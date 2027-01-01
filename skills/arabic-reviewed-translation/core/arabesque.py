"""Arabesque for the front page: split leaves, palmettes, rolling tendrils and lobed fields.

Nothing is traced from a picture. Every leaf is a curve with a width that swells and thins along it, as a brush would draw
it. The shapes have a bold gold edge and are filled with red, silver or nothing, which is how foils are stamped on a
binding. Measures are millimetres, y goes down, and angles are degrees from the right, clockwise."""

import math

GOLD, RED, SILVER, BLACK = '#FF0000', '#00FF00', '#0000FF', '#000000'  # one channel of the picture for every foil
EDGE = 0.46  # the gold edge of a coloured shape


def f(v):
    return f'{v:.2f}'.rstrip('0').rstrip('.')


def closed(points):
    return 'M' + 'L'.join(f'{f(x)},{f(y)}' for x, y in points) + 'Z'


# ---------------------------------------------------------------- curves
def bezier(a, b, c, d, n=26):
    out = []
    for k in range(n + 1):
        t = k / n
        u = 1 - t
        out.append(tuple(u**3 * a[i] + 3 * u * u * t * b[i] + 3 * u * t * t * c[i] + t**3 * d[i] for i in (0, 1)))
    return out


def sweep(p, way, length, turn, n=26):
    """a curve that starts at p in the direction way and turns evenly by turn degrees along its length"""
    (x, y), out = p, [p]
    for k in range(n):
        a = math.radians(way + turn * (k + 0.5) / n)
        x, y = x + length / n * math.cos(a), y + length / n * math.sin(a)
        out.append((x, y))
    return out


def roll(cx, cy, a0, a1, r0, r1, n=46, ease=0.8, flat=1.0):
    """a spiral round a middle, from the angle a0 to a1, whose radius goes from r0 to r1"""
    out = []
    for k in range(n + 1):
        t = k / n
        a, r = math.radians(a0 + (a1 - a0) * t), r0 + (r1 - r0) * t**ease
        out.append((cx + r * math.cos(a), cy + flat * r * math.sin(a)))
    return out


def width(points):
    """a smooth half width along a curve through these points [(part of the way, half width)], with no bump between them"""
    X, Y = zip(*points)
    n = len(X)
    H = [b - a for a, b in zip(X, X[1:])]
    D = [(Y[k + 1] - Y[k]) / H[k] for k in range(n - 1)]
    M = [D[0]] + [0.0] * (n - 2) + [D[-1]]
    for k in range(1, n - 1):
        if D[k - 1] * D[k] > 0:
            a, b = 2 * H[k] + H[k - 1], H[k] + 2 * H[k - 1]
            M[k] = (a + b) / (a / D[k - 1] + b / D[k])

    def at(t):
        k = next((i for i in range(n - 1) if t <= X[i + 1]), n - 2)
        h, u = H[k], (t - X[k]) / H[k]
        v = (2 * u**3 - 3 * u * u + 1) * Y[k] + (u**3 - 2 * u * u + u) * h * M[k]
        return max(0.0, v + (3 * u * u - 2 * u**3) * Y[k + 1] + (u**3 - u * u) * h * M[k + 1])

    return at


def ribbon(c, points):
    """the edge of a stroke along the curve c whose half width goes through these points"""
    at, n, left, right = width(points), len(c) - 1, [], []
    for k, (x, y) in enumerate(c):
        (x0, y0), (x1, y1) = c[max(0, k - 1)], c[min(n, k + 1)]
        q = math.hypot(x1 - x0, y1 - y0) or 1
        w = at(k / n) / q
        left.append((x + (y1 - y0) * w, y - (x1 - x0) * w))
        right.append((x - (y1 - y0) * w, y + (x1 - x0) * w))
    return left + right[::-1]


# ---------------------------------------------------------------- shapes
def medal(cx, cy, r, lobes, depth):
    """a round shape of lobes that meet in notches"""
    out = []
    for k in range(360):
        t = math.radians(k)
        q = r * (1 - depth + depth * abs(math.sin(lobes * t / 2)) ** 0.9)
        out.append((cx + q * math.sin(t), cy - q * math.cos(t)))
    return out


def field(cx, cy, a, b, cut, lobe, tip, side, soft):
    """a field for words. Its corners are drawn in, each with a round lobe between two notches, and the middle of every
    side rises to a small point. a, b: half its width and height. cut: how far the corners are drawn in. lobe: the radius
    of the lobe. tip, side: how high the points are. soft: the radius of the other corners"""
    p = cut * 0.80  # the middle of the lobe lies this far from both sides
    drop = p - math.sqrt(lobe * lobe - (cut - p) ** 2)  # where the lobe begins
    w, h, x0, y0 = min(11.0, a * 0.3), min(9.0, b * 0.3), a - cut - soft, -b + cut + soft
    t = math.degrees(math.atan2(drop - p, p - cut))
    quarter = bezier((0, -b - tip), (1.6, -b - 0.5), (w * 0.45, -b), (w, -b), 16)  # from the top to the right
    quarter += [(x0, -b), *roll(x0, -b + soft, -90, 0, soft, soft, 10), (a - cut, -b + drop)]
    quarter += [*roll(a - p, -b + p, t, -t - 90, lobe, lobe, 30), (a - drop, -b + cut)]
    quarter += [*roll(a - soft, y0, -90, 0, soft, soft, 10), (a, -h)]
    quarter += bezier((a, -h), (a, -h * 0.45), (a + 0.4, -1.3), (a + side, 0), 16)
    half = quarter + [(x, -y) for x, y in quarter[::-1]]
    return [(cx + x, cy + y) for x, y in half + [(-x, y) for x, y in half[::-1]]]


class Art:
    """a list of shapes. What comes later covers what came before"""

    def __init__(self):
        self.out = []

    def add(self, points, fill=None, edge=GOLD, wide=EDGE, join='round'):
        self.out.append(
            f'<path d="{closed(points)}" fill="{fill or "none"}"'
            + (f' stroke="{edge}" stroke-width="{f(wide)}" stroke-linejoin="{join}"/>' if wide else '/>')
        )

    def ball(self, p, r, fill=GOLD, wide=0.4):
        self.out.append(f'<circle cx="{f(p[0])}" cy="{f(p[1])}" r="{f(r)}" fill="{fill}" stroke="{GOLD}" stroke-width="{f(wide)}"/>')

    def ribbon(self, c, points, fill):
        self.add(ribbon(c, points), fill)

    def bud(self, p, way, long, fat, fill):
        """a pointed bud"""
        w = long * fat
        self.ribbon(sweep(p, way, long, 0), [(0, 0.12 * w), (0.30, w), (0.62, 0.62 * w), (0.86, 0.16 * w), (1, 0)], fill)

    def flower(self, p, way, high, fat):
        """a bud between two leaves"""
        for side in (1, -1):
            c = sweep(p, way + side * 60, 0.78 * high, -side * 80)
            self.ribbon(c, [(0, 0.04 * high), (0.4, 0.115 * high), (0.75, 0.065 * high), (1, 0)], SILVER)
        self.bud(p, way, high, fat, RED)
        self.ball(p, 0.125 * high, GOLD, 0.2)

    def svg(self, place=''):
        body = ''.join(self.out)
        return f'<g transform="{place}">{body}</g>' if place else body


# ---------------------------------------------------------------- the border
def band(long, h):
    """a border along the x axis, from 0 to long. h: half its width"""
    a = Art()
    n = max(1, round(long / (3.9 * h)))
    step = long / n
    kx, ky = step / 21, h / 5.4  # it is drawn for a step of 21 and a half width of 5.4
    for i in range(n):
        x = (i + 0.5) * step
        for sx in (1, -1):
            for sy in (1, -1):
                put = lambda c: [(x + sx * kx * u, sy * ky * v) for u, v in c]
                a.ribbon(put(bezier((8.3, -3.9), (6.6, -5.6), (4.4, -5.2), (2.0, -4.9))), [(0, 0.25), (0.3, 0.64), (0.7, 0.36), (1, 0)], SILVER)
                tendril = put(roll(7.0, -2.35, 40, -285, 4.2, 0.95, 70, 0.55, 0.95))
                a.ribbon(tendril, [(0, 0.34), (0.2, 0.72), (0.5, 0.80), (0.8, 0.5), (1, 0.34)], RED)
                a.ball(tendril[-1], 0.66, SILVER)
        a.add(medal(x, 0, 0.80 * h, 4, 0.21), SILVER)
        a.add(medal(x, 0, 0.50 * h, 4, 0.22), RED)
        a.ball((x, 0), 0.12 * h)
    for i in range(n + 1):
        for way in (90, -90, 0, 180):
            up = way in (90, -90)
            a.bud((i * step, 0), way, h * (0.86 if up else 0.50), 0.30 if up else 0.34, RED if up else SILVER)
        a.ball((i * step, 0), 0.15 * h)
    return a


def corner(a, x, y, h):
    """the square in which two borders meet"""
    a.add([(x - h, y - h), (x + h, y - h), (x + h, y + h), (x - h, y + h)], RED, GOLD, 0.6)
    for r, lobes, depth, fill in ((0.85, 8, 0.15, SILVER), (0.60, 8, 0.15, RED), (0.32, 4, 0.25, SILVER)):
        a.add(medal(x, y, r * h, lobes, depth), fill)
    a.ball((x, y), 0.09 * h)


# ---------------------------------------------------------------- what fills the corners of a panel, and the crests
def spandrel(a, x, y, sx, sy, s):
    """the arabesque of a corner. x, y: the corner. sx, sy: the way into the page. s: its size"""
    for turned in (False, True):
        put = lambda c: [(x + sx * s * (v if turned else u), y + sy * s * (u if turned else v)) for u, v in c]
        end = roll(17.1, 4.75, -125, 190, 3.0, 0.85)
        tendril = put(bezier((5.6, 5.6), (8.6, 1.2), (12.4, 1.7), (15.4, 2.3))[:-1] + end)
        a.ribbon(tendril, [(0, 0.25), (0.25, 0.62), (0.55, 0.70), (0.85, 0.42), (1, 0.28)], RED)
        a.ball(tendril[-1], 0.72 * max(0.8, s), SILVER)
        a.ribbon(put(bezier((14.2, 2.2), (17.0, 1.0), (19.6, 1.2), (22.6, 2.4))), [(0, 0.2), (0.35, 0.62), (0.7, 0.36), (1, 0)], SILVER)
        a.ribbon(put(bezier((10.2, 2.4), (10.8, 4.2), (10.8, 5.4), (9.9, 7.4))), [(0, 0.16), (0.35, 0.66), (0.7, 0.40), (1, 0)], SILVER)
    a.flower((x + sx * 6.9 * s, y + sy * 6.9 * s), math.degrees(math.atan2(-sy, -sx)), 7.4 * s, 0.25)


def crest(a, x, y, up, s):
    """a crest: a flower between two pairs of rolling tendrils. up: 1 points up, -1 down. Its foot stands at y"""
    for sx in (1, -1):
        put = lambda c: [(x + sx * s * u, y - up * s * v) for u, v in c]
        outer = put(bezier((5.4, 1.5), (10.4, 0.5), (15.0, 1.0), (19.4, 3.0))[:-1] + roll(20.6, 1.55, 130, -150, 1.9, 0.6, 34))
        a.ribbon(outer, [(0, 0.24), (0.3, 0.52), (0.6, 0.55), (1, 0.24)], RED)
        a.ball(outer[-1], 0.6, SILVER)
        a.ribbon(put(bezier((15.6, 1.5), (19.0, 0.1), (23.4, -0.1), (27.5, 1.3))), [(0, 0.18), (0.3, 0.60), (0.65, 0.36), (1, 0)], SILVER)
        inner = put(bezier((0.8, 1.0), (3.2, 0.6), (5.4, 1.2), (7.2, 2.8))[:-1] + roll(6.5, 4.9, -72, 230, 2.25, 0.75, 44))
        a.ribbon(inner, [(0, 0.3), (0.3, 0.66), (0.6, 0.68), (1, 0.28)], RED)
        a.ball(inner[-1], 0.70, SILVER)
        a.ribbon(put(bezier((8.4, 3.6), (10.6, 4.6), (11.8, 6.0), (12.2, 8.2))), [(0, 0.18), (0.35, 0.66), (0.7, 0.36), (1, 0)], SILVER)
    a.flower((x, y - up * 2.0 * s), -90 * up, 8.6 * s, 0.22)
