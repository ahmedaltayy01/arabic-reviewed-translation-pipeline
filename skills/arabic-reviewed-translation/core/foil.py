"""The front page as a binding: leather with a grain, three foils pressed into it, and raised lettering.

What comes in are sheets that say where each foil lies, from 0 to 1. What comes out is the picture, lit from the upper
left. All of it is computed from noise, so nothing has to be stored, and the same page always looks the same."""

import math

import numpy as np
from PIL import Image

GOLD = ((0, '#33210A'), (0.22, '#7A561B'), (0.42, '#B48836'), (0.60, '#D8B35A'), (0.78, '#F1DA93'), (1, '#FFF8DC'))
SILVER = ((0, '#3B3D42'), (0.30, '#7D8188'), (0.55, '#A9ADB4'), (0.80, '#CFD2D7'), (1, '#F4F5F7'))
LEATHER = ((0, '#010102'), (0.35, '#0A0A0C'), (0.60, '#161619'), (0.85, '#2E2E34'), (1, '#55555D'))


def blur(a, far):
    """soft over about so many cells: a running mean, three times"""
    a = a.astype(np.float32)
    w = int(round(math.sqrt(4 * far * far + 1))) | 1
    if w < 3:
        return a
    for _ in range(3):
        for axis in (0, 1):
            pad = [(w // 2 + 1, w // 2) if i == axis else (0, 0) for i in (0, 1)]
            c = np.cumsum(np.pad(a, pad, mode='edge'), axis=axis, dtype=np.float64)
            a = ((c[w:] - c[:-w]) if axis == 0 else (c[:, w:] - c[:, :-w])).astype(np.float32) / w
    return a


def noise(h, w, size, rng):
    """soft unevenness, about -1 to 1. size: how many cells from one bump to the next"""
    g = rng.standard_normal((int(h / size) + 3, int(w / size) + 3)).astype(np.float32)
    y, x = np.arange(h, dtype=np.float32) / size, np.arange(w, dtype=np.float32) / size
    i, j = y.astype(int), x.astype(int)
    v, u = y - i, x - j
    v, u = (v * v * (3 - 2 * v))[:, None], (u * u * (3 - 2 * u))[None]
    rows = g[i] * (1 - v) + g[i + 1] * v
    return rows[:, j] * (1 - u) + rows[:, j + 1] * u


def cells(h, w, size, rng, bend):
    """the pattern of a hide: for every point, how far it is from the border between two cells. bend: how much the
    borders wander, as two sheets"""
    ny, nx = int(h / size) + 5, int(w / size) + 5
    px = np.arange(nx, dtype=np.float32)[None] + 0.5 + (rng.random((ny, nx), np.float32) - 0.5) * 0.95
    py = np.arange(ny, dtype=np.float32)[:, None] + 0.5 + (rng.random((ny, nx), np.float32) - 0.5) * 0.95
    x = np.arange(w, dtype=np.float32)[None] / size + 2 + bend[0]
    y = np.arange(h, dtype=np.float32)[:, None] / size + 2 + bend[1]
    ix, iy = np.clip(x.astype(int), 1, nx - 2), np.clip(y.astype(int), 1, ny - 2)
    first = np.full((h, w), 9, np.float32)
    second = first.copy()
    for j in (-1, 0, 1):
        for i in (-1, 0, 1):
            d = (px[iy + j, ix + i] - x) ** 2 + (py[iy + j, ix + i] - y) ** 2
            second = np.minimum(second, np.maximum(first, d))
            first = np.minimum(first, d)
    return np.sqrt(second) - np.sqrt(first)


def hide(h, w, mm, rng):
    """the height of the leather: small full cells with fine creases between them, and a few longer folds. It is soft, so
    it is computed half as fine and made larger"""
    full, h, w, mm = (w, h), h // 2 + 1, w // 2 + 1, mm / 2
    bend = lambda far, much: (noise(h, w, far * mm, rng) * much, noise(h, w, far * mm, rng) * much)
    fine = np.sqrt(np.clip(cells(h, w, 0.80 * mm, rng, bend(1.9, 0.34)) / 0.45, 0, 1))
    coarse = np.sqrt(np.clip(cells(h, w, 1.7 * mm, rng, bend(3.1, 0.34)) / 0.35, 0, 1))
    folds = np.clip(cells(h, w, 7.5 * mm, rng, bend(7.0, 0.40)) / 0.08, 0, 1)
    a = (0.34 * fine + 0.30 * coarse + 0.20 * folds + 0.05 * noise(h, w, 0.4 * mm, rng)).astype(np.float32)
    return np.asarray(Image.fromarray(a).resize(full, Image.Resampling.BICUBIC))


def light(a):
    """how much the slope of a sheet turns to the upper left"""
    gy, gx = np.gradient(a)
    return gx + gy


def tone(v, scale):
    """values from 0 to 1 -> colours of the scale"""
    at = [s[0] for s in scale]
    return np.stack([np.interp(v, at, [int(s[1][k : k + 2], 16) for s in scale]) for k in (1, 3, 5)], -1).astype(np.float32)


def shades(colour):
    """a scale of tones about one colour"""
    own = [int(colour[k : k + 2], 16) for k in (1, 3, 5)]
    mix = lambda t, to: '#' + ''.join(f'{round(c + (d - c) * t):02X}' for c, d in zip(own, to))
    black, pale = (0, 0, 0), (255, 200, 190)
    return ((0, mix(0.72, black)), (0.35, mix(0.28, black)), (0.58, colour), (0.82, mix(0.16, pale)), (1, mix(0.42, pale)))


def bind(gold, red, silver, raised, mm, accent):
    """gold, red, silver: where each foil lies. raised: the lettering, which is gold and stands up. mm: cells in a
    millimetre. accent: the colour of the red foil. -> the picture as an array"""
    h, w = gold.shape
    rng = np.random.default_rng(7)
    grain = light(hide(h, w, mm, rng)) * mm * 0.23
    pressed = -light(blur(np.minimum(1, gold + red + silver), 0.09 * mm)) * mm * 0.15
    bevel = light(0.55 * blur(raised, 0.13 * mm) + 0.45 * blur(raised, 0.32 * mm)) * mm * 0.30
    y, x = np.arange(h, dtype=np.float32)[:, None] / h, np.arange(w, dtype=np.float32)[None] / w
    board = 0.5 * np.cos((1.1 * x + 0.9 * y - 0.55) * math.pi * 1.15)  # the slow change of the light over the board
    sheen = 0.045 * noise(h, w, 16 * mm, rng) + 0.03 * noise(h, w, 4 * mm, rng)
    dust = noise(h, w, 0.16 * mm, rng)
    glint = np.clip(dust - 1.55, 0, 1)
    down, right = round(0.32 * mm), round(0.28 * mm)  # the lettering throws a shadow to the lower right
    shadow = (1 - 0.62 * blur(np.roll(raised, (down, right), (0, 1)), 0.26 * mm))[..., None]

    out = tone(0.43 + 0.20 * board + 1.00 * grain + sheen + 0.4 * pressed, LEATHER) * shadow
    for where, scale, v, dark in (
        (red, shades(accent), 0.55 + 0.13 * board + 0.50 * grain + 0.7 * sheen + 0.25 * pressed + 0.012 * dust, shadow),
        (silver, SILVER, 0.64 + 0.14 * board + 0.28 * grain + sheen + 0.45 * pressed + 0.03 * dust + 0.25 * glint, 1),
        (gold, GOLD, 0.56 + 0.20 * board + 0.30 * grain + 1.6 * sheen + 0.85 * pressed + 0.055 * dust + 0.55 * glint, 1),
        (raised, GOLD, 0.62 + 0.16 * board + 0.14 * grain + 1.3 * sheen + 1.05 * bevel + 0.035 * dust + 0.35 * glint, 1),
    ):
        k = where[..., None]
        out = out * (1 - k) + tone(v, scale) * dark * k
    return np.clip(out, 0, 255).astype(np.uint8)
