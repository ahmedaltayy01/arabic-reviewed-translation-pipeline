"""Words as outlines: the letters are shaped by HarfBuzz (the library that the PDF maker needs anyway) and drawn from the
font file, so that the title of a book can be measured exactly and filled like gold."""
import ctypes
import ctypes.util
import functools
import io
import math
import os

from fontTools.pens.basePen import BasePen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont


class Info(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint32) for n in ('glyph', 'mask', 'cluster', 'var1', 'var2')]


class Place(ctypes.Structure):
    _fields_ = [(n, ctypes.c_int32) for n in ('x_advance', 'y_advance', 'x_offset', 'y_offset')] + [('var', ctypes.c_uint32)]


@functools.cache
def harfbuzz():
    for name in (ctypes.util.find_library('harfbuzz'), 'libharfbuzz.so.0', 'libharfbuzz.0.dylib', 'libharfbuzz-0.dll'):
        try:
            hb = ctypes.CDLL(name)
            break
        except (OSError, TypeError):
            continue
    else:
        raise OSError('the HarfBuzz library was not found')
    P, U = ctypes.c_void_p, ctypes.c_uint
    for f, res, args in (
        ('hb_blob_create', P, [ctypes.c_char_p, U, ctypes.c_int, P, P]),
        ('hb_face_create', P, [P, U]),
        ('hb_font_create', P, [P]),
        ('hb_buffer_create', P, []),
        ('hb_buffer_add_utf8', None, [P, ctypes.c_char_p, ctypes.c_int, U, ctypes.c_int]),
        ('hb_buffer_guess_segment_properties', None, [P]),
        ('hb_shape', None, [P, P, P, U]),
        ('hb_buffer_get_glyph_infos', ctypes.POINTER(Info), [P, ctypes.POINTER(U)]),
        ('hb_buffer_get_glyph_positions', ctypes.POINTER(Place), [P, ctypes.POINTER(U)]),
        ('hb_buffer_destroy', None, [P]),
    ):
        getattr(hb, f).restype, getattr(hb, f).argtypes = res, args
    return hb


KEPT = []  # the bytes of the fonts. HarfBuzz reads them where they lie, so they stay for as long as the program runs


class Font:
    """a font that is read: its outlines, the names of its shapes, what HarfBuzz needs, and which shapes are marks"""

    def __init__(self, data):
        hb = harfbuzz()
        self.tables = TTFont(io.BytesIO(data))  # a file that is no font fails here, before HarfBuzz sees it
        KEPT.append(data)
        self.shapes, self.order, self.upem = self.tables.getGlyphSet(), self.tables.getGlyphOrder(), self.tables['head'].unitsPerEm
        self.hb = hb.hb_font_create(hb.hb_face_create(hb.hb_blob_create(data, len(data), 1, None, None), 0))
        kinds = getattr(self.tables['GDEF'].table.GlyphClassDef, 'classDefs', {}) if 'GDEF' in self.tables and self.tables['GDEF'].table.GlyphClassDef else {}
        self.marks = frozenset(n for n, kind in kinds.items() if kind == 3)  # vowel signs and the like
        self.blank = frozenset(n for c, n in (self.tables.getBestCmap() or {}).items() if c in (0x20, 0xA0))


@functools.cache
def loaded(path, stamp):
    with open(path, 'rb') as f:
        return Font(f.read())


def font(path):
    """a font is read once. A file that has changed since is read again"""
    s = os.stat(path)
    return loaded(path, (s.st_mtime_ns, s.st_size))


def shape(path, text, track=0, gap=0):
    """-> [(shape, x, y)] in the units of the font, from left to right, the width of the line, and for every shape
    the letter that it belongs to. track: room added after every letter, for a line of capitals. gap: room added to
    every space between two words"""
    hb, F = harfbuzz(), font(path)
    buf = hb.hb_buffer_create()
    raw = text.encode('utf-8')
    hb.hb_buffer_add_utf8(buf, raw, len(raw), 0, len(raw))
    hb.hb_buffer_guess_segment_properties(buf)
    hb.hb_shape(F.hb, buf, None, 0)
    n = ctypes.c_uint(0)
    I, Pn = hb.hb_buffer_get_glyph_infos(buf, ctypes.byref(n)), hb.hb_buffer_get_glyph_positions(buf, ctypes.byref(n))
    out, of, x = [], [], 0
    for k in range(n.value):
        name = F.order[I[k].glyph]
        out.append((name, x + Pn[k].x_offset, Pn[k].y_offset))
        of.append(I[k].cluster)
        x += Pn[k].x_advance + (track if Pn[k].x_advance else 0) + (gap if name in F.blank else 0)
    hb.hb_buffer_destroy(buf)
    return out, x - (track if out else 0), of


class Ink(BasePen):
    """the highest and the lowest point of the ink in every narrow column of a line"""

    def __init__(self, shapes, step):
        super().__init__(shapes)
        self.step, self.top, self.foot = step, {}, {}
        self.at, self.dx, self.dy = (0, 0), 0, 0

    def dot(self, x, y):
        col, y = math.floor((x + self.dx) / self.step), y + self.dy
        if y > self.top.get(col, -1e9):
            self.top[col] = y
        if y < self.foot.get(col, 1e9):
            self.foot[col] = y

    def _moveTo(self, p):
        self.at = p

    def _lineTo(self, p):
        (x0, y0), (x1, y1) = self.at, p
        n = int(max(abs(x1 - x0), abs(y1 - y0)) / (self.step / 2)) + 1
        for k in range(n + 1):
            self.dot(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n)
        self.at = p

    def _curveToOne(self, a, b, c):
        (x0, y0), parts = self.at, 12
        for k in range(1, parts + 1):
            t = k / parts
            u = 1 - t
            self._lineTo((
                u ** 3 * x0 + 3 * u * u * t * a[0] + 3 * u * t * t * b[0] + t ** 3 * c[0],
                u ** 3 * y0 + 3 * u * u * t * a[1] + 3 * u * t * t * b[1] + t ** 3 * c[1],
            ))


# for a font of 1000 units: the room between a letter and a sign over it, and a sign under it (a slanted kasra can
# come nearer), the lowest that a sign over a low letter comes, the highest that a sign under a letter on the line
# comes, and how far to the sides a sign looks for ink
OVER, UNDER, LOWEST_OVER, HIGHEST_UNDER, ASIDE = 90, 55, 450, -150, 22
APART = 25  # the room between two signs


def seated(F, shaped, of):
    """Amiri sets all vowel signs of a line at one height, as the Bulaq press did. In body text this reads well. In a
    large title the signs then hang far from low letters. Here every sign is brought to its own letter: over the ink
    under it and under the ink over it, with the same room everywhere. Signs of one letter that stand on each other
    move together"""
    u = F.upem / 1000
    step = 8 * u
    ink = Ink(F.shapes, step)  # the ink of the letters

    def lay(on, name, x, y):
        on.dx, on.dy = x, y
        F.shapes[name].draw(on)

    boxes = []
    for name, x, y in shaped:
        b = BoundsPen(F.shapes)
        F.shapes[name].draw(b)
        boxes.append(b.bounds and (b.bounds[0] + x, b.bounds[1] + y, b.bounds[2] + x, b.bounds[3] + y))
        if name not in F.marks:
            lay(ink, name, x, y)
    groups = []  # [over (1) or under (-1), the letter, the places of the signs]
    for k, (name, _, _) in enumerate(shaped):
        if name not in F.marks or not boxes[k]:
            continue
        x0, y0, x1, y1 = boxes[k]
        side = 1 if y0 >= 300 * u else -1 if y1 <= -100 * u else 0
        if not side:
            continue
        for g in groups:
            if g[0] == side and g[1] == of[k] and any(boxes[i][0] < x1 and x0 < boxes[i][2] for i in g[2]):
                g[2].append(k)
                break
        else:
            groups.append([side, of[k], [k]])
    shaped, seated_ones = list(shaped), []
    for side, _, members in groups:
        left, right = min(boxes[i][0] for i in members), max(boxes[i][2] for i in members)
        cols = range(math.floor((left - ASIDE * u) / step), math.floor((right + ASIDE * u) / step) + 1)
        if side > 0:
            under = [ink.top[c] for c in cols if c in ink.top]
            low = min(boxes[i][1] for i in members)
            if not under:
                continue
            move = max(max(under) + OVER * u, min(LOWEST_OVER * u, low)) - low
        else:
            over = [ink.foot[c] for c in cols if c in ink.foot]
            high = max(boxes[i][3] for i in members)
            if not over:
                continue
            move = min(min(over) - UNDER * u, max(HIGHEST_UNDER * u, high)) - high
        own = Ink(F.shapes, step)
        for i in members:
            lay(own, *shaped[i])
        for _ in range(4):  # further from the letter where it would run into a sign that is seated already
            push = 0.0
            for other in seated_ones:
                for c in own.top.keys() & other.top.keys():
                    if own.foot[c] + move < other.top[c] + APART * u and other.foot[c] - APART * u < own.top[c] + move:
                        if side > 0:
                            push = max(push, other.top[c] + APART * u - own.foot[c] - move)
                        else:
                            push = min(push, other.foot[c] - APART * u - own.top[c] - move)
            if not push:
                break
            move += push
        now = Ink(F.shapes, step)
        for i in members:
            name, x, y = shaped[i]
            shaped[i] = (name, x, y + move)
            lay(now, name, x, y + move)
        seated_ones.append(now)
    return shaped


class Line:
    """one line of words in one font, as a shape. size in points; all measures in millimetres"""

    def __init__(self, path, text, size, track=0, gap=0, seat=False):
        """track and gap in parts of the size. seat: bring every vowel sign to its letter (see seated)"""
        F = font(path)
        self.glyphs, self.upem = F.shapes, F.upem
        upem = F.upem
        self.text, self.size = text, size
        self.k = size * 25.4 / 72 / upem  # font units -> mm
        self.shaped, width, of = shape(path, text, round(track * upem), round(gap * upem))
        if seat:
            self.shaped = seated(F, self.shaped, of)
        self.advance = width * self.k
        b = BoundsPen(self.glyphs)
        for name, x, y in self.shaped:
            self.glyphs[name].draw(TransformPen(b, (1, 0, 0, 1, x, y)))
        x0, y0, x1, y1 = b.bounds or (0, 0, 0, 0)
        # the ink: left and right of the pen's start, and above (rise) and below (drop) the line the letters stand on
        self.left, self.right, self.rise, self.drop = x0 * self.k, x1 * self.k, y1 * self.k, -y0 * self.k
        self.width, self.height = self.right - self.left, self.rise + self.drop

    def columns(self):
        """the ink in narrow columns: [(from the middle of the ink, highest point, lowest point)] in millimetres,
        the heights from the line the letters stand on, upwards"""
        ink = Ink(self.glyphs, 12 * self.upem / 1000)
        for name, x, y in self.shaped:
            ink.dx, ink.dy = x, y
            self.glyphs[name].draw(ink)
        mid = (self.left + self.right) / 2
        return [((c + 0.5) * ink.step * self.k - mid, ink.top[c] * self.k, ink.foot[c] * self.k) for c in sorted(ink.top)]

    def path(self, cx, base):
        """the outline with the middle of its ink at cx and the letters standing on the line base"""
        pen = SVGPathPen(self.glyphs, lambda v: f'{v:.2f}'.rstrip('0').rstrip('.'))
        dx = cx - (self.left + self.right) / 2
        for name, x, y in self.shaped:
            self.glyphs[name].draw(TransformPen(pen, (self.k, 0, 0, -self.k, dx + x * self.k, base - y * self.k)))
        return pen.getCommands()
