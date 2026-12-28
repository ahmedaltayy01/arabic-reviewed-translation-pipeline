"""The clean reading PDF, in the layout of the Saudi editions (17 x 24 cm)."""

import html
import os
import re

from . import ornament as O
from .arabic import norm, strip
from .book import clean

HERE = os.path.dirname(os.path.abspath(__file__))
esc = lambda t: html.escape(t, quote=False)


class Pdf:
    def __init__(self, book, quran, names, questions=None):
        """questions: {id of a block: [(number, level, words)]}. With it the PDF is a preliminary one: the words are coloured and numbered"""
        self.b, self.q, self.names = book, quran, names
        c = book.cfg
        self.ask = questions or {}
        self.page_of = {}
        self.M = c['design'].get('colour', '#A8258F')
        self.notes = {b.f['id']: b for b in book.blocks() if b.type == 'footnote'}

    # ---- text
    def en(self, t):
        t = esc(t)
        t = re.sub(r'\s?ﷺ', ' <span class="sal">ﷺ</span>', t)
        t = re.sub(r'\[\[(.*?)\]\]', r'<span class="ref">[\1]</span>', t)
        t = re.sub(r'\*\*(.+?)\*\*', r'<b class="lb">\1</b>', t)
        t = re.sub(r'\^\^(.+?)\^\^', r'<b class="lm">\1</b>', t)
        t = re.sub(r'\*(.+?)\*', r'<i>\1</i>', t)
        t = re.sub(
            '\ue000(\\d+)([RAB])\ue001',
            lambda m: f'<span class="qu{m[2]}"><a class="qn" id="q{m[1]}-{self.seen(m[1])}">{m[1]}</a>',
            t,
        ).replace('\ue002', '</span>')

        def fn(m):
            n = self.notes[m[1]]
            return f'<span class="fnt">{self.en(self.marked(n)["en"])}</span>'

        return re.sub(r'\{\{fn:(\w+)\}\}', fn, t)

    def seen(self, n):
        self.page_of[n] = self.page_of.get(n, 0) + 1
        return self.page_of[n]

    def marked(self, b):
        """the English of a block with the words of its questions marked"""
        out = {k: b.f.get(k, '') for k in ('en', 'sub', 'who')}
        for n, l, used in self.ask.get(b.id, []):
            for k in out:
                if used in out[k]:
                    out[k] = out[k].replace(used, f'\ue000{n}{l}\ue001{used}\ue002', 1)
                    break
        return out

    def verse(self, ref, typed):
        u = self.q.uthmani(ref, typed)
        w = u.split(' ')
        k = 2 if u[-1] in '٠١٢٣٤٥٦٧٨٩' else 1
        tail = ' '.join(w[-k:])
        w = w[:-k]
        return f'<span class="q">﴿{" ".join(w)}{" " if w else ""}<span class="nw">{tail}﴾</span></span>'

    def ar(self, t):
        def v(m):
            ref = m[1]
            if not ref:
                h = self.q.find(m[2])
                ref = f'{h[0][0]}:{h[0][1]}' if len(h) == 1 else None
            return self.verse(ref, m[2]) if ref else f'﴿{esc(m[2])}﴾'

        return re.sub(r'﴿(?:([\d:\-]+)\|)?([^﴾]*)﴾', v, esc(t))

    # ---- blocks
    def block(self, b):
        a = b.printed
        i = f' id="b{b.id}"'
        t = b.type
        e = b.en
        m = self.marked(b)
        E = self.en(m['en'])
        S = self.en(m['sub'])
        if t == 'body':
            return f'<p class="b{" kn" if e.rstrip().endswith(":") else ""}"{i}>{E}</p>'
        if t == 'ayah':
            return f'<p class="ar ay" lang="ar"{i}>{self.verse(b.q or self.auto(a), a)}</p><p class="tr">{E} <span class="ref">[{esc(self.q.label(b.q or self.auto(a), self.names))}]</span></p>'
        if t == 'matn':
            return (
                f'<p class="mw"{i}><span class="dot">●</span> {self.en(m["who"])}</p>'
                if b.who
                else f'<p class="mw"{i}></p>'
            ) + f'<p class="ar mt" lang="ar">{self.ar(a)}</p><p class="mt en">{E}</p>'
        if t == 'hadith':
            return f'<p class="ar hd{" lng" if len(strip(a)) > 260 else ""}" lang="ar"{i}>{self.ar(a)}</p><p class="tr">{E}</p>'
        if t == 'saying':
            n = len(strip(a))
            c = ' ct' if n < 75 else ''
            return f'<p class="ar sy{" long" if n > 330 else ""}{c}" lang="ar"{i}>{self.ar(a)}</p><p class="tr sy{c}">{E}</p>'
        if t == 'chapter':
            if b.plain:
                return f'<header class="ch plain"{i}><div class="cha" lang="ar">{a}</div><h1>{E}</h1></header>'
            H = 42 if b.sub else 35
            two = len(b.sub) > 58
            H += 5 if two else 0
            return (
                f'<header class="ch"{i}><img class="fr" src="{O.uri(O.frame(self.M, H))}" style="height:{H}mm"><div class="cht" style="margin-top:-{H - 13.5}mm"><div class="cha" lang="ar">{a}</div><h1>{E}</h1>'
                + (f'<div class="chs">{S}</div>' if b.sub else '')
                + '</div></header>'
            )
        if t == 'section':
            return f'<div class="sec"{i}><div class="sa" lang="ar">{a}</div><h2>{E}</h2></div>'
        if t == 'item':
            if len(e) + len(strip(a)) > 72:
                return f'<div class="it" style="display:block"{i}><div class="ia" style="text-align:right;white-space:normal">{a}</div><h3>{E}</h3></div>'
            return f'<div class="it"{i}><h3>{E}</h3><span class="ia" lang="ar">{a}</span></div>'
        if t == 'ornament':
            return f'<div class="end"><img src="{O.uri(O.end(self.M))}"></div>'
        if t == 'date':
            return f'<p class="date">{E}</p>'
        return ''

    def auto(self, a):
        h = [self.q.find(p.strip()) for p in a.split('*')]
        if any(len(x) != 1 for x in h):
            raise SystemExit(f'which verse is this? add a q: line to the block: {a[:60]}')
        return f'{h[0][0][0]}:{h[0][0][1]}' + (f'-{h[-1][0][1]}' if len(h) > 1 else '')

    # ---- pages
    def contents(self):
        rows = contents(self.b)
        if not rows:
            return ''
        L = ''.join(f'<a class="l{l}" href="#b{i}">{self.en(e)}</a>' for l, e, i in rows)
        c = self.b.cfg.get('contents', {})
        return f'<section class="c"><div class="sn">{esc(c.get("en", "Contents"))}</div><header class="ch plain" style="margin:4mm 0 5mm"><div class="cha" lang="ar">{c.get("ar", "الْفِهْرِس")}</div><h1>{esc(c.get("en", "Contents"))}</h1></header><div class="toc">{L}</div></section>'

    def html(self):
        c = self.b.cfg
        T = c['title']
        css = open(os.path.join(HERE, 'page.css'), encoding='utf-8').read()
        for k, v in {
            '@M@': self.M,
            '@K@': O.K,
            '@TITLE@': T['en'].replace('"', '\\"'),
            '@BOX@': O.uri(O.box(self.M)),
            '@FONTS@': 'file://' + os.path.abspath(os.path.join(HERE, '..', 'fonts')),
        }.items():
            css = css.replace(k, v)
        hd = lambda s: (
            f'<div class="hd{s}"><div class="t"></div><div class="rl"></div><div class="nb"><div class="ni"></div></div></div>'
        )
        P = c['people']
        big = c['design'].get('title_size', 58)
        front = f'''<div class="front"><img class="band" src="{O.uri(O.band(self.M))}"><div class="vline"></div><div class="vt" lang="ar">{T['ar_1']}</div><div class="tp">
<div class="A" lang="ar" style="top:24mm;font-size:{big}pt;line-height:1.15">{T['ar_1']}</div><div class="A" lang="ar" style="top:54mm;font-size:29pt;line-height:1.3;color:{self.M}">{T.get('ar_2', '')}</div>
<div style="top:77mm;font-size:21pt;font-weight:bold;line-height:1.25">{'<br>'.join(esc(x) for x in T['en_lines'])}</div><div style="top:103mm;font-size:12pt">{'<br>'.join(self.en(x) for x in T.get('note', []))}</div>
<div class="A" lang="ar" style="top:135mm;font-size:15pt;font-weight:normal">تَأْلِيفُ</div><div class="A" lang="ar" style="top:144mm;font-size:24pt;line-height:1.3">{P['author_ar']}</div><div style="top:159mm;font-size:14.5pt;font-weight:bold">{esc(P['author'])}</div>
<div style="top:196mm;font-size:11.5pt">{esc('Working copy. The coloured words and their numbers belong to the Excel sheet' if self.ask else c['edition'].get('state', ''))}</div></div></div>
<div class="front"><div class="bas" lang="ar">بِسۡمِ ٱللَّهِ ٱلرَّحۡمَٰنِ ٱلرَّحِيمِ</div><div class="imp">{'<br>'.join(esc(x) for x in c['edition'].get('source', []))}</div></div>'''
        body = ''.join(
            f'<section class="c{"" if k else " first"}">{"" if k else hd("L") + hd("R")}<div class="sn">{esc(x.header)}</div>'
            + '\n'.join(self.block(b) for b in x.blocks)
            + '</section>\n'
            for k, x in enumerate(self.b.chapters)
        )
        return f'<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><title>{esc(T["en"])}</title><meta name="author" content="{esc(P["author"])}"><style>{css}</style></head><body>{front}{body}{self.contents()}</body></html>'

    def build(self, out):
        import logging

        import weasyprint

        logging.getLogger('weasyprint').setLevel(logging.ERROR)
        logging.getLogger('fontTools').setLevel(logging.ERROR)
        h = self.html()
        doc = weasyprint.HTML(string=h, base_url=HERE).render()
        doc.write_pdf(out)
        self.pages = {}
        self.where = {}
        for k, p in enumerate(doc.pages, 1):
            for a in p.anchors:
                if re.fullmatch(r'b\d{3}\.\d+', a):
                    self.where.setdefault(a[1:], k)
                if re.fullmatch(r'q\d+-\d+', a):
                    self.pages.setdefault(int(a[1:].split('-')[0]), []).append(k)
        return len(doc.pages)


def contents(book):
    """contents.csv (level, ar, en, place, place_ar) if there is one, otherwise the headings. The Arabic marks the place best, because it does not change when the English does"""
    import csv

    p = book.path('contents.csv')
    bl = book.blocks()
    if os.path.exists(p):
        out = []
        at = 0
        for r in csv.DictReader(open(p, encoding='utf-8-sig')):
            R = list(range(at, len(bl))) + list(range(at))
            k = next((i for i in R if r.get('place_ar') and norm(bl[i].ar).startswith(r['place_ar'])), None)
            if k is None:
                k = next((i for i in R if r['place'] and r['place'] in clean(bl[i].en)), None)
            if k is None:
                raise SystemExit(f'contents.csv: the place "{r["place"]}" was not found in the text')
            at = k
            out.append((int(r['level']), r['en'], bl[k].id))
        return out
    lv = {'chapter': 0, 'section': 1, 'item': 2}
    return [(lv[b.type], b.en + (f': {b.sub}' if b.sub else ''), b.id) for b in bl if b.type in lv]
