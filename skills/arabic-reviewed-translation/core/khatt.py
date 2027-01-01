"""Arabic lettering for the front page, set the way a calligrapher sets a title and not the way a line of text is set.

A font gives the letters. What makes a title of them is done here:
- a word is stretched: a stroke is drawn out between two letters (kashida), at the place where a calligrapher would do it,
  until the line has the width that is wanted;
- the letters stand at even distances, measured where a reader sees them. A letter may stand over the tail of the one before
  it, and the distance between two words is always the larger one;
- the letters are made heavier along the edge of the pen. This thickens the strokes and leaves the hairlines fine;
- every vowel sign stands at the nearest free place by its own letter, and a fatha is as long as its place allows.

Nothing is added that is not in the text. The small signs and letters with which calligraphers fill the holes of a title
are left out, also where a font has drawn them into its letters.

All measures are in parts of the em (the size of the font), and y goes up from the line that the letters stand on."""

import copy
import functools
import itertools
import math
import re
import unicodedata

import numpy as np
from fontTools.pens.basePen import BasePen
from PIL import Image, ImageDraw, ImageFilter

from . import letters

STEP = 1 / 150  # the width of a cell of the grid on which the places are tried
BAD = 1e6  # what a place costs that is not a good one
NIB = math.radians(62)  # the edge of the pen in thuluth, measured from the line
KASHIDA, JOINER = '\u0640', '\u200d'
SIGNS = {chr(c) for c in (*range(0x610, 0x61B), *range(0x64B, 0x660), 0x670, *range(0x6D6, 0x6ED))}
LOW = set('\u0650\u064d\u0656\u065f\u06e3\u06ea\u06ed')  # the signs that stand under a letter
ENDS = set('اأإآٱدذرزوؤةءڈڑژڌڎۀەۃۆۇۈۋےۓ')  # these letters do not join the letter after them
# letters of a Persian or Urdu keyboard, and the Arabic ones that they stand for in an Arabic title
OTHER = {'ک': 'ك', 'ی': 'ي', 'ہ': 'ه', 'ھ': 'ه', 'ۃ': 'ة', '\u08f0': '\u064b', '\u08f1': '\u064c', '\u08f2': '\u064d'}


# ---------------------------------------------------------------- the words
def letter(c):
    """whether this is an Arabic letter"""
    return '\u0620' <= c <= '\u08ff' and unicodedata.category(c) == 'Lo'


def joins(a, b):
    """whether a letter is joined to the letter after it"""
    return a == KASHIDA or letter(a) and a not in ENDS and (b == KASHIDA or letter(b) and b != 'ء')


def clean(text):
    """the words of a title as they are to be written: every letter as one character, nothing that nobody sees, and a kashida
    only where a stroke can be drawn out"""
    text = ''.join(unicodedata.normalize('NFKC', c) if '\ufb50' <= c <= '\ufefc' and not letters.HONOUR.match(c) else c for c in text)
    text = re.sub(f'{KASHIDA}([\u064b-\u0652]*)\u0654', r'ئ\1', letters.visible(text))  # a hamza that stands on a stroke
    text, out = unicodedata.normalize('NFC', text).replace(JOINER, ''), []
    for i, c in enumerate(text):
        if c == KASHIDA:
            before = next((x for x in reversed(out) if x not in SIGNS), ' ')
            after = next((x for x in text[i + 1 :] if x not in SIGNS and x != KASHIDA), ' ')
            if before == KASHIDA or not joins(before, 'ا'):
                continue
            c = KASHIDA if letter(after) and after != 'ء' else JOINER  # as in هـ, where it only says that the letter goes on
        out.append(c)
    return ''.join(out)


def writes(path, text):
    """whether a font has every letter and vowel sign of an Arabic text. Numbers, brackets and signs of respect do not count,
    because they can come from another font"""
    have = letters.font(path).chars
    return all(ord(c) in have for c in text if c in SIGNS or letter(c))


def usual(text):
    """the same words with Arabic letters for those of a Persian or Urdu keyboard"""
    out = [OTHER.get(c, c) for c in text]
    for i, c in enumerate(text):
        if c == 'ی' and not letter(next((x for x in text[i + 1 :] if x not in SIGNS), ' ')):
            out[i] = 'ى'  # at the end of a word it has no dots
    return ''.join(out)


class Look:
    """how a line is set"""

    def __init__(self, **other):
        self.pen = 0.036  # how much wider the edge of the pen is than in the font
        self.sign_pen = 0.014  # the same for the vowel signs, which are written with a finer pen
        self.near, self.apart = 0.09, 0.22  # the distance between the letters of a word, and between two words
        self.gap, self.word_gap = 0.030, 0.060  # their ink never comes nearer than this, over and under that height as well
        # so far before the next word a tail ends, and 0.1 less far the bar of a kaf. If None, it may pass under or over that word,
        self.strip = None  # as in a large title
        self.narrow = 0.0  # so much more room after a ra or a zay that carries a sign, if it is narrower than its signs
        self.high = 0.0  # the signs may stand up to this height also in a line that has no tall letters
        self.even = True  # the letters of a word are set at even distances. If not, they stay as the font has them
        self.seat = True  # the vowel signs are moved to the nearest free place. If not, they stay where the font has them
        self.clear = 0.028  # free room between a sign and other ink
        self.aside = 0.05  # how far beside its letter a sign may stand at most
        self.fatha, self.long_fatha = 4, 1  # the longest fatha (1 to 9) that is used freely, and how many longer ones
        self.__dict__.update(other)


class Hand:
    """a style of writing: its font, and how it is set"""

    def __init__(self, font, stroke, **look):
        self.font = font
        self.stroke = stroke  # so many kashida signs give the longest stroke that is used
        self.look = look


HANDS = {
    'thuluth': Hand('AMoshrefThulth_400Regular.ttf', 9, high=0.62),
    'naskh': Hand('AMoshrefNaskh_400Regular.ttf', 3, pen=0.030, narrow=0.07, high=0.62),
}
OWN_FONT = Hand('', 4, pen=0.0, sign_pen=0.0, even=False, seat=False)  # a font that the person brings is left as it is
SPARE = Hand('ScheherazadeNew_700Bold.ttf', 4, pen=0.0, sign_pen=0.0, even=False, seat=False)  # for letters that a hand does not have
BODY = 0.13, 0.36  # the height of the letters, where a reader sees the distance between them
LINE = -0.10, 0.40  # the same with the ends of their tails, which count between two words
# what the fonts have drawn into their letters although it is not in the text. In the thuluth the small letters that stand by
# letters without dots, and a small ha over the ha, which looks like a damma. In the naskh the small alif over every ى
FILLERS = 'NameMe.714', 'NameMe.715', 'NameMe.720', 'NameMe.721'
FILLED = 'HAA_00M', 'amaksora.isol'  # only the loose part of these
UPRIGHT = {'LAMALF_000': 'LAMAZB_000 plain'}  # after an alif the lam alif with an upright lam, which leaves no hole beside it
# the thuluth font writes a small alif after a fatha on a stroke of its own. Where the word does not go on, it stands alone
SMALL_ALIF, ALONE = 'AMK_001', 'uni0670'
# a fatha that ends in a hook, and those of the naskh that are as long as the bar of a kaf: the plain ones in their place
PLAIN = {'FTH_05': 'FTH_04', 'fath2': 'fath1', 'fath3': 'fath1', 'fathtan2': 'fathtan1', 'fathtan3': 'fathtan1'}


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


def like(p):
    """the form of an edge without its size"""
    return (p - p.min(0)) / np.ptp(p, 0)


@functools.cache
def fillers(path):
    """the loose parts of letters that are not in the text: {number of points: [form]}"""
    F, out = letters.font(path), {}
    for name in (*FILLERS, *FILLED):
        if name in F.shapes:
            for edge, *_ in islands_of(path, name)[name in FILLED :]:
                out.setdefault(len(edge), []).append(like(edge))
    return out


@functools.cache
def outline(path, name):
    """the islands of ink of one shape, and of a letter only what belongs to it. "plain" after the name: without its dots and
    its hamza as well"""
    name, _, plain = name.partition(' ')
    if name in letters.font(path).marks:
        return islands_of(path, name)
    extra = lambda o: any(np.abs(like(o[0]) - form).max() < 0.08 for form in fillers(path).get(len(o[0]), ()))
    main, *loose = islands_of(path, name) or [None]
    return [main, *(o for o in loose if not extra(o) and not (plain and o[2]))] if main else []


def islands_of(path, name):
    """all islands of ink of one shape, the largest first: [(edge, [holes], is it small, its middle)]. Small are the dots and a
    hamza, which are not written with the whole width of the pen"""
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
    edges.sort(key=lambda p: -abs(area(p)))
    for i, p in enumerate(edges):  # the tooth of a ba can be as small as a dot, but it is the letter
        x0, y0, x1, y1 = limits(p)
        small = i > 0 and whole > 0.3 and max(x1 - x0, y1 - y0) < 0.26 and abs(area(p)) < 0.02
        out.append((p, [], small, np.array([(x0 + x1) / 2, (y0 + y1) / 2])))
    for h in holes:
        x0, y0, x1, y1 = limits(h)
        home = [o for o in out if limits(o[0])[0] <= x0 and limits(o[0])[1] <= y0 and limits(o[0])[2] >= x1 and limits(o[0])[3] >= y1]
        if home:
            min(home, key=lambda o: abs(area(o[0])))[1].append(h)
    return out


class Piece:
    """one shape at its place. kind: a letter, a stretched stroke, a vowel sign, or a symbol, which comes from another font
    and is not written with the pen of the line. size: how large it is drawn"""

    def __init__(self, path, name, x, y, kind='letter', at=0, wide=1.0, size=1.0):
        self.path, self.name, self.x, self.y, self.kind, self.at, self.wide, self.size = path, name, x, y, kind, at, wide, size

    def islands(self, grow=1.0):
        """[(edge, holes, small)] where the shape stands. grow: how much larger the small ones are drawn"""
        move, out = np.array([self.x, self.y]), []
        for edge, holes, small, mid in outline(self.path, self.name):
            if self.kind == 'symbol':
                put = lambda p: p * self.size + move
            elif small:
                put = lambda p, m=mid: (p - m) * grow + m + move
            else:
                put = lambda p: self.drawn(p) + move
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
            own = p.kind == 'letter'
            for i in p.islands(1 + 3.2 * pen if own else 1.0):
                (small if i[2] and own or p.kind == 'symbol' else big).append(i)
        a = thick(self.draw(big, holes), pen / self.step, round_ / self.step)
        if small:
            a = a | thick(self.draw(small, holes), 0.3 * pen / self.step, round_ / self.step)
        return a


# ---------------------------------------------------------------- where a word is stretched
def groups_of(text):
    """for every character of the text: the number of its group, and of its word. Letters that are joined are one group, and
    so is a number or an English word"""
    out, group, word, before, whole = [], 0, 0, '', set()
    for m in letters.LEFT_TO_RIGHT.finditer(text):
        whole.update(range(m.start() + 1, m.end()))
    for i, c in enumerate(text):
        if c not in SIGNS and i not in whole:
            word += c == ' '
            group += bool(before) and not joins(before, c)
            before = c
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
        if not joins(a, b):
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


@functools.cache
def strokes(path, most):
    """the lengths of the strokes that a font draws for one kashida sign, for two and so on. Each length has its own form"""
    out = []
    for n in range(1, most + 1):
        shaped = letters.written('ب' + KASHIDA * n + 'ب', path, True)
        out.append(sum(wide for file, *_, at, wide, _ in shaped if file == path and 0 < at <= n))
    return out


# ---------------------------------------------------------------- a line
class Line:
    """one line of lettering. At first only its letters are set, which is enough to measure it. finish() sets the signs.

    path: the font. want: the width that the line is stretched to. stroke: how many kashida signs give the longest stroke"""

    def __init__(self, path, text, look=None, want=0.0, stroke=9):
        self.path, self.look, self.stroke = path, look or Look(), stroke
        self.F = letters.font(path)
        self.stretch(text, want)

    def stretch(self, text, want):
        """the strokes drawn out until the line is as wide as wanted. It is not stretched beyond what looks natural"""
        plain = bare(text)
        self.set(plain, {})
        if want <= self.right - self.left + 0.04:
            return
        places, longest = joints(text), strokes(self.path, self.stroke)[-1]
        if not places or not longest:
            return
        # the places counted in the text without the kashidas that stand in it
        places = [i - text[:i].count(KASHIDA) for i, _ in places]
        for n in range(1, len(places) + 1):
            use = sorted(places[:n])
            factor = {i: 1.0 for i in use}
            for _ in range(3):
                self.set(plain, factor)
                more = (want - (self.right - self.left)) / longest / len(factor)
                factor = {i: f + more for i, f in factor.items()}
                if abs(more) * longest * len(factor) < 0.02:
                    break
            f = max(factor.values())
            if f <= 1.6 or n == len(places):
                break
        factor = {i: min(2.1, f) for i, f in factor.items()}
        if min(factor.values()) < 0.14:  # so short a stroke is a blot
            self.set(plain, {} if len(factor) == 1 else {i: 0.14 for i in factor})
        else:
            self.set(plain, factor)

    def set(self, text, factor):
        """shapes the text, with a stroke of its own length at every place in factor {place: part of the longest}. It is the
        stroke of the font that comes nearest to that length, drawn out or shortened a little"""
        out, where, before, wides = '', [], '', {}
        for i, c in enumerate(text):
            if i in factor:
                L = strokes(self.path, self.stroke)
                long = max(0.05, factor[i]) * L[-1]
                n = min((k for k in range(len(L)) if L[k]), key=lambda k: abs(math.log(L[k] / long))) + 1
                wides[i] = long / L[n - 1]
                where += [i] * n
                out += KASHIDA * n
            elif c == 'ن' and before == 'م':  # the font writes these two as one, and its nun then looks like a zay
                where.append(i)
                out += JOINER
            before = c if c not in SIGNS else before
            out += c
            where.append(i)
        self.text = text
        info, F = groups_of(text), self.F
        # dots and hamzas belong to their letter and stay where the font has them. Some fonts keep them as marks, like the
        # vowel signs. They are the marks that are there without any vowel sign
        plain = ''.join(c for c in out if c not in SIGNS)
        own = {n for n, *_ in letters.shape(self.path, plain) if n in F.marks} | {F.chars.get(0x654), F.chars.get(0x655)}
        self.letters, self.signs, self.strokes, more, other = [], [], [], 0.0, {}
        shaped = letters.written(out, self.path, True)
        for path, name, x, y, at, wide, size in shaped:
            i, drawn = where[at], out[at] == KASHIDA
            if name == SMALL_ALIF:
                end = min((g[4] for g in shaped if g[4] > at), default=len(out))
                if end == len(out) or not joins(next(c for c in reversed(out[:end]) if c not in SIGNS), out[end]):
                    more -= wide
                    name, x = ALONE, x + wide
            if name in UPRIGHT and self.after_alif(i):
                other[i] = Piece(path, name, x + more, y).box()
                name = UPRIGHT[name]
            if name in letters.font(path).blank or not outline(path, name):
                continue
            kind = 'symbol' if path != self.path else 'sign' if name in F.marks and name not in own else 'letter'
            p = Piece(path, name, x + more, y, kind, i, size=size)
            p.group, p.word = info[i]
            if drawn and p.kind == 'letter':
                p.kind, p.wide, p.long = 'stroke', wides[i], wide
                more += wide * (p.wide - 1)
                self.strokes.append(p)
            if name in PLAIN:
                self.change(p, PLAIN[name])
            (self.signs if p.kind == 'sign' else self.letters).append(p)
        self.owners()
        for m in letters.LEFT_TO_RIGHT.finditer(text):  # the figures of a number are not further apart than letters
            figures = sorted((p for p in self.letters if m.start() <= p.at < m.end() and m[0][0].isdigit()), key=lambda p: p.x)
            for a, b in itertools.pairwise(figures):
                b.x = min(b.x, b.x + a.box()[2] + self.look.near - b.box()[0])
        for p in self.signs:  # the signs of a letter that got another shape go with it
            for q in self.letters if p.at in other else ():
                if q.at == p.at:
                    (a, _, b, _), (c, _, d, _) = other[p.at], q.box()
                    p.x += c + (p.middle()[0] - a) / (b - a) * (d - c) - p.middle()[0]
        self.together()

    def owners(self):
        """of: the letter that a sign belongs to. Where the font writes several letters as one shape, they all have the place of
        the first (at), and their signs follow from the last letter to the first"""
        ends = sorted({p.at for p in self.letters} | {len(self.text)})
        for at, signs in itertools.groupby(self.signs, lambda p: p.at):
            signs, places, own = list(signs), [], at
            for i in range(at, next((i for i in ends if i > at), len(self.text))):
                if self.text[i] in SIGNS:
                    places.append(own)
                else:
                    own = i
            if len(places) != len(signs):  # the font has other signs than the text
                places = [at if own == at else -1 - i for i in range(len(signs))]
            for p, p.of in zip(signs, reversed(places)):
                pass

    def after_alif(self, i):
        """whether the letter before this one, in the same word, is an alif"""
        before = [c for c in self.text[:i] if c not in SIGNS]
        return bool(before) and before[-1] in 'اأإآٱ'

    def together(self):
        """the groups of joined letters at even distances, from right to left"""
        L, by, signs = self.look, {}, {}
        for p in self.letters:
            by.setdefault(p.group, []).append(p)
        for p in self.signs:
            signs.setdefault(p.group, []).append(p)
        boxes = [p.box() for p in self.letters]
        # room enough on both sides for everything that moves: a long line grows by the distances between its words
        g = Grid(min(b[0] for b in boxes) - 1 - 0.7 * len(by), min(b[1] for b in boxes) - 0.2, max(b[2] for b in boxes) + 1.5, max(b[3] for b in boxes) + 0.2)
        foot = g.y1 - g.h * g.step
        bands = BODY, LINE, (foot, LINE[1]), (foot, g.y1)  # the third: with all of the tails. The fourth: with what stands over the line
        before = np.full(g.h, 10**6)  # in every row, the left end of the ink so far
        total, word, edge = 0.0, None, None  # edge: the left end of the letters so far, in each of these bands
        self.bodies, self.sides, self.ceiling = {}, {}, g.y1  # where each group lies. ceiling: the height of the first row of sides
        carries = set()  # the groups that end with a narrow letter under a sign
        for k in signs if L.narrow else ():
            last = max((p.at for p in by.get(k, ())), default=0)
            if self.text[last] in 'رز' and any(p.at == last and self.stands_over(p, len(self.text)) for p in signs[k]):
                carries.add(k)
        for k in sorted(by):
            ps, new = by[k], word is not None and by[k][0].word != word
            for p in ps:
                p.x += total
            ink = g.lay(ps, L.pen)
            bare_ink = g.draw([i for p in ps for i in p.islands() if not i[2] or p.kind == 'symbol'], False)  # without the dots
            left, right = zip(*(self.body(bare_ink, g, band) for band in bands))
            shift = 0.0
            if word is not None and (new or L.even):
                wide = thick(ink, 0, (L.word_gap if new else L.gap) / g.step)
                rows = np.where(wide.any(1))[0]
                front = g.w - 1 - np.argmax(wide[rows][:, ::-1], 1)
                near = L.near + (L.narrow if k - 1 in carries else 0)
                room = [edge[0] - near - right[0]] if not new else [edge[1] - L.apart - right[1]]
                if new and L.strip is not None:
                    room += [edge[2] - L.strip - right[2], edge[3] - L.strip + 0.1 - right[3]]
                shift = min((before[rows] - front).min() * g.step, *room)
            for p in ps:
                p.x += shift
            total += shift
            for p in signs.get(k, ()):
                p.x += total
            ink = moved(ink, round(shift / g.step), 0)
            rows = np.where(ink.any(1))[0]
            before[rows] = np.minimum(before[rows], np.argmax(ink[rows], 1))
            ends = [x + shift for x in left]
            edge = ends if word is None else list(map(min, edge, ends))
            # as the signs see it, a new word begins a little earlier, so that the last sign before it does not come near
            word, self.bodies[k] = ps[0].word, (left[0] + shift, right[0] + shift + 0.1 * new)
            self.sides[k] = self.side(bare_ink, g, shift)
            self.sides[k][1][:] += 0.1 * new
        half, boxes = L.pen / 2, [p.box() for p in self.letters]
        self.left = min(b[0] for b in boxes) - half * math.cos(NIB)
        self.right = max(b[2] for b in boxes) + half * math.cos(NIB)
        self.top = max(L.high, max(b[3] for b in boxes) + half * math.sin(NIB))
        self.foot = min(-0.16, min(b[1] for b in boxes) - half * math.sin(NIB))  # a kasra needs room in any case
        starts = sorted({p.at for p in self.letters} | {len(self.text)})
        for p in self.signs:
            p.home = p.middle()  # where the font has it
            p.over = self.stands_over(p, next((i for i in starts if i > p.at), len(self.text)))
        boxes = [(p.box(), p.over) for p in self.signs]
        if not L.seat:  # its signs stay there
            self.top, self.foot = max([self.top, *(b[3] for b, _ in boxes)]), min([self.foot, *(b[1] for b, _ in boxes)])
        self.low = min([self.foot, *(b[1] + 0.05 for b, over in boxes if not over)])  # the line with the signs under its letters
        self.grid, self.span = None, None

    def body(self, a, g, band):
        """the left and the right end of the ink of a group of letters between two heights. Some are so low that they have none
        there, as the ra of the naskh after a ba: then it is measured at the line, without the tail"""
        between = lambda low, high: a[round((g.y1 - high) / g.step) : round((g.y1 - low) / g.step)]
        rows = next((x for x in (between(*band), between(*LINE)) if x.any()), a)
        cols = np.nonzero(rows.any(0))[0]
        return g.x0 + cols[0] * g.step - self.look.pen / 4, g.x0 + cols[-1] * g.step + self.look.pen / 4

    @staticmethod
    def side(a, g, shift):
        """the left and the right end of the ink in every row, and 0.1 over and under it. Far away where there is none"""
        there, far = a.any(1), round(0.1 / g.step)
        left = np.where(there, g.x0 + shift + np.argmax(a, 1) * g.step, 1e9)
        right = np.where(there, g.x0 + shift + (g.w - 1 - np.argmax(a[:, ::-1], 1)) * g.step, -1e9)
        rows = range(-far, far + 1, 3)  # the sheet has empty rows enough over and under the ink
        return np.min([np.roll(left, d) for d in rows], 0), np.max([np.roll(right, d) for d in rows], 0)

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
        new.signs, new.grid = [copy.copy(p) for p in self.signs], None
        return new

    # ------------------------------------------------------------ the signs
    def sit(self, inside=None):
        """gives every vowel sign its place. inside(x, y): whether a place is free and lies in the field of the title.
        -> whether there was a place for each of them"""
        self.grid = g = Grid(self.left - 0.5, self.foot - 0.7, self.right + 0.5, self.top + 0.7)
        self.ink = g.lay(self.letters, self.look.pen)
        self.shut = np.zeros_like(self.ink)  # where nothing may stand
        if inside:
            y, x = np.mgrid[0 : g.h, 0 : g.w]
            self.shut = ~inside(g.x0 + x * g.step, g.y1 - y * g.step)
        if self.look.seat:
            good = self.seat()
            self.lengthen()
        else:
            good = not (g.lay(self.signs, self.look.sign_pen) & self.shut).any()
        self.taken = self.ink | g.lay(self.signs, self.look.sign_pen)
        return good

    def finish(self):
        """sets the vowel signs of a line that stands alone"""
        self.sit()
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
        L, taken, good, done = self.look, self.ink | self.shut, True, []
        for p in self.signs:  # two fathas close to each other are written short, so that they can stand side by side
            short = p.name.rstrip('0123456789') + '02'
            if p.over and p.name > short in self.F.shapes and self.single(p) and self.twin(p, 0.45):
                self.change(p, short)
        for _, both in itertools.groupby(self.signs, lambda p: (p.of, p.over)):  # a shadda and its vowel: whichever fits better first
            both, plans = tuple(both), []
            for order in itertools.permutations(both) if len(both) < 4 else [both]:
                ink, signs, total = taken, [], 0
                for p in map(copy.copy, order):
                    total += self.place(p, done + signs, ink)
                    signs, ink = [*signs, p], ink | self.grid.lay([p], L.sign_pen)
                plans.append((total, len(plans), order, signs, ink))
            total, _, order, signs, taken = min(plans)
            for p, q in zip(order, signs):
                p.x, p.y = q.x, q.y
            good, done = good and total < BAD, done + signs
        return good

    def place(self, p, others, taken):
        """moves a sign to the best place that is free -> what it costs, and BAD if it is not a good one.
        others: the signs that stand already. taken: where there is ink"""
        floor, wrong = min(0.14, p.box()[1]), self.strange(p, others)
        # past the letter after it, or before the one before it, a sign would be read with that letter
        later, sooner = self.bodies.get(p.group + 1, (0, -1e9))[1], self.bodies.get(p.group - 1, (1e9, 0))[0]
        start, end = self.head(p)
        later, sooner = min(later, start), max(sooner, end)
        # a shadda and its vowel stand over each other if they can, and not at the right of a lam, where they would seem to
        # belong to the alif before it
        mates = [q.middle()[0] for q in others if self.mates(p, q)]
        first = p.of == min((q.at for q in self.letters if q.group == p.group), default=-1)
        two = any(self.mates(p, q) for q in self.signs)
        lam = two and first and self.text[p.of] == 'ل'
        after_it = min((q.at for q in self.letters if q.at > p.of), default=-1)
        joint = two and any(q.over and q.at == after_it and q.group == p.group for q in self.signs)  # nor over the next one, if that has a sign
        none = np.array([1e9]), np.array([-1e9])
        after, before = self.sides.get(p.group + 1, none)[1], self.sides.get(p.group - 1, none)[0]

        def cost(dx, dy, b, most=0.05):
            """a sign never changes its side: what stands under a letter stays under it"""
            beyond, mid = b[3] + dy - self.top if p.over else self.low - b[1] - dy, (b[0] + b[2]) / 2 + dx
            astray = np.maximum(0, later - mid) + np.maximum(0, mid - sooner)
            if p.over:  # nor beyond the stem of a neighbour at its own height
                row = np.rint((self.ceiling - (b[1] + b[3]) / 2 - dy) / STEP).astype(int)
                at = lambda side: side[np.clip(row, 0, len(side) - 1)]
                astray = np.maximum(astray, np.maximum(at(after) - mid, mid - at(before)))
            no = (b[1] + dy < floor - 1e-6 if p.over else dy > 0.05) | (astray > most) | wrong(dx, dy, b)
            away = (dx / 0.13) ** 2 + (dy / 0.22) ** 2 + 40 * np.maximum(0, beyond) + 60 * astray + 30 * lam * np.maximum(0, mid - end)
            if joint:  # the vowel has more freedom: some slant to the left
                away = away + 60 * np.maximum(0, start - (0 if self.shadda(p) else 0.08) - mid)
            for x in mates:
                away = away + np.minimum(2, ((mid - x) / 0.15) ** 2)
            return np.where(no, np.inf, away)

        far, clear = ((0.34, 0.5), (0.6, 0.9)) if p.over else ((0.34, 0.25), (0.5, 0.35)), self.look.clear
        best, bad = self.spot(p, taken, far[0], cost, clear) or self.spot(p, taken, far[1], cost, 0.008), 0
        if not best:
            best, bad = self.spot(p, taken, far[1], functools.partial(cost, most=9), 0.008), BAD
        if best:
            p.x, p.y = p.x + best[1], p.y + best[2]
        return bad + (best[0] if best else BAD)

    def head(self, p):
        """the left and the right end of the upper part of the letter that a sign belongs to, or of its lower part"""
        own = [edge for q in self.letters if q.at == p.at and q.kind == 'letter' for edge, _, small in q.islands() if not small]
        if not own:
            return p.home[0], p.home[0]
        own = np.concatenate(own)
        end = own[:, 1].max() - 0.2 if p.over else own[:, 1].min() + 0.2
        part = own[own[:, 1] > end if p.over else own[:, 1] < end]
        return part[:, 0].min(), part[:, 0].max()

    def strange(self, p, others):
        """a test for places where a sign would be misread: beside its own letter, between the letter and its dots or its
        hamza, beyond a sign of the next letter, with another fatha or kasra close over it, which would look like tanwin,
        a fatha under its shadda, which would be a kasra, or a shadda right under the vowel of another letter, which would
        then have it. others: the signs that stand already"""
        mine = [q for q in self.letters if q.at == p.at and q.kind == 'letter']
        own, parts = [q.box() for q in mine], []
        for q, b in zip(mine, own):
            parts += [limits(edge) for edge, _, small in q.islands() if small or max(b[2] - b[0], b[3] - b[1]) < 0.3]
        a, b = (min(x[0] for x in own) - self.look.aside, max(x[2] for x in own) + self.look.aside) if own else (-1e9, 1e9)
        # the order of the signs is that of their letters, also where a font sets letters over each other, as in the word Muhammad
        ahead = lambda q: q.of - p.of if p.of >= 0 <= q.of != p.of and q.group == p.group else p.home[0] - q.home[0]
        rules = [(q.middle()[0], ahead(q)) for q in others if q.over == p.over and 0.05 < abs(p.home[0] - q.home[0]) < 0.9]
        low = max([x for x, d in rules if d > 0], default=-1e9) + 0.02
        high = min([x for x, d in rules if d < 0], default=1e9) - 0.02
        twins = [q.box() for q in others if q.at != p.at and q.over == p.over and self.single(q) and self.single(p)]
        pairs = [(q.box(), q.of == p.of) for q in others if self.mates(p, q) or q.at != p.at and p.over and q.over and self.shadda(p) != self.shadda(q)]

        def test(dx, dy, x):
            bad = (x[2] + dx < a) | (x[0] + dx > b) | ((x[0] + x[2]) / 2 + dx < low) | ((x[0] + x[2]) / 2 + dx > high)
            for t in twins + parts:
                shared = np.minimum(x[2] + dx, t[2]) - np.maximum(x[0] + dx, t[0]) > 0.2 * min(x[2] - x[0], t[2] - t[0])
                higher = (x[1] + x[3]) / 2 + dy - (t[1] + t[3]) / 2
                bad = bad | shared & ((higher < 0 if p.over else higher > 0) if t in parts else np.abs(higher) < 0.3)
            for t, own in pairs:
                higher = (x[1] + x[3]) / 2 + dy - (t[1] + t[3]) / 2
                shared = np.minimum(x[2] + dx, t[2]) - np.maximum(x[0] + dx, t[0])
                if own:  # beside it, the vowel may stand as high as the shadda, and over it, it must stand higher
                    bad = bad | ((-higher if self.shadda(p) else higher) < np.where(shared > 0, 0.05, -0.08))
                else:
                    bad = bad | (shared > 0.15 * min(x[2] - x[0], t[2] - t[0])) & (np.abs(higher) < 0.3)
            return bad

        return test

    def shadda(self, p):
        return p.name == self.F.chars.get(0x651)

    def mates(self, p, q):
        """whether two signs are a shadda and the vowel of the same letter, both over it"""
        return p.of == q.of and p.over and q.over and self.shadda(p) != self.shadda(q)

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
                if name not in self.F.shapes or name in PLAIN:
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

    # ------------------------------------------------------------ what comes out
    def joined(self, ink, g):
        """the letters with a smooth edge where a stroke that was drawn out meets them"""
        col, row = lambda x: round((x - g.x0) / g.step), lambda y: round((g.y1 - y) / g.step)
        soft, rim = float(0.011 / g.step), round(0.04 / g.step)
        for p in self.strokes:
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
        ink = self.joined(g.lay(self.letters, L.pen, 0, True), g) | g.lay(self.signs, L.sign_pen, 0, True)
        out = np.zeros((h, w), np.float32)
        out[c:d, a:b] = ink.reshape(d - c, fine, b - a, fine).mean((1, 3), dtype=np.float32)
        return out
