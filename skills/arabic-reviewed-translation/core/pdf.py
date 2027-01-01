"""The clean reading PDF, in the layout of the Saudi editions (17 x 24 cm)."""

import base64
import html
import os
import re

from . import cover
from . import ornament as O
from .arabic import norm, strip
from .book import NOTE_MARK, clean
from .fit import EM, HIGH, MM, Fit

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.abspath(os.path.join(HERE, '..', 'fonts'))
WORKING = 'Working copy. The coloured words and their numbers belong to the Excel sheet'
BASMALA = 'بِسۡمِ ٱللَّهِ ٱلرَّحۡمَٰنِ ٱلرَّحِيمِ'  # in the letters of the Quran font
esc = lambda t: html.escape(t, quote=False)


class Pdf:
    def __init__(self, book, quran, names, questions=None):
        """questions: {id of a block: [(number, level, words)]}. With it the PDF is a preliminary one: the words are coloured and numbered"""
        self.b, self.q, self.names = book, quran, names
        c = book.cfg
        self.ask = questions or {}
        self.page_of = {}
        self.M = c['design'].get('colour', '#A8258F')
        self.notes = {str(n.serial): n for n in book.notes}  # by the number that Book.linked puts in place of a mark
        self.drawn = {}
        self.css = self.style()
        self.fit = Fit(book)

    def sized(self, font, title, room, sizes, most=2, more=0):
        """the style for a title: a size at which it fits, and a width at which its lines are about equally long.
        more: mm that stand in the title besides its words"""
        size, n, width = self.fit.choose(font, title, room - more, sizes, most)
        return f'font-size:{size:g}pt' + (f';width:{width + more:.1f}mm' if n > 1 else '')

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

        # a mark that was never tied to a footnote (in a contents line, or one whose footnote is missing) is not printed
        return re.sub(r'\{\{fn:\w+\}\}', '', NOTE_MARK.sub(fn, t))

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
        return {k: self.b.linked(b, k, v) for k, v in out.items()}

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

    def arabic(self, kind, title, room, sizes, most=2):
        """an Arabic heading. The box that comes out ends exactly where its ink ends"""
        X = self.fit.arabic(title, room, sizes, most)
        em = X.size * MM
        lead = X.lead / em
        base = self.fit.base + (lead - HIGH / EM) / 2
        rows = ''.join(f'<div>{x}</div>' for x in X.rows)
        return (
            f'<div class="{kind} rows" lang="ar" style="font-size:{X.size:g}pt;line-height:{lead:.3f}">'
            f'<div style="margin:{X.up / em - base:.3f}em 0 {X.down / em - lead + base:.3f}em">{rows}</div></div>'
        )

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
            asked = 5 * len(self.ask.get(b.id, []))  # room for the numbers of the questions
            h1 = self.sized('Gen', b.en, 106, (16.5, 15.5, 14.5, 13.5), 3, asked)
            star = f'<img class="ru" src="{self.art("rule")}">'
            if b.plain:
                ar = self.arabic('cha', a, 118, (28, 25, 22, 19))
                return f'<header class="ch plain"{i}>{ar}{star}<h1 style="{h1}">{E}</h1></header>'
            ar = self.arabic('cha', a, 104, (24, 22, 20, 18, 16.5))
            return (
                f'<header class="ch"{i}><img class="cr" src="{self.art("crest")}"><div class="fx">'
                f'{ar}{star}<h1 style="{h1}">{E}</h1>'
                + (f'<div class="chs">{S}</div>' if b.sub else '')
                + f'</div><img class="dr" src="{self.art("drop")}"></header>'
            )
        if t == 'section':
            ar = self.arabic('sa', a, 98, (18, 17, 16))
            h2 = self.sized('Gen', b.en, 98, (13.6, 13, 12.4), 3, 5 * len(self.ask.get(b.id, [])))
            bud = f'src="{self.art("side")}"'
            return (
                f'<div class="sec"{i}><img class="bu l" {bud}><img class="bu r" {bud}>'
                f'{ar}<h2 style="{h2}">{E}</h2></div>'
            )
        if t == 'item':
            asked = 5 * len(self.ask.get(b.id, []))
            star = f'src="{self.art("mark")}"'
            wide = [self.fit.lines(*x, 10**6)[1] * size for x, size in ((('Sch', a), 16.5), (('Gen', b.en), 12.6))]
            if sum(wide) + 28 + asked > 126:  # one below the other
                h3 = self.sized('Gen', b.en, 120, (12.6,), 9, asked)
                return (
                    f'<div class="it st"{i}>{self.arabic("ia", a, 126, (16.5,), 9)}<div class="un"><img class="mk" {star}></div>'
                    f'<h3 style="{h3}">{E}</h3></div>'
                )
            return (
                f'<div class="it"{i}><img class="mk" {star}><h3>{E}</h3><div class="ln"></div>'
                f'<span class="ia" lang="ar">{a}</span><img class="mk" {star}></div>'
            )
        if t == 'ornament':
            return f'<div class="end"><img src="{self.art("end")}"></div>'
        if t == 'date':
            return f'<p class="date">{E}</p>'
        return ''

    def auto(self, a):
        h = [self.q.find(p.strip()) for p in a.split('*')]
        if any(len(x) != 1 for x in h):
            raise SystemExit(f'which verse is this? add a q: line to the block: {a[:60]}')
        return f'{h[0][0][0]}:{h[0][0][1]}' + (f'-{h[-1][0][1]}' if len(h) > 1 else '')

    # ---- pages
    def entry(self, level, title):
        """a line of the contents list. If its last line is full, the last words go on to the next one with the dots"""
        size, room = (11.4, 126) if level == 0 else (10.1 * 0.94, 126 - 5 * level)  # the bold type is a little wider
        W, at = title.split(), 0
        gap = 0.25 * MM * size
        for w in W:
            wide = self.fit.lines('Gen', w, 10**6)[1] * size
            at = wide if at + gap + wide > room else at + gap + wide
        if at > room - 13 and len(W) > 3:
            title = ' '.join(W[:-2]) + '\ue003' + ' '.join(W[-2:])
        return self.en(title).replace('\ue003', '<br>')

    def contents(self):
        rows = contents(self.b)
        if not rows:
            return ''
        self.fit.learn([('Gen', e) for _, e, _ in rows])
        L = ''.join(f'<a class="l{l}" href="#b{i}">{self.entry(l, e)}</a>' for l, e, i in rows)
        c = self.b.cfg.get('contents', {})
        return f'<section class="c"><div class="sn">{esc(c.get("en", "Contents"))}</div><header class="ch plain" style="margin:4mm 0 5mm">{self.arabic("cha", c.get("ar", "الْفِهْرِس"), 118, (24, 21, 18))}<h1 style="margin-top:3mm">{esc(c.get("en", "Contents"))}</h1></header><div class="toc">{L}</div></section>'

    def art(self, name):
        """an ornament as the address of a picture. Each is drawn once"""
        if name not in self.drawn:
            self.drawn[name] = O.uri(getattr(O, name)(self.M))
        return self.drawn[name]

    def style(self):
        """page.css with the colours, the pictures and the fonts"""
        css = open(os.path.join(HERE, 'page.css'), encoding='utf-8').read()
        for k, v in {
            '@M@': self.M,
            '@K@': O.K,
            '@BOX@': self.art('box'),
            '@TILE@': self.art('tile'),
            '@CUT@': f'{O.BAND * 10:g}',
            '@PALE@': O.pale(self.M, 0.05),
            '@SOFT@': O.pale(self.M, 0.5),
            '@FONTS@': 'file://' + os.path.abspath(os.path.join(HERE, '..', 'fonts')),
        }.items():
            css = css.replace(k, v)
        return css

    def title_page(self):
        """the front page, which is a picture (cover.py), and behind it the page with the basmala and the edition. Where
        it cannot be drawn, the plain title page of the earlier versions takes its place"""
        c = self.b.cfg
        T, P = c['title'], c['people']
        try:
            front = cover.front_page(c, WORKING if self.ask else c['edition'].get('state', ''), FONTS, self.b.dir)
        except Exception:  # no HarfBuzz library here, or a font file of the book that cannot be read
            return self.plain_title_page()
        # the same words as text that cannot be seen, so that the name of the book can be found and copied
        said = ' '.join(esc(x) for x in (strip(T.get('ar_1', '')), strip(T.get('ar_2', '')), T['en'], P['author']) if x)
        art = base64.b64encode(front).decode()
        return f'''<div class="cover"><img src="data:image/jpeg;base64,{art}"><div class="said">{said}</div></div>
<div class="front"><div class="bas" lang="ar">{BASMALA}</div><div class="imp">{'<br>'.join(esc(x) for x in c['edition'].get('source', []))}</div></div>'''

    def plain_title_page(self):
        """the titles stand one below the other with free space between their ink. A long title gets smaller type"""
        c, fit, room = self.b.cfg, self.fit, 106
        T, P = c['title'], c['people']
        note = T.get('note', [])
        first, last = 15, 131  # below the ornament and above the author

        def used(one, two, size, n):  # without the free space over, between and under the titles
            second = fit.apart(one.rows[-1], one.size, two.rows[0], two.size) if two.rows else one.down
            return (
                one.tall
                - one.down
                + second
                + (two.tall - two.up if two.rows else 0)
                + n * size * 1.25 * MM
                + 5 * len(note)
            )

        free = [7, 4.5, 7, 5 if note else 0]
        one, two, title, s3, n3, w3 = fit.cover(c, room, lambda *x: used(*x) + sum(free) <= last - first)
        more = min(1.5, max(1, (last - first - 16 - used(one, two, s3, n3)) / sum(free)))
        free = [x * more for x in free]

        def put(X, y, look=''):
            """the lines of a title, the first with its baseline at y"""
            top = lambda k: y + k * X.lead - (self.fit.base - (HIGH / EM - 1) / 2) * X.size * MM
            return ''.join(
                f'<div class="A" lang="ar" style="top:{top(k):.2f}mm;font-size:{X.size:g}pt{look}">{x}</div>'
                for k, x in enumerate(X.rows)
            )

        y = first + free[0] + one.up
        titles = put(one, y)
        y += one.lead * (len(one.rows) - 1)
        if two.rows:
            y += fit.apart(one.rows[-1], one.size, two.rows[0], two.size) + free[1]
            titles += put(two, y, f';color:{self.M}')
            y += two.lead * (len(two.rows) - 1)
        y3 = (
            y + (two if two.rows else one).down + free[2] - 0.12 * s3 * MM
        )  # the English letters begin lower than their line
        y4 = y3 + n3 * s3 * 1.25 * MM + free[3]
        low = y4 + 5 * len(note)
        star = (
            f'<img class="ru" style="top:{(low + 135) / 2 - 2.2:.1f}mm" src="{self.art("rule")}">' if low < 122 else ''
        )
        pad = f';padding:0 {max(0, room - w3) / 2:.1f}mm;box-sizing:border-box' if w3 else ''

        author = fit.arabic(P['author_ar'], room, (24, 21, 18, 16), 1)
        by = 146 + author.up
        y5 = max(159, by + author.lead * (len(author.rows) - 1) + author.down + 2.5)
        en_by = fit.choose('Gen', P['author'], room, (14.5, 13, 12), 1)[0]
        state = WORKING if self.ask else c['edition'].get('state', '')

        # the name on the side ornament: one line, or two smaller ones, or its beginning
        tries = [(x, 1, 15) for x in (29, 26, 23, 20, 18, 16)] + [(x, 2, 14.5) for x in (14.5, 13, 12, 11, 10)]
        for size, most, high in tries:
            side = fit.arabic(T['ar_1'], 57, (size,), 9)
            if len(side.rows) <= most and side.tall <= high and side.width <= 58:
                break
        else:
            side = fit.arabic(fit.short('Sch', T['ar_1'], 16, 58), 58, (16, 14), 1)
        side = put(side, (19 - side.tall) / 2 + side.up)
        return f'''<div class="front"><img class="band" src="{self.art('band')}"><div class="vline"></div><div class="vt">{side}</div><div class="tp"><img class="hp" src="{self.art('headpiece')}">{star}
{titles}
<div style="top:{y3:.1f}mm;font-size:{s3}pt;font-weight:bold;line-height:1.25{pad}">{'<br>'.join(esc(x) for x in title)}</div><div style="top:{y4:.1f}mm;font-size:12pt">{'<br>'.join(self.en(x) for x in note)}</div>
<div class="A" lang="ar" style="top:136mm;font-size:15pt;font-weight:normal">تَأْلِيفُ</div>{put(author, by)}<div style="top:{y5:.1f}mm;font-size:{en_by:g}pt;font-weight:bold">{esc(P['author'])}</div>
<div style="top:196mm;font-size:11.5pt">{esc(state)}</div></div></div>
<div class="front"><div class="bas" lang="ar">{BASMALA}</div><div class="imp">{'<br>'.join(esc(x) for x in c['edition'].get('source', []))}</div></div>'''

    def html(self):
        c = self.b.cfg
        T, P = c['title'], c['people']
        head = lambda t: self.fit.short('Gen', t, 9.6, 103)  # beside the page number
        css = self.css.replace('@TITLE@', head(T['en']).replace('\\', '').replace('"', '\\"'))
        hd = lambda s: (
            f'<div class="hd{s}"><div class="t"></div><div class="rl"></div><div class="nb"><div class="ni"></div></div></div>'
        )
        front = self.title_page()
        body = ''.join(
            f'<section class="c{"" if k else " first"}">{"" if k else hd("L") + hd("R")}<div class="sn">{esc(head(x.header))}</div>'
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
