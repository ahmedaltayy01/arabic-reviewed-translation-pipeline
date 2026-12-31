"""The Word file of the finished book. It can also carry the questions as comments (levels), which the engine does not use now."""

import io
import os
import re
import uuid
import zipfile

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH as A
from docx.enum.text import WD_LINE_SPACING as LS
from docx.oxml import OxmlElement as OE
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Mm, Pt, RGBColor

from . import cover
from . import ornament as O
from .arabic import strip
from .book import NOTE_MARK, clean
from .fit import Fit
from .pdf import contents

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, '..', 'fonts')
EN, AR, QF = 'Gentium Book Plus', 'Scheherazade New', 'KFGQPC Uthmanic Script HAFS'
W = 126
PT = 0.352778  # a point in mm
TALL = 1.62  # the least height of an Arabic line for each point of size
OVER = 0.8  # share of a line with a fixed height that lies over the baseline, in Word as in LibreOffice


def dxa(mm):
    return round(mm * 56.693)


class Word:
    def __init__(self, book, quran, names, levels='RAB', pages=None):
        self.b, self.q, self.names, self.levels, self.pages = book, quran, names, levels, pages or {}
        self.M = book.cfg['design'].get('colour', '#A8258F').lstrip('#')
        self.K = '1A1A1A'
        self.notes = {str(n.serial): n for n in book.notes}  # by the number that Book.linked puts in place of a mark
        self.used_notes = []
        self.bm = 0
        self.ncom = 0
        self.lost = []
        self.C = '#' + self.M  # as the drawings want it
        self.fit = Fit(book)

    # ---------------------------------------------------------------- runs
    def run(self, p, text, font=EN, size=11.5, bold=False, italic=False, color=None, rtl=False):
        r = p.add_run(text)
        rp = r._r.get_or_add_rPr()
        f = OE('w:rFonts')
        for k in ('ascii', 'hAnsi', 'cs'):
            f.set(qn('w:' + k), font)
        rp.insert(0, f)

        def add(tag, **a):
            e = OE('w:' + tag)
            for k, v in a.items():
                e.set(qn('w:' + k), str(v))
            rp.append(e)

        if bold:
            add('b')
            add('bCs')
        if italic:
            add('i')
        if color:
            add('color', val=color)
        add('sz', val=round(size * 2))
        add('szCs', val=round(size * 2))
        if rtl:
            add('rtl')
        return r

    def segs(self, t, **base):
        """English with marks -> [(text, format)]"""
        out = []
        st = dict(base)
        for tok in re.split(r'(\*\*|\^\^|\*|\[\[.*?\]\]|\{\{fn:\w+\}\}|' + NOTE_MARK.pattern.replace('(', '').replace(')', '') + r'|\s?ﷺ)', t):
            if not tok:
                continue
            if tok == '**':
                st['bold'] = not st.get('bold') if not base.get('bold') else True
            elif tok == '^^':
                on = st.get('color') == self.M and not base.get('color')
                st['bold'] = base.get('bold', False) if on else True
                st['color'] = base.get('color') if on else self.M
            elif tok == '*':
                st['italic'] = not st.get('italic', False)
            elif tok.startswith('[['):
                out.append(('[' + tok[2:-2].replace('-', '\u2011').replace(' ', '\u00a0') + ']', {'size': 9}))
            elif NOTE_MARK.fullmatch(tok):
                out.append((tok[1:-1], {'fn': 1}))
            elif tok.startswith('{{fn:'):
                continue  # a mark that is not tied to a footnote
            elif 'ﷺ' in tok:
                out.append((' ﷺ', {'font': AR, 'size': 14}))
            else:
                out.append((tok, dict(st)))
        return out

    def en(self, p, t, flags=(), **base):
        S = self.segs(t, **base)
        plain = ''.join('' if 'fn' in f else x for x, f in S)
        cuts = set()
        anchors = []
        for fl in flags:
            u = clean(fl.used)
            i = plain.find(u)
            if i < 0:
                i = re.sub(r'\s+ﷺ', ' ﷺ', plain).find(re.sub(r'\s+ﷺ', ' ﷺ', u))
            if i < 0:
                self.lost.append((fl.used, plain[:60]))
                continue
            anchors.append((i, i + len(u), fl))
            cuts |= {i, i + len(u)}
        runs = []
        pos = 0
        for x, f in S:
            if 'fn' in f:
                r = p.add_run()
                rp = r._r.get_or_add_rPr()
                v = OE('w:vertAlign')
                v.set(qn('w:val'), 'superscript')
                rp.append(v)
                self.used_notes.append(x)
                e = OE('w:footnoteReference')
                e.set(qn('w:id'), str(len(self.used_notes)))
                r._r.append(e)
                continue
            c = sorted(k - pos for k in cuts if pos < k < pos + len(x))
            a = 0
            for k in c + [len(x)]:
                runs.append((pos + a, pos + k, self.run(p, x[a:k], **f)))
                a = k
            pos += len(x)
        for i, j, fl in anchors:
            rs = [r for a, b, r in runs if a >= i and b <= j]
            if rs:
                self.comment(rs, fl)
        return p

    def comment(self, rs, fl):
        c = self.doc.add_comment(runs=[rs[0], rs[-1]], text='', author='Translator', initials='TR')
        self.ncom += 1
        lab = {'R': 'Hard to read.', 'A': 'Please decide.', 'B': 'A second look.', 'C': 'For the record.', 'D': 'Decided.'}[fl.level]
        L = (
            [f'{lab} {fl.ask}' if fl.ask else lab, f'Arabic: {fl.ar}', f'Used here: {clean(fl.used)}']
            + ([f'Or: {clean(fl.alt.split("=>")[0])}'] if fl.alt else [])
            + ([f'Evidence: {fl.why}'] if fl.why else [])
        )
        for k, line in enumerate(L):
            p = c.paragraphs[0] if k == 0 else c.add_paragraph()
            for part in re.split(r'([\u0600-\u06FF][\u0600-\u06FF\s]*[\u0600-\u06FF])', line):
                if part:
                    self.run(
                        p,
                        part,
                        AR if re.search('[\u0600-\u06ff]', part) else EN,
                        12 if re.search('[\u0600-\u06ff]', part) else 10,
                        bold=k == 0,
                        rtl=bool(re.search('[\u0600-\u06ff]', part)),
                    )

    def verse(self, p, ref, typed, size):
        self.run(p, '﴿', AR, size, rtl=True)
        self.run(p, re.sub(r' (?=[٠-٩]+$)', '\u00a0', self.q.uthmani(ref, typed)), QF, size, rtl=True)
        self.run(p, '﴾', AR, size, rtl=True)

    def ar(self, p, t, size=15.5, bold=False, color=None):
        for part in re.split(r'(﴿[^﴾]*﴾)', t):
            m = re.match(r'﴿(?:([\d:\-]+)\|)?([^﴾]*)﴾', part)
            if m:
                ref = m[1]
                if not ref:
                    h = self.q.find(m[2])
                    ref = f'{h[0][0]}:{h[0][1]}'
                self.verse(p, ref, m[2], size + 0.5)
            elif part:
                self.run(p, part, AR, size, bold=bold, color=color, rtl=True)

    # ---------------------------------------------------------------- paragraphs
    def p(
        self,
        align=A.JUSTIFY,
        before=0,
        after=0,
        line=None,
        exact=True,
        first=0,
        ind=0,
        keep=False,
        bidi=False,
        style=None,
    ):
        q = (self.box or self.doc).add_paragraph(style=style)
        f = q.paragraph_format
        f.alignment = align
        f.space_before = Pt(before)
        f.space_after = Pt(after)
        f.widow_control = True
        if line:
            f.line_spacing_rule = LS.EXACTLY if exact else LS.MULTIPLE
            f.line_spacing = Pt(line) if exact else line
        if first:
            f.first_line_indent = Mm(first)
        if ind:
            f.left_indent = f.right_indent = Mm(ind)
        if keep:
            f.keep_with_next = True
        if bidi:
            q._p.get_or_add_pPr().insert_element_before(
                OE('w:bidi'),
                'w:adjustRightInd',
                'w:snapToGrid',
                'w:spacing',
                'w:ind',
                'w:contextualSpacing',
                'w:mirrorIndents',
                'w:suppressOverlap',
                'w:jc',
                'w:textDirection',
                'w:textAlignment',
                'w:outlineLvl',
                'w:divId',
                'w:rPr',
                'w:sectPr',
            )
        return q

    def border(self, p, sides, style='single', size=24, color=None, space=5):
        b = OE('w:pBdr')
        for s in ('top', 'left', 'bottom', 'right'):
            if s in sides:
                e = OE('w:' + s)
                for k, v in (('val', style), ('sz', size), ('space', space), ('color', color or self.K)):
                    e.set(qn('w:' + k), str(v))
                b.append(e)
        p._p.get_or_add_pPr().insert_element_before(
            b,
            'w:shd',
            'w:tabs',
            'w:suppressAutoHyphens',
            'w:kinsoku',
            'w:wordWrap',
            'w:overflowPunct',
            'w:topLinePunct',
            'w:autoSpaceDE',
            'w:autoSpaceDN',
            'w:bidi',
            'w:adjustRightInd',
            'w:snapToGrid',
            'w:spacing',
            'w:ind',
            'w:contextualSpacing',
            'w:mirrorIndents',
            'w:suppressOverlap',
            'w:jc',
            'w:outlineLvl',
            'w:rPr',
        )

    def mark(self, p, name):
        self.bm += 1
        s = OE('w:bookmarkStart')
        s.set(qn('w:id'), str(self.bm))
        s.set(qn('w:name'), name)
        e = OE('w:bookmarkEnd')
        e.set(qn('w:id'), str(self.bm))
        ppr = p._p.pPr
        ppr.addnext(s) if ppr is not None else p._p.insert(0, s)
        s.addnext(e)

    def layout(self, b):
        """how a chapter or section heading is set: the sizes, and the height of its artwork. Every line has a fixed height
        and a width in which it breaks as measured, so that the picture behind it fits"""
        sizes = (24, 22, 20, 18, 16.5), (16.5, 15.5, 14.5, 13.5)
        room, gap, foot = 104, 17, 8  # gap: the line with the star; foot: under the text
        if b.type == 'section':
            sizes, room, gap, foot = ((18, 17, 16), (13.5, 13, 12.5)), 98, 1, 9
        ar = self.fit.arabic(b.printed, room, sizes[0])
        line, spill = self.heights(ar)
        gap = max(gap, 2 * (spill + 9)) if b.type == 'chapter' else spill + 3
        en, en_n, en_w = self.fit.choose('Gen', b.en, room, sizes[1], 3)
        sub = 17 * self.fit.lines('Gen', b.sub, room / 12)[0] if b.type == 'chapter' and b.sub else 0
        star = 3 + len(ar.rows) * line + gap / 2
        tall = star + gap / 2 + en_n * en * 1.3 + sub + foot
        side = lambda wide: max(6, (W - wide - 3) / 2)
        L = {'ar': (ar, line, side(ar.width)), 'en': (en, side(en_w)), 'gap': gap, 'foot': foot}
        if b.type == 'section':
            return L | {'art': O.plate(self.C, round(tall * PT, 2))}
        return L | {'art': O.frame(self.C, round(tall * PT, 2), round(star * PT, 2))}

    def heights(self, X):
        """the height of a line of this Arabic title in points, so that no sign touches the next line or is cut off, and how
        far the ink reaches out of the last line"""
        line = max(TALL * X.size, X.lead / PT, X.up / PT / OVER)
        return line, max(0, X.down / PT - (1 - OVER) * line)

    def title(self, X, line, before, after=0, ind=0, keep=True, color=None):
        """a paragraph with the lines of an Arabic title"""
        q = self.p(A.CENTER, before, after, line, ind=ind, keep=keep, bidi=True)
        for k, row in enumerate(X.rows):
            if k:
                q.add_run().add_break()
            self.ar(q, row, X.size, True, color)
        return q

    def draw(self):
        """all pictures of the book, made in one go"""
        heads = [b for b in self.b.blocks() if b.type == 'section' or b.type == 'chapter' and not b.plain]
        self.set = {b.id: self.layout(b) for b in heads}
        self.arts = {name: getattr(O, name)(self.C) for name in ('end', 'headpiece', 'rule')}
        wanted = sorted({*self.arts.values(), *(x['art'] for x in self.set.values())})
        self.png = dict(zip(wanted, O.pictures(wanted)))
        try:  # the front page is the same picture as in the PDF
            c = self.b.cfg
            png = O.pictures([cover.front_page(c, c['edition'].get('state', ''), FONTS, self.b.dir)], 220)[0]
            from PIL import Image

            small = io.BytesIO()  # as a photograph it is a sixth of the size, and the fine lines stay clean
            Image.open(io.BytesIO(png)).convert('RGB').save(small, 'JPEG', quality=91, optimize=True)
            self.front = small.getvalue()
        except Exception:  # the letters cannot be drawn as outlines here: the plain title page
            self.front = None

    def pic(self, name, w, before=0, after=0, keep=False):
        q = self.p(A.CENTER, before, after, keep=keep)
        q.add_run().add_picture(io.BytesIO(self.png[self.arts[name]]), width=Mm(w))
        return q

    def behind(self, p, art, down=0):
        """puts a picture as wide as the text behind it. down: points from the top of the paragraph"""
        shape = p.add_run().add_picture(io.BytesIO(self.png[art]), width=Mm(W))._inline
        size, frame, graphic = shape.extent, shape.docPr, shape.graphic
        anchor = parse_xml(
            f'<wp:anchor {nsdecls("wp", "a")} distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="2" '
            'behindDoc="1" locked="0" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/>'
            '<wp:positionH relativeFrom="column"><wp:posOffset>0</wp:posOffset></wp:positionH>'
            f'<wp:positionV relativeFrom="paragraph"><wp:posOffset>{int(Pt(down))}</wp:posOffset></wp:positionV>'
            f'<wp:extent cx="{size.cx}" cy="{size.cy}"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapNone/>'
            '<wp:cNvGraphicFramePr/></wp:anchor>'
        )
        anchor.insert(-1, frame)
        anchor.append(graphic)
        shape.getparent().replace(shape, anchor)

    # ---------------------------------------------------------------- blocks
    def block(self, b):
        a = b.printed
        t = b.type
        e, who, sub = (self.b.linked(b, k) for k in ('en', 'who', 'sub'))
        fl = [x for x in b.flags if x.level in self.levels]
        first = None

        def arab(center=False, bold=False, before=3, ind=0, after=1.5, line=28.5):
            q = self.p(A.CENTER if center else A.LEFT, before, after, line, ind=ind, keep=True, bidi=True)
            return q

        def eng(center=False, ind=0, after=8, **k):
            q = self.p(A.CENTER if center else A.JUSTIFY, 0, after, 16.6, ind=ind)
            self.en(q, e, fl, **k)
            return q

        if t == 'body':
            first = self.p(first=7, after=5.5, line=16.6, keep=b.en.rstrip().endswith(':'))
            self.en(first, e, fl)
        elif t == 'ayah':
            ref = b.q or self.auto(a)
            first = arab(True, before=4.5, line=30)
            self.verse(first, ref, a, 16)
            q = eng(True, 4)
            self.run(
                q,
                ' [' + self.q.label(ref, self.names).replace('-', '\u2011').replace(' ', '\u00a0') + ']',
                size=9,
            )
        elif t == 'matn':
            first = self.p(A.LEFT, 3, 1.5, keep=True)
            if b.who:
                self.run(first, '● ', size=8, color=self.M)
                self.en(first, who, [x for x in fl if clean(x.used) in clean(b.who)], bold=True)
                fl = [x for x in fl if clean(x.used) not in clean(b.who)]
            q = arab()
            self.ar(q, a, bold=True)
            eng(bold=True)
        elif t == 'hadith':
            first = arab(True)
            self.ar(first, a, bold=True)
            eng(True, 4)
        elif t == 'saying':
            c = len(strip(a)) < 75
            first = arab(c, ind=6)
            self.ar(first, a)
            eng(c, 6)
        elif t == 'chapter':
            if b.plain:
                ar = self.fit.arabic(a, 122, (27, 24, 21, 18))
                line, spill = self.heights(ar)
                first = self.title(ar, line, 45, spill + 4, color=self.M)
                q = self.p(A.CENTER, 0, 21, keep=True, style='Heading 1')
                self.en(q, e, fl, size=16.5, bold=True, color=self.M)
            else:
                X = self.set[b.id]
                first = self.p(line=(O.CREST + O.BAND) / PT + 3, keep=True)
                self.behind(first, X['art'])
                ar, line, side = X['ar']
                self.title(ar, line, 0, ind=side, color=self.M)
                size, side = X['en']
                foot = X['foot'] + (O.BAND + O.DROP) / PT + 5
                q = self.p(A.CENTER, X['gap'], 0 if b.sub else foot, size * 1.3, ind=side, keep=True, style='Heading 1')
                self.en(q, e, [] if b.sub else fl, size=size, bold=True, color=self.K)
                if b.sub:
                    q = self.p(A.CENTER, 0, foot, 17, ind=11, keep=True)
                    self.en(q, sub, [x for x in fl if clean(x.used) in clean(b.sub)], size=12, italic=True)
        elif t == 'section':
            X = self.set[b.id]
            first = self.p(line=15, keep=True)
            self.behind(first, X['art'], 12)
            ar, line, side = X['ar']
            self.title(ar, line, 0, ind=side, color=self.M)
            size, side = X['en']
            q = self.p(A.CENTER, X['gap'], X['foot'] + 11, size * 1.3, ind=side, keep=True, style='Heading 2')
            self.en(q, e, fl, size=size, bold=True, color=self.K)
        elif t == 'item':
            first = self.p(A.LEFT, 11, 0, 1, False, keep=True, bidi=True)
            self.border(first, ('bottom',), 'single', 3, O.pale(self.C, 0.5).lstrip('#').upper(), 3)
            self.ar(first, a, 16.5, True, self.M)
            q = self.p(A.LEFT, 4, 4, keep=True, style='Heading 3')
            self.en(q, e, fl, size=12.5, bold=True, color=self.M)
        elif t == 'ornament':
            self.pic('end', 44, 15)
        elif t == 'date':
            q = self.p(A.RIGHT, 14)
            self.en(q, e)
        if first is not None and b.id in self.targets:
            self.mark(first, 'b' + b.id.replace('.', '_'))

    def auto(self, a):
        h = [self.q.find(x.strip()) for x in a.split('*')]
        return f'{h[0][0][0]}:{h[0][0][1]}' + (f'-{h[-1][0][1]}' if len(h) > 1 else '')

    # ---------------------------------------------------------------- pages
    def header(self, sec, title, odd):
        h = sec.header if odd else sec.even_page_header
        h.is_linked_to_previous = False
        n, e = 12.5, 5
        w = W - n - e
        widths = [w, n, e] if odd else [e, n, w]
        t = h.add_table(2, 3, Mm(W))
        t.autofit = False
        tp = t._tbl.tblPr
        for x in tp.findall(qn('w:tblStyle')):
            tp.remove(x)
        look = tp.find(qn('w:tblLook'))
        put = look.addprevious if look is not None else tp.append
        put(
            parse_xml(
                f'<w:tblCellMar {nsdecls("w")}><w:left w:w="0" w:type="dxa"/><w:right w:w="0" w:type="dxa"/></w:tblCellMar>'
            )
        )
        for r, ht in zip(t.rows, (250, 150)):
            trp = r._tr.get_or_add_trPr()
            x = OE('w:trHeight')
            x.set(qn('w:val'), str(ht))
            x.set(qn('w:hRule'), 'exact')
            trp.append(x)
        for j, wd in enumerate(widths):
            t.columns[j].width = Mm(wd)
            for i in (0, 1):
                c = t.cell(i, j)
                c.width = Mm(wd)
                tc = c._tc.get_or_add_tcPr()
                box = j == 1
                if box:
                    v = OE('w:vMerge')
                    v.set(qn('w:val'), 'restart' if i == 0 else 'continue')
                    tc.append(v)
                bd = OE('w:tcBorders')
                for s in ('top', 'left', 'bottom', 'right'):
                    if box or (s == 'bottom' and i == 0):
                        z = OE('w:' + s)
                        for k, val in (('val', 'double'), ('sz', 4), ('space', 0), ('color', self.M)):
                            z.set(qn('w:' + k), str(val))
                        bd.append(z)
                if len(bd):
                    tc.append(bd)
                va = OE('w:vAlign')
                va.set(qn('w:val'), 'center' if box else 'bottom')
                tc.append(va)
                p = c.paragraphs[0]
                f = p.paragraph_format
                f.space_before = f.space_after = Pt(0)
                f.line_spacing_rule = LS.EXACTLY
                f.line_spacing = Pt(11)
                if box and i == 0:
                    p.alignment = A.CENTER
                    r = self.run(p, '', size=10, bold=True, color=self.M)
                    for ty, tx in (('begin', None), (None, 'PAGE'), ('end', None)):
                        if ty:
                            x = OE('w:fldChar')
                            x.set(qn('w:fldCharType'), ty)
                        else:
                            x = OE('w:instrText')
                            x.text = tx
                        r._r.append(x)
                elif not box and i == 0 and wd == w:
                    p.alignment = A.LEFT if odd else A.RIGHT
                    self.en(p, self.fit.short('Gen', title, 9.5, w - 4), size=9.5, bold=True, color=self.M)
        h.paragraphs[0]._p.getparent().remove(h.paragraphs[0]._p)
        q = h.add_paragraph()
        q.paragraph_format.space_after = Pt(0)
        q.paragraph_format.line_spacing = Pt(4)

    def section(self, title, first=False):
        s = self.doc.add_section(WD_SECTION.ODD_PAGE if first else WD_SECTION.NEW_PAGE)
        self.header(s, title, True)
        self.header(s, clean(self.b.cfg['title']['en']), False)
        return s

    def whole_page(self, png, says):
        """a picture that fills the page, behind the text. says: what it shows, for someone who cannot see it"""
        p = self.p(A.CENTER, 0, 0)
        shape = p.add_run().add_picture(io.BytesIO(png), width=Mm(170), height=Mm(240))._inline
        frame, graphic = shape.docPr, shape.graphic
        frame.set('descr', says)
        anchor = parse_xml(
            f'<wp:anchor {nsdecls("wp", "a")} distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="1" '
            'behindDoc="1" locked="0" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/>'
            '<wp:positionH relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionH>'
            '<wp:positionV relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionV>'
            f'<wp:extent cx="{int(Mm(170))}" cy="{int(Mm(240))}"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapNone/>'
            '<wp:cNvGraphicFramePr/></wp:anchor>'
        )
        anchor.insert(-1, frame)
        anchor.append(graphic)
        shape.getparent().replace(shape, anchor)
        return p

    def cover(self):
        c = self.b.cfg
        T, P, E = c['title'], c['people'], c['edition']
        if self.front:
            says = ', '.join(x for x in (strip(T.get('ar_1', '') + ' ' + T.get('ar_2', '')).strip(), T['en'], P['author']) if x)
            self.whole_page(self.front, says)
            if E.get('source'):  # the edition has the next page to itself, as in the PDF
                p = self.p(A.CENTER, 0, 0)
                p.paragraph_format.page_break_before = True
                p.paragraph_format.space_before = Pt(430)
                for k, x in enumerate(E['source']):
                    q = p if k == 0 else self.p(A.CENTER, 0, 0, 14)
                    self.en(q, x, size=9.5)
            return

        def L(t, size, line, after=0, before=0, bold=False, color=None, arabic=False, wide=0):
            q = self.p(A.CENTER, before, after, line, bidi=arabic, ind=max(0, (W - wide - 3) / 2) if wide else 0)
            self.ar(q, t, size, bold, color) if arabic else self.en(q, t, size=size, bold=bold, color=color)

        # a longer title gets smaller type, so that everything still has its place on one page of 541 points
        others = 330 + 14 * len(E.get('source', [])) + 18 * len(T.get('note', []))

        def between(one, two):  # the space before the second title
            need = self.fit.apart(one.rows[-1], one.size, two.rows[0], two.size) / PT + 5
            return max(0, need - (1 - OVER) * self.heights(one)[0] - OVER * self.heights(two)[0])

        def fits(one, two, size, n):
            tall = sum(len(x.rows) * self.heights(x)[0] for x in (one, two)) + n * size * 1.35
            return others + tall + (between(one, two) if two.rows else 0) <= 541

        one, two, title, s3, n3, w3 = self.fit.cover(c, W - 4, fits)
        self.pic('headpiece', 106)
        self.title(one, self.heights(one)[0], 10)
        if two.rows:
            self.title(two, self.heights(two)[0], between(one, two), color=self.M)
        for k, x in enumerate(title):
            L(x, s3, s3 * 1.35, before=0 if k else 10 + self.heights(two if two.rows else one)[1], bold=True, wide=w3)
        for k, x in enumerate(T.get('note', [])):
            L(x, 12, 18, before=14 if k == 0 else 0)
        self.pic('rule', 64, 14)
        L('تَأْلِيفُ', 15, 26, before=10, arabic=True)
        by = self.fit.arabic(P['author_ar'], W - 4, (24, 21, 18, 16), 1)
        self.title(by, max(1.75 * by.size, self.heights(by)[0]), 0)
        L(P['author'], 14.5, 22, bold=True)
        L(E.get('state', ''), 11.5, 17, before=32)
        for x in E.get('source', []):
            L(x, 9.5, 14)

    def toc(self):
        c = self.b.cfg.get('contents', {})
        q = self.p(A.CENTER, 0, 0, bidi=True, keep=True)
        self.ar(q, c.get('ar', 'الْفِهْرِس'), 27, True, self.M)
        q = self.p(A.CENTER, 0, 10, keep=True, style='Heading 1')
        self.run(q, c.get('en', 'Contents'), size=16.5, bold=True, color=self.M)
        for l, e, i in self.rows:
            q = self.p(A.LEFT, 6 if l == 0 else 0, 1.5, 15)
            f = q.paragraph_format
            f.left_indent = Mm(5 * l + 4)
            f.first_line_indent = Mm(-4)
            f.right_indent = Mm(9)
            if l == 0:
                f.keep_with_next = True
            tabs = OE('w:tabs')
            tb = OE('w:tab')
            for k, v in (('val', 'right'), ('leader', 'dot'), ('pos', dxa(W))):
                tb.set(qn('w:' + k), str(v))
            tabs.append(tb)
            q._p.pPr.insert_element_before(
                tabs,
                'w:suppressAutoHyphens',
                'w:bidi',
                'w:adjustRightInd',
                'w:snapToGrid',
                'w:spacing',
                'w:ind',
                'w:contextualSpacing',
                'w:mirrorIndents',
                'w:jc',
                'w:outlineLvl',
                'w:rPr',
            )
            st = dict(size=11.5 if l == 0 else 10.5, bold=l == 0, color=self.M if l == 0 else None)
            self.en(q, e, **st)
            self.run(q, '\t', **st)
            name = 'b' + i.replace('.', '_')
            for ty, tx in (
                ('begin', None),
                (None, f' PAGEREF {name} \\h '),
                ('separate', None),
                ('text', str(self.pages.get(i, ''))),
                ('end', None),
            ):
                r = self.run(q, tx if ty == 'text' else '', **st)
                if ty == 'text':
                    continue
                for z in r._r.findall(qn('w:t')):
                    r._r.remove(z)
                if ty:
                    x = OE('w:fldChar')
                    x.set(qn('w:fldCharType'), ty)
                else:
                    x = OE('w:instrText')
                    x.set(qn('xml:space'), 'preserve')
                    x.text = tx
                r._r.append(x)

    def build(self, out):
        d = self.doc = Document()
        self.box = None
        self.rows = contents(self.b)
        self.targets = {i for _, _, i in self.rows}
        st = d.styles['Normal']
        st.font.name = EN
        st.font.size = Pt(11.5)
        st.element.rPr.rFonts.set(qn('w:cs'), AR)
        st.paragraph_format.space_after = Pt(0)
        lang = OE('w:lang')
        lang.set(qn('w:val'), 'en-GB')
        lang.set(qn('w:bidi'), 'ar-SA')
        st.element.rPr.append(lang)
        for k in (1, 2, 3):
            h = d.styles[f'Heading {k}']
            h.font.name = EN
            h.font.color.rgb = RGBColor.from_string(self.M)
            h.font.bold = True
            rf = h.element.rPr.rFonts
            for x in list(rf.attrib):
                if 'heme' in x:
                    del rf.attrib[x]
            for x in ('ascii', 'hAnsi', 'cs', 'eastAsia'):
                rf.set(qn('w:' + x), EN)
        s = d.sections[0]
        s.page_width, s.page_height = Mm(170), Mm(240)
        s.top_margin, s.bottom_margin, s.left_margin, s.right_margin = Mm(30), Mm(19), Mm(22), Mm(22)
        s.header_distance, s.footer_distance = Mm(15), Mm(8)
        d.settings.odd_and_even_pages_header_footer = True
        d.core_properties.title = self.b.cfg['title']['en']
        d.core_properties.author = self.b.cfg['people']['author']
        d.core_properties.comments = ''
        self.draw()
        self.cover()
        for k, c in enumerate(self.b.chapters):
            self.section(c.header, k == 0)
            for b in c.blocks:
                self.block(b)
        if self.rows:
            self.section('Contents')
            self.toc()
        buf = io.BytesIO()
        d.save(buf)
        self.finish(buf, out)
        return self.ncom

    # ---------------------------------------------------------------- footnotes and fonts, written straight into the package
    def finish(self, buf, out):
        z = zipfile.ZipFile(buf)
        I = {n: z.read(n) for n in z.namelist() if not n.endswith('/')}
        ns = nsdecls('w', 'r')
        rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
        ct = I['[Content_Types].xml'].decode()
        dr = I['word/_rels/document.xml.rels'].decode()
        se = I['word/settings.xml'].decode()
        if self.used_notes:
            hold = Document()
            notes = ''
            for k, i in enumerate(self.used_notes, 1):
                p = hold.add_paragraph()
                self.en(p, ' ' + self.notes[i].en, size=9.5)
                body = ''.join(self._xml(r._r) for r in p.runs)
                notes += f'<w:footnote w:id="{k}"><w:p><w:pPr><w:spacing w:after="40"/><w:jc w:val="both"/></w:pPr><w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:footnoteRef/></w:r>{body}</w:p></w:footnote>'
            I['word/footnotes.xml'] = (
                f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:footnotes {ns}><w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote><w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r><w:continuationSeparator/></w:r></w:p></w:footnote>{notes}</w:footnotes>'.encode()
            )
            ct = ct.replace(
                '</Types>',
                '<Override PartName="/word/footnotes.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/></Types>',
            )
            dr = dr.replace(
                '</Relationships>',
                f'<Relationship Id="rIdFn" Type="{rel}footnotes" Target="footnotes.xml"/></Relationships>',
            )
        F = {
            EN: {
                'embedRegular': 'GentiumBookPlus_400Regular.ttf',
                'embedBold': 'GentiumBookPlus_700Bold.ttf',
                'embedItalic': 'GentiumBookPlus_400Regular_Italic.ttf',
            },
            AR: {
                'embedRegular': 'ScheherazadeNew_400Regular.ttf',
                'embedBold': 'ScheherazadeNew_700Bold.ttf',
            },
            QF: {'embedRegular': 'Hafs.ttf'},
        }
        rels = tab = ''
        k = 0
        for name, d in F.items():
            e = ''
            for tag, f in d.items():
                k += 1
                g = str(uuid.uuid4()).upper()
                key = bytes.fromhex(g.replace('-', ''))[::-1]
                b = bytearray(open(os.path.join(FONTS, f), 'rb').read())
                for i in range(32):
                    b[i] ^= key[i % 16]
                I[f'word/fonts/font{k}.odttf'] = bytes(b)
                rels += f'<Relationship Id="rId{k}" Type="{rel}font" Target="fonts/font{k}.odttf"/>'
                e += f'<w:{tag} r:id="rId{k}" w:fontKey="{{{g}}}"/>'
            tab += f'<w:font w:name="{name}"><w:charset w:val="{"00" if name == EN else "B2"}"/><w:family w:val="auto"/><w:pitch w:val="variable"/>{e}</w:font>'
        I['word/fontTable.xml'] = (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:fonts {ns}>{tab}</w:fonts>'.encode()
        )
        I['word/_rels/fontTable.xml.rels'] = (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rels}</Relationships>'.encode()
        )
        ct = re.sub(
            r'(<Types[^>]*>)',
            r'\1<Default Extension="odttf" ContentType="application/vnd.openxmlformats-officedocument.obfuscatedFont"/>',
            ct,
            count=1,
        )
        if 'fontTable+xml' not in ct:
            ct = ct.replace(
                '</Types>',
                '<Override PartName="/word/fontTable.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.fontTable+xml"/></Types>',
            )
        if 'fontTable' not in dr:
            dr = dr.replace(
                '</Relationships>',
                f'<Relationship Id="rIdFt" Type="{rel}fontTable" Target="fontTable.xml"/></Relationships>',
            )
        se = re.sub(r'<w:zoom[^>]*/>', '<w:zoom w:percent="100"/>', se)
        if 'embedTrueTypeFonts' not in se:
            se = (
                re.sub(r'(<w:zoom[^>]*/>)', r'\1<w:embedTrueTypeFonts/>', se, count=1)
                if '<w:zoom' in se
                else re.sub(r'(<w:settings[^>]*>)', r'\1<w:embedTrueTypeFonts/>', se, count=1)
            )
        I['[Content_Types].xml'], I['word/_rels/document.xml.rels'], I['word/settings.xml'] = (
            ct.encode(),
            dr.encode(),
            se.encode(),
        )
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as o:
            for n in ['[Content_Types].xml'] + [n for n in I if n != '[Content_Types].xml']:
                o.writestr(n, I[n])

    def _xml(self, el):
        from lxml import etree

        return re.sub(r' xmlns:\w+="[^"]+"', '', etree.tostring(el, encoding='unicode'))


# ---------------------------------------------------------------- page numbers
def pages_of(docx, pdf=None):
    """{passage: page}, worked out with LibreOffice if it is installed. With pdf, the PDF that it makes is kept"""
    import glob
    import os
    import re
    import shutil
    import subprocess
    import tempfile

    office = shutil.which('soffice') or shutil.which('libreoffice')
    if not office:
        return {}
    options = (
        '{"ExportBookmarksToPDFDestination":{"type":"boolean","value":"true"},'
        '"IsSkipEmptyPages":{"type":"boolean","value":"false"}}'
    )
    with tempfile.TemporaryDirectory() as folder:
        cmd = [office, f'-env:UserInstallation=file://{folder}/profile', '--headless', '--convert-to']
        try:
            subprocess.run(
                [*cmd, 'pdf:writer_pdf_Export:' + options, '--outdir', folder, docx], capture_output=True, timeout=240
            )
            made = glob.glob(os.path.join(folder, '*.pdf'))[0]
        except (subprocess.TimeoutExpired, IndexError, OSError):
            return {}
        if pdf:
            shutil.copy(made, pdf)
        if not shutil.which('pdfinfo'):
            return {}
        places = subprocess.run(['pdfinfo', '-dests', made], capture_output=True, text=True).stdout
        found = re.finditer(r'^\s*(\d+) .*"b(\d{3})(?:_|5F)(\d+)"', places, re.M)
        return {f'{m[2]}.{m[3]}': int(m[1]) for m in found}
