"""Fits titles into the artwork: measures the words with the real fonts, chooses the size, and divides long titles into
lines of about the same length. For Arabic it also measures the ink of every line, because the vowel signs and dots of one
line would otherwise run into the line below it."""

import html
import os
import re
import subprocess
import tempfile
from typing import NamedTuple

from .arabic import strip
from .book import clean

LETTER = {'Sch': 0.165, 'Gen': 0.17}  # width of an average letter in mm for each point, where nothing can be measured
GAP = {'Sch': 'د د', 'Gen': 'n n'}  # two letters with a space between them, to measure the space
MM = 0.352778  # a point in mm
EM, WIDE, HIGH = 100, 3000, 400  # for measuring the ink: pixels of the type size, and of the picture of one line
CLEAR = 0.15  # the free space between the ink of two lines, for each mm of type size
BESIDE = 12  # signs that stand diagonally this close (in hundredths of the type size) count as well


class Set(NamedTuple):
    """an Arabic title, ready to be set. Lengths in mm; lead: from one baseline to the next; up and down: the ink over the
    first baseline and under the last one"""

    size: float
    rows: list
    lead: float
    up: float
    down: float
    width: float

    @property
    def tall(self):
        return self.up + self.lead * (len(self.rows) - 1) + self.down


def words_of(title):
    return re.sub(r'[\ue000-\ue002]', ' ', clean(title or '')).split()


class Fit:
    """widths of words in bold type, in the titles of one book"""

    def __init__(self, book):
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, 'page.css'), encoding='utf-8') as f:
            fonts = ''.join(re.findall(r'@font-face\{[^}]*\}', f.read()))
        self.fonts = fonts.replace('@FONTS@', 'file://' + os.path.abspath(os.path.join(here, '..', 'fonts')))
        self.known = {}
        self.inks = {}
        self.base = 2.0  # the baseline in a line of HIGH pixels, in type sizes from its top
        T, P = book.cfg['title'], book.cfg['people']
        ar = [T['ar_1'], T.get('ar_2'), P['author_ar']]
        en = [T['en'], P['author'], *T['en_lines'], *(c.header for c in book.chapters)]
        for b in book.blocks():
            if b.type in ('chapter', 'section', 'item'):
                ar.append(b.printed)
                en.append(b.en)
        self.learn([('Sch', x) for x in ar] + [('Gen', x) for x in en])

    def learn(self, titles):
        """measures all words at once. titles: [(font, title)]"""
        W = {(font, w) for font, title in titles for w in words_of(title)}
        W = sorted((W | {(font, x) for font, t in GAP.items() for x in (t, t[0], t[2])}) - set(self.known))
        if not W:
            return
        try:
            import weasyprint

            rows = ''.join(
                f'<div style="font-family:{font};direction:{"rtl" if font == "Sch" else "ltr"}"><a id="a{i}"></a>'
                f'{html.escape(w)}<a id="z{i}"></a></div>'
                for i, (font, w) in enumerate(W)
            )
            css = f'{self.fonts}@page{{size:3000px 90000px;margin:0}}div{{font-size:100px;font-weight:bold;white-space:nowrap}}'
            pages = weasyprint.HTML(string=f'<style>{css}</style>{rows}').render().pages
            at = {name: place[0] for p in pages for name, place in p.anchors.items()}
            for i, w in enumerate(W):
                wide = abs(at[f'a{i}'] - at[f'z{i}']) / 100
                if wide > 0.05:
                    self.known[w] = wide * MM
        except Exception:  # another version of WeasyPrint: the letters are counted
            pass

    def wide(self, font, word):
        """width in mm for each point of size"""
        return self.known.get((font, word)) or max(1, len(strip(word))) * LETTER[font]

    def lines(self, font, title, room):
        """divides the words into as few lines as possible, and these as evenly as possible.
        room: mm for each point of size -> (number of lines, width of the widest)"""
        W = [self.wide(font, w) for w in words_of(title)]
        if not W:
            return 0, 0
        gap = (
            self.wide(font, GAP[font]) - 2 * self.wide(font, GAP[font][0])
            if (font, GAP[font]) in self.known
            else 0.25 * MM
        )
        whole = sum(W) + gap * (len(W) - 1)

        def broken(width):  # how a page breaks the words at this width
            n, at = 1, 0
            for w in W:
                if at and at + gap + w > width:
                    n, at = n + 1, w
                else:
                    at += w + (gap if at else 0)
            return n

        if whole <= room:
            return 1, whole
        low, high = max(W), max(room, max(W))
        n = broken(high)
        for _ in range(30):
            middle = (low + high) / 2
            low, high = (low, middle) if broken(middle) <= n else (middle, high)
        return n, high

    def choose(self, font, title, room, sizes, most=2):
        """the largest size at which the title needs no more than `most` lines -> (size, lines, width in mm).
        If none is small enough, the last size is taken, and every word still has to fit"""
        for size in sizes:
            n, width = self.lines(font, title, room / size)
            if n <= most and width * size <= room + 0.1:
                break
        while width * size > room + 0.1 and size > 5:  # one very long word
            size -= 0.5
            n, width = self.lines(font, title, room / size)
        return size, n, min(room, width * size + 0.8)

    def rows(self, title, room):
        """the lines of an Arabic title. room: mm for each point of size"""
        width, rows, at = self.lines('Sch', title, room)[1] + 1e-6, [], 0
        gap = (
            self.wide('Sch', GAP['Sch']) - 2 * self.wide('Sch', 'د') if ('Sch', GAP['Sch']) in self.known else 0.25 * MM
        )
        for word in words_of(title):
            w = self.wide('Sch', word)
            if rows and at + gap + w <= width:
                rows[-1] += ' ' + word
                at += gap + w
            else:
                rows.append(word)
                at = w
        return rows

    def measure(self, rows):
        """draws lines of Arabic and notes for every column how far the ink reaches over and under the baseline"""
        new = sorted(set(rows) - set(self.inks))
        if not new:
            return
        try:
            import cv2
            import numpy as np
            import weasyprint

            css = (
                f'{self.fonts}@page{{size:{WIDE}px {HIGH}px;margin:0}}body{{margin:0}}div{{font:bold {EM}px/{HIGH}px Sch;'
                f'height:{HIGH}px;direction:rtl;text-align:center;white-space:nowrap;break-after:page;overflow:hidden}}'
            )
            body = ''.join(f'<div lang="ar">{html.escape(x)}</div>' for x in ['ا', *new])
            with tempfile.TemporaryDirectory() as d:
                file = os.path.join(d, 'ink')
                weasyprint.HTML(string=f'<style>{css}</style>{body}').write_pdf(file + '.pdf')
                subprocess.run(['pdftoppm', '-gray', '-r', '96', file + '.pdf', file], check=True)
                found = sorted(x for x in os.listdir(d) if x.endswith('.pgm'))
                black = [cv2.imread(os.path.join(d, x), cv2.IMREAD_GRAYSCALE) < 140 for x in found]
            zero = int(np.where(black[0].any(1))[0].max()) + 1  # the letter alif stands on the baseline
            for row, ink in zip(new, black[1:]):
                some = ink.any(0)
                up = np.where(some, zero - ink.argmax(0), -9999).astype(np.float32)
                down = np.where(some, HIGH - ink[::-1].argmax(0) - zero, -9999).astype(np.float32)
                self.inks[row] = up / EM, down / EM
            self.base = zero / EM
        except Exception:  # not possible here: usual values for all lines
            pass

    def ink(self, row):
        """how far the ink of a line reaches over and under the baseline, for each mm of type size"""
        self.measure([row])
        return tuple(float(x.max()) for x in self.inks[row]) if row in self.inks else (1.3, 0.72)

    def apart(self, above, size, below, size_below, clear=CLEAR):
        """the distance of two baselines in mm at which no sign of one line comes near the other"""
        a, b = size * MM, size_below * MM
        free = clear * (a + b) / 2
        self.measure([above, below])
        if above not in self.inks or below not in self.inks:
            return self.ink(above)[1] * a + self.ink(below)[0] * b + free
        import cv2
        import numpy as np

        down, up = self.inks[above][1], self.inks[below][0]
        if a != b:  # the same place on the paper
            x = ((np.arange(WIDE, dtype=np.float32) - WIDE / 2) * a / b + WIDE / 2)[None]
            up = cv2.remap(up[None], x, np.zeros_like(x), cv2.INTER_NEAREST, borderValue=-9999)[0]
        near = cv2.dilate(down[None], np.ones((1, 2 * BESIDE + 1), np.uint8))[0]
        return float((near * a + up * b).max()) + free

    def arabic(self, title, room, sizes, most=2):
        """sets an Arabic title into a room of so many mm -> Set"""
        size, _, width = self.choose('Sch', title, room, sizes, most)
        return self.stack(self.rows(title, room / size), size, width)

    def stack(self, rows, size, width=0):
        if not rows:
            return Set(size, [], 0, 0, 0, 0)
        self.measure(rows)
        lead = max([self.apart(a, size, b, size) for a, b in zip(rows, rows[1:])] + [1.3 * size * MM])
        return Set(size, rows, lead, self.ink(rows[0])[0] * size * MM, self.ink(rows[-1])[1] * size * MM, width)

    def cover(self, cfg, room, place):
        """the titles on the title page, as large as there is room. place: (first Arabic title, second one, size of the
        English title, its number of lines) -> is it enough? -> (Set, Set, English lines, size, width for the English)"""
        T = cfg['title']
        given = [x for x in T['en_lines'] if x.strip()] or [T['en']]
        steps = [
            [round(x, 1) for x in (cfg['design'].get('title_size', 58) * k, max(16, 29 * k), max(13, 21 * k))]
            for k in (1, 0.92, 0.84, 0.76, 0.68, 0.6, 0.52, 0.45, 0.4)
        ]
        self.measure(
            [
                x
                for a, b, _ in steps
                for t, z in ((T['ar_1'], a), (T.get('ar_2', ''), b))
                for x in self.rows(t, room / z)
            ]
        )
        best = None
        for k, (a, b, c) in enumerate(steps):
            one, two = (self.arabic(t, room, (z,), 99) for t, z in ((T['ar_1'], a), (T.get('ar_2', ''), b)))
            title, n, width = given, len(given), 0
            if any(self.lines('Gen', x, room / c)[0] > 1 for x in given):
                title = [' '.join(given)]
                n, width = self.lines('Gen', title[0], room / c)
                width = width * c + 0.8
            found = one, two, title, c, n, width
            if max(one.width, two.width, width) <= room + 1 and len(one.rows) <= 4 and place(one, two, c, n):
                if not best or len(one.rows) < len(best[0].rows):  # a little smaller, if it saves a line
                    best = found
                if len(best[0].rows) == 1 or k >= 4:
                    break
        return best or found

    def short(self, font, title, size, room):
        """a running head on one line: whole words, then three dots"""
        W = words_of(title)
        if self.lines(font, title, room / size)[0] <= 1:
            return ' '.join(W)
        while len(W) > 1 and self.lines(font, ' '.join(W) + ' ...', room / size)[0] > 1:
            W.pop()
        while len(W) > 1 and len(W[-1].strip(',;:')) < 4:  # not to end with "of the ..."
            W.pop()
        return ' '.join(W).rstrip(',;:') + ' ...'
