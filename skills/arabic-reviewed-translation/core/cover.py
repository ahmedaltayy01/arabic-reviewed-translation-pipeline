"""The front page, in the manner of Arabic bindings: a black ground, gold, and the name of the book in Arabic and in English.

Everything is drawn here from nothing, in millimetres on a page of 170 by 240. The words are not set as text but drawn as
the outlines of their letters (letters.py), for two reasons: their ink can be measured exactly, so a long title is made
smaller or broken until it fits its field, and an outline can be filled like gold leaf, light at the top and deep below.

The Arabic title stands in Amiri, a font after the classical naskh of the Bulaq press. A book can name another font file
in book.toml ([design] title_font), for someone who has a thuluth font of their own.
"""

import math
import os

from .letters import Line

W, H = 170.0, 240.0
MID = W / 2
CREAM = '#F6EDD6'  # the English words
GOLD = '#D2A94E'  # thin lines and small shapes
DEEP = '#0A0A0C'  # the ground at its edge
ACCENT = '#5E141B'  # the field behind the title


def f(v):
    return f'{v:.2f}'.rstrip('0').rstrip('.')


def closed(points):
    return 'M' + ' L'.join(f'{f(x)},{f(y)}' for x, y in points) + 'Z'


def opened(points):
    return 'M' + ' L'.join(f'{f(x)},{f(y)}' for x, y in points)


def around(cx, cy, r, angle):
    """the point at this angle (0 is up, clockwise) and distance"""
    return cx + r * math.sin(angle), cy - r * math.cos(angle)


def star(cx, cy, outer, inner, points, turn=0.0):
    step = math.pi / points
    return closed([around(cx, cy, outer if k % 2 == 0 else inner, turn + k * step) for k in range(2 * points)])


def scallop(cx, cy, r, lobes):
    """a circle whose edge is a row of small arcs"""
    pts = [around(cx, cy, r, 2 * math.pi * k / lobes) for k in range(lobes)]
    bulge = r * math.sin(math.pi / lobes) * 1.02
    d = f'M{f(pts[0][0])},{f(pts[0][1])}'
    for k in range(1, lobes + 1):
        x, y = pts[k % lobes]
        d += f' A{f(bulge)},{f(bulge)} 0 0 1 {f(x)},{f(y)}'
    return d + 'Z'


def oblong(cx, cy, a, b, power=3.2, lobes=0, depth=0.0, steps=720):
    """a rounded oblong, with a row of lobes along its edge if wanted"""
    base = []
    for k in range(steps):
        t = 2 * math.pi * k / steps
        c, s = math.cos(t), math.sin(t)
        base.append((cx + a * math.copysign(abs(c) ** (2 / power), c), cy + b * math.copysign(abs(s) ** (2 / power), s)))
    if not lobes:
        return closed(base)
    run = [0.0]
    for k in range(1, steps + 1):
        (x1, y1), (x2, y2) = base[k - 1], base[k % steps]
        run.append(run[-1] + math.hypot(x2 - x1, y2 - y1))
    out = []
    for k in range(steps):
        (x0, y0), (x2, y2) = base[k - 1], base[(k + 1) % steps]
        nx, ny = (y2 - y0), -(x2 - x0)
        q = math.hypot(nx, ny) or 1
        far = depth * abs(math.sin(math.pi * lobes * run[k] / run[-1]))
        out.append((base[k][0] + nx / q * far, base[k][1] + ny / q * far))
    return closed(out)


def room_in_oblong(a, b, away, power=3.2):
    """how wide a rounded oblong is at this distance from its middle line"""
    if abs(away) >= b:
        return 0.0
    return 2 * a * (1 - (abs(away) / b) ** power) ** (1 / power)


class Front:
    """one front page. cfg: the settings of the book. state: the line at the foot. fonts: the folder of the fonts"""

    def __init__(self, cfg, state, fonts, folder=''):
        self.cfg, self.state = cfg, state
        look = cfg.get('design', {})
        self.accent = look.get('front_colour') or ACCENT
        own = look.get('title_font', '')
        own = os.path.join(folder, own) if own else ''
        font = lambda name: os.path.join(fonts, name)
        self.AR = own if own and os.path.exists(own) else font('Amiri_700Bold.ttf')
        self.amiri = self.AR == font('Amiri_700Bold.ttf')  # its vowel signs are brought to their letters; a font of the person is left as it is
        self.NASKH = font('ScheherazadeNew_400Regular.ttf')
        self.BOLD, self.PLAIN = font('GentiumBookPlus_700Bold.ttf'), font('GentiumBookPlus_400Regular.ttf')
        self.SLANT = font('GentiumBookPlus_400Regular_Italic.ttf')
        self.defs, self.count = [], 0
        self.made, self.breaks = {}, {}  # lines that are shaped, and the best breaks of a row of words

    def name(self):
        self.count += 1
        return f'fr{self.count}'

    # ------------------------------------------------------------ gold
    def gold(self, line, cx, base, light=1.0):
        """a line of words in gold leaf, with a little shadow under it"""
        n = self.name()
        top, foot = base - line.rise, base + line.drop
        self.defs.append(
            f'<linearGradient id="{n}" gradientUnits="userSpaceOnUse" x1="0" y1="{f(top)}" x2="0" y2="{f(foot)}">'
            '<stop offset="0" stop-color="#FFF4C6"/><stop offset=".32" stop-color="#EBCB6F"/>'
            '<stop offset=".52" stop-color="#C99A36"/><stop offset=".68" stop-color="#B38327"/>'
            '<stop offset="1" stop-color="#F1DA8E"/></linearGradient>'
        )
        away = 0.022 * line.size * 25.4 / 72 + 0.12
        return (
            f'<path d="{line.path(cx + away, base + away * 1.15)}" fill="#000" opacity=".62"/>'
            f'<path d="{line.path(cx, base)}" fill="url(#{n})" opacity="{light}"/>'
        )

    def plain(self, line, cx, base, colour=CREAM):
        return f'<path d="{line.path(cx + 0.18, base + 0.2)}" fill="#000" opacity=".5"/><path d="{line.path(cx, base)}" fill="{colour}"/>'

    def tinted(self, d, cx, cy, rx, ry, line=None, width=0.6):
        """a shape in the colour of the field, lighter in its middle"""
        n = self.name()
        self.defs.append(
            f'<clipPath id="{n}c"><path d="{d}"/></clipPath><radialGradient id="{n}">'
            f'<stop offset="0" stop-color="{self.accent}" stop-opacity="1"/><stop offset="1" stop-color="{self.accent}" stop-opacity="0"/></radialGradient>'
        )
        out = f'<path d="{d}" fill="#0C0708"/><path d="{d}" fill="{self.accent}" opacity=".38"/>'
        out += f'<ellipse cx="{f(cx)}" cy="{f(cy)}" rx="{f(rx)}" ry="{f(ry)}" fill="url(#{n})" clip-path="url(#{n}c)"/>'
        return out + (f'<path d="{d}" fill="none" stroke="{line}" stroke-width="{width}" stroke-linejoin="round"/>' if line else '')

    # ------------------------------------------------------------ ornament
    def tiles(self, x, y, w, h, step, colour, width, opacity, clip):
        """the star and cross pattern of tile work, as fine lines"""
        d = ''
        nx, ny = int(w / step) + 2, int(h / step) + 2
        ox, oy = x + (w - (nx - 1) * step) / 2, y + (h - (ny - 1) * step) / 2
        inner = math.cos(math.pi / 4) / math.cos(math.pi / 8)
        for i in range(nx):
            for j in range(ny):
                d += star(ox + i * step, oy + j * step, step / 2, step / 2 * inner, 8)
        return f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{width}" opacity="{opacity}" clip-path="url(#{clip})"/>'

    def braid(self, x0, y0, x1, y1, swing=1.45, wave=6.2):
        """two gold cords that cross over and under each other, along a straight line"""
        long = math.hypot(x1 - x0, y1 - y0)
        ux, uy = (x1 - x0) / long, (y1 - y0) / long
        halves = max(2, round(long / (wave / 2)))
        wave = 2 * long / halves

        def piece(sign, k):  # the part of one cord around crossing k
            a, b = (k - 0.52) * wave / 2, (k + 0.52) * wave / 2
            pts = []
            for i in range(15):
                s = min(long, max(0.0, a + (b - a) * i / 14))
                off = sign * swing * math.sin(2 * math.pi * s / wave)
                pts.append((x0 + ux * s - uy * off, y0 + uy * s + ux * off))
            return opened(pts)

        out = ''
        for k in range(halves + 1):
            over, under = (1, -1) if k % 2 == 0 else (-1, 1)
            out += f'<path d="{piece(under, k)}" fill="none" stroke="url(#sweep)" stroke-width=".46"/>'
            out += f'<path d="{piece(over, k)}" fill="none" stroke="{DEEP}" stroke-width="1.25"/>'
            out += f'<path d="{piece(over, k)}" fill="none" stroke="url(#sweep)" stroke-width=".46"/>'
        for k in range(halves):  # a pearl in every eye of the braid
            s = (k + 0.5) * wave / 2
            out += f'<circle cx="{f(x0 + ux * s)}" cy="{f(y0 + uy * s)}" r=".34" fill="{GOLD}"/>'
        return out

    def rosette(self, cx, cy, r, petals=16, rays=True):
        """a round ornament of the kind that stands on old bindings: rays, a lobed rim, a ring of petals and a star"""
        out = ''
        if rays:
            for k in range(petals * 4):
                a = 2 * math.pi * k / (petals * 4)
                far = (1.2, 1.09, 1.14, 1.09)[k % 4]
                (xa, ya), (xb, yb) = around(cx, cy, r * 1.03, a), around(cx, cy, r * far, a)
                out += f'<path d="M{f(xa)},{f(ya)} L{f(xb)},{f(yb)}" stroke="{GOLD}" stroke-width=".16"/>'
        out += self.tinted(scallop(cx, cy, r, petals * 2), cx, cy, r, r, GOLD, 0.34)
        out += f'<circle cx="{f(cx)}" cy="{f(cy)}" r="{f(r * 0.9)}" fill="none" stroke="{GOLD}" stroke-width=".16"/>'
        half = math.pi / petals * 0.8
        for k in range(petals):  # petals with a point
            a = 2 * math.pi * k / petals
            (xa, ya), (xt, yt), (xb, yb) = around(cx, cy, r * 0.54, a - half), around(cx, cy, r * 0.86, a), around(cx, cy, r * 0.54, a + half)
            (x1, y1), (x2, y2) = around(cx, cy, r * 0.76, a - half * 1.05), around(cx, cy, r * 0.76, a + half * 1.05)
            d = f'M{f(xa)},{f(ya)} Q{f(x1)},{f(y1)} {f(xt)},{f(yt)} Q{f(x2)},{f(y2)} {f(xb)},{f(yb)}Z'
            out += f'<path d="{d}" fill="{DEEP}" stroke="{GOLD}" stroke-width=".24" stroke-linejoin="round"/>'
            (xv, yv), (xw, yw) = around(cx, cy, r * 0.6, a), around(cx, cy, r * 0.78, a)
            out += f'<path d="M{f(xv)},{f(yv)} L{f(xw)},{f(yw)}" stroke="{GOLD}" stroke-width=".14"/>'
        out += f'<circle cx="{f(cx)}" cy="{f(cy)}" r="{f(r * 0.52)}" fill="{DEEP}" stroke="url(#sweep)" stroke-width=".42"/>'
        for k in range(petals):
            x, y = around(cx, cy, r * 0.455, 2 * math.pi * (k + 0.5) / petals)
            out += f'<circle cx="{f(x)}" cy="{f(y)}" r="{f(r * 0.022)}" fill="{GOLD}"/>'
        out += f'<path d="{star(cx, cy, r * 0.4, r * 0.27, 8)}" fill="{self.accent}" stroke="{GOLD}" stroke-width=".26" stroke-linejoin="round"/>'
        out += f'<path d="{star(cx, cy, r * 0.25, r * 0.16, 8, math.pi / 8)}" fill="{DEEP}" stroke="{GOLD}" stroke-width=".2" stroke-linejoin="round"/>'
        return out + f'<circle cx="{f(cx)}" cy="{f(cy)}" r="{f(r * 0.07)}" fill="{GOLD}"/>'

    def drop(self, cx, cy, r, up):
        """a small pendant: a pearl, and a leaf that points away"""
        s = -1 if up else 1
        d = f'M{f(cx)},{f(cy + s * r * 2.6)} Q{f(cx + r * 1.25)},{f(cy + s * r * 0.9)} {f(cx)},{f(cy - s * r * 0.5)} Q{f(cx - r * 1.25)},{f(cy + s * r * 0.9)} {f(cx)},{f(cy + s * r * 2.6)}Z'
        return f'<path d="{d}" fill="{GOLD}"/><circle cx="{f(cx)}" cy="{f(cy - s * r * 1.35)}" r="{f(r * 0.42)}" fill="{GOLD}"/>'

    def rule(self, cy, wide=62, around_it=0.0):
        """a fine line that grows thin at both ends, with a star in its middle, or with room for a rosette there"""
        out = ''
        for s in (-1, 1):
            a, b = MID + s * (around_it + 4.6), MID + s * (around_it + wide / 2)
            out += f'<path d="M{f(a)},{f(cy - 0.2)} L{f(b)},{f(cy)} L{f(a)},{f(cy + 0.2)}Z" fill="{GOLD}"/>'
            out += f'<circle cx="{f(MID + s * (around_it + 3.5))}" cy="{f(cy)}" r=".42" fill="{GOLD}"/>'
        if around_it:
            return out
        out += f'<path d="{star(MID, cy, 2.2, 1.45, 8)}" fill="{GOLD}"/>'
        return out + f'<path d="{star(MID, cy, 1.0, 0.62, 8, math.pi / 8)}" fill="{self.accent}"/>'

    def frame(self):
        """rules of gold with a braid between them, a small star in each corner, and a quarter rosette inside"""
        out = f'<rect x="4.4" y="4.4" width="{f(W - 8.8)}" height="{f(H - 8.8)}" fill="none" stroke="url(#sweep)" stroke-width=".95"/>'
        a, b = 6.1, 11.3  # the band of the braid
        m = (a + b) / 2
        for d, w in ((a, 0.26), (b, 0.26), (13.0, 0.72), (14.5, 0.2)):
            out += f'<rect x="{d}" y="{d}" width="{f(W - 2 * d)}" height="{f(H - 2 * d)}" fill="none" stroke="{GOLD if w < 0.5 else "url(#sweep)"}" stroke-width="{w}"/>'
        out += self.braid(b, m, W - b, m) + self.braid(b, H - m, W - b, H - m)
        out += self.braid(m, b, m, H - b) + self.braid(W - m, b, W - m, H - b)
        for x in (m, W - m):
            for y in (m, H - m):
                out += f'<rect x="{f(x - 2.6)}" y="{f(y - 2.6)}" width="5.2" height="5.2" fill="{DEEP}" stroke="{GOLD}" stroke-width=".26"/>'
                out += f'<path d="{star(x, y, 2.0, 1.25, 8)}" fill="{GOLD}"/><circle cx="{f(x)}" cy="{f(y)}" r=".5" fill="{self.accent}"/>'
        inside = 14.5
        self.defs.append(f'<clipPath id="inside"><rect x="{inside}" y="{inside}" width="{f(W - 2 * inside)}" height="{f(H - 2 * inside)}"/></clipPath>')
        out += self.tiles(inside, inside, W - 2 * inside, H - 2 * inside, 9.2, '#2B2B31', 0.2, 1, 'inside')
        corners = ''.join(self.rosette(x, y, 13.2) for x in (inside, W - inside) for y in (inside, H - inside))
        return out + f'<g clip-path="url(#inside)">{corners}</g>'

    # ------------------------------------------------------------ words
    def line(self, font, text, size):
        """one line as outlines. Each is shaped once"""
        key = (font, text, size)
        if key not in self.made:
            self.made[key] = Line(font, text, size, gap=self.WORDS if font == self.AR else 0, seat=font == self.AR and self.amiri)
        return self.made[key]

    def lines(self, font, rows, size):
        return [self.line(font, r, size) for r in rows]

    def best_rows(self, font, words, count):
        """the break into this many lines whose widest line is as narrow as it can be -> the lines, and the width of
        the widest for a size of one point. It is judged by the widths of the single words, which is quick"""
        key = (font, tuple(words), count)
        if key in self.breaks:
            return self.breaks[key]
        wide = [self.line(font, w, 100).advance / 100 for w in words]
        pair, single = ('ا ا', 'ا') if font == self.AR else ('n n', 'n')
        space = (self.line(font, pair, 100).advance - 2 * self.line(font, single, 100).advance) / 100
        run = [0.0]
        for w in wide:
            run.append(run[-1] + w)
        width = lambda i, j: run[j] - run[i] + space * (j - i - 1)  # the words i to j-1 on one line
        n = len(words)
        best = {(0, 0): (0.0, [])}  # (words used, lines used) -> (widest line, where the lines end)
        for k in range(1, count + 1):
            for j in range(k, n + 1):
                tries = [(max(best[i, k - 1][0], width(i, j)), best[i, k - 1][1] + [j]) for i in range(k - 1, j) if (i, k - 1) in best]
                if tries:
                    best[j, k] = min(tries, key=lambda t: t[0])
        widest, ends = best[n, count]
        rows = [' '.join(words[i:j]) for i, j in zip([0, *ends], ends)]
        self.breaks[key] = rows, widest
        return self.breaks[key]

    def arabic_title(self, cap, tall):
        """the Arabic name of the book as lines of outlines that fit the field: [(line, gap before it)], its height.
        The first part is as large as the field allows. A long name is broken into lines of about the same width"""
        T = self.cfg['title']
        one, two = T.get('ar_1', '').split(), T.get('ar_2', '').split()
        sizes = [s for s in (70, 64, 58, 52, 47, 42, 38, 34, 30, 27, 24, 21, 18.5, 16.5, 15) if s <= cap]
        widest = 2 * self.HALF - 12
        block, high = [], 0.0
        for size in sizes:
            for count in range(1, min(4, len(one)) + 1):
                rows, wide = self.best_rows(self.AR, one, count)
                if wide * size * 0.92 > widest:
                    continue
                first = self.lines(self.AR, rows, size)
                small = [s for s in (34, 30, 27, 24, 21, 19, 17, 15, 13) if s <= size * 0.62] or [13]
                seconds = [(s, n) for s in small for n in range(1, min(2, len(two)) + 1)] if two else [None]
                for pick in seconds:
                    second = []
                    if pick:
                        rows2, wide2 = self.best_rows(self.AR, two, pick[1])
                        if wide2 * pick[0] * 0.92 > widest:
                            continue
                        second = self.lines(self.AR, rows2, pick[0])
                    block = [(x, 0 if k == 0 else 0.07 * size * 0.3528 + 1.3) for k, x in enumerate(first)]
                    block += [(x, 3.4 if k == 0 else 1.6) for k, x in enumerate(second)]
                    high = sum(x.height + gap for x, gap in block)
                    if high <= tall and self.inside_field(block, high, tall):
                        return block, high
        if not block:  # nothing came near: the smallest size in the most lines
            rows, _ = self.best_rows(self.AR, one, min(4, len(one)))
            block = [(x, 0 if k == 0 else 2.4) for k, x in enumerate(self.lines(self.AR, rows, sizes[-1]))]
            high = sum(x.height + gap for x, gap in block)
        return block, high  # it is drawn even if it is a little too large

    def inside_field(self, block, high, tall):
        """do all lines keep away from the lobed rim of the field?"""
        b = (max(self.LOW, min(self.HIGH, high + 2 * self.PAD))) / 2
        y = -high / 2
        for line, gap in block:
            y += gap
            far = max(abs(y), abs(y + line.height))
            if line.width > room_in_oblong(self.HALF - 7.5, b - 3.5, far):
                return False
            y += line.height
        return True

    def wrapped(self, font, text, sizes, room, most=3, given=None):
        """English words in the largest size that fits, in as few lines as possible, the lines about equally wide.
        given: the lines as the book names them, which are kept if they fit"""
        words = text.split()
        for rows_given in ((given, None) if given else (None,)):
            for size in sizes:
                for count in range(1, min(most, len(words)) + 1):
                    if rows_given:
                        if count > 1:
                            break
                        rows = rows_given
                    else:
                        rows, wide = self.best_rows(font, words, count)
                        if wide * size * 0.97 > room:
                            continue
                    made = self.lines(font, rows, size)
                    if max(x.width for x in made) <= room:
                        return made
        return self.lines(font, self.best_rows(font, words, min(most, len(words)))[0], sizes[-1])

    def author_name(self, text, mid, small, word, under):
        """the Arabic name of the author in the largest size that its field holds -> the line, and where it stands.
        mid: the middle line of the field, small: its height. word: the small word over the name, whose ink ends at
        under. The name keeps away from the rounded rim at every point of its ink, and from the small word where it
        passes under it. It stands in the middle of the room under the small word, as far as these limits allow"""
        a, b, power, away = self.BY - 2, small / 2 - 1.9, 2.6, 1.3  # the inner line of the field, and the room to it
        line = base = None
        for size in (25, 23, 21, 19, 17, 15, 13, 11.5):
            line = self.line(self.AR, text, size)
            lowest, highest = mid - b, mid + b  # the line the letters stand on, between these
            for x, top, foot in line.columns():
                half = b * (1 - min(1.0, (abs(x) + away) / a) ** power) ** (1 / power) - away
                ceiling = max(mid - half, under + 1.3) if abs(x) <= word.width / 2 + 1.5 else mid - half
                lowest, highest = max(lowest, ceiling + top), min(highest, mid + half + foot)
            first, last = under + 1.3, mid + b - 2.2
            wanted = first + (last - first - line.height) / 2 + line.rise
            base = min(highest, max(lowest, wanted))
            if highest - lowest >= self.PLAY and line.width <= 2 * a - 6:
                break
        return line, base

    def english_title(self):
        """the English name of the book: large in one or two lines, and a long name smaller in up to three"""
        T = self.cfg['title']
        title = self.wrapped(self.BOLD, T['en'], (25, 23, 21, 19), self.ROOM, 2, T.get('en_lines'))
        if max(x.width for x in title) > self.ROOM:
            title = self.wrapped(self.BOLD, T['en'], (19, 17.5, 16, 14.5, 13, 12, 11, 10), self.ROOM, 3, T.get('en_lines'))
        return title

    def mixed(self, text, size, cx, base, colour):
        """a line in which *these words* are slanted"""
        parts = [Line(self.SLANT if k % 2 else self.PLAIN, p, size) for k, p in enumerate(text.split('*')) if p]
        x = cx - sum(p.advance for p in parts) / 2
        out = ''
        for p in parts:
            if p.shaped and p.width:
                out += f'<path d="{p.path(x + (p.left + p.right) / 2, base)}" fill="{colour}"/>'
            x += p.advance
        return out

    # ------------------------------------------------------------ the page
    HALF, LOW, HIGH, PAD, TOP = 62.0, 56.0, 88.0, 9.5, 22.0  # the field of the title: half its width, its heights, room inside, its top
    ROOM = 126.0  # the widest line of English
    BY, BY_TALL = 56.0, 34.0  # the field of the author: half its width, and its height
    PLAY = 1.5  # the author's name is made smaller until it could move this far up and down in its field
    WORDS = 0.07  # room added between two Arabic words, in parts of the size: with all their signs they stand close

    def svg(self):
        c = self.cfg
        T, P = c['title'], c['people']
        for cap in (70, 58, 47, 38, 30, 24, 18.5, 15):  # a smaller title if the page is too full
            page = self.compose(T, P, cap)
            if page:
                break
        else:
            page = self.compose(T, P, 15, True)
        ground = (
            '<radialGradient id="ground"><stop offset="0" stop-color="#25252B" stop-opacity="1"/>'
            '<stop offset="1" stop-color="#25252B" stop-opacity="0"/></radialGradient>'
            f'<linearGradient id="sweep" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="{W}" y2="{H}">'
            '<stop offset="0" stop-color="#F4E2A4"/><stop offset=".28" stop-color="#CFA449"/><stop offset=".5" stop-color="#A9802D"/>'
            '<stop offset=".76" stop-color="#E7CE84"/><stop offset="1" stop-color="#BB9240"/></linearGradient>'
        )
        frame = self.frame()
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{f(W)}mm" height="{f(H)}mm" viewBox="0 0 {f(W)} {f(H)}">'
            f'<defs>{ground}{"".join(self.defs)}</defs><rect width="{f(W)}" height="{f(H)}" fill="{DEEP}"/>'
            f'<ellipse cx="{f(MID)}" cy="{f(H * 0.42)}" rx="{f(W * 0.62)}" ry="{f(H * 0.55)}" fill="url(#ground)"/>{frame}{page}</svg>'
        )

    def compose(self, T, P, cap, anyway=False):
        """everything inside the frame, or nothing if it does not fit with a title of this size"""
        block, high = self.arabic_title(cap, self.HIGH - 2 * self.PAD)
        tall = max(self.LOW, min(self.HIGH, high + 2 * self.PAD))
        cy = self.TOP + tall / 2
        out = self.tinted(oblong(MID, cy, self.HALF, tall / 2, 3.2, round((self.HALF * 2 + tall) / 5.2), 1.35), MID, cy, self.HALF * 1.02, tall * 0.62, 'url(#sweep)', 0.7)
        n = self.name()
        self.defs.append(f'<clipPath id="{n}"><path d="{oblong(MID, cy, self.HALF - 2.6, tall / 2 - 2.6)}"/></clipPath>')
        out += self.tiles(MID - self.HALF, cy - tall / 2, 2 * self.HALF, tall, 7.4, GOLD, 0.14, 0.2, n)
        out += f'<path d="{oblong(MID, cy, self.HALF - 2.6, tall / 2 - 2.6)}" fill="none" stroke="{GOLD}" stroke-width=".22"/>'
        out += f'<path d="{oblong(MID, cy, self.HALF - 3.8, tall / 2 - 3.8)}" fill="none" stroke="{GOLD}" stroke-width=".5"/>'
        for s in (-1, 1):
            out += self.rosette(MID + s * (self.HALF + 5.6), cy, 3.5, 8, False)
        out += self.drop(MID, self.TOP - 2.2, 1.25, True) + self.drop(MID, self.TOP + tall + 2.2, 1.25, False)
        y = cy - high / 2
        for line, gap in block:
            y += gap + line.rise
            out += self.gold(line, MID, y)
            y += line.drop

        # from the foot upwards: the state of the copy, the author in English, the author in Arabic in a small field
        foot = H - 21.5
        state = self.state_lines()
        for k, line in enumerate(reversed(state)):
            out += f'<path d="{line.path(MID, foot - k * 4.5)}" fill="{GOLD}" opacity=".92"/>'
        top_of_state = foot - (len(state) - 1) * 4.5 - (3.2 if state else -2)
        under = top_of_state - 2.0  # how far up the foot of the page reaches
        if P.get('author', '').strip():
            en_by = self.wrapped(self.BOLD, P['author'], (14, 13, 12, 11, 10), 126, 1)[0]
            out += self.plain(en_by, MID, top_of_state - 6.0)
            under = top_of_state - 6.0 - en_by.rise - 6.6
        if P.get('author_ar', '').strip():  # a book without a named author has no field for one
            low, small = under, self.BY_TALL
            mid, up = low - small / 2, low - small  # the field of the author: its middle line and its top
            word = Line(self.NASKH, 'تَأْلِيفُ', 12)
            by, base = self.author_name(P['author_ar'], mid, small, word, up + 3.4 + word.height)
            out += self.tinted(oblong(MID, mid, self.BY, small / 2, 2.6), MID, mid, self.BY - 2, small * 0.7, 'url(#sweep)', 0.6)
            out += f'<path d="{oblong(MID, mid, self.BY - 2, small / 2 - 1.9, 2.6)}" fill="none" stroke="{GOLD}" stroke-width=".2"/>'
            for s in (-1, 1):
                out += f'<path d="{star(MID + s * (self.BY + 3.2), mid, 1.7, 1.05, 8)}" fill="{GOLD}"/>'
            out += f'<path d="{word.path(MID, up + 3.4 + word.rise)}" fill="{CREAM}" opacity=".9"/>'
            out += self.gold(by, MID, base)
            under = up

        # between the two fields: the English name of the book, and what the book is
        over = self.TOP + tall + 7.5
        title = self.english_title()
        lead = title[0].size * 0.3528 * 1.24
        notes = T.get('note', [])
        need = title[0].rise + lead * (len(title) - 1) + title[-1].drop + (6.2 + 4.9 * len(notes) if notes else 0)
        free = under - 5.0 - over - need
        if free < 0 and not anyway:
            return ''
        if free >= 33:  # a rosette between the name and the author, as the middle piece of a binding
            r = min(11.5, (free - 13) / 2.6)
            gap = (free - 2.6 * r) / 3
            centre = under - 5.0 - gap * 0.9 - 1.3 * r
            out += self.rule(centre, 46, r * 1.22) + self.rosette(MID, centre, r, 16)
            free = gap * 2.1
        elif free >= 13:
            out += self.rule(under - 6.4)
            free -= 9.5
        y = over + max(0, free) / 2 + title[0].rise
        for line in title:
            out += self.plain(line, MID, y)
            y += lead
        y += -lead + title[-1].drop + 6.2 + 2.4
        for note in notes:
            out += self.mixed(note, 10.6, MID, y, '#E4D9BF')
            y += 4.9
        return out

    def state_lines(self):
        text = self.state.strip()
        if not text:
            return []
        if len(text) <= 46:
            return [Line(self.PLAIN, text.upper(), 8.4, 0.17)]
        return self.wrapped(self.PLAIN, text, (9.4, 9, 8.6), 98, 2)


def front_page(cfg, state, fonts, folder=''):
    """-> the SVG of the front page. A font of the person that cannot be used is left aside, and Amiri draws the title"""
    try:
        return Front(cfg, state, fonts, folder).svg()
    except Exception:
        if not cfg.get('design', {}).get('title_font'):
            raise
        return Front(cfg, state, fonts, '').svg()  # without a folder the font of the person is not found
