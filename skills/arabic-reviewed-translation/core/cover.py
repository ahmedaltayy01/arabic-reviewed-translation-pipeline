"""The front page, in the manner of Arabic bindings: black leather, foils of gold, silver and one colour pressed into it, and
the name of the book in Arabic and in English. The colour (red, green or brown) and the script of the Arabic (thuluth or
naskh) are chosen by the person, from the picture that choices() makes.

The page has three parts, as the opening pages of old copies of the Qurʾān have: a field for the title, a free field in
the middle for the English, and a field for the author. Everything is drawn here from nothing, in millimetres on a page of
170 by 240: the ornament in arabesque.py, the Arabic lettering in khatt.py and the leather and the foils in foil.py. The
words are outlines and not text, so their ink can be measured exactly, and a long title is broken or made smaller until
every letter lies inside its field."""

import copy
import functools
import hashlib
import io
import itertools
import json
import os
import re
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import arabesque as A
from . import foil, khatt, letters
from . import ornament as O

W, H, MID = 170.0, 240.0, 85.0
DPI = 300
COLOURS = {'red': '#5E141B', 'green': '#0E3B2E', 'brown': '#4A2C12'}  # the coloured foil. The first is the usual one

EDGE, BORDER = 16.0, 5.4  # the middle line of the border, from the edge of the page, and half its width
INNER = 24.9  # where the free page begins inside the frame
BAR = 1.45  # half the width of the bars that part the page
UPPER, LOWER = 113.5, 169.0  # the two bars, if nothing asks for more room in the middle


class Room:
    """the free room inside a field: every place that is far enough from its edge"""

    STEP = 0.25

    def __init__(self, points, away):
        im = Image.new('L', (int(W / self.STEP) + 1, int(H / self.STEP) + 1), 0)
        ImageDraw.Draw(im).polygon([(x / self.STEP, y / self.STEP) for x, y in points], fill=1)
        self.free = ~khatt.thick(~np.asarray(im, bool), 0, away / self.STEP)

    def ink(self, line, em, cx, base):
        """the cells of the page under the ink of a line, with the signs that it has so far"""
        g, L = khatt.Grid(0, 0, 0, 0, self.STEP / em), line.look
        g.x0, g.y1, (g.h, g.w) = (line.left + line.right) / 2 - cx / em, base / em, self.free.shape
        return g.lay(line.letters, L.pen) | g.lay(line.signs, L.sign_pen)

    def beside(self, lines, away=0.7):
        """the room that other lines leave"""
        new = copy.copy(self)
        for x in lines:
            new.free = new.free & ~khatt.thick(self.ink(*x), 0, away / self.STEP)
        return new

    def seen_from(self, line, em, cx, base):
        """the room as a line sees it, in its own measures: a function of x and y"""
        mid = (line.left + line.right) / 2
        return lambda x, y: self.has(cx + (x - mid) * em, base - y * em)

    def has(self, x, y):
        i, j = np.rint(y / self.STEP).astype(int), np.rint(x / self.STEP).astype(int)
        h, w = self.free.shape
        good = (i >= 0) & (j >= 0) & (i < h) & (j < w)
        return good & self.free[np.clip(i, 0, h - 1), np.clip(j, 0, w - 1)]

    def width(self, y0, y1):
        """how wide the room is between two heights, the same to both sides of the middle"""
        shut = np.nonzero(~self.free[int(y0 / self.STEP) : int(y1 / self.STEP) + 2].all(0))[0] * self.STEP
        return 2 * np.abs(shut - MID).min()

    def place(self, line, em, base, play=0):
        """where the middle of a line has to stand so that all its letters lie in the room, as near to the middle of the
        page as it can be and not more than play from it. None if there is no such place"""
        g = khatt.Grid(line.left - 0.05, line.foot - 0.05, line.right + 0.05, line.top + 0.05, self.STEP / em)
        i, j = np.nonzero(g.lay(line.letters, line.look.pen))
        x, y = MID + (g.x0 + j * g.step - (line.left + line.right) / 2) * em, base - (g.y1 - i * g.step) * em
        for d in sorted(np.arange(-play, play + 0.1, 0.5), key=abs):
            if self.has(x + d, y).all():
                return MID + float(d)


# a row does not end with one of these if it can be helped, because they belong to the word after them
IN_NAMES = set('ibn bin bint abd ʿabd abu abi abū abī umm al عبد بن ابن بنت أبو أبي أبا أم ذو ذي آل'.split())
IN_TITLES = set('of the a an and in on to for from with by or at في من على إلى عن أن إن لا ما هو هي الذي التي'.split())


def rows_of(words, count, wide):
    """the words in this many rows of about the same width, broken where it reads well. wide(word): its width with the
    space after it. None if there are not so many words"""
    if count > len(words):
        return None
    ends = list(itertools.accumulate((wide(w) for w in words), initial=0))
    bare = [''.join(c for c in w if c not in khatt.SIGNS).strip('.,:;*').lower() for w in words]
    bad = [0.6 if w in IN_NAMES else 0.25 if w in IN_TITLES else 0 for w in bare]
    for i, (w, after) in enumerate(itertools.pairwise(bare)):
        if after.startswith('ال') and not w.startswith(('ال', 'وال', 'بال', 'لل')):  # as in ahl al-ʿilm
            bad[i] = max(bad[i], 0.2)
        if letters.HONOUR.match(after) or ' '.join(words[: i + 1]).count('(') > ' '.join(words[: i + 1]).count(')'):
            bad[i] = 0.6
    # for every number of words that are placed: {how bad the breaks are: (the widest row, where the rows end)}
    placed = {0: {0: (0, ())}}
    for row in range(1, count + 1):
        new = {}
        for i, ways in placed.items():
            for j in range(i + 1, len(words) - count + row + 1) if row < count else (len(words),):
                for cost, (most, cut) in ways.items():
                    way, cost = (max(most, ends[j] - ends[i]), (*cut, j)), round(cost + (bad[j - 1] if row < count else 0), 2)
                    at = new.setdefault(j, {})
                    at[cost] = min(at.get(cost, way), way)
        placed = new
    _, cut = min((most * (1 + cost), cut) for cost, (most, cut) in placed[len(words)].items())
    return [' '.join(words[i:j]) for i, j in itertools.pairwise((0, *cut))]


def lines_of(x):
    """a setting that is a list of lines, or one line"""
    return [line for each in ([x] if isinstance(x, str) else x or []) if (line := letters.visible(str(each)))]


class Front:
    """one front page. cfg: the settings of the book. state: the line at the foot. fonts: the folder of the fonts.
    folder: where a font of the person lies. None if it is not to be used"""

    def __init__(self, cfg, state, fonts, folder='', dpi=DPI):
        self.cfg, self.state, self.mm = cfg, state, dpi / 25.4
        look = cfg.get('design', {})
        colour = str(look.get('front_colour') or '').strip()
        self.accent = colour if re.fullmatch('#[0-9A-Fa-f]{6}', colour) else COLOURS.get(colour.lower(), COLOURS['red'])
        font = lambda name: os.path.join(fonts, name)
        hand = khatt.HANDS.get(str(look.get('title_hand') or '').strip().lower(), khatt.HANDS['thuluth'])
        own = own_font(cfg, folder)
        self.chosen = self.hand = (khatt.OWN_FONT, own) if own else (hand, font(hand.font))
        self.spare = khatt.SPARE, font(khatt.SPARE.font)
        self.CAPS, self.NAMES = font('Cinzel_700Bold.ttf'), font('SpectralSC_700Bold.ttf')
        self.PLAIN, self.SLANT = font('GentiumBookPlus_400Regular.ttf'), font('GentiumBookPlus_400Regular_Italic.ttf')
        self.flat, self.high = A.Art(), A.Art()  # what is pressed into the leather, and what stands up from it
        self.lettering = []  # the Arabic lines: (line, size of the font, middle, the line it stands on)
        self.made = {}

    # ------------------------------------------------------------ Arabic
    def written(self, *texts):
        """the words of these lines as they can be written in the hand that was chosen, or in the spare one if that hand does
        not have all their letters. From here on self.hand is that hand"""
        for self.hand, change in (self.chosen, str), (self.chosen, khatt.usual), (self.spare, str):
            said = [change(khatt.clean(x)) for x in texts]
            if all(khatt.writes(self.hand[1], x) for x in said):
                break
        return [[w for w in x.split() if letters.drawn(w, self.hand[1])] for x in said]

    def line(self, text, want=0.0, pen=1.0, sign_pen=1.0, **look):
        """a line of lettering, measured. Each is made once. pen, sign_pen: the width of the pens, as a part of what the
        hand has for a title"""
        hand, font = self.hand
        key = (font, text, round(want, 2), pen, sign_pen, *sorted(look.items()))
        if key not in self.made:
            own = khatt.Look(**hand.look)
            look = {**hand.look, **look, 'pen': own.pen * pen, 'sign_pen': own.sign_pen * sign_pen}
            self.made[key] = khatt.Line(font, text, khatt.Look(**look), want, hand.stroke)
        return self.made[key]

    def natural(self, text, **look):
        line = self.line(text, **look)
        return line.right - line.left

    @staticmethod
    def seat(rows, room):
        """the rows with their vowel signs. No sign may leave the field or come near another row. -> the rows, and whether
        every sign has found a place by its letter"""
        rows, good = [(x.copy(), *place) for x, *place in rows], True
        for i, row in enumerate(rows):
            later = [(x.copy(), *place) for x, *place in rows[i + 1 :]]
            for x, *_ in later:
                x.signs = []  # they have no place yet
            good = row[0].sit(room.beside(rows[:i] + later).seen_from(*row)) and good
        return rows, good

    LARGE = 20.0  # from this size on, in mm, the words of a title stand close together
    BOLD = {'word_gap': 0.17}
    EVEN = {'apart': 0.32, 'word_gap': 0.20}
    SECOND = {'pen': 0.84, 'sign_pen': 1.2, 'near': 0.10, 'apart': 0.27, 'word_gap': 0.18, 'strip': 0.10, 'long_fatha': 0}

    def title(self, points):
        """the Arabic name of the book. Of all the ways to break it into rows, the one is taken that covers most of the
        field, and every row is stretched towards the width of the field. The first part is the large one"""
        one, two = self.written(self.cfg['title'].get('ar_1', ''), self.cfg['title'].get('ar_2', ''))
        if not one:
            one, two = two, []
        if not one:
            return
        room = Room(points, 3.3)  # from the middle of the edge, which is 3 wide
        rows = np.nonzero(room.free.sum(1) * Room.STEP > 60)[0] * Room.STEP
        top, foot, widest = rows[0] + 0.3, rows[-1] - 0.3, room.free.sum(1).max() * Room.STEP - 3
        plans = {}
        for n in range(1, min(5, len(one)) + 1):
            a = [self.line(r) for r in rows_of(one, n, lambda w: self.natural(w) + 0.06)]
            for m in range(1, min(3, len(two)) + 1) if two else (0,):
                b = [self.line(r, **self.SECOND) for r in rows_of(two, m, lambda w: self.natural(w, **self.SECOND) + 0.12)] if two else []
                for share in (0.47, 0.56, 0.64, 0.72) if two else (0,):
                    em = min(56.0, widest / max(x.right - x.left for x in a))
                    most = 0.98 * widest / max((x.right - x.left for x in b), default=1)
                    while em > 2:
                        small = min(share * em, most)
                        high = sum((x.top - x.foot) * em for x in a) + sum((x.top - x.foot) * small for x in b)
                        if high + self.between(n, m) <= foot - top:
                            break
                        em *= 0.985
                    plans[n, m, round(em, 1), round(small, 1)] = a, b, em, small
        # what each of them covers at most. They are tried in that order, until no other can be better. The second part
        # counts for less, so that the first stays the large one
        area = lambda x, e: e * e * self.reach(x, e, widest)
        cover = lambda a, b, em, small: sum(area(x, em) for x in a) + 0.6 * sum(area(x, small) for x in b)
        best, spare, self.tries = (0, None), None, 0
        for _, a, b, em, small in sorted(((cover(*p), *p) for p in plans.values()), key=lambda p: -p[0]):
            for k, wide in itertools.product(0.97 ** np.arange(-3, 30), (False, True)):
                if cover(a, b, em * k, small * k) <= best[0] or self.tries > 160 and (best[1] or spare):
                    break
                self.tries += 1
                done = self.rows(room, top, foot, widest, [x.text for x in a], [x.text for x in b], em * k, small * k, wide)
                done, good = self.seat(done, room) if done else (None, False)
                spare = done or spare  # if nothing is right for every sign, this is better than no title
                if good:
                    real = sum(e * e * (x.right - x.left) * (1 if i < len(a) else 0.6) for i, (x, e, _, _) in enumerate(done))
                    best = max(best, (real, done), key=lambda p: p[0])
                    break
        best = best if best[1] else (0, spare)
        if not best[1]:
            raise ValueError('the title does not fit its field')
        self.lettering += best[1]

    @staticmethod
    def between(n, m):
        return 1.8 * (n - 1) + (4.4 if m else 0) + 1.6 * max(0, m - 1)

    @staticmethod
    def reach(line, em, widest):
        """how wide a row can become when it is stretched, in parts of the size of its letters"""
        wide = line.right - line.left
        more = min(1.05, 0.35 * wide + 0.45) * (2 if len(line.text.split()) > 3 else 1) if khatt.joints(line.text) else 0
        return min(widest / em, wide + more)

    def rows(self, room, top, foot, widest, a, b, em, small, wide):
        """the rows of the title at their places, each as wide as the field is there. None if one does not fit. wide: every
        row has room for all its signs, over and under its letters. If not, they stand between the letters of the rows"""
        rows = [(r, em, self.BOLD if em >= self.LARGE else self.EVEN) for r in a] + [(r, small, self.SECOND) for r in b]
        plain = [self.line(r, **k) for r, _, k in rows]
        most = [self.reach(x, e, widest) for x, (_, e, _) in zip(plain, rows)]
        full = [self.line(r, self.near(w), **k) for (r, _, k), w in zip(rows, most)]  # a stretched word can be lower than a plain one
        span = [x.extent() if wide else (x.top, x.low if x is full[-1] else x.foot) for x in full]
        high = sum((t - f) * e for (t, f), (_, e, _) in zip(span, rows)) + self.between(len(a), len(b))
        if high > foot - top:
            return None
        more = min(4.0, (foot - top - high) / 4) if b else 0  # free height goes between the two parts as well
        y, out = (top + foot - high - more) / 2, []
        for i, (r, e, k) in enumerate(rows):
            base, natural, left = y + span[i][0] * e, plain[i].right - plain[i].left, room.beside(out)
            for want in np.linspace(most[i], natural, 9) if most[i] > natural * 1.03 else (0.0,):
                line = self.line(r, self.near(want), **k)
                cx = left.place(line, e, base, 3)
                if cx is not None:
                    break
            else:
                return None
            out.append((line, e, cx, base))
            y += (span[i][0] - span[i][1]) * e + (4.4 + more if i == len(a) - 1 else 1.8 if i < len(a) else 1.6)
        return out

    @staticmethod
    def near(width):
        """a width in steps, so that a line that was made once can serve again"""
        return round(float(width) * 32) / 32

    def spread(self, name, wide):
        """a name that takes the width that it is given: its words stand further apart, and then its strokes are drawn out, both
        as far as it looks natural"""
        words = len(name.split())
        apart = self.NAME['apart'] + round(min(0.3, max(0, wide - self.natural(name, **self.NAME)) / 2 / max(1, words - 1)), 2)
        look = {**self.NAME, 'apart': apart}
        return self.line(name, self.near(min(wide, self.natural(name, **look) + 0.9)), **look)

    NAME = {'pen': 0.84, 'sign_pen': 1.15, 'near': 0.10, 'apart': 0.33, 'word_gap': 0.22, 'strip': 0.14, 'fatha': 3, 'long_fatha': 0}

    def author(self, room):
        """the field of the author: a small word, the name in Arabic as wide as the field allows, and the name in English"""
        P = self.cfg['people']
        (arabic,), english = self.written(P.get('author_ar', '')), letters.visible(P.get('author', '')).split()
        rows = np.nonzero(room.free.sum(1) * Room.STEP > 60)[0] * Room.STEP
        top, foot = rows[0], rows[-1]
        if english:
            sizes = (16, 1), (15, 1), (14, 1), (13, 1), (12, 1), (11, 1), (11.5, 2), (10.5, 2), (9.5, 2), (9.5, 3), (8.5, 3), (7.5, 3), (6.5, 4), (5.5, 4), (4.5, 4)
            if not arabic:  # the name stands alone in the field
                sizes = (22, 1), (20, 1), (18, 1), (20, 2), (18, 2), *sizes
            for size, n in ((x, n) for x, n in sizes if n <= len(english)):
                lines = [letters.Line(self.NAMES, r, size, 0.03) for r in rows_of(english, n, lambda w: len(w) + 1)]
                lead = size * 0.3528 * 1.18
                if max(x.width for x in lines) <= (room.width(foot - lines[0].rise - lead * (n - 1), foot - 0.6) - 3 if arabic else 94):
                    break
            high = lines[0].rise + lead * (len(lines) - 1)
            y = (foot - 0.2 if arabic else (top + foot + high) / 2) - lead * (len(lines) - 1)
            foot = y - lines[0].rise - 1.7
            for x in lines:
                self.words(x, MID, y)
                y += lead
        if not arabic:
            return
        by, size = self.line('تَأْلِيفُ', **self.NAME).finish(), 5.6
        high, low = by.extent()
        self.lettering.append((by, size, MID, top - 1.2 + high * size))  # the field is highest in its middle
        top += (high - low) * size - 0.4
        widest, plans = room.free.sum(1).max() * Room.STEP - 5, []
        for n in (1, 2)[: len(arabic)]:
            lines = [self.line(r, **self.NAME) for r in rows_of(arabic, n, lambda w: self.natural(w, **self.NAME) + 0.3)]
            high = sum(x.extent()[0] - x.extent()[1] for x in lines)
            em = min(widest / max(x.right - x.left for x in lines), (foot - top - 0.8 * (n - 1)) / high)
            plans.append((em * (1 if n == 1 else 0.85), n, em, [x.text for x in lines]))
        _, n, em, said = max(plans)
        for _ in range(60):
            lines = [self.spread(r, widest / em) for r in said]
            high = sum((x.extent()[0] - x.extent()[1]) * em for x in lines) + 0.8 * (n - 1)
            y, places = (top + foot - high) / 2, []
            for x in lines:
                places.append((x, em, MID, y + x.extent()[0] * em))
                y += (x.extent()[0] - x.extent()[1]) * em + 0.8
            places, good = self.seat(places, room)
            if good and high <= foot - top + 0.1 and all(room.place(x, e, base) is not None for x, e, _, base in places):
                break
            em *= 0.98
        self.lettering += places

    # ------------------------------------------------------------ English
    def words(self, line, cx, base, colour=A.GOLD):
        art = self.high if colour == A.GOLD else self.flat
        art.out.append(f'<path d="{line.path(cx, base)}" fill="{colour}"/>')

    def note(self, text, size):
        """a line in which *these words* are slanted -> its parts and its width"""
        parts = [letters.Line(self.SLANT if k % 2 else self.PLAIN, p, size) for k, p in enumerate(text.split('*')) if p]
        return parts, sum(p.advance for p in parts)

    def notes(self):
        """the lines under the English name, broken into rows that fit -> [(parts, width)], and the size of their letters"""
        words = []
        for line in lines_of(self.cfg['title'].get('note')):
            words.append([])
            slanted = False
            for w in line.split():  # every word gets its own asterisks, so that a line can be broken anywhere
                before, slanted = slanted, slanted ^ (w.count('*') % 2)
                words[-1].append('*' * before + w + '*' * slanted)
        for size, most in ((11.5, 2), (10.5, 5), (9.5, 7), (8.5, 99)):
            rows = []
            for line in words:
                for n in range(1, len(line) + 1):
                    broken = [self.note(r, size) for r in rows_of(line, n, lambda w: self.note(w + ' ', size)[1])]
                    if max(wide for _, wide in broken) < 106:
                        break
                rows += broken
            if len(rows) <= most:
                break
        return rows, size

    def english(self, top, foot, least=10):
        """the English name of the book and the lines under it, between the two crests. A short name may be larger than 24
        points if air is left around it. least: the smallest size. -> whether it fits"""
        T = self.cfg['title']
        words, given = letters.visible(T.get('en', '')).split(), lines_of(T.get('en_lines'))
        rows, small = self.notes()
        if not words and not rows:
            return True
        face = self.CAPS if letters.font(self.CAPS).has(' '.join(words)) else self.NAMES
        lead, step = lambda size: size * 0.3528 * 1.30, small * 0.47
        plans = [given] if given and ' '.join(given).split() == words else []
        plans += [x for n in range(1, 6 if least >= 10 else 9) if (x := rows_of(words, n, lambda w: len(w) + 1))]
        for size in (x for x in (32, 30, 28, 26, 24, 22.5, 21, 19.5, 18, 16.5, 15, 13.5, 12, 11, 10, 9, 8, 7, 6, 5) if x >= least):
            under = 2.9 + 0.1 * size + step * len(rows) if rows else 0
            for plan in plans or [[]]:
                lines = [letters.Line(face, r, size, 0.03) for r in plan]
                high = (lines[0].rise + lead(size) * (len(lines) - 1) if lines else 0) + under
                if max((x.width for x in lines), default=0) <= (111 if size <= 24 else 100) and high <= (foot - top) * (1 if size <= 24 else 0.72):
                    y = (top + foot - high) / 2 + (lines[0].rise if lines else 0)
                    for x in lines:
                        self.words(x, MID, y)
                        y += lead(size)
                    y += 2 + 0.1 * size + step - (lead(size) if lines else 0)
                    for parts, wide in rows:
                        x = MID - wide / 2
                        for p in parts:
                            if p.width:
                                self.words(p, x + (p.left + p.right) / 2 * p.k, y, A.SILVER)
                            x += p.advance
                        y += step
                    return True
        return False

    def plaque(self):
        """the line that says what this copy is, on a small plate in the border at the foot"""
        said = letters.visible(self.state or '').split()
        if not said:
            return
        y, make = H - EDGE, lambda n, size: [letters.Line(self.NAMES, r, size, 0.04) for r in rows_of(said, n, lambda w: len(w) + 1)]
        for n, size, most in ((1, 9.0, 60), *((min(2, len(said)), x, 96) for x in (8.4, 7.4, 6.8, 6.2, 5.6, 5, 4.4, 3.8, 3.2))):
            lines = make(n, size)
            if max(x.width for x in lines) <= most:
                break
        half, high = max(x.width for x in lines) / 2 + 7.5, 5.0 if len(lines) == 1 else 6.0
        plate = A.field(MID, y, half, high, 3.2, 1.9, 0.8, 1.6, 0.9)
        self.flat.add(plate, A.RED, A.GOLD, 1.9, 'miter')
        self.flat.add(plate, None, A.SILVER, 0.8, 'miter')
        step = lines[0].size * 0.3528 * 1.25
        rise = letters.Line(self.NAMES, 'E', lines[0].size).rise
        for k, x in enumerate(lines):
            self.words(x, MID, y + rise / 2 + (k - (len(lines) - 1) / 2) * step)

    # ------------------------------------------------------------ the page
    def frame(self, bars):
        """the rules and the border round the page, and the bars that part it"""
        a = self.flat
        box = lambda d: [(d, d), (W - d, d), (W - d, H - d), (d, H - d)]
        for d, colour, wide in ((5.5, A.GOLD, 1.0), (7.55, A.RED, 1.9), (8.9, A.GOLD, 0.55)):
            a.add(box(d), None, colour, wide, 'miter')
        e, far = EDGE, 2 * EDGE
        for place, long in ((f'translate({e} {e})', W - far), (f'translate({e} {H - e})', W - far), (f'translate({e} {e}) rotate(90)', H - far), (f'translate({W - e} {e}) rotate(90)', H - far)):
            a.out.append(A.band(long, BORDER).svg(place))
        for x in (e, W - e):
            for y in (e, H - e):
                A.corner(a, x, y, BORDER + 0.6)
        d = INNER - BAR
        lines = f'M{d},{d}H{W - d}V{H - d}H{d}Z' + ''.join(f'M{d},{y}H{W - d}' for y in bars)
        for colour, wide in ((A.GOLD, 2.9), (A.SILVER, 1.6)):
            a.out.append(f'<path d="{lines}" fill="none" stroke="{colour}" stroke-width="{wide}"/>')

    def panel(self, top, foot, cut, lobe, tip, side, soft, edge, leaves):
        """a red field with its corners, between two heights -> its edge"""
        out = edge / 2 + 1.6
        points = A.field(MID, (top + foot) / 2, MID - INNER - out - side / 2, (foot - top) / 2 - out - tip / 2, cut, lobe, tip, side, soft)
        self.flat.add(points, A.RED, A.GOLD, edge, 'miter')
        self.flat.add(points, None, A.SILVER, edge * 0.52, 'miter')
        for x, sx in ((INNER, 1), (W - INNER, -1)):
            for y, sy in ((top, 1), (foot, -1)):
                A.spandrel(self.flat, x, y, sx, sy, leaves)
        return points

    def compose(self):
        P, T = self.cfg['people'], self.cfg['title']
        titled = any(self.written(T.get('ar_1', ''), T.get('ar_2', '')))
        named = any(self.written(P.get('author_ar', ''))) or bool(letters.visible(P.get('author', '')))
        first, last = INNER, H - INNER
        lower = LOWER if named else last + BAR
        # the English name comes as near to its usual size as it can. Then the field of the title gives way to it
        wide = [(21, 0, 0.74), (21, 0, 0.62), (21, 4, 0.62)]
        for least, less, crest in (*wide, (10, 0, 0.74), (10, 4, 0.74), (10, 8, 0.66), (10, 12, 0.0), (10, 20, 0.0), (5, 24, 0.0)):
            upper = UPPER - less if titled else first - BAR
            self.high = A.Art()
            room = 12.6 * crest + 1.8 if crest else 3.5
            if self.english(upper + BAR + room, lower - BAR - room, least):
                break
        self.frame([y for y, there in ((upper, titled), (lower, named)) if there])
        if titled:
            self.title(self.panel(first, upper - BAR, 13.5, 6.6, 2.4, 1.8, 2.6, 3.1, 0.62))
        if named:
            points = self.panel(lower + BAR, last, 9.5, 4.8, 1.6, 1.6, 2.2, 2.7, 0.46)
            self.author(Room(points, 2.6))
        if crest:
            A.crest(self.flat, MID, upper + BAR + 11.8 * crest, 1, crest)
            A.crest(self.flat, MID, lower - BAR - 11.8 * crest, -1, crest)
        self.plaque()

    def sheets(self):
        """where every foil lies, from 0 to 1: gold, red and silver in one sheet of three, and the raised lettering"""
        self.compose()
        head = f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:g}mm" height="{H:g}mm" viewBox="0 0 {W:g} {H:g}"><rect width="{W:g}" height="{H:g}" fill="#000"/>'
        pages = O.pictures([head + a.svg() + '</svg>' for a in (self.flat, self.high)], round(self.mm * 25.4))
        flat, high = (np.asarray(Image.open(io.BytesIO(p)).convert('RGB'), np.float32) / 255 for p in pages)
        for sheet in flat, high:  # a page is not a whole number of cells wide and high, and its white paper shows at the end
            sheet[-1], sheet[:, -1] = 0, 0
        h, w = flat.shape[:2]
        raised = high[..., 0].copy()
        for line, em, cx, base in self.lettering:
            np.maximum(raised, line.sheet(em * self.mm, cx * self.mm, base * self.mm, w, h), out=raised)
        return flat, raised

    def bound(self, flat, raised):
        """the page in its leather and its foils"""
        gold, red, silver = (flat[..., k] * (1 - raised) for k in range(3))
        return Image.fromarray(foil.bind(gold, red, silver, raised, self.mm, self.accent))


# ---------------------------------------------------------------- what the makers of the files ask for
@functools.cache
def code():
    """a mark of the code that draws the page, so that an older picture is not used after a change"""
    here, mark = os.path.dirname(os.path.abspath(__file__)), hashlib.sha1()
    for name in ('arabesque', 'cover', 'foil', 'khatt', 'letters'):
        with open(os.path.join(here, name + '.py'), 'rb') as x:
            mark.update(x.read())
    return mark.hexdigest()


def drawn(cfg, state, fonts, folder, dpi):
    """-> a front page and where its foils lie. A font of the person that cannot be used is left aside"""
    try:
        front = Front(cfg, state, fonts, folder, dpi)
        return front, *front.sheets()
    except Exception:
        if not own_font(cfg, folder):
            raise
        front = Front(cfg, state, fonts, None, dpi)
        return front, *front.sheets()


def own_font(cfg, folder):
    """the file with a font of the person, if there is one"""
    name = cfg.get('design', {}).get('title_font')
    file = folder is not None and name and os.path.join(folder, str(name))
    return file if file and os.path.isfile(file) else ''


def front_page(cfg, state, fonts, folder='', dpi=DPI):
    """-> the front page as a JPEG picture. It takes some seconds, so it is kept for the next time"""
    look = cfg.get('design', {})
    own, mark = own_font(cfg, folder), ''
    if own:
        with open(own, 'rb') as x:
            mark = hashlib.sha1(x.read()).hexdigest()
    what = [cfg.get('title'), cfg.get('people'), state, look.get('front_colour'), look.get('title_hand'), mark, dpi, code()]
    key = hashlib.sha1(json.dumps(what, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    kept = os.path.join(tempfile.gettempdir(), 'arabic-front-pages', key + '.jpg')
    if os.path.exists(kept):
        with open(kept, 'rb') as x:
            return x.read()
    front, *sheets = drawn(cfg, state, fonts, folder, dpi)
    im, out = front.bound(*sheets), io.BytesIO()
    im.save(out, 'JPEG', quality=88, optimize=True, dpi=(dpi, dpi))
    try:
        os.makedirs(os.path.dirname(kept), exist_ok=True)
        with open(kept + '.part', 'wb') as x:
            x.write(out.getvalue())
        os.replace(kept + '.part', kept)
    except OSError:
        pass
    return out.getvalue()


def choices(cfg, state, fonts, folder=''):
    """-> one JPEG picture of all front pages that the person can choose from, each with its name over it, and whether the
    hands differ. In a font of the person, or with letters that only the spare font has, they look the same"""
    look, made = {**cfg.get('design', {}), 'front_colour': ''}, []
    for hand in khatt.HANDS:
        front, *sheets = drawn({**cfg, 'design': {**look, 'title_hand': hand}}, state, fonts, folder, 110)
        differs = any(line.path == os.path.join(fonts, khatt.HANDS[hand].font) for line, *_ in front.lettering)
        for colour, front.accent in COLOURS.items():
            made.append((f'{colour.capitalize()}, {hand}' if differs else colour.capitalize(), front.bound(*sheets)))
        if not differs:
            break
    wide, high, gap, head = 600, round(600 * H / W), 28, 50
    rows = (len(made) + len(COLOURS) - 1) // len(COLOURS)
    sheet = Image.new('RGB', (len(COLOURS) * (wide + gap) + gap, rows * (high + head + gap // 2) + gap // 2), '#F4F2ED')
    draw, font = ImageDraw.Draw(sheet), ImageFont.truetype(os.path.join(fonts, 'GentiumBookPlus_700Bold.ttf'), 30)
    for k, (said, im) in enumerate(made):
        x, y = gap + k % len(COLOURS) * (wide + gap), k // len(COLOURS) * (high + head + gap // 2)
        draw.text((x + wide / 2, y + head / 2 + 4), said, '#222', font, 'mm')
        sheet.paste(im.resize((wide, high), Image.Resampling.LANCZOS), (x, y + head))
    out = io.BytesIO()
    sheet.save(out, 'JPEG', quality=88, optimize=True)
    return out.getvalue(), differs
