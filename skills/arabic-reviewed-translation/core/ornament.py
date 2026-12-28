"""The artwork of the book: illuminated headings in the manner of old Arabic manuscripts. All of it is drawn here from
scratch in the one colour of the book, so it can be used for any book. Lengths are in mm.

The PDF puts a heading together from parts (crest, a border that repeats itself, drop), so that it grows with its title.
The Word file gets the same heading as one picture of the right height, which lies behind the text (frame, plate)."""

import base64
import math

K = '#1a1a1a'
W = '#fff'
WIDE = 126  # width of the text on a page
CREST, DROP, BAND = 14, 6, 3.8  # heights of the crest and the drop, and width of the border of a chapter heading

PALM = (
    'M0,-8.4 C1.7,-6.2 2.5,-4.6 1.5,-2.5 C3.4,-5.2 6.4,-5.3 7.2,-3.2 C7.8,-1.6 6.4,-.5 5.3,-1 C5.7,.7 3.9,2.3 1.8,1.7 '
    'C1.3,1.6 .6,2.4 0,3.8 C-.6,2.4 -1.3,1.6 -1.8,1.7 C-3.9,2.3 -5.7,.7 -5.3,-1 C-6.4,-.5 -7.8,-1.6 -7.2,-3.2 '
    'C-6.4,-5.3 -3.4,-5.2 -1.5,-2.5 C-2.5,-4.6 -1.7,-6.2 0,-8.4Z'
)
CURL = (
    'M0,0 C2.2,-3.4 6.2,-4.6 9.2,-2.9 C11.2,-1.7 11,1 9,1.3 C7.6,1.5 6.8,.3 7.6,-.6 C5.6,-1 4.3,.4 4.6,2.2 '
    'C4.8,3.6 6.2,4.6 8,4.6 C5.2,6.6 1.4,5 0,0Z'
)
LEAF = 'M0,0 C2.6,-3.6 7.6,-5.2 13.4,-3.2 C10.2,-3 8.6,-1.6 7.6,-.1 C6,2.2 2.4,2.6 0,0Z'


def pale(colour, share):
    """the colour on white paper, printed with this share of its strength"""
    rgb = [int(colour[i : i + 2], 16) for i in (1, 3, 5)]
    return '#' + ''.join(f'{round(255 - (255 - v) * share):02x}' for v in rgb)


def svg(w, h, body, unit='mm'):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}{unit}" height="{h}{unit}" viewBox="0 0 {w} {h}">{body}</svg>'


def uri(s):
    return 'data:image/svg+xml;base64,' + base64.b64encode(s.encode()).decode()


def fill(d, colour):
    return f'<path d="{d}" fill="{colour}"/>'


def line(d, colour, w):
    return f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{w}" stroke-linecap="round"/>'


def at(x, y, s, turn, body, flip=1):
    """the body at x, y, scaled by s and turned. flip -1: its underside up"""
    return f'<g transform="translate({x:g},{y:g}) rotate({turn:g}) scale({s:g},{s * flip:g})">{body}</g>'


def both(half):
    """the right half and its mirror image"""
    return f'<g>{half}</g><g transform="scale(-1,1)">{half}</g>'


def star(r):
    """the outline of two squares laid over each other"""

    def square(a):
        points = ((math.cos(math.radians(a + k * 90)), math.sin(math.radians(a + k * 90))) for k in range(4))
        return 'M' + ' L'.join(f'{r * x:.3f},{r * y:.3f}' for x, y in points) + 'Z'

    return square(0) + square(45)


def rosette(r, colour, ground=W):
    return fill(star(r), colour) + fill(star(r * 0.54), ground) + f'<circle r="{r * 0.18:.3f}" fill="{colour}"/>'


# ---------------------------------------------------------------- chapter headings
def branch(b, p):
    """one wave of the winding branch in the border, b high and p long"""
    m, a, s = b / 2, b * 0.24, b * 0.074
    d = f'M0,{m} C{p * 0.13},{m - a * 1.45} {p * 0.37},{m - a * 1.45} {p / 2},{m} S{p * 0.87},{m + a * 1.45} {p},{m}'
    turned = f'<g transform="rotate(24)">{fill(CURL, W)}</g>'
    return (
        line(d, W, 0.26)
        + f'<g transform="translate({p * 0.02:.3f},{m - 0.05:.3f}) scale({s:.4f})">{turned}</g>'
        + f'<g transform="translate({p * 0.52:.3f},{m + 0.05:.3f}) scale({s:.4f},{-s:.4f})">{turned}</g>'
        + f'<circle cx="{p * 0.25}" cy="{m - b * 0.31:.3f}" r=".16" fill="{W}"/>'
        + f'<circle cx="{p * 0.75}" cy="{m + b * 0.31:.3f}" r=".16" fill="{W}"/>'
    )


def border(M, w, h, across=1, down=1, inside=W):
    """the border of a heading, w by h, with so many waves of the branch across and down"""
    b = BAND
    px, py = (w - 2 * b) / across, (h - 2 * b) / down
    o = f'<rect width="{w}" height="{h}" fill="{M}"/>'
    o += f'<rect x="{b}" y="{b}" width="{w - 2 * b}" height="{h - 2 * b}" fill="{inside}"/>'
    for k in range(across):
        for y in (0, h - b):
            o += f'<g transform="translate({b + k * px:.3f},{y:.3f})">{branch(b, px)}</g>'
    for k in range(down):
        for x in (b, w):
            o += f'<g transform="translate({x:.3f},{b + k * py:.3f}) rotate(90)">{branch(b, py)}</g>'
    for x in (b / 2, w - b / 2):
        for y in (b / 2, h - b / 2):
            o += at(x, y, 1, 0, rosette(b * 0.36, W, M))
    for d, t in ((0.11, 0.22), (b - 0.11, 0.22)):  # a thin line outside and one inside
        o += f'<rect x="{d}" y="{d}" width="{w - 2 * d}" height="{h - 2 * d}" fill="none" stroke="{K}" stroke-width="{t}"/>'
    return o


def tile(M):
    """the border as a picture of 9 pieces for border-image, and the width of a piece at the corner"""
    s = 2 * BAND + 9
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{s * 10}" height="{s * 10}" viewBox="0 0 {s} {s}">{border(M, s, s)}</svg>'


def dome(k):
    right = ((1.9, -9.6, 4.6, -8.2, 7.6, -6.5), (10.2, -5, 13.2, -5.3, 15.2, -2.9), (16.6, -1.2, 18.4, -0.2, 21, 0))
    left = (
        (-18.4, -0.2, -16.6, -1.2, -15.2, -2.9),
        (-13.2, -5.3, -10.2, -5, -7.6, -6.5),
        (-4.6, -8.2, -1.9, -9.6, 0, -13),
    )
    return f'M{-21 * k},0' + ''.join(' C' + ' '.join(f'{v * k:.2f}' for v in q) for q in left + right)


def crown(M):
    """the dome on the border, with a branch that runs out to both sides. Its foot is at 0,0"""
    inner = line('M.6,-1.1 C3.4,-.7 5.6,-.9 7.6,-2.2 S11.6,-2.6 14.4,-.9', W, 0.24)
    inner += at(4.6, -1.2, 0.26, -32, fill(LEAF, W)) + at(9, -2.5, 0.2, 16, fill(LEAF, W), -1)
    inner += at(11.6, -2, 0.17, -24, fill(LEAF, W))
    outer = line(
        'M21.2,-.5 C23.6,-3.9 28,-4.1 30.6,-2 S36.8,-.1 39.6,-1.9 S45.2,-3.4 47.6,-1.7 S52.4,-.5 55,-1.6 '
        'C56.4,-2.2 57,-1.2 56.2,-.8',
        M,
        0.32,
    )
    for x, y, s, turn, flip in (
        (23.3, -2.6, 0.33, -38, 1),
        (27.6, -3.4, 0.24, 14, -1),
        (31, -1.8, 0.31, 20, -1),
        (35.6, -1.1, 0.22, -26, 1),
        (40, -2.1, 0.28, -26, 1),
        (44.4, -2.8, 0.2, 18, -1),
        (48, -1.5, 0.24, 18, -1),
        (52, -1, 0.17, -24, 1),
    ):
        outer += at(x, y, s, turn, fill(LEAF, M), flip)
    outer += line('M59.8,-2 V0', M, 0.34) + at(59.8, -3.3, 0.38, 0, fill(PALM, M))
    return (
        both(outer)
        + f'<path d="{dome(1)}Z" fill="{M}" stroke="{K}" stroke-width=".24"/>'
        + line(dome(0.885), W, 0.22)
        + at(0, -3.9, 0.52, 0, fill(PALM, W))
        + f'<circle cy="-1.1" r=".42" fill="{W}"/>'
        + both(inner)
    )


def crest(M):
    return svg(WIDE, CREST, f'<g transform="translate({WIDE / 2},{CREST})">{crown(M)}</g>')


def pendant(M):
    d = 'M-9,0 C-6,.2 -4.6,1.2 -3,2.2 C-1.6,3 -.6,3.8 0,5.6 C.6,3.8 1.6,3 3,2.2 C4.6,1.2 6,.2 9,0Z'
    return f'<path d="{d}" fill="{M}" stroke="{K}" stroke-width=".2"/>' + at(0, 1.35, 0.2, 180, fill(PALM, W))


def drop(M):
    """the small point under a chapter heading"""
    return svg(WIDE, DROP, f'<g transform="translate({WIDE / 2},0)">{pendant(M)}</g>')


def parting(M, w=64):
    half = f'<path d="M3.6,0 C8,-.1 20,-.05 {w / 2 - 1},0 C20,.05 8,.1 3.6,0Z" fill="{M}" stroke="{M}" stroke-width=".12"/>'
    half += at(2.6, 0, 0.2, -14, fill(LEAF, M)) + at(2.6, 0, 0.2, 14, fill(LEAF, M), -1)
    return both(half + f'<circle cx="{w / 2 - 0.6}" r=".32" fill="{M}"/>') + rosette(1.75, M)


def rule(M, w=64, h=4.4):
    """the line with a star between the Arabic title and the English one"""
    return svg(w, h, f'<g transform="translate({w / 2},{h / 2})">{parting(M, w)}</g>')


def frame(M, h, y):
    """a whole chapter heading for Word. h: height of the field for the text, y: where the line with the star lies in it"""
    tall = h + 2 * BAND
    waves = max(1, round((tall - 2 * BAND) / 9))
    return svg(
        WIDE,
        round(CREST + tall + DROP, 3),
        f'<g transform="translate(0,{CREST})">{border(M, WIDE, tall, 13, waves, pale(M, 0.05))}</g>'
        f'<g transform="translate({WIDE / 2},{CREST + 0.1})">{crown(M)}</g>'
        f'<g transform="translate({WIDE / 2},{CREST + tall - 0.1})">{pendant(M)}</g>'
        f'<g transform="translate({WIDE / 2},{CREST + BAND + y:.3f})">{parting(M)}</g>',
    )


# ---------------------------------------------------------------- section headings
def notched(x, y, w, h, r, t):
    """a rectangle, each corner cut by a quarter circle of radius r with a small step t on both sides"""
    q, X, Y = r + t, x + w, y + h
    return (
        f'M{x + q},{y} H{X - q} V{y + t} A{r},{r} 0 0 0 {X - t},{y + q} H{X} V{Y - q} H{X - t} A{r},{r} 0 0 0 {X - q},{Y - t} '
        f'V{Y} H{x + q} V{Y - t} A{r},{r} 0 0 0 {x + t},{Y - q} H{x} V{y + q} H{x + t} A{r},{r} 0 0 0 {x + q},{y + t}Z'
    )


def field(M, w, h, k=1):
    """the field of a section heading. k: units in a mm"""
    outer = notched(0.35 * k, 0.35 * k, w - 0.7 * k, h - 0.7 * k, 2.3 * k, 0.7 * k)
    inner = notched(1.3 * k, 1.3 * k, w - 2.6 * k, h - 2.6 * k, 2.3 * k, 0.7 * k)
    stars = ''.join(
        at(x, y, k, 0, fill(star(0.7), M)) for x in (1.05 * k, w - 1.05 * k) for y in (1.05 * k, h - 1.05 * k)
    )
    return (
        f'<path d="{outer}" fill="{pale(M, 0.055)}" stroke="{M}" stroke-width="{0.58 * k}" stroke-linejoin="round"/>'
        f'<path d="{inner}" fill="none" stroke="{K}" stroke-width="{0.2 * k}"/>{stars}'
    )


def box(M):
    """the field as a picture of 9 pieces for border-image, 9 units (5 mm) wide at the corners"""
    return svg(60, 60, field(M, 60, 60, 1.8), '')


def bud(M):
    drawn = fill(
        'M0,-11.6 C1.7,-8.6 5,-6.6 4.4,-3.4 C4,-1.2 2,-.6 0,0 C-2,-.6 -4,-1.2 -4.4,-3.4 C-5,-6.6 -1.7,-8.6 0,-11.6Z', M
    )
    drawn += fill(
        'M0,-9 C.9,-7 2.8,-5.6 2.4,-3.7 C2.1,-2.5 1,-2.2 0,-1.8 C-1,-2.2 -2.1,-2.5 -2.4,-3.7 C-2.8,-5.6 -.9,-7 0,-9Z', W
    )
    return at(0, 0, 0.42, 90, drawn + f'<circle cy="-4.2" r=".9" fill="{M}"/>')


def side(M):
    """the bud on the right side of a section heading"""
    return svg(5.4, 7, f'<g transform="translate(0,3.5)">{bud(M)}</g>')


def plate(M, h):
    """a whole section heading for Word, h high"""
    return svg(
        WIDE,
        h,
        f'<g transform="translate(6,0)">{field(M, WIDE - 12, h)}</g><g transform="translate({WIDE - 6},{h / 2})">{bud(M)}</g>'
        f'<g transform="translate(6,{h / 2}) scale(-1,1)">{bud(M)}</g>',
    )


def mark(M):
    """the small star beside a heading of the third kind"""
    return svg(3.4, 3.4, at(1.7, 1.7, 1, 0, rosette(1.55, M)))


# ---------------------------------------------------------------- the end of a chapter and the title page
def end(M):
    half = (
        at(4, 0, 0.42, 90, fill(PALM, K)) + at(11.6, 0, 0.3, 0, fill(PALM, M)) + f'<circle cx="16" r=".4" fill="{M}"/>'
    )
    return svg(44, 12, f'<g transform="translate(22,6)">{both(half)}{rosette(1.9, M)}</g>')


def headpiece(M, w=106):
    """the ornament over the title on the title page"""
    k = w / WIDE
    h = CREST + BAND
    strip = f'<rect width="{WIDE}" height="{BAND}" fill="{M}"/>'
    strip += ''.join(f'<g transform="translate({BAND + n * 9.1:.2f},0)">{branch(BAND, 9.1)}</g>' for n in range(13))
    strip += ''.join(at(x, BAND / 2, 1, 0, rosette(BAND * 0.36, W, M)) for x in (BAND / 2, WIDE - BAND / 2))
    strip += f'<rect x=".11" y=".11" width="{WIDE - 0.22}" height="{BAND - 0.22}" fill="none" stroke="{K}" stroke-width=".22"/>'
    return svg(
        w,
        round(h * k, 2),
        f'<g transform="scale({k:.4f})"><g transform="translate(0,{CREST})">{strip}</g>'
        f'<g transform="translate({WIDE / 2},{CREST + 0.1})">{crown(M)}</g></g>',
    )


def band(M):
    """the ornament along the side of the title page: stars and leaves, and a white field for the name of the book"""
    w, h = 26, 212
    c, m = h / 2, w / 2
    o = f'<rect x=".3" y=".3" width="{w - 0.6}" height="{h - 0.6}" fill="{M}" stroke="{K}" stroke-width=".6"/>'
    o += f'<rect x="1.7" y="1.7" width="{w - 3.4}" height="{h - 3.4}" fill="none" stroke="{W}" stroke-width=".3"/>'
    for j in range(17):
        y = 10 + j * 12
        if abs(y - c) < 40:
            continue
        o += f'<path transform="translate({m},{y})" d="{star(6.4)}" fill="none" stroke="{W}" stroke-width=".32"/>'
        o += at(m, y, 1, 0, fill(star(4.3), W) + fill(star(2.5), M) + f'<circle r=".8" fill="{W}"/>')
        o += line(f'M2.6,{y} H6.2 M{w - 6.2},{y} H{w - 2.6}', W, 0.3)
        if abs(y + 6 - c) > 38 and y + 6 < h - 4:  # between two stars
            leaf = at(3.2, 0, 0.36, -30, fill(LEAF, W)) + at(3.2, 0, 0.36, 30, fill(LEAF, W), -1)
            o += at(m, y + 6, 1, 0, both(leaf) + fill(star(1.1), W))
    y0, y1 = c - 36, c + 36

    def shield(d):
        a, z = 3.5 + d, w - 3.5 - d
        return (
            f'M{m},{y0 + d} C18,{y0 + 4 + d} {z},{y0 + 4 + d} {z},{y0 + 11} V{y1 - 11} C{z},{y1 - 4 - d} 18,{y1 - 4 - d} '
            f'{m},{y1 - d} C8,{y1 - 4 - d} {a},{y1 - 4 - d} {a},{y1 - 11} V{y0 + 11} C{a},{y0 + 4 + d} 8,{y0 + 4 + d} {m},{y0 + d}Z'
        )

    return svg(
        w,
        h,
        o
        + f'<path d="{shield(0)}" fill="{W}" stroke="{K}" stroke-width=".6"/>'
        + f'<path d="{shield(1.3)}" fill="none" stroke="{M}" stroke-width=".35"/>',
    )


# ---------------------------------------------------------------- pictures for Word
def pictures(drawings, dpi=300):
    """SVG drawings -> PNG pictures, in one go. Uses the two programs that make the PDF and read it"""
    import glob
    import os
    import re
    import subprocess
    import tempfile

    import weasyprint

    if not drawings:
        return []
    with tempfile.TemporaryDirectory() as d:
        css = body = ''
        for k, s in enumerate(drawings):
            w, h = re.search(r'width="([\d.]+)mm" height="([\d.]+)mm"', s).groups()
            css += f'@page p{k}{{size:{w}mm {h}mm;margin:0}}.p{k}{{page:p{k};break-before:page}}'
            body += f'<div class="p{k}"><img src="{uri(s)}"></div>'
        html = f'<style>{css}body{{margin:0}}img{{display:block}}div{{line-height:0}}</style>{body}'
        weasyprint.HTML(string=html).write_pdf(os.path.join(d, 'all.pdf'))
        subprocess.run(
            ['pdftoppm', '-r', str(dpi), '-png', os.path.join(d, 'all.pdf'), os.path.join(d, 'p')], check=True
        )
        out = []
        for f in sorted(glob.glob(os.path.join(d, 'p-*.png'))):
            with open(f, 'rb') as x:
                out.append(x.read())
    assert len(out) == len(drawings), 'a drawing is missing'
    return out
