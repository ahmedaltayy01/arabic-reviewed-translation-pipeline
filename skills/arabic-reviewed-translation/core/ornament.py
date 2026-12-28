"""Page ornaments. All drawn from scratch, so they can be used in any book."""

import base64
import math

K = '#1a1a1a'
LEAF = """<g fill="%s">
 <path d="M0,-7 C2,-4.6 1.9,-2.2 0,0 C-1.9,-2.2 -2,-4.6 0,-7Z"/>
 <path d="M.5,.6 C1.6,-3.6 5.4,-6.4 8.6,-4.6 C11.2,-3 10.4,.6 7.8,.7 C6,.8 5.3,-1.1 6.7,-1.9 C4.4,-2.6 2.8,-.6 2.5,1.6 C4.6,.9 7.2,2 7,4.2 C6.8,6.2 4.2,6.2 4,4.6 C2.4,4.2 1,5 .5,7Z"/>
 <path d="M-.5,.6 C-1.6,-3.6 -5.4,-6.4 -8.6,-4.6 C-11.2,-3 -10.4,.6 -7.8,.7 C-6,.8 -5.3,-1.1 -6.7,-1.9 C-4.4,-2.6 -2.8,-.6 -2.5,1.6 C-4.6,.9 -7.2,2 -7,4.2 C-6.8,6.2 -4.2,6.2 -4,4.6 C-2.4,4.2 -1,5 -.5,7Z"/></g>"""


def leaf(c):
    return LEAF % c


def at(x, y, s, r, g):
    return f'<g transform="translate({x},{y}) rotate({r}) scale({s})">{g}</g>'


def svg(w, h, body, unit='mm'):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}{unit}" height="{h}{unit}" viewBox="0 0 {w} {h}">{body}</svg>'


def uri(s):
    return 'data:image/svg+xml;base64,' + base64.b64encode(s.encode()).decode()


def row(M, y=5.6, W=126):
    b = ''
    x = 16
    while x <= W - 15.9:
        b += at(round(x, 3), y, 0.19, 0, leaf(M))
        x += 94 / 22
    return b


def frame(M, H=35):
    W = 126
    b = at(6.2, 4.2, 0.52, 0, leaf(M)) + at(W - 6.2, 4.2, 0.52, 0, leaf(M)) + row(M)
    b += f'<path d="M.5,{H - 0.6} V9.4 H{W - 0.5} V{H - 0.6}" fill="none" stroke="{K}" stroke-width=".9"/><path d="M2.6,11.2 H{W - 2.6}" stroke="{M}" stroke-width=".25"/>'
    return svg(W, H, b + at(7.4, 16.6, 0.5, 180, leaf(M)) + at(W - 7.4, 16.6, 0.5, 180, leaf(M)))


def box(M):
    s, n = 60, 5

    def p(o):
        a, b, c, d = n + o, s - n - o, s - o, o
        return f'M{a},{d} H{b} Q{b},{a} {c},{a} V{b} Q{b},{b} {b},{c} H{a} Q{a},{b} {d},{b} V{a} Q{a},{a} {a},{d}Z'

    return svg(
        s,
        s,
        f'<path d="{p(0.5)}" fill="none" stroke="{M}" stroke-width=".9"/><path d="{p(2)}" fill="none" stroke="{K}" stroke-width=".45"/>',
        '',
    )


def star(x, y, r, c, w):
    def sq(a):
        return (
            '<polygon points="'
            + ' '.join(
                f'{x + r * math.cos(math.radians(a + k * 90)):.2f},{y + r * math.sin(math.radians(a + k * 90)):.2f}'
                for k in range(4)
            )
            + f'" fill="none" stroke="{c}" stroke-width="{w}"/>'
        )

    return sq(0) + sq(45)


def end(M):
    return svg(
        44,
        12,
        at(17.2, 6, 0.5, -90, leaf(K))
        + at(26.8, 6, 0.5, 90, leaf(K))
        + star(22, 6, 1.5, K, 0.4)
        + at(6, 6, 0.36, 0, leaf(M))
        + at(38, 6, 0.36, 0, leaf(M)),
    )


def strip(M):
    return svg(126, 9, at(6.2, 4.4, 0.52, 0, leaf(M)) + at(119.8, 4.4, 0.52, 0, leaf(M)) + row(M))


def band(M):
    W, H = 26, 212
    b = f'<rect x=".6" y=".6" width="{W - 1.2}" height="{H - 1.2}" fill="none" stroke="{K}" stroke-width=".9"/><rect x="2.2" y="2.2" width="{W - 4.4}" height="{H - 4.4}" fill="none" stroke="{K}" stroke-width=".3"/>'
    cy = H / 2
    for j in range(17):
        y = 10 + j * 12
        if abs(y - cy) < 40:
            continue
        b += (
            star(13, y, 6.2, K, 0.4)
            + star(13, y, 3.4, M, 0.35)
            + at(13, y, 0.18, 0, leaf(M))
            + f'<path d="M2.2,{y} L6.8,{y} M19.2,{y} L23.8,{y}" stroke="{K}" stroke-width=".4"/>'
        )
        b += at(5, y + 6, 0.2, 90, leaf(K)) + at(21, y + 6, 0.2, -90, leaf(K)) + star(13, y + 6, 1.1, K, 0.3)
    y0, y1 = cy - 36, cy + 36

    def m(o):
        return f'M13,{y0 + o} C18,{y0 + 4 + o} {22.5 - o},{y0 + 4 + o} {22.5 - o},{y0 + 11} V{y1 - 11} C{22.5 - o},{y1 - 4 - o} 18,{y1 - 4 - o} 13,{y1 - o} C8,{y1 - 4 - o} {3.5 + o},{y1 - 4 - o} {3.5 + o},{y1 - 11} V{y0 + 11} C{3.5 + o},{y0 + 4 + o} 8,{y0 + 4 + o} 13,{y0 + o}Z'

    return svg(
        W,
        H,
        b
        + f'<path d="{m(0)}" fill="#fff" stroke="{K}" stroke-width=".9"/><path d="{m(1.3)}" fill="none" stroke="{M}" stroke-width=".35"/>',
    )
