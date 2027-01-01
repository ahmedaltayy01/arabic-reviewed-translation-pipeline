"""Words as outlines: the letters are shaped by HarfBuzz (the library that the PDF maker needs anyway) and drawn from the
font file, so that the title of a book can be measured exactly and stamped like gold."""

import ctypes
import ctypes.util
import functools
import io
import os

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont


class Info(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint32) for n in ('glyph', 'mask', 'cluster', 'var1', 'var2')]


class Place(ctypes.Structure):
    _fields_ = [(n, ctypes.c_int32) for n in ('x_advance', 'y_advance', 'x_offset', 'y_offset')] + [('var', ctypes.c_uint32)]


class Feature(ctypes.Structure):
    _fields_ = [('tag', ctypes.c_uint32), ('value', ctypes.c_uint32), ('start', ctypes.c_uint), ('end', ctypes.c_uint)]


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
        ('hb_shape', None, [P, P, ctypes.POINTER(Feature), U]),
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
        self.chars = self.tables.getBestCmap() or {}
        self.blank = frozenset(n for c, n in self.chars.items() if c in (0x20, 0xA0))

    def has(self, text):
        """whether the font can write all of this text"""
        return all(ord(c) in self.chars for c in text if c not in ' \u200c\u200d')


@functools.cache
def loaded(path, stamp):
    with open(path, 'rb') as f:
        return Font(f.read())


def font(path):
    """a font is read once. A file that has changed since is read again"""
    s = os.stat(path)
    return loaded(path, (s.st_mtime_ns, s.st_size))


def shape(path, text, features=()):
    """-> [(shape, x, y, the place of its letter in the text, its width)] in the units of the font, from left to right.
    features: names of the alternates of the font that are wanted"""
    hb, F = harfbuzz(), font(path)
    buf = hb.hb_buffer_create()
    raw = text.encode('utf-8')
    at, n = {}, 0
    for i, c in enumerate(text):
        at[n] = i
        n += len(c.encode('utf-8'))
    hb.hb_buffer_add_utf8(buf, raw, len(raw), 0, len(raw))
    hb.hb_buffer_guess_segment_properties(buf)
    want = [Feature(int.from_bytes(t.encode(), 'big'), 1, 0, 0xFFFFFFFF) for t in features]
    hb.hb_shape(F.hb, buf, (Feature * len(want))(*want) if want else None, len(want))
    n = ctypes.c_uint(0)
    I, P = hb.hb_buffer_get_glyph_infos(buf, ctypes.byref(n)), hb.hb_buffer_get_glyph_positions(buf, ctypes.byref(n))
    out, x = [], 0
    for k in range(n.value):
        out.append((F.order[I[k].glyph], x + P[k].x_offset, P[k].y_offset, at[I[k].cluster], P[k].x_advance))
        x += P[k].x_advance
    hb.hb_buffer_destroy(buf)
    return out


class Line:
    """one line of English words as outlines. size in points, all other measures in millimetres.
    rise and drop: how far the ink reaches over and under the line the letters stand on. track: room added after every
    letter, in parts of the size"""

    def __init__(self, path, text, size, track=0.0):
        F = font(path)
        self.glyphs, upem = F.shapes, F.upem
        self.text, self.size = text, size
        self.k = size * 25.4 / 72 / upem  # font units -> mm
        self.shaped, more, end = [], 0, 0
        for name, x, y, _, wide in shape(path, text):
            self.shaped.append((name, x + more, y))
            end += wide
            more += track * upem if wide else 0
        self.advance = (end + more) * self.k  # with the spaces at its ends
        b = BoundsPen(self.glyphs)
        for name, gx, gy in self.shaped:
            self.glyphs[name].draw(TransformPen(b, (1, 0, 0, 1, gx, gy)))
        x0, y0, x1, y1 = b.bounds or (0, 0, 0, 0)
        self.left, self.right, self.rise, self.drop = x0, x1, y1 * self.k, -y0 * self.k
        self.width, self.height = (x1 - x0) * self.k, (y1 - y0) * self.k

    def path(self, cx, base):
        """the outline as an SVG path, the middle of its ink at cx and its line at base"""
        k = self.k
        pen = SVGPathPen(self.glyphs, ntos=lambda v: f'{v:.3f}'.rstrip('0').rstrip('.'))
        mid = (self.left + self.right) / 2
        for name, x, y in self.shaped:
            self.glyphs[name].draw(TransformPen(pen, (k, 0, 0, -k, cx + (x - mid) * k, base - y * k)))
        return pen.getCommands()
