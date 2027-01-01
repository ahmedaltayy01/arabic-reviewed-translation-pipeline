"""Words as outlines: the letters are shaped by HarfBuzz (the library that the PDF maker needs anyway) and drawn from the
font file, so that the title of a book can be measured exactly and stamped like gold."""

import ctypes
import ctypes.util
import functools
import io
import os
import re
import unicodedata

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont


# what is written from left to right in an Arabic line: numbers, and English words with the spaces between them
LEFT_TO_RIGHT = re.compile(
    '[0-9]+(?:[-.,:/][0-9]+)*|[\u0660-\u0669\u06f0-\u06f9]+(?:[.,:/\u066b\u066c][\u0660-\u0669\u06f0-\u06f9]+)*'
    "|[A-Za-z\u00c0-\u024f\u1e00-\u1eff](?:[A-Za-z\u00c0-\u024f\u02bb-\u02bf\u0300-\u036f\u1e00-\u1eff '’-]*[A-Za-z\u00c0-\u024f\u0300-\u036f\u1e00-\u1eff])?"
)
ARABIC = '[\u0610-\u065f\u066a-\u06ef\u06fa-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufefc]+'
RIGHT_TO_LEFT = re.compile(f'{ARABIC}(?: +{ARABIC})*')  # what is written the other way in an English line
HONOUR = re.compile('[\ufd40-\ufd4f\ufdcf\ufdfa\ufdfb\ufdfe\ufdff]')  # ﷺ and the other signs of respect
FONTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'fonts')
HELP = [os.path.join(FONTS, f) for f in ('ScheherazadeNew_700Bold.ttf', 'SpectralSC_700Bold.ttf', 'GentiumBookPlus_700Bold.ttf')]


def visible(text):
    """a text without the characters that nobody sees, such as the marks for the direction of writing that come along when a
    title is copied from a web page or a Word file, and with single spaces"""
    return ' '.join(''.join(c for c in text if unicodedata.category(c) != 'Cf' or c in '\u200c\u200d').split())


def drawn(text, path):
    """whether there is anything to see of a text: a letter or a sign that this font has, or one of those that help out"""
    return any(ord(c) in font(f).chars for c in text if unicodedata.category(c) not in ('Mn', 'Cf', 'Zs') for f in (path, *HELP))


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
        ('hb_buffer_set_direction', None, [P, ctypes.c_int]),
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
        if self.tables.flavor:  # a font for the web is packed in a way that HarfBuzz cannot read
            self.tables.flavor, plain = None, io.BytesIO()
            self.tables.save(plain)
            data = plain.getvalue()
            self.tables = TTFont(io.BytesIO(data))
        KEPT.append(data)
        self.shapes, self.order, self.upem = self.tables.getGlyphSet(), self.tables.getGlyphOrder(), self.tables['head'].unitsPerEm
        self.hb = hb.hb_font_create(hb.hb_face_create(hb.hb_blob_create(data, len(data), 1, None, None), 0))
        kinds = getattr(self.tables['GDEF'].table.GlyphClassDef, 'classDefs', {}) if 'GDEF' in self.tables and self.tables['GDEF'].table.GlyphClassDef else {}
        self.marks = frozenset(n for n, kind in kinds.items() if kind == 3)  # vowel signs and the like
        self.chars = self.tables.getBestCmap() or {}
        self.blank = frozenset(n for c, n in self.chars.items() if c in (0x20, 0xA0))

    def has(self, text):
        """whether the font can write this English text. Arabic words and signs in it come from another font"""
        return all(ord(c) in self.chars for c in RIGHT_TO_LEFT.sub('', text) if c not in ' \u200c\u200d')

    @functools.cached_property
    def tall(self):
        """the height of an alif, or of a capital letter if there is none"""
        b = BoundsPen(self.shapes)
        self.shapes[self.chars.get(0x627) or self.chars.get(0x45) or self.order[0]].draw(b)
        return b.bounds[3] / self.upem if b.bounds else 0.7


@functools.cache
def loaded(path, stamp):
    with open(path, 'rb') as f:
        return Font(f.read())


def font(path):
    """a font is read once. A file that has changed since is read again"""
    s = os.stat(path)
    return loaded(path, (s.st_mtime_ns, s.st_size))


def shape(path, text, back=None):
    """-> [(shape, x, y, the place of its letter in the text, its width)] in the units of the font, from left to right.
    back: whether it is written from right to left. If it is not said, the letters decide"""
    hb, F = harfbuzz(), font(path)
    buf = hb.hb_buffer_create()
    raw = text.encode('utf-8')
    at, n = {}, 0
    for i, c in enumerate(text):
        at[n] = i
        n += len(c.encode('utf-8'))
    hb.hb_buffer_add_utf8(buf, raw, len(raw), 0, len(raw))
    hb.hb_buffer_guess_segment_properties(buf)
    if back is not None:
        hb.hb_buffer_set_direction(buf, 5 if back else 4)
    hb.hb_shape(F.hb, buf, None, 0)
    n = ctypes.c_uint(0)
    I, P = hb.hb_buffer_get_glyph_infos(buf, ctypes.byref(n)), hb.hb_buffer_get_glyph_positions(buf, ctypes.byref(n))
    out, x = [], 0
    for k in range(n.value):
        out.append((F.order[I[k].glyph], x + P[k].x_offset, P[k].y_offset, at[I[k].cluster], P[k].x_advance))
        x += P[k].x_advance
    hb.hb_buffer_destroy(buf)
    return out


def parts(text, path, back):
    """a line cut where the direction of writing or the font changes -> [(its first place, the words, font, is it written from
    right to left)]. Characters that the font does not have come from one of the fonts that help out"""
    ways = [back] * len(text)
    for m in (LEFT_TO_RIGHT if back else RIGHT_TO_LEFT).finditer(text):
        ways[m.start() : m.end()] = [not back] * len(m[0])
    out, file = [], path
    for i, (c, way) in enumerate(zip(text, ways)):
        if c != ' ' and unicodedata.category(c) not in ('Mn', 'Cf'):  # these go with the letter before them
            file = next((f for f in (path, *HELP) if ord(c) in font(f).chars), path)
        if out and out[-1][2:] == [file, way]:
            out[-1][1] += c
        else:
            out.append([i, c, file, way])
    return out


def written(text, path, back):
    """-> [(font, shape, x, y, the place of its letter in the text, its width, its size)] in parts of the em, from left to
    right. back: whether the line as a whole is written from right to left. A sign of respect is made as high as an alif.
    What no font has is left out"""
    out, x, cut = [], 0.0, parts(text, path, back)
    for start, words, file, way in reversed(cut) if back else cut:
        F, size, up = font(file), 1.0, 0.0
        if file != path:
            size = font(path).tall / F.tall
            if HONOUR.match(words):
                b = BoundsPen(F.shapes)
                F.shapes[F.chars[ord(words[0])]].draw(b)
                size = 0.9 * font(path).tall * F.upem / (b.bounds[3] - b.bounds[1])
                up = 0.05 * font(path).tall - b.bounds[1] / F.upem * size
        k, missing = size / F.upem, 0
        for name, gx, gy, at, wide in shape(file, words, way):
            if name == F.order[0]:
                missing += wide
            else:
                out.append((file, name, x + (gx - missing) * k, gy * k + up, start + at, wide * k, size))
        x += sum(p[5] for p in out if start <= p[4] < start + len(words))
    return out


class Line:
    """one line of English words as outlines. size in points, all other measures in millimetres.
    rise and drop: how far the ink reaches over and under the line the letters stand on. track: room added after every
    letter, in parts of the size"""

    def __init__(self, path, text, size, track=0.0):
        self.text, self.size = text, size
        self.k = size * 25.4 / 72  # em -> mm
        self.shaped, more, end = [], 0.0, 0.0
        for file, name, x, y, _, wide, scale in written(text, path, False):
            self.shaped.append((file, name, x + more, y, scale))
            more += track if wide else 0
            end += wide
        self.advance = (end + more) * self.k  # with the spaces at its ends
        x0, y0, x1, y1 = self.bounds()
        self.left, self.right, self.rise, self.drop = x0, x1, y1 * self.k, -y0 * self.k
        self.width, self.height = (x1 - x0) * self.k, (y1 - y0) * self.k

    def draw(self, pen, k, cx, base):
        """every shape at its place. k: em -> mm, base: the height of the line, with y going down"""
        for file, name, x, y, scale in self.shaped:
            F = font(file)
            pen.glyphSet = F.shapes  # a letter with a sign over it can be made of two shapes
            F.shapes[name].draw(TransformPen(pen, (k * scale / F.upem, 0, 0, -k * scale / F.upem, cx + x * k, base - y * k)))

    def bounds(self):
        b = BoundsPen(None)
        self.draw(b, 1, 0, 0)
        x0, y0, x1, y1 = b.bounds or (0, 0, 0, 0)
        return x0, -y1, x1, -y0

    def path(self, cx, base):
        """the outline as an SVG path, the middle of its ink at cx and its line at base"""
        pen = SVGPathPen(None, ntos=lambda v: f'{v:.3f}'.rstrip('0').rstrip('.'))
        self.draw(pen, self.k, cx - (self.left + self.right) / 2 * self.k, base)
        return pen.getCommands()
