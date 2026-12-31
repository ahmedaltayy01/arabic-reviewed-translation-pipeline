"""Words as outlines: the letters are shaped by HarfBuzz (the library that the PDF maker needs anyway) and drawn from the
font file, so that the title of a book can be measured exactly and filled like gold."""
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


@functools.cache
def loaded(path, stamp):
    hb = harfbuzz()
    with open(path, 'rb') as f:
        data = f.read()
    t = TTFont(io.BytesIO(data))  # a file that is no font fails here, before HarfBuzz sees it
    KEPT.append(data)
    made = hb.hb_font_create(hb.hb_face_create(hb.hb_blob_create(data, len(data), 1, None, None), 0))
    return t, t.getGlyphSet(), t.getGlyphOrder(), made, t['head'].unitsPerEm


def font(path):
    """a font is read once. A file that has changed since is read again"""
    s = os.stat(path)
    return loaded(path, (s.st_mtime_ns, s.st_size))


def shape(path, text, track=0):
    """-> [(glyph name, x, y)] in the units of the font, from left to right, and the width of the line.
    track: room added after every letter, for a line of capitals"""
    hb = harfbuzz()
    _, _, order, f, _ = font(path)
    buf = hb.hb_buffer_create()
    raw = text.encode('utf-8')
    hb.hb_buffer_add_utf8(buf, raw, len(raw), 0, len(raw))
    hb.hb_buffer_guess_segment_properties(buf)
    hb.hb_shape(f, buf, None, 0)
    n = ctypes.c_uint(0)
    I, Pn = hb.hb_buffer_get_glyph_infos(buf, ctypes.byref(n)), hb.hb_buffer_get_glyph_positions(buf, ctypes.byref(n))
    out, x = [], 0
    for k in range(n.value):
        out.append((order[I[k].glyph], x + Pn[k].x_offset, Pn[k].y_offset))
        x += Pn[k].x_advance + (track if Pn[k].x_advance else 0)
    hb.hb_buffer_destroy(buf)
    return out, x - (track if out else 0)


class Line:
    """one line of words in one font, as a shape. size in points; all measures in millimetres"""

    def __init__(self, path, text, size, track=0):
        _, self.glyphs, _, _, upem = font(path)
        self.text, self.size = text, size
        self.k = size * 25.4 / 72 / upem  # font units -> mm
        self.shaped, width = shape(path, text, round(track * upem))  # track in parts of the size
        self.advance = width * self.k
        b = BoundsPen(self.glyphs)
        for name, x, y in self.shaped:
            self.glyphs[name].draw(TransformPen(b, (1, 0, 0, 1, x, y)))
        x0, y0, x1, y1 = b.bounds or (0, 0, 0, 0)
        # the ink: left and right of the pen's start, and above (rise) and below (drop) the line the letters stand on
        self.left, self.right, self.rise, self.drop = x0 * self.k, x1 * self.k, y1 * self.k, -y0 * self.k
        self.width, self.height = self.right - self.left, self.rise + self.drop

    def path(self, cx, base):
        """the outline with the middle of its ink at cx and the letters standing on the line base"""
        pen = SVGPathPen(self.glyphs, lambda v: f'{v:.2f}'.rstrip('0').rstrip('.'))
        dx = cx - (self.left + self.right) / 2
        for name, x, y in self.shaped:
            self.glyphs[name].draw(TransformPen(pen, (self.k, 0, 0, -self.k, dx + x * self.k, base - y * self.k)))
        return pen.getCommands()
