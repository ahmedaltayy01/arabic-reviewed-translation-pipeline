"""The front page, in the manner of Arabic bindings: black leather, foils of gold, red and silver pressed into it, and the
name of the book in Arabic and in English.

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
from PIL import Image, ImageDraw

from . import arabesque as A
from . import foil, khatt, letters
from . import ornament as O

W, H, MID = 170.0, 240.0, 85.0
DPI = 300
ACCENT = '#5E141B'  # the red foil

EDGE, BORDER = 16.0, 5.4  # the middle line of the border, from the edge of the page, and half its width
INNER = 24.9  # where the free page begins inside the frame
BAR = 1.45  # half the width of the bars that part the page
UPPER, LOWER = 116.5, 174.5  # the two bars, if nothing asks for more room in the middle


class Room:
    """the free room inside a field: every place that is far enough from its edge"""

    STEP = 0.25

    def __init__(self, points, away):
        im = Image.new('L', (int(W / self.STEP) + 1, int(H / self.STEP) + 1), 0)
        ImageDraw.Draw(im).polygon([(x / self.STEP, y / self.STEP) for x, y in points], fill=1)
        self.free = ~khatt.thick(~np.asarray(im, bool), 0, away / self.STEP)

    def ink(self, line, em, cx, base):
        """the cells of the page under the ink of a line, with the signs and ornaments that it has so far"""
        g, L = khatt.Grid(0, 0, 0, 0, self.STEP / em), line.look
        g.x0, g.y1, (g.h, g.w) = (line.left + line.right) / 2 - cx / em, base / em, self.free.shape
        return g.lay(line.letters, L.pen) | g.lay(line.signs, L.sign_pen) | g.lay(line.ornaments, L.small_pen)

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
    space after it"""
    each, best = [wide(w) for w in words], None
    bare = [''.join(c for c in w if c not in khatt.SIGNS).strip('.,:;').lower() for w in words]
    bad = [0.6 if w in IN_NAMES else 0.25 if w in IN_TITLES else 0 for w in bare]
    for cut in itertools.combinations(range(1, len(words)), count - 1):
        rows = list(zip((0, *cut), (*cut, len(words))))
        most = max(sum(each[i:j]) for i, j in rows) * (1 + sum(bad[j - 1] for j in cut))
        if best is None or most < best[0]:
            best = most, [' '.join(words[i:j]) for i, j in rows]
    return best[1] if best else None


class Front:
    """one front page. cfg: the settings of the book. state: the line at the foot. fonts: the folder of the fonts"""

    def __init__(self, cfg, state, fonts, folder='', dpi=DPI):
        self.cfg, self.state, self.mm = cfg, state, dpi / 25.4
        look = cfg.get('design', {})
        colour = str(look.get('front_colour') or '')
        self.accent = colour if re.fullmatch('#[0-9A-Fa-f]{6}', colour) else ACCENT
        font = lambda name: os.path.join(fonts, name)
        self.small = font(khatt.HANDS['thuluth'].font)  # the ornaments come from this font in every hand
        hand = khatt.HANDS.get(look.get('title_hand') or 'thuluth', khatt.HANDS['thuluth'])
        own = look.get('title_font') and os.path.join(folder, look['title_font'])
        if own and os.path.exists(own):
            self.hands = [(khatt.OWN_FONT, own)] * 2
        else:  # the hand of the title, and the hand of the smaller lines
            self.hands = [(h, font(h.font)) for h in (hand, khatt.HANDS.get(hand.lines, hand))]
        self.spare = khatt.SPARE, font(khatt.SPARE.font)
        self.CAPS, self.NAMES = font('Cinzel_700Bold.ttf'), font('SpectralSC_700Bold.ttf')
        self.PLAIN, self.SLANT = font('GentiumBookPlus_400Regular.ttf'), font('GentiumBookPlus_400Regular_Italic.ttf')
        self.flat, self.high = A.Art(), A.Art()  # what is pressed into the leather, and what stands up from it
        self.lettering = []  # the Arabic lines: (line, size of the font, middle, the line it stands on)
        self.made = {}

    # ------------------------------------------------------------ Arabic
    def line(self, text, want=0.0, small=False, pen=1.0, sign_pen=1.0, **look):
        """a line of lettering, measured. Each is made once. small: a smaller line under the title. pen, sign_pen: the
        width of the pens, as a part of what the hand has for a title"""
        key = (text, round(want, 2), small, pen, sign_pen, *sorted(look.items()))
        if key not in self.made:
            hand, font = self.hands[small]
            if not letters.font(font).has(khatt.bare(text)):
                hand, font = self.spare
            own = khatt.Look(**hand.look)
            look = {**look, 'pen': own.pen * pen, 'sign_pen': own.sign_pen * sign_pen, 'fill': own.fill and look.get('fill', True)}
            self.made[key] = khatt.Line(font, text, khatt.Look(**{**hand.look, **look}), want, hand.stroke, self.small)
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

    LARGE = 20.0  # from this size on, in mm, the lettering is filled with ornaments
    BOLD = {'hole': 0.094, 'air': 0.050}
    EVEN = {'word_gap': 0.12, 'word_nest': 0.20, 'fill': False}
    SECOND = {'small': True, 'pen': 0.84, 'sign_pen': 1.2, 'word_gap': 0.12, 'word_nest': 0.16, 'fill': False, 'long_fatha': 0}

    def title(self, points):
        """the Arabic name of the book. Of all the ways to break it into rows, the one is taken that covers most of the
        field, and every row is stretched towards the width of the field. The first part is the large one"""
        T = self.cfg['title']
        one, two = T.get('ar_1', '').split(), T.get('ar_2', '').split()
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
                    most = 0.95 * widest / max((x.right - x.left for x in b), default=1)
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
        for i, row in enumerate(best[1]):
            row[0].adorn(room.beside(best[1][:i] + best[1][i + 1 :]).seen_from(*row))
        self.lettering += best[1]
        # a title that leaves much of its field free stands between two crests
        over = min(base - line.top * size for line, size, _, base in best[1]) - top
        under = foot - max(base - line.low * size for line, size, _, base in best[1])
        self.free = over, under
        if min(over, under) > 11:
            A.crest(self.flat, MID, top + 1.4, -1, 0.9)
            A.crest(self.flat, MID, foot - 1.4, 1, 0.9)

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

    def author(self, room, top, foot):
        """the field of the author: a small word, the name in Arabic and the name in English"""
        P = self.cfg['people']
        arabic, english = P.get('author_ar', '').strip(), P.get('author', '').strip()
        if english:
            for size, n in ((13.5, 1), (12.5, 1), (11.5, 1), (10.5, 1), (10.5, 2), (9.5, 2), (8.5, 2), (8.5, 3), (7.5, 3)):
                rows = rows_of(english.split(), n, lambda w: len(w) + 1)
                lines = [letters.Line(self.NAMES, r, size, 0.03) for r in rows or ()]
                low = foot - (4.4 if n > 1 else 5.2)  # where the last row stands if there is an Arabic name over it
                if lines and max(x.width for x in lines) <= (room.width(low - lines[0].rise, low) - 4 if arabic else 92):
                    break
            lead = size * 0.3528 * 1.18
            high = lines[0].rise + lead * (len(lines) - 1)
            y = (foot - 5.2 if arabic else (top + foot + high) / 2) - lead * (len(lines) - 1)
            if arabic and len(lines) > 1:
                y += 0.8
            foot = y - lines[0].rise - 1.6
            for x in lines:
                self.words(x, MID, y)
                y += lead
        if not arabic:
            return
        look = {'small': True, 'pen': 0.72, 'sign_pen': 1.15, 'word_gap': 0.17, 'word_pull': 0.3, 'word_nest': 0.06, 'fill': False, 'fatha': 3, 'long_fatha': 0}
        by, size = self.line('تَأْلِيفُ', **look), 6.4
        top += 3.9
        self.lettering.append((by.finish(), size, MID, top + by.top * size))
        top += (by.top - by.foot) * size + 0.6
        plans = []
        for n in (1, 2)[: len(arabic.split())]:
            lines = [self.line(r, **look).finish() for r in rows_of(arabic.split(), n, lambda w: self.natural(w, **look) + 0.17)]
            wide, high = max(x.right - x.left for x in lines), sum(x.box()[3] - x.box()[1] for x in lines)
            plans.append((min(90 / wide, (foot - top - 0.8 * (n - 1)) / high) * (1 if n == 1 else 0.85), n, lines, high))
        _, n, lines, high = max(plans, key=lambda p: p[0])
        em = min(90 / max(x.right - x.left for x in lines), (foot - top - 0.8 * (n - 1)) / high)
        for _ in range(50):
            y, places = (top + foot - high * em - 0.8 * (n - 1)) / 2, []
            for x in lines:
                _, low, _, top_ = x.box()
                places.append((x, em, MID, y + top_ * em))
                y += (top_ - low) * em + 0.8
            if all(room.place(x, e, base) is not None for x, e, _, base in places):
                break
            em *= 0.97
        self.lettering += places

    # ------------------------------------------------------------ English
    def words(self, line, cx, base, colour=A.GOLD):
        art = self.high if colour == A.GOLD else self.flat
        art.out.append(f'<path d="{line.path(cx, base)}" fill="{colour}"/>')

    def note(self, text, size, base):
        """a line in which *these words* are slanted"""
        parts = [letters.Line(self.SLANT if k % 2 else self.PLAIN, p, size) for k, p in enumerate(text.split('*')) if p]
        x = MID - sum(p.advance for p in parts) / 2
        for p in parts:
            if p.width:
                self.words(p, x + (p.left + p.right) / 2 * p.k, base, A.SILVER)
            x += p.advance

    def english(self, top, foot, sizes=(32, 30, 28, 26, 24, 22.5, 21, 19.5, 18, 16.5, 15, 13.5, 12, 11, 10)):
        """the English name of the book and the lines under it, between the two crests. A short name may be larger than 24
        points if air is left around it. -> whether it fits"""
        T = self.cfg['title']
        notes, given = T.get('note', []), T.get('en_lines')
        face = self.CAPS if letters.font(self.CAPS).has(T['en']) else self.NAMES
        make = lambda row, size: letters.Line(face, row, size, 0.03)
        lead = lambda size: size * 0.3528 * 1.30
        under = (5.4 * len(notes) + 2.4) if notes else 0
        for size in sizes:
            plans = [given] if given and ' '.join(given) == T['en'] else []
            plans += [rows_of(T['en'].split(), n, lambda w: len(w) + 1) for n in range(1, min(5, len(T['en'].split())) + 1)]
            for rows in plans:
                lines = [make(r, size) for r in rows]
                high = lines[0].rise + lead(size) * (len(rows) - 1) + under
                if max(x.width for x in lines) <= (111 if size <= 24 else 100) and high <= (foot - top) * (1 if size <= 24 else 0.72):
                    y = (top + foot - high) / 2 + lines[0].rise - (0.9 if notes else 0)
                    for x in lines:
                        self.words(x, MID, y)
                        y += lead(size)
                    y += 7.4 - lead(size) + 0.1 * size
                    for x in notes:
                        self.note(x, 11.5 if len(notes) < 3 else 10.5, y)
                        y += 5.4
                    return True
        return False

    def plaque(self):
        """the line that says what this copy is, on a small plate in the border at the foot"""
        if not self.state:
            return
        y, text = H - EDGE, self.state
        for size, rows in ((9.0, [text]), (8.4, rows_of(text.split(), 2, lambda w: len(w) + 1) or [text]), (7.4, rows_of(text.split(), 2, lambda w: len(w) + 1) or [text])):
            lines = [letters.Line(self.NAMES, r, size, 0.04) for r in rows]
            if max(x.width for x in lines) <= (60 if len(rows) == 1 else 96):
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
        named = bool(P.get('author', '').strip() or P.get('author_ar', '').strip())
        titled = bool(T.get('ar_1', '').strip() or T.get('ar_2', '').strip())
        first, last = INNER, H - INNER
        lower = LOWER if named else last + BAR
        sizes = ((0, 0.74), (4, 0.74), (8, 0.66), (12, 0.0), (20, 0.0))  # the field of the title gives way to a long English one
        for less, crest in sizes:
            upper = UPPER - less if titled else first - BAR
            self.high = A.Art()
            room = 12.6 * crest + 1.8 if crest else 3.5
            if self.english(upper + BAR + room, lower - BAR - room):
                break
        self.frame([y for y, there in ((upper, titled), (lower, named)) if there])
        if titled:
            self.title(self.panel(first, upper - BAR, 13.5, 6.6, 2.4, 1.8, 2.6, 3.1, 0.62))
        if named:
            points = self.panel(lower + BAR, last, 11.5, 5.6, 1.6, 1.6, 2.2, 2.7, 0.52)
            self.author(Room(points, 2.6), lower + BAR + 2.9, last - 2.9)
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

    def image(self):
        flat, raised = self.sheets()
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


def front_page(cfg, state, fonts, folder='', dpi=DPI):
    """-> the front page as a JPEG picture. It takes some seconds, so it is kept for the next time. A font of the person
    that cannot be used is left aside"""
    look = cfg.get('design', {})
    own, mark = look.get('title_font') and os.path.join(folder, look['title_font']), ''
    if own and os.path.exists(own):
        with open(own, 'rb') as x:
            mark = hashlib.sha1(x.read()).hexdigest()
    what = [cfg.get('title'), cfg.get('people'), state, look.get('front_colour'), look.get('title_hand'), mark, dpi, code()]
    key = hashlib.sha1(json.dumps(what, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    kept = os.path.join(tempfile.gettempdir(), 'arabic-front-pages', key + '.jpg')
    if os.path.exists(kept):
        with open(kept, 'rb') as x:
            return x.read()
    try:
        im = Front(cfg, state, fonts, folder, dpi).image()
    except Exception:
        if not own:
            raise
        im = Front(cfg, state, fonts, '', dpi).image()  # without a folder the font of the person is not found
    out = io.BytesIO()
    im.save(out, 'JPEG', quality=88, optimize=True, dpi=(dpi, dpi))
    try:
        os.makedirs(os.path.dirname(kept), exist_ok=True)
        with open(kept + '.part', 'wb') as x:
            x.write(out.getvalue())
        os.replace(kept + '.part', kept)
    except OSError:
        pass
    return out.getvalue()
