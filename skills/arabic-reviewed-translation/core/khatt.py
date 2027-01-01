"""Arabic lettering for the front page, set the way a calligrapher sets a title and not the way a line of text is set.

A font gives the letters. What makes a title of them is done here:
- a word is stretched: a stroke is drawn out between two letters (kashida), at the place where a calligrapher would do it,
  until the line has the width that is wanted;
- the words are moved together until their ink nearly touches, so that they lock into each other;
- the letters are made heavier along the edge of the pen. This thickens the strokes and leaves the hairlines fine;
- every vowel sign stands at the nearest free place by its own letter, and a fatha is as long as its place allows;
- what is still empty is filled with the small signs that calligraphers use for this, between one straight line over the
  letters and one under them. An undotted letter gets its own small letter, as in the old books.

All measures are in parts of the em (the size of the font), and y goes up from the line that the letters stand on."""

import copy
import functools
import math

import numpy as np
from fontTools.pens.basePen import BasePen
from PIL import Image, ImageDraw, ImageFilter

from . import letters

STEP = 1 / 150  # the width of a cell of the grid on which the places are tried
NIB = math.radians(62)  # the edge of the pen in thuluth, measured from the line
KASHIDA = '\u0640'
SIGNS = {chr(c) for c in (*range(0x610, 0x61B), *range(0x64B, 0x660), 0x670, *range(0x6D6, 0x6ED))}
LOW = set('\u0650\u064d\u0656\u065f\u06e3\u06ea\u06ed')  # the signs that stand under a letter
ENDS = set('اأإآٱدذرزژوؤةىء')  # these letters do not join the letter after them


class Look:
    """how a line is set"""

    def __init__(self, **other):
        self.pen = 0.036  # how much wider the edge of the pen is than in the font
        self.sign_pen = 0.014  # the same for the vowel signs, which are written with a finer pen
        self.small_pen = 0.006  # and for the ornaments
        self.gap, self.word_gap = 0.030, 0.060  # free room between two groups of letters, and between two words
        self.pull, self.word_pull = 0.16, 0.55  # how far they are moved together at most
        self.nest, self.word_nest = 0.42, 0.42  # how far letters may reach over those before them, and a word over a word
        self.seat = True  # the vowel signs are moved to the nearest free place. If not, they stay where the font has them
        self.clear = 0.028  # free room between a sign and other ink
        self.aside = 0.05  # how far beside its letter a sign may stand at most
        self.fatha, self.long_fatha = 4, 1  # the longest fatha (1 to 9) that is used freely, and how many longer ones
        self.fill = True  # ornaments
        self.hole = 0.088  # the smallest free half width in which an ornament is set
        self.air = 0.046  # free room round an ornament
        self.sizes = (1.45, 1.3, 1.15, 1.0, 0.88)
        self.features = ()
        self.__dict__.update(other)


class Hand:
    """a style of writing: its font, and how it is set"""

    def __init__(self, font, stroke, lines=None, **look):
        self.font = font
        self.stroke = stroke  # so many kashida signs give the longest single stroke that the font has
        self.lines = lines  # the hand of the smaller lines under the title, if it is another one
        self.look = look


HANDS = {
    'thuluth': Hand('AMoshrefThulth_400Regular.ttf', 9),
    'naskh': Hand('AMoshrefNaskh_400Regular.ttf', 3, pen=0.030, word_gap=0.10),
    'kufi': Hand('Qahiri_400Regular.ttf', 6, 'thuluth', pen=0.0, sign_pen=0.0, word_gap=0.16, nest=0.05, word_nest=0.05, fill=False),
}
OWN_FONT = Hand('', 4, pen=0.0, sign_pen=0.0, pull=0.0, word_gap=0.10, word_nest=0.2, seat=False)  # a font that the person brings is left as it is
SPARE = Hand('ScheherazadeNew_700Bold.ttf', 4, pen=0.0, sign_pen=0.0, pull=0.0, word_gap=0.14, word_nest=0.1, seat=False, fill=False)  # for letters that a hand does not have
ORNAMENTS = ('uni065A', 'uni065B')  # in the thuluth font: the small seven, and the hook
OWN = {'ح': 'NameMe.714', 'ع': 'NameMe.715', 'ص': 'NameMe.720', 'س': 'NameMe.721'}  # the small letter for an undotted one


# ---------------------------------------------------------------- outlines
class Flat(BasePen):
    """the outline of a shape as polygons"""

    def __init__(self, shapes, parts=10):
        super().__init__(shapes)
        self.parts, self.out = parts, []

    def _moveTo(self, p):
        self.out.append([p])

    def _lineTo(self, p):
        self.out[-1].append(p)

    def _curveToOne(self, a, b, c):
        x, y = self.out[-1][-1]
        for k in range(1, self.parts + 1):
            t = k / self.parts
            u = 1 - t
            self.out[-1].append((
                u**3 * x + 3 * u * u * t * a[0] + 3 * u * t * t * b[0] + t**3 * c[0],
                u**3 * y + 3 * u * u * t * a[1] + 3 * u * t * t * b[1] + t**3 * c[1],
            ))

    def _closePath(self):
        pass

    _endPath = _closePath


def area(p):
    x, y = p[:, 0], p[:, 1]
    return float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2


def limits(p):
    return p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()


@functools.cache
def outline(path, name):
    """the islands of ink of one shape: [(edge, [holes], is it small, its middle)]. Small are the dots and a hamza, which
    are not written with the whole width of the pen"""
    F = letters.font(path)
    pen = Flat(F.shapes)
    F.shapes[name].draw(pen)
    polys = [np.array(p, float) / F.upem for p in pen.out if len(p) > 2]
    polys = [p for p in polys if abs(area(p)) > 1e-5]
    if not polys:
        return []
    way = math.copysign(1, area(max(polys, key=lambda p: abs(area(p)))))
    edges, holes = [p for p in polys if area(p) * way > 0], [p for p in polys if area(p) * way < 0]
    x0, y0, x1, y1 = limits(np.concatenate(edges))
    whole = max(x1 - x0, y1 - y0)
    out = []
    for p in edges:
        x0, y0, x1, y1 = limits(p)
        small = whole > 0.3 and max(x1 - x0, y1 - y0) < 0.26 and abs(area(p)) < 0.02
        out.append((p, [], small, np.array([(x0 + x1) / 2, (y0 + y1) / 2])))
    for h in holes:
        x0, y0, x1, y1 = limits(h)
        home = [o for o in out if limits(o[0])[0] <= x0 and limits(o[0])[1] <= y0 and limits(o[0])[2] >= x1 and limits(o[0])[3] >= y1]
        if home:
            min(home, key=lambda o: abs(area(o[0])))[1].append(h)
    return out


class Piece:
    """one shape at its place: a letter, a stretched stroke, a vowel sign or an ornament"""

    def __init__(self, path, name, x, y, kind='letter', at=0, size=1.0, wide=1.0):
        self.path, self.name, self.x, self.y, self.kind, self.at, self.size, self.wide = path, name, x, y, kind, at, size, wide

    def islands(self, grow=1.0):
        """[(edge, holes, small)] where the shape stands. grow: how much larger the small ones are drawn"""
        move, out = np.array([self.x, self.y]), []
        for edge, holes, small, mid in outline(self.path, self.name):
            put = (lambda p, m=mid: ((p - m) * grow + m) * self.size + move) if small else (lambda p: self.drawn(p) * self.size + move)
            out.append((put(edge), [put(h) for h in holes], small))
        return out

    def drawn(self, p):
        """the edge of a stroke that is drawn out to a part of its length (wide). Its two ends keep their slope, so that they
        meet the letters without a step, and what is between them becomes longer"""
        if self.kind != 'stroke' or self.wide == 1:
            return p
        next_ = np.roll(p, -1, 0)
        parts = np.maximum(1, np.ceil(np.abs(next_ - p).max(1) / 0.02)).astype(int)
        p = np.concatenate([a + (b - a) * np.arange(n)[:, None] / n for a, b, n in zip(p, next_, parts)])
        u, end = np.clip(p[:, 0] / self.long, 0, 1), 0.16
        far = np.where(u < end, u * u / 2 / end, np.where(u > 1 - end, 1 - end - (1 - u) ** 2 / 2 / end, u - end / 2)) / (1 - end)
        return np.stack([p[:, 0] + self.long * (self.wide - 1) * far, p[:, 1]], 1)

    def box(self):
        return limits(np.concatenate([e for e, _, _ in self.islands()]))

    def middle(self):
        x0, y0, x1, y1 = self.box()
        return (x0 + x1) / 2, (y0 + y1) / 2


# ---------------------------------------------------------------- ink on a grid
def moved(a, dx, dy):
    """the sheet moved by whole cells, empty where nothing comes in"""
    out = np.zeros_like(a)
    h, w = a.shape
    if abs(dx) < w and abs(dy) < h:
        out[max(0, dy) : h + min(0, dy), max(0, dx) : w + min(0, dx)] = a[max(0, -dy) : h + min(0, -dy), max(0, -dx) : w + min(0, -dx)]
    return out


def thick(a, nib, round_=0.0):
    """ink made wider by the edge of the pen (nib) and a little to all sides (round_), in cells"""
    if nib >= 0.5:  # moved along the edge of the pen, each time twice as far
        a = moved(a, round(-nib / 2 * math.cos(NIB)), round(nib / 2 * math.sin(NIB)))
        done = 0.0
        while done < nib:
            far = min(max(1.0, done), nib - done)
            a = a | moved(a, round(far * math.cos(NIB)), round(-far * math.sin(NIB)))
            done += far
    if round_ >= 0.5:
        out, reach_ = a.copy(), math.ceil(round_)
        for dy in range(-reach_, reach_ + 1):
            half = int(math.sqrt(max(0, round_ * round_ - dy * dy)))
            for dx in {-half, half} if abs(dy) < reach_ and half > 1 else range(-half, half + 1):
                if dx or dy:
                    out |= moved(a, dx, dy)
        a = out
    return a


def reach(a, most):
    """how many cells every empty cell is away from ink, measured in eight directions"""
    d, now = np.zeros(a.shape, np.int16), a.copy()
    for k in range(1, most):
        new = now.copy()
        new[1:] |= now[:-1]
        new[:-1] |= now[1:]
        new[:, 1:] |= now[:, :-1]
        new[:, :-1] |= now[:, 1:]
        if k % 2 == 0:
            new[1:, 1:] |= now[:-1, :-1]
            new[1:, :-1] |= now[:-1, 1:]
            new[:-1, 1:] |= now[1:, :-1]
            new[:-1, :-1] |= now[1:, 1:]
        fresh = new & ~now
        if not fresh.any():
            break
        d[fresh] = k
        now = new
    d[~now] = most
    return d


class Grid:
    """a sheet of small cells on which ink is laid"""

    def __init__(self, x0, y0, x1, y1, step=STEP):
        self.step, self.x0, self.y1 = step, x0, y1
        self.w, self.h = math.ceil((x1 - x0) / step) + 1, math.ceil((y1 - y0) / step) + 1

    def draw(self, islands, holes):
        im = Image.new('L', (self.w, self.h), 0)
        d = ImageDraw.Draw(im)
        on = lambda p: [((x - self.x0) / self.step, (self.y1 - y) / self.step) for x, y in p]
        for edge, _, _ in islands:
            d.polygon(on(edge), fill=1, outline=1)
        for _, inner, _ in islands if holes else ():
            for h in inner:
                d.polygon(on(h), fill=0, outline=0)
        return np.asarray(im, bool)

    def lay(self, pieces, pen=0.0, round_=0.0, holes=False):
        """the ink of these pieces, written with a wider pen"""
        big, small = [], []
        for p in pieces:
            letter = p.kind == 'letter'
            for i in p.islands(1 + 3.2 * pen if letter else 1.0):
                (small if i[2] and letter else big).append(i)
        a = thick(self.draw(big, holes), pen / self.step, round_ / self.step)
        if small:
            a = a | thick(self.draw(small, holes), 0.3 * pen / self.step, round_ / self.step)
        return a


# ---------------------------------------------------------------- where a word is stretched
def groups_of(text):
    """for every character of the text: the number of its group of joined letters, and of its word"""
    out, group, word, cut = [], 0, 0, False
    for c in text:
        if c == ' ':
            word, cut = word + 1, True
        elif c not in SIGNS:
            if cut:
                group += 1
            cut = c in ENDS
        out.append((group, word))
    return out


def joints(text):
    """the places where a stroke can be drawn out between two joined letters, the best first: [(place in the text, rank)].
    The order is the usual one: after the teeth of a seen or the loop of a sad, before a last ta marbuta, ha or dal,
    before a last alif, lam or kaf, and only then elsewhere. A kashida that stands in the text decides it"""
    base = [(i, c) for i, c in enumerate(text) if c not in SIGNS]
    info = groups_of(text)
    own = [i for i, c in base if c == KASHIDA]
    if own:
        return [(i, 0) for i in own]
    out = []
    for k in range(len(base) - 1):
        (i, a), (j, b) = base[k], base[k + 1]
        if a == ' ' or b == ' ' or a in ENDS or info[i] != info[j]:
            continue
        word = ''.join(c for x, c in base if info[x][1] == info[i][1])
        after = base[k + 2][1] if k + 2 < len(base) and info[base[k + 2][0]][0] == info[j][0] else ''
        last = not after
        if a == 'ل' and b in 'اأإآ' or 'لله' in word:
            continue  # lam alif is one shape, and the name of Allah is not taken apart
        if a in 'سشصض':
            rank = 1
        elif last and b in 'ةهدذ':
            rank = 2
        elif last and b in 'اأإآلك' or b == 'ل' and after in tuple('اأإآ'):
            rank = 3
        elif last:
            rank = 4
        else:
            rank = 5 if a not in 'لكمهة' else 6
        out.append((j, rank))
    words = {}
    for place, rank in out:  # one in a word, the last of the best
        w = info[place][1]
        if w not in words or rank <= words[w][1]:
            words[w] = (place, rank)
    return sorted(words.values(), key=lambda x: (x[1], -x[0]))


def bare(text):
    return ''.join(c for c in text if c != KASHIDA)


# ---------------------------------------------------------------- a line
class Line:
    """one line of lettering. At first only its letters are set, which is enough to measure it. finish() sets the signs.

    path: the font. want: the width that the line is stretched to. small: the font of the ornaments"""

    def __init__(self, path, text, look=None, want=0.0, stroke=9, small=None):
        self.path, self.small, self.look, self.stroke = path, small, look or Look(), stroke
        self.F = letters.font(path)
        self.stretch(text, want)

    def stretch(self, text, want):
        """the strokes drawn out until the line is as wide as wanted. It is not stretched beyond what looks natural"""
        plain = bare(text)
        self.set(plain, {})
        if want <= self.right - self.left + 0.04:
            return
        places = joints(text)
        if not places:
            return
        # the places counted in the text without the kashidas that stand in it
        places = [i - text[:i].count(KASHIDA) for i, _ in places]
        for n in range(1, len(places) + 1):
            use = sorted(places[:n])
            factor = {i: 1.0 for i in use}
            for _ in range(3):
                self.set(plain, factor)
                wide = sum(w for p, w in self.strokes)
                if not wide:
                    return
                more = (want - (self.right - self.left)) / wide
                factor = {i: f * 1.0 + more for i, f in factor.items()}
                if abs(more) * wide < 0.02:
                    break
            f = max(factor.values())
            if f <= 1.6 or n == len(places):
                break
        factor = {i: min(2.1, f) for i, f in factor.items()}
        if min(factor.values()) < 0.3:  # so short a stroke is a blot
            self.set(plain, {} if len(factor) == 1 else {i: 0.3 for i in factor})
        else:
            self.set(plain, factor)

    def set(self, text, factor):
        """shapes the text, with a stroke of its own length at every place in factor {place: part of the longest}"""
        out, where = '', []
        for i, c in enumerate(text):
            if i in factor:
                where += [i] * self.stroke
                out += KASHIDA * self.stroke
            out += c
            where.append(i)
        self.text = text
        info, F, u = groups_of(text), self.F, self.F.upem
        # dots and hamzas belong to their letter and stay where the font has them. Some fonts keep them as marks, like the
        # vowel signs. They are the marks that are there without any vowel sign
        plain = ''.join(c for c in out if c not in SIGNS)
        own = {n for n, *_ in letters.shape(self.path, plain, self.look.features) if n in F.marks} | {F.chars.get(0x654), F.chars.get(0x655)}
        self.letters, self.signs, self.strokes, more = [], [], [], 0.0
        for name, x, y, at, wide in letters.shape(self.path, out, self.look.features):
            i, drawn = where[at], out[at] == KASHIDA
            if name in F.blank or not outline(self.path, name):
                continue
            p = Piece(self.path, name, x / u + more, y / u, 'sign' if name in F.marks and name not in own else 'letter', i)
            p.group, p.word = info[i]
            if drawn and p.kind == 'letter':
                f = max(0.05, factor[i])
                p.kind, p.wide, p.long = 'stroke', f, wide / u
                more += wide / u * (f - 1)
                self.strokes.append((p, wide / u))
            (self.signs if p.kind == 'sign' else self.letters).append(p)
        self.together()

    def together(self):
        """the groups of letters moved together, from right to left, until their ink nearly touches"""
        L, by, signs = self.look, {}, {}
        for p in self.letters:
            by.setdefault(p.group, []).append(p)
        for p in self.signs:
            signs.setdefault(p.group, []).append(p)
        boxes = [p.box() for p in self.letters]
        g = Grid(min(b[0] for b in boxes) - 1, min(b[1] for b in boxes) - 0.2, max(b[2] for b in boxes) + 1.5, max(b[3] for b in boxes) + 0.2)
        before = np.full(g.h, 10**6)  # in every row, the left end of the ink so far
        total, last = 0.0, None
        for k in sorted(by):
            ps = by[k]
            for p in ps:
                p.x += total
            new = last is not None and ps[0].word != last[0]
            ink = g.lay(ps, L.pen)
            wide = thick(ink, 0, (L.word_gap if new else L.gap) / g.step)
            rows = np.where(wide.any(1))[0]
            left, right = min(p.box()[0] for p in ps), max(p.box()[2] for p in ps)
            shift = 0.0
            if last is not None:
                end = g.w - 1 - np.argmax(wide[rows][:, ::-1], 1)
                shift = min((before[rows] - end).min() * g.step, L.word_pull if new else L.pull)
                # it may reach over the letters before it, but not pass them
                shift = min(shift, last[1] + min(L.word_nest if new else L.nest, 0.5 * (right - left), 0.5 * last[2]) - right)
            for p in ps:
                p.x += shift
            total += shift
            for p in signs.get(k, ()):
                p.x += total
            ink = moved(ink, round(shift / g.step), 0)
            rows = np.where(ink.any(1))[0]
            before[rows] = np.minimum(before[rows], np.argmax(ink[rows], 1))
            last = (ps[0].word, left + shift, right - left)
        half, boxes = L.pen / 2, [p.box() for p in self.letters]
        self.left = min(b[0] for b in boxes) - half * math.cos(NIB)
        self.right = max(b[2] for b in boxes) + half * math.cos(NIB)
        self.top = max(b[3] for b in boxes) + half * math.sin(NIB)
        self.foot = min(-0.16, min(b[1] for b in boxes) - half * math.sin(NIB))  # a kasra needs room in any case
        starts = sorted({p.at for p in self.letters} | {len(self.text)})
        for p in self.signs:
            p.home = p.middle()  # where the font has it
            p.over = self.stands_over(p, next((i for i in starts if i > p.at), len(self.text)))
        boxes = [(p.box(), p.over) for p in self.signs]
        if not L.seat:  # its signs stay there
            self.top, self.foot = max([self.top, *(b[3] for b, _ in boxes)]), min([self.foot, *(b[1] for b, _ in boxes)])
        self.low = min([self.foot, *(b[1] + 0.05 for b, over in boxes if not over)])  # the line with the signs under its letters
        self.ornaments, self.grid, self.span = [], None, None

    def extent(self):
        """the highest and the lowest ink of the line when nothing is near it and every sign stands where it likes best"""
        if self.span is None:
            new = self.copy()
            if not new.sit() and self.look.seat:  # so crowded that its signs have to stand further aside
                self.look = new.look = copy.copy(self.look)
                self.look.aside, new = 0.3, self.copy()
                new.sit()
            self.span = new.box()[3], new.box()[1]
        return self.span

    def copy(self):
        """the same line before it was finished, with signs of its own"""
        new = copy.copy(self)
        new.signs, new.ornaments, new.grid = [copy.copy(p) for p in self.signs], [], None
        return new

    # ------------------------------------------------------------ the signs
    def sit(self, inside=None):
        """gives every vowel sign its place. inside(x, y): whether a place is free and lies in the field of the title.
        -> whether there was a place for each of them"""
        self.grid = g = Grid(self.left - 0.5, self.foot - 0.7, self.right + 0.5, self.top + 0.7)
        self.ink = g.lay(self.letters, self.look.pen)
        self.close(inside)
        if self.look.seat:
            good = self.seat()
            self.lengthen()
        else:
            good = not (g.lay(self.signs, self.look.sign_pen) & self.shut).any()
        self.taken = self.ink | g.lay(self.signs, self.look.sign_pen)
        return good

    def close(self, inside):
        """marks the cells where nothing may stand"""
        g, self.shut = self.grid, np.zeros_like(self.ink)
        if inside:
            y, x = np.mgrid[0 : g.h, 0 : g.w]
            self.shut = ~inside(g.x0 + x * g.step, g.y1 - y * g.step)

    def adorn(self, inside=None):
        """sets the ornaments, when the signs of this line and of its neighbours stand"""
        if self.look.fill and self.small:
            self.close(inside)
            self.decorate()

    def finish(self, inside=None):
        """sets the vowel signs and the ornaments of a line that stands alone"""
        self.sit(inside)
        self.adorn(inside)
        return self

    def spot(self, p, ink, far, cost, clear):
        """the best free place for a sign near where it is -> (cost, dx, dy), or None. far: how far to look, both ways.
        cost(dx, dy, box): what a place costs"""
        g, L, b = self.grid, self.look, p.box()
        pad = clear + L.sign_pen + 3 * g.step
        s = Grid(b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad)
        cx, cy = round((s.x0 - g.x0) / g.step), round((g.y1 - s.y1) / g.step)  # brought onto the cells of the large sheet
        s.x0, s.y1 = g.x0 + cx * g.step, g.y1 - cy * g.step
        me = s.lay([p], L.sign_pen, clear)
        rx, ry = int(far[0] / g.step), int(far[1] / g.step)
        h, w = me.shape
        part = np.ones((h + 2 * ry, w + 2 * rx), np.float32)  # nothing may stand outside the sheet
        ya, xa = cy - ry, cx - rx
        y0, y1, x0, x1 = max(0, ya), min(g.h, ya + part.shape[0]), max(0, xa), min(g.w, xa + part.shape[1])
        if y1 <= y0 or x1 <= x0:
            return None
        part[y0 - ya : y1 - ya, x0 - xa : x1 - xa] = ink[y0:y1, x0:x1]
        # how many cells the sign would share with other ink, for every place at once
        hit = np.fft.irfft2(np.fft.rfft2(part) * np.conj(np.fft.rfft2(me.astype(np.float32), part.shape)), part.shape)
        hit = hit[: 2 * ry + 1, : 2 * rx + 1]
        dy, dx = np.mgrid[0 : hit.shape[0], 0 : hit.shape[1]]
        dx, dy = (dx - rx) * g.step, (ry - dy) * g.step
        c = np.where(hit < 0.5, cost(dx, dy, b), np.inf)
        k = np.unravel_index(np.argmin(c), c.shape)
        return (float(c[k]), float(dx[k]), float(dy[k])) if np.isfinite(c[k]) else None

    def seat(self):
        """every vowel sign at the nearest free place, and between the two straight lines if there is room. -> whether each
        of them has found one"""
        L, taken, good = self.look, self.ink | self.shut, True
        for p in self.signs:  # two fathas close to each other are written short, so that they can stand side by side
            short = p.name.rstrip('0123456789') + '02'
            if p.over and p.name > short in self.F.shapes and self.single(p) and self.twin(p, 0.45):
                self.change(p, short)
        for k, p in enumerate(self.signs):
            floor, wrong = min(0.14, p.box()[1]), self.strange(p, self.signs[:k])

            def cost(dx, dy, b, over=p.over, floor=floor, wrong=wrong):
                """a sign never changes its side: what stands under a letter stays under it"""
                beyond = b[3] + dy - self.top if over else self.low - b[1] - dy
                no = (b[1] + dy < floor - 1e-6 if over else dy > 0.05) | wrong(dx, dy, b)
                return np.where(no, np.inf, (dx / 0.13) ** 2 + (dy / 0.22) ** 2 + 40 * np.maximum(0, beyond))

            far = ((0.34, 0.5), (0.6, 0.9)) if p.over else ((0.34, 0.25), (0.5, 0.35))
            best = self.spot(p, taken, far[0], cost, L.clear) or self.spot(p, taken, far[1], cost, 0.008)
            if best:
                p.x, p.y = p.x + best[1], p.y + best[2]
            good = good and best is not None
            taken = taken | self.grid.lay([p], L.sign_pen)
        return good

    def strange(self, p, others):
        """a test for places where a sign would be misread: beside its own letter, between the letter and its dots or its
        hamza, beyond a sign of the next letter, or with another fatha or kasra close over it, which would look like tanwin.
        others: the signs that stand already"""
        mine = [q for q in self.letters if q.at == p.at and q.kind == 'letter']
        own, parts = [q.box() for q in mine], []
        for q, b in zip(mine, own):
            parts += [limits(edge) for edge, _, small in q.islands() if small or max(b[2] - b[0], b[3] - b[1]) < 0.3]
        a, b = (min(x[0] for x in own) - self.look.aside, max(x[2] for x in own) + self.look.aside) if own else (-1e9, 1e9)
        rules = [(q.middle()[0], p.home[0] - q.home[0]) for q in others if q.over == p.over and 0.05 < abs(p.home[0] - q.home[0]) < 0.9]
        low = max([x for x, d in rules if d > 0], default=-1e9) + 0.02
        high = min([x for x, d in rules if d < 0], default=1e9) - 0.02
        twins = [q.box() for q in others if q.at != p.at and q.over == p.over and self.single(q) and self.single(p)]

        def test(dx, dy, x):
            bad = (x[2] + dx < a) | (x[0] + dx > b) | ((x[0] + x[2]) / 2 + dx < low) | ((x[0] + x[2]) / 2 + dx > high)
            for t in twins + parts:
                shared = np.minimum(x[2] + dx, t[2]) - np.maximum(x[0] + dx, t[0]) > 0.2 * min(x[2] - x[0], t[2] - t[0])
                higher = (x[1] + x[3]) / 2 + dy - (t[1] + t[3]) / 2
                bad = bad | shared & ((higher < 0 if p.over else higher > 0) if t in parts else np.abs(higher) < 0.3)
            return bad

        return test

    def single(self, p):
        """whether a sign is one slanted stroke, a fatha or a kasra. A font can have several of them, as FTH_01 to FTH_09"""
        stem = lambda name: name.rstrip('0123456789').rstrip('_.')
        usual = [self.F.chars[c] for c in (0x64E, 0x650) if c in self.F.chars]
        return p.name in usual or stem(p.name) in {stem(n) for n in usual} - {'uni'}

    def twin(self, p, near):
        """whether another single stroke stands on the same side so near to a sign"""
        return any(q is not p and q.over == p.over and abs(q.home[0] - p.home[0]) < near and self.single(q) for q in self.signs)

    def change(self, p, name):
        """another shape for a sign, with its middle at the same place"""
        x, y = p.middle()
        p.name = name
        a, b = p.middle()
        p.x, p.y = p.x + x - a, p.y + y - b

    def stands_over(self, p, end):
        """whether a sign belongs over its letter. What the text says decides it, and not its height: some hands climb"""
        said = [c in LOW for c in self.text[p.at : end] if c in SIGNS]
        if all(said) or not any(said):
            return not any(said)
        name = {n: c for c, n in self.F.chars.items()}.get(p.name)
        if name and chr(name) in SIGNS:
            return chr(name) not in LOW
        own = [q.middle()[1] for q in self.letters if q.at == p.at]
        return p.home[1] > sum(own) / len(own) if own else p.home[1] > 0.12

    def lengthen(self):
        """a fatha as long as its place allows. Two long ones side by side would look like tanwin"""
        L, rest = self.look, self.look.long_fatha
        flat = [p for p in self.signs if p.name[:3] in ('FTH', 'TFH')]
        for p in flat:
            mx, my = p.middle()
            wrong = self.strange(p, [q for q in self.signs if q is not p])
            near = any(q is not p and q.over and q.name[:3] in ('FTH', 'TFH', 'uni') and abs(q.middle()[0] - mx) < 0.62 for q in self.signs)
            most = 2 if self.twin(p, 0.45) else min(3, L.fatha) if near else 8 if rest else L.fatha
            others = self.ink | self.shut | self.grid.lay([q for q in self.signs if q is not p], L.sign_pen)
            for n in range(most, 1, -1):
                name = f'{p.name[:3]}_0{n}'
                if name not in self.F.shapes:
                    continue
                q = Piece(self.path, name, p.x, p.y, 'sign', p.at)
                x, y = q.middle()
                q.x, q.y = q.x + mx - x, q.y + my - y
                cost = lambda dx, dy, b: np.where(wrong(dx, dy, b), np.inf, (dx / 0.13) ** 2 + (dy / 0.16) ** 2 + 60 * np.maximum(0, b[3] + dy - self.top))
                best = self.spot(q, others, (0.16, 0.2), cost, L.clear * (1.25 if n > L.fatha else 1))
                if best and best[0] < 1.3:
                    p.name, p.x, p.y = name, q.x + best[1], q.y + best[2]
                    rest -= n > L.fatha
                    break

    def decorate(self):
        """fills what is still empty, the largest hole first"""
        L, g, F = self.look, self.grid, letters.font(self.small)
        taken = self.taken | self.shut

        def keep(q):
            nonlocal taken
            self.ornaments.append(q)
            taken = taken | g.lay([q], L.small_pen)

        # an undotted letter gets its own small letter under it, where there is room
        for p in self.letters:
            name = OWN.get(self.text[p.at]) if p.kind == 'letter' else None
            if name not in F.shapes or len(p.islands()) > 1:
                continue
            b, q = p.box(), Piece(self.small, name, 0, 0, 'ornament', p.at)
            o = q.box()
            q.x, q.y = (b[0] + b[2] - o[0] - o[2]) / 2, max(self.foot, b[1] - 0.2) - o[1]
            cost = lambda dx, dy, b: np.where(b[1] + dy < self.foot - 0.5 * g.step, np.inf, (dx / 0.16) ** 2 + (dy / 0.14) ** 2)
            best = self.spot(q, taken, (0.2, 0.2), cost, L.clear)
            if best and best[0] < 1.6:
                q.x, q.y = q.x + best[1], q.y + best[2]
                keep(q)

        def cost(dx, dy, b):
            top, foot = b[3] + dy, b[1] + dy
            out = (top > self.top + 0.5 * g.step) | (foot < self.foot - 0.5 * g.step) | (b[0] + dx < self.left) | (b[2] + dx > self.right)
            edge = np.minimum(np.abs(self.top - top), np.abs(foot - self.foot))  # near a straight line it stands on it
            return np.where(out, np.inf, (dx / 0.12) ** 2 + (dy / 0.12) ** 2 + 1.2 * np.minimum(1, edge / 0.16))

        r0, r1 = round((g.y1 - self.top) / g.step), round((g.y1 - self.foot) / g.step)
        c0, c1 = round((self.left - g.x0) / g.step), round((self.right - g.x0) / g.step)
        given_up = np.zeros_like(taken)
        for _ in range(160):
            far = reach(taken, 60)
            far[given_up] = 0
            room = far[r0 : r1 + 1, c0 : c1 + 1]
            i, j = np.unravel_index(np.argmax(room), room.shape)
            if room[i, j] * g.step < L.hole:
                break
            i, j = i + r0, j + c0
            px, py = g.x0 + j * g.step, g.y1 - i * g.step
            # the kind that is rarer near this place comes first
            crowd = dict.fromkeys(ORNAMENTS, 0.0)
            for q in self.ornaments:
                if q.name in crowd:
                    x, y = q.middle()
                    crowd[q.name] += 1 / (0.1 + math.hypot(x - px, y - py)) ** 2
            for size, name in ((s, n) for s in L.sizes for n in sorted(crowd, key=crowd.get)):
                q = Piece(self.small, name, 0, 0, 'ornament', 0, size)
                x, y = q.middle()
                q.x, q.y = px - x, py - y
                best = self.spot(q, taken, (0.16, 0.16), cost, L.air)
                if best and best[0] < 2.6:
                    q.x, q.y = q.x + best[1], q.y + best[2]
                    keep(q)
                    break
            else:
                n = max(2, int(0.05 / g.step))
                given_up[max(0, i - n) : i + n + 1, max(0, j - n) : j + n + 1] = True
        self.taken = self.taken | g.lay(self.ornaments, L.small_pen)

    # ------------------------------------------------------------ what comes out
    def joined(self, ink, g):
        """the letters with a smooth edge where a stroke that was drawn out meets them"""
        col, row = lambda x: round((x - g.x0) / g.step), lambda y: round((g.y1 - y) / g.step)
        soft, rim = float(0.011 / g.step), round(0.04 / g.step)
        for p, _ in self.strokes:
            x0, y0, x1, y1 = p.box()
            for x in (x0 + 0.03, x1 - 0.03):
                a, b, c, d = col(x - 0.07), col(x + 0.07), row(y1 + 0.06), row(y0 - 0.03)
                if min(a, c) < rim or b + rim > g.w or d + rim > g.h:
                    continue
                part = Image.fromarray(ink[c - rim : d + rim, a - rim : b + rim].astype(np.uint8) * 255)
                ink[c:d, a:b] = (np.asarray(part.filter(ImageFilter.GaussianBlur(soft))) > 127)[rim:-rim, rim:-rim]
        return ink

    def box(self):
        """the left, lowest, right and highest point of all ink"""
        if self.grid is None:
            return self.left, self.foot, self.right, self.top
        g, rows, cols = self.grid, np.where(self.taken.any(1))[0], np.where(self.taken.any(0))[0]
        return g.x0 + cols[0] * g.step, g.y1 - rows[-1] * g.step, g.x0 + cols[-1] * g.step, g.y1 - rows[0] * g.step

    def sheet(self, em, cx, base, w, h, fine=3):
        """the ink of the finished line on a page of w by h cells, from 0 to 1. em: the size of the font in cells.
        cx, base: where its middle and its line stand, in cells. fine: how many times finer it is drawn"""
        L, (x0, y0, x1, y1), mid = self.look, self.box(), (self.left + self.right) / 2
        a, b = max(0, int(cx + (x0 - 0.1 - mid) * em)), min(w, int(cx + (x1 + 0.1 - mid) * em) + 1)
        c, d = max(0, int(base - (y1 + 0.1) * em)), min(h, int(base - (y0 - 0.1) * em) + 1)
        g = Grid(0, 0, 0, 0, 1 / (em * fine))
        g.x0, g.y1, g.w, g.h = mid + (a - cx) / em, (base - c) / em, (b - a) * fine, (d - c) * fine
        ink = self.joined(g.lay(self.letters, L.pen, 0, True), g) | g.lay(self.signs, L.sign_pen, 0, True) | g.lay(self.ornaments, L.small_pen, 0, True)
        out = np.zeros((h, w), np.float32)
        out[c:d, a:b] = ink.reshape(d - c, fine, b - a, fine).mean((1, 3), dtype=np.float32)
        return out
