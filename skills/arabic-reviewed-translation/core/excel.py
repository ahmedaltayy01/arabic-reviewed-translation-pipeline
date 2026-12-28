"""The Excel sheet in two parts, the review decisions and the glossary, and (hidden) the book itself, so that the sheet alone is enough to go on."""
import base64, os, re
from openpyxl import Workbook, load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.comments import Comment
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
from openpyxl.worksheet.datavalidation import DataValidation
from .arabic import norm, strip
from .book import clean
from .decisions import cut, ekey, say_, spot
FN = 'Arial'; fill = lambda c: PatternFill('solid', fgColor=c); LINE = Border(bottom=Side(style='thin', color='D0D0D0'), right=Side(style='thin', color='EDEDED')); UNSURE = 'Not sure, ask again'
HEAD = ('Your choice', 'Better English, only if needed'); DEC = 'Review decisions'; GLO = 'Glossary'; ELSE = 'ANYTHING ELSE'; NEW = 'NEW WORDS'
def lines(t, w, size=11): return sum(max(1, -(-len(x) // max(1, int(w * 10.2 / size)))) for x in str(t).split('\n'))
def same(t): return re.sub(r'\s+', ' ', str(t)).strip().casefold().replace('’', "'").replace('‘', "'").replace('“', '"').replace('”', '"')
def sheet(ws, title, how, cols):
    ws.sheet_view.showGridLines = False; ws['A1'] = title; ws['A1'].font = Font(name=FN, size=16, bold=True, color='5B2A66'); ws.row_dimensions[1].height = 26
    for i, t in enumerate(how, 2): ws.cell(i, 1, t).font = Font(name=FN, size=11); ws.row_dimensions[i].height = 17
    r = len(how) + 3
    for j, (t, w) in enumerate(cols, 1):
        c = ws.cell(r, j, t); c.font = Font(name=FN, size=11, bold=True, color='FFFFFF'); c.fill = fill('5B2A66'); c.alignment = Alignment(wrap_text=True, vertical='center', horizontal='left', indent=1); ws.column_dimensions[chr(64 + j)].width = w
    ws.row_dimensions[r].height = 34; ws.freeze_panes = ws.cell(r + 1, 1); ws.print_title_rows = f'{r}:{r}'; p = ws.protection; p.sheet = True; p.formatColumns = p.formatRows = False
    ws.page_setup.orientation = 'landscape'; ws.page_setup.paperSize = 9; ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 0; ws.sheet_properties.pageSetUpPr.fitToPage = True; return r + 1
def cell(ws, r, j, v, kind='en', bold=False, colour=None):
    c = ws.cell(r, j); c.value = v; c.border = LINE; ar = kind == 'ar'; c.font = Font(name=FN, size=14 if ar else 11, bold=bold)
    c.alignment = Alignment(wrap_text=True, vertical='top', horizontal='right' if ar else 'center' if kind == 'no' else 'left', readingOrder=2 if ar else 1, indent=0 if kind == 'no' else 1)
    if colour: c.fill = fill(colour)
    if kind == 'open': c.fill = fill('FFF2B3'); c.protection = Protection(locked=False)
    return c

def write(book, Q, pages, where, saved, out, again=None):
    """Q: the open questions. pages: {number: pages of the PDF}. where: {id of a passage: page of the PDF}. saved: the whole book as the bytes of a zip"""
    again = again or {}; wb = Workbook(); ws = wb.active; en = wb.create_sheet('engine'); bk = wb.create_sheet('book'); en.append(['arabic-reviewed-translation', os.path.basename(book.dir)]); T = book.cfg['title']['en'] or os.path.basename(book.dir)
    ws.title = DEC; red = InlineFont(rFont=FN, sz=11, b=True, color='C00000'); std = InlineFont(rFont=FN, sz=11); num = InlineFont(rFont=FN, sz=11, b=True, color='5B2A66'); page = 'PDF page' if where else 'Arabic page'; y = 7
    cols = [('No.', 5), (page, 7), ('Arabic', 32), ('The sentence in the book now', 40), ('Question', 32), ('Suggestions. 1 is in the book now', 42), (HEAD[0], 32), ('Name', 11), ('Note', 20)]
    def band(ws, r, t, colour, n):
        for j in range(1, n + 1): ws.cell(r, j).fill = fill(colour)
        ws.cell(r, 1, t).font = Font(name=FN, size=12, bold=True); ws.row_dimensions[r].height = 24; return r + 1
    r = first = sheet(ws, f'{T}: {len(Q)} {"decision" if len(Q) == 1 else "decisions"} to review' if Q else f'{T}: every decision is made', ['1. Open the working PDF next to this sheet. The numbers are the same in both.', '2. In the yellow column, click the cell and pick from its list, or type your own English. If suggestion 1 is right, leave the cell empty.', '3. Look at the second tab, “Glossary”, for the words that are used in the whole book.', '4. Share the file and fill it in together if you like. When you are done, upload it to Claude, and the text is changed.', 'Point at a question to read the evidence behind it.'] if Q else ['Nothing is open. To change something later, write it at the bottom of this tab or in the glossary, and upload the file to Claude.'], cols); part = ''
    for q in Q:
        if q.level != part:
            part = q.level; k = sum(x.level == part for x in Q)
            r = band(ws, r, f'PLEASE DECIDE ({k}). The meaning depends on these. They are yellow in the PDF.' if part == 'A' else f'A SECOND LOOK ({k}). Change one only if you would say it better. They are blue in the PDF.', 'FFE08A' if part == 'A' else 'CFE2F7', len(cols))
        b, f = q.items[0]; k = next((x for x in ('en', 'who', 'sub') if f.used in b.f.get(x, '')), 'en'); raw = b.f.get(k, ''); i = max(0, raw.find(f.used)); x, z = raw[:i], raw[i + len(f.used):]; bef = cut(clean(x).strip(), 120, True) + (' ' if x.endswith(' ') else ''); aft = (' ' if z.startswith(' ') else '') + cut(clean(z).strip(), 110, False)
        S = [clean(f.used)] + [say_(o) for o in q.options]; en.append(['choice', q.no, q.key, len(S)] + S + [UNSURE]); e = en.max_row; more = len(q.items) - 1; ask = q.ask + (f' (The same in {more} more {"place" if more == 1 else "places"}.)' if more else '') + (f'\nNot settled last time: {again[q.key]}' if again.get(q.key) else ''); P = sorted(set(pages.get(q.no, []))) if pages else [b.page]; ar = spot(b, f)
        cell(ws, r, 1, q.no, 'no', True); cell(ws, r, 2, P[0] if len(P) == 1 else ', '.join(map(str, P)), 'no'); cell(ws, r, 3, ar, 'ar'); cell(ws, r, 4, CellRichText(*([TextBlock(std, bef)] if bef else []), TextBlock(red, S[0]), *([TextBlock(std, aft)] if aft else []))); a = cell(ws, r, 5, ask, bold=True)
        if f.why: a.comment = Comment(f.why, 'The evidence', width=420, height=30 + 17 * lines(f.why, 60))
        cell(ws, r, 6, CellRichText(*(x_ for j, t in enumerate(S, 1) for x_ in (TextBlock(num, f'{j}   '), TextBlock(std, t + ('\n' if j < len(S) else ''))))))
        for j in range(3): cell(ws, r, y + j, None, 'open', bold=j == 0)
        dv = DataValidation(type='list', formula1=f'engine!$E${e}:${chr(69 + len(S))}${e}', allow_blank=True, showErrorMessage=False); ws.add_data_validation(dv); dv.add(ws.cell(r, y))
        ws.row_dimensions[r].height = min(400, 10 + max(20 * lines(strip(str(ar)), 33, 12), 14.5 * lines(bef + S[0] + aft, 39), 15 * lines(ask, 29), sum(14.5 * lines(s, 38) for s in S))); r += 1
    if Q: L = chr(64 + y); G = f'{L}{first}:{L}{r - 1}'; ws.conditional_formatting.add(G, FormulaRule(formula=[f'{L}{first}="{UNSURE}"'], fill=PatternFill('solid', bgColor='F6B26B'), stopIfTrue=True)); ws.conditional_formatting.add(G, FormulaRule(formula=[f'LEN({L}{first})>0'], fill=PatternFill('solid', bgColor='B7DDB0')))
    r = band(ws, r, f'{ELSE} in the PDF that should be changed? Copy the words into “The sentence in the book now” and write what they should be under “Your choice”.', 'E7E0EC', len(cols))
    for r in range(r, r + 12):
        for j in range(1, len(cols) + 1): cell(ws, r, j, None, 'open' if j in (2, 4, 7, 8, 9) else 'en')
        ws.row_dimensions[r].height = 32
    ws.sheet_view.zoomScale = 85
    # the glossary: every fixed term that the book uses
    gl = wb.create_sheet(GLO, 1); C = [('Arabic', 26), ('English in the book', 34), ('Times', 8), ('First page', 8), ('Note', 46), ('Change it to', 34), ('Name', 12), ('Note of the reviewer', 28)]
    r = sheet(gl, f'{T}: the glossary', ['These words are translated in the same way in the whole book.', 'If a word is right, do nothing. If not, write the better English in the yellow column. It is then changed everywhere.'], C); g0 = r; B = [b for b in book.blocks() if b.ar and b.en]
    for g in book.glossary():
        pat = re.compile(g['forms'] or re.escape(norm(g['ar']))); H = [(b, len(pat.findall(norm(b.ar)))) for b in B]; H = [(b, k) for b, k in H if k]
        if not H: continue
        cell(gl, r, 1, g['ar'], 'ar', True); cell(gl, r, 2, g['en'], bold=True); cell(gl, r, 3, sum(k for _, k in H), 'no'); cell(gl, r, 4, where.get(H[0][0].id, H[0][0].page) if where else H[0][0].page, 'no'); cell(gl, r, 5, g.get('note') or None); [cell(gl, r, 6 + j, None, 'open', bold=j == 0) for j in range(3)]
        en.append(['word', r, g['ar'], 0, g['en']]); gl.row_dimensions[r].height = 10 + max(20 * lines(g['ar'], 25, 14), 14.5 * lines(g['en'], 31), 14.5 * lines(g.get('note') or '', 43)); r += 1
    if r > g0: gl.conditional_formatting.add(f'F{g0}:F{r - 1}', FormulaRule(formula=[f'LEN(F{g0})>0'], fill=PatternFill('solid', bgColor='B7DDB0')))
    r = band(gl, r, f'{NEW} that should always be translated in the same way: write the Arabic and the English.', 'E7E0EC', len(C))
    for r in range(r, r + 8):
        for j in range(1, len(C) + 1): cell(gl, r, j, None, 'open' if j in (1, 6, 7, 8) else 'en'); gl.cell(r, 1).font = Font(name=FN, size=14)
        gl.row_dimensions[r].height = 24
    code = base64.b64encode(saved).decode()
    for i in range(0, len(code), 30000): bk.append([code[i:i + 30000]])
    en.sheet_state = bk.sheet_state = 'hidden'; os.makedirs(os.path.dirname(out), exist_ok=True); wb.save(out); return out

def about(path):
    """-> name of the book and the book itself as the bytes of a zip, or None if this is not one of our sheets"""
    try: wb = load_workbook(path, read_only=True, data_only=True)
    except Exception: return None
    if 'engine' not in wb.sheetnames or 'book' not in wb.sheetnames: return None
    a = next(wb['engine'].iter_rows(min_row=1, max_row=1, values_only=True)); return str(a[1]), base64.b64decode(''.join(str(r[0]) for r in wb['book'].iter_rows(values_only=True) if r and r[0]))
def read(path, unfinished=False):
    """-> decisions {key: [(who, answer, note)]}, corrections of whole passages {key: [(who, English, note)]}, words [(Arabic, English, who, note)], anything else [(page, words now, words wanted, who, note)], how many cells were filled in"""
    wb = load_workbook(path, data_only=True); D = {}; C = {}; W = []; X = []; n = 0; E = [list(r) for r in wb['engine'].iter_rows(min_row=2, values_only=True)]; Q = {int(r[1]): r for r in E if r[0] == 'choice'}; val = lambda c: re.sub(r'\s+', ' ', str(c.value if c.value is not None else '')).strip()
    def top(ws, title):
        for row in ws.iter_rows(min_row=1, max_row=12):
            for c in row:
                if c.value == title: return row[0].row, c.column
        return None, None
    def cells(row, y): return [val(row[y - 1 + j]) if y - 1 + j < len(row) else '' for j in range(3)]
    ws = next((wb[t] for t in (DEC, 'Choices') if t in wb.sheetnames), None); h, y = top(ws, HEAD[0]) if ws else (None, None); rest = False
    for row in ws.iter_rows(min_row=h + 1) if h else []:
        v = val(row[0]).removesuffix('.0'); rest = rest or v.startswith(ELSE); a, who, note = cells(row, y); who = who or 'the reader'
        if rest:
            now = val(row[3])
            if not v and (now or a or note): X.append((val(row[1]).removesuffix('.0'), now, a, who, note)); n += 1
            continue
        if not v.isdigit() or int(v) not in Q: continue
        q = Q[int(v)]; S = [same(s) for s in q[4:4 + int(q[3])]]; n += bool(a); a = a.removesuffix('.0')
        if not a: a = '?' if note else '' if unfinished and who == 'the reader' else '1'
        elif same(a) in S: a = str(S.index(same(a)) + 1)
        elif same(a) in (same(UNSURE), '?'): a = '?'
        if a: D.setdefault(q[2], []).append((who, a, note))
    ws = wb[GLO] if GLO in wb.sheetnames else None; h, y = top(ws, 'Change it to') if ws else (None, None)
    for row in ws.iter_rows(min_row=h + 1) if h else []:
        a, who, note = cells(row, y); ar = val(row[0])
        if ar and not ar.startswith(NEW) and (a or note) and same(a) != same(val(row[1])): W.append((ar, a, who or 'the reader', note)); n += 1
    if 'Whole text' in wb.sheetnames:                      # sheets of the first version
        ws = wb['Whole text']; h, y = top(ws, HEAD[1]); T = {same(r[4]): r[2] for r in reversed(E) if r[0] == 'text'}
        for row in ws.iter_rows(min_row=h + 1) if h else []:
            a, who, note = cells(row, y); k = T.get(same(str(row[2].value or '')[:200]))
            if k and (a or note): C.setdefault(k, []).append((who or 'the reader', a, note)); n += 1
    return D, C, W, X, n
