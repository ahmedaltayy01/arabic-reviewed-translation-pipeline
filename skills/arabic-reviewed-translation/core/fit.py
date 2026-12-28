"""Fits titles into the artwork: measures the words with the real fonts, chooses the size, and divides long titles into
lines of about the same length."""

import html
import os
import re

from .arabic import strip
from .book import clean

LETTER = {'Sch': 0.165, 'Gen': 0.17}  # width of an average letter in mm for each point, where nothing can be measured
GAP = {'Sch': 'د د', 'Gen': 'n n'}  # two letters with a space between them, to measure the space
MM = 0.352778  # a point in mm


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

    def cover(self, cfg, room, place):
        """the sizes for the titles on the title page. place: (sizes, their lines) -> is there enough room for them?
        -> [(text or lines, size, number of lines, width in mm)] for both Arabic titles and the English one"""
        T = cfg['title']
        given = [x for x in T['en_lines'] if x.strip()] or [T['en']]
        for k in (1, 0.92, 0.84, 0.76, 0.68, 0.6, 0.52, 0.45, 0.4):
            sizes = cfg['design'].get('title_size', 58) * k, max(16, 29 * k), max(13, 21 * k)
            out = []
            for font, text, size in zip(('Sch', 'Sch', 'Gen'), (T['ar_1'], T.get('ar_2', ''), given), sizes):
                size = round(size, 1)
                if text is given and all(self.lines(font, x, room / size)[0] == 1 for x in given):
                    out.append((given, size, len(given), 0))
                    continue
                text = ' '.join(text) if text is given else text
                n, width = self.lines(font, text, room / size)
                out.append(([text], size, n, width * size + 0.8))
            if all(x[3] <= room + 1 for x in out) and out[0][2] <= 4 and place(out):
                break
        return out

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
