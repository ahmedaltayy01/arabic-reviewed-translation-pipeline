"""The Excel sheet that people fill in. It has two parts, the review decisions and the glossary.

Two hidden tabs travel with it: `engine` says which row belongs to which question, and `book` holds the whole
book as a packed zip, so that the Excel alone is enough to go on in another chat.

The look is kept quiet on purpose: white rows, thin lines between them, and only one tinted column, the one to
fill in.

A group fills in one sheet together, in Google Sheets. Its sheet has room for a second opinion beside every answer,
because two people who differ must not write over each other.
"""

import base64
import datetime
import os
import re

from openpyxl import Workbook, load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.comments import Comment
from openpyxl.drawing.image import Image as Picture
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
from openpyxl.drawing.xdr import XDRPositiveSize2D
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.hyperlink import Hyperlink

from .arabic import norm, strip
from .book import clean, form_of
from .decisions import A_DATE, cut, say_, spot, understand

DECISIONS, GLOSSARY = 'Review decisions', 'Glossary'
CHOICE, CHANGE = 'Your choice', 'Change it to'
UNSURE = 'Not sure, ask again'
NOW, QUESTION, WORD = 'English in the book now', 'Question and suggestions', 'English in the book'
SOURCE = 'Source'
SECOND, SECOND_NAME = 'Second opinion', 'Name 2'
GAP = ('', 1.5)  # a narrow column. Google Sheets leaves no room at the edge of a cell, so the Arabic needs one beside it
ELSE, NEW = 'ANYTHING ELSE', 'NEW WORDS'

LATIN, ARABIC = 'Calibri', 'Times New Roman'
TEXT, QUIET, ACCENT, LINK = '262626', '7A7A7A', '5B2A66', '2F5D8A'
INPUT, DONE, WAIT, BAND = 'FFF9E3', 'E4F2E1', 'FBE3CF', 'F6F4F8'
LINE = Side(style='thin', color='E4E4E4')
FRAME = Side(style='thin', color='E9DDB2')
# level of a question -> (colour of its words, heading of the group)
GROUPS = {
    'R': ('B42318', 'HARD TO READ ({n})', 'The scan is not clear here. Look at the picture and say what it says.'),
    'A': ('B45309', 'PLEASE DECIDE ({n})', 'The meaning depends on these. They are yellow in the PDF.'),
    'B': ('1D4E89', 'A SECOND LOOK ({n})', 'Change one only if you would say it better. They are blue in the PDF.'),
}


# ---------------------------------------------------------------- small helpers
def fill(colour):
    return PatternFill('solid', fgColor=colour)


def lines(text, width, size=12):
    """about how many lines a text needs in a column of this width"""
    room = max(1, int(width * 12.4 / size))
    return sum(max(1, -(-len(x) // room)) for x in str(text).split('\n'))


def same(text):
    """a text without the differences that a spreadsheet program can make"""
    t = re.sub(r'\s+', ' ', str(text)).strip().casefold()
    return t.translate(str.maketrans('’‘“”', '\'\'""'))


def rich(*parts):
    """(text, bold, colour, size) -> the content of one cell"""
    return CellRichText(
        *(
            TextBlock(InlineFont(rFont=LATIN, sz=size, b=bold, color=colour), text)
            for text, bold, colour, size in parts
            if text
        )
    )


class Sheet:
    """one visible tab: a title, a few lines of help, and a table"""

    def __init__(self, ws, title, help_, columns):
        self.ws, self.columns, self.width = ws, columns, dict(columns)
        self.number = {name: j for j, (name, _) in enumerate(columns, 1)}
        ws.sheet_view.showGridLines = False
        ws['A1'] = title
        ws['A1'].font = Font(name=LATIN, size=18, bold=True, color=ACCENT)
        ws.row_dimensions[1].height = 34
        for i, text in enumerate(help_, 2):
            ws.cell(i, 1, text).font = Font(name=LATIN, size=12, color='4A4A4A')
            ws.row_dimensions[i].height = 19
        r = len(help_) + 3
        for j, (name, width) in enumerate(columns, 1):
            c = ws.cell(r, j, name)
            c.font = Font(name=LATIN, size=11, bold=True, color=QUIET)
            side = 'right' if name == 'Arabic' else 'left'
            c.alignment = Alignment(
                vertical='center', horizontal=side, indent=0 if width < 10 and side == 'left' else 1
            )
            c.border = Border(bottom=Side(style='medium', color='BFB3C6'))
            ws.column_dimensions[get_column_letter(j)].width = width
        ws.row_dimensions[r].height = 24
        ws.freeze_panes = ws.cell(r + 1, 1)
        ws.print_title_rows = f'{r}:{r}'
        ws.protection.sheet = True
        ws.protection.formatColumns = ws.protection.formatRows = False
        ws.page_setup.orientation, ws.page_setup.paperSize = 'landscape', 9
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_margins.left = ws.page_margins.right = 0.4
        ws.page_margins.top = ws.page_margins.bottom = 0.5
        self.row = r + 1

    def band(self, title, text, colour):
        """the heading of a group of rows"""
        ws, r = self.ws, self.row
        ws.row_dimensions[r].height = 12
        r += 1
        for j in range(1, len(self.columns) + 1):
            ws.cell(r, j).fill = fill(BAND)
        ws.cell(r, 1).value = rich((title, True, colour, 13), (f'    {text}', False, '4A4A4A', 12))
        ws.cell(r, 1).alignment = Alignment(vertical='center', indent=0)
        ws.row_dimensions[r].height = 28
        self.row = r + 1

    def put(self, column, value, kind='text', bold=False, quiet=False, middle=False):
        """one cell under this heading. kind: text, ar (Arabic), no (a number), input (to fill in), free (optional, to fill in)"""
        c = self.ws.cell(self.row, self.number[column])
        c.value = value
        arabic = kind == 'ar'
        c.font = Font(
            name=ARABIC if arabic else LATIN, size=16 if arabic else 12, bold=bold, color=QUIET if quiet else TEXT
        )
        c.alignment = Alignment(
            wrap_text=True,
            vertical='center' if middle else 'top',
            horizontal='right' if arabic else 'left',
            readingOrder=2 if arabic else 1,
            indent=0 if kind == 'no' else 1,
        )
        c.border = Border(bottom=LINE)
        if kind in ('input', 'free'):
            c.protection = Protection(locked=False)
            c.number_format = '@'  # text, so that Excel does not make a date of 1/2
        if kind == 'input':
            c.fill = fill(INPUT)
            c.border = Border(left=FRAME, right=FRAME, top=FRAME, bottom=FRAME)
        return c

    def air(self, height=7):
        """a little space above a row, because a cell has no margin of its own"""
        self.ws.row_dimensions[self.row].height = height
        self.row += 1

    def link(self, column, target, text):
        """a cell that opens a page in the browser"""
        c = self.put(column, text or 'open')
        c.hyperlink = Hyperlink(ref=c.coordinate, target=target, tooltip='Opens the page in Shamela')
        c.font = Font(name=LATIN, size=11, color=LINK, underline='single')

    def close(self, points):
        """the row is complete"""
        for j in range(1, len(self.columns) + 1):
            c = self.ws.cell(self.row, j)
            if not c.border.bottom.style:
                c.border = Border(bottom=LINE)
        self.height(points)
        self.row += 1

    def height(self, points):
        self.ws.row_dimensions[self.row].height = min(400, points)

    def colours(self, column, first, last, name='', beside=''):
        """a cell turns green when it is answered, which a name alone in the column `name` also does, and orange when
        somebody is not sure, or sees it in another way than the answer in the column `beside`"""
        if last < first:
            return
        at = lambda x: f'{get_column_letter(self.number[x])}{first}'
        cell = at(column)
        rules = [(f'{cell}="{UNSURE}"', WAIT)]
        if beside:
            rules.append((f'AND(LEN({cell})>0,LEN({at(beside)}&{at("Name")})>0,{cell}<>{at(beside)})', WAIT))
        rules.append((f'LEN({cell}&{at(name)})>0' if name else f'LEN({cell})>0', DONE))
        for formula, colour in rules:
            rule = FormulaRule(formula=[formula], fill=PatternFill('solid', bgColor=colour), stopIfTrue=True)
            self.ws.conditional_formatting.add(f'{cell}:{get_column_letter(self.number[column])}{last}', rule)


# ---------------------------------------------------------------- writing
def write(book, Q, pages, where, saved, out, again=None, crops=None, links=None, group=0):
    """Q: the open questions. pages: {number: pages of the PDF}. where: {id of a passage: page of the PDF}.
    saved: the packed book. again: {key: what people said last time}. crops: {key: picture of the printed line}.
    links: {key: (link, volume and page) of the source}. group: the round, if a group fills the sheet in together"""
    wb = Workbook()
    hidden = wb.create_sheet('engine')
    hidden.append(['arabic-reviewed-translation', os.path.basename(book.dir), group or None])
    title = book.cfg['title']['en'] or os.path.basename(book.dir)
    page = 'PDF page' if where else 'Page'
    write_decisions(wb.active, hidden, Q, pages, title, page, again or {}, crops or {}, links or {}, group)
    write_glossary(wb.create_sheet(GLOSSARY, 1), hidden, book, where, title, group)
    store = wb.create_sheet('book')
    code = base64.b64encode(saved).decode()
    for i in range(0, len(code), 30000):
        store.append([code[i : i + 30000]])
    hidden.sheet_state = store.sheet_state = 'hidden'
    os.makedirs(os.path.dirname(out), exist_ok=True)
    wb.save(out)
    return out


def write_decisions(ws, hidden, Q, pages, title, page, again, crops, links, group):
    ws.title = DECISIONS
    n = len(Q)
    if not Q:
        help_ = ['Nothing is open. To change something later, write it below or in the glossary, and ']
        help_[0] += 'give Claude the link of this sheet.' if group else 'upload this file to Claude.'
    elif group:
        help_ = [
            'Open the working PDF beside this sheet. The numbers are the same in both. Several people can fill this in at the same time.',
            'Click a yellow cell, pick from its list or type your own words (Google may mark them, which does not matter), and put your name beside it. If suggestion 1 is right, your name alone is enough.',
            'If you see it differently from somebody else, leave that answer and give yours under Second opinion, with your name beside it. Then look at the second tab, Glossary.',
        ]
    else:
        help_ = [
            'Open the working PDF beside this sheet. The numbers are the same in both.',
            'Click a yellow cell and pick from its list, or type your own words. Leave it empty if suggestion 1 is right.',
            'Then look at the second tab, Glossary. When you are done, upload this file to Claude, and the text is changed.',
        ]
    heading = (
        f'{title}: {n} {"decision" if n == 1 else "decisions"} to review' if Q else f'{title}: every decision is made'
    ) + (f' (round {group})' if Q and group > 1 else '')
    source = (SOURCE, 11) if links else GAP
    if group and Q:
        columns = [('No.', 5), (page, 9), ('Arabic', 34), GAP, (NOW, 40), (QUESTION, 45), source, (CHOICE, 29)]
        columns += [('Name', 12), (SECOND, 25), (SECOND_NAME, 12), ('Note', 19)]
    else:
        columns = [('No.', 5), (page, 9), ('Arabic', 38), (NOW, 44), (QUESTION, 48), source, (CHOICE, 34), ('Name', 12)]
        columns += [('Note', 22)]
    s = Sheet(ws, heading, help_, columns)
    first = s.row
    level = ''
    for q in Q:
        if q.level != level:
            level = q.level
            colour, name, text = GROUPS[level]
            s.band(name.format(n=sum(x.level == level for x in Q)), text, colour)
        write_question(s, hidden, q, pages, again.get(q.key), crops.get(q.key), links.get(q.key))
    if Q:
        s.colours(CHOICE, first, s.row - 1, 'Name')
        if group:
            s.colours(SECOND, first, s.row - 1, SECOND_NAME, beside=CHOICE)
    s.band(ELSE, 'to change? Give the page, copy the words from the PDF, and write what they should be.', ACCENT)
    s.air()
    for _ in range(20 if group else 10):
        for name in (page, NOW, 'Name', 'Note'):
            s.put(name, None, 'free')
        s.put(CHOICE, None, 'input')
        s.close(30)


def write_question(s, hidden, q, pages, before, crop, link):
    b, f = q.items[0]
    colour = GROUPS[q.level][0]
    field = next((x for x in ('en', 'who', 'sub') if f.used in b.f.get(x, '')), 'en')
    raw = b.f.get(field, '')
    i = max(0, raw.find(f.used))
    left, right = raw[:i], raw[i + len(f.used) :]
    left = cut(clean(left).strip(), 120, True) + (' ' if left.endswith(' ') else '')
    right = (' ' if right.startswith(' ') else '') + cut(clean(right).strip(), 110, False)
    options = [clean(f.used)] + [say_(o) for o in q.options]
    hidden.append(['choice', q.no, q.key, len(options), *options, UNSURE])

    more = len(q.items) - 1
    ask = q.ask + (f' (The same in {more} more {"place" if more == 1 else "places"}.)' if more else '')
    parts = [(ask, True, TEXT, 12)]
    if before:
        parts.append((f'\nNot settled last time: {before}', False, 'B42318', 11))
    for k, o in enumerate(options, 1):
        parts += [(('\n\n' if k == 1 else '\n') + f'{k}   ', True, ACCENT, 12), (o, False, TEXT, 12)]
    P = sorted(set(pages.get(q.no, []))) if pages else [b.page]
    arabic = spot(b, f, colour, ARABIC, 16)

    s.air()
    s.put('No.', q.no, 'no', bold=True)
    s.put(s.columns[1][0], P[0] if len(P) == 1 else ', '.join(map(str, P)), 'no', quiet=True)
    s.put('Arabic', arabic, 'ar')
    s.put(NOW, rich((left, False, TEXT, 12), (options[0], True, colour, 12), (right, False, TEXT, 12)))
    cell = s.put(QUESTION, rich(*parts))
    if link:
        s.link(SOURCE, link[0], link[1])
    if f.why:
        cell.comment = Comment(f.why, 'The evidence', width=420, height=34 + 17 * lines(f.why, 62))
    answers = [s.put(CHOICE, None, 'input', bold=True)]
    s.put('Name', None, 'free')
    if SECOND in s.number:
        answers.append(s.put(SECOND, None, 'free'))
        s.put(SECOND_NAME, None, 'free')
    s.put('Note', None, 'free')
    r = hidden.max_row
    pick = DataValidation(
        type='list',
        formula1=f'engine!$E${r}:${get_column_letter(5 + len(options))}${r}',
        allow_blank=True,
        showErrorMessage=False,
    )
    s.ws.add_data_validation(pick)
    for cell in answers:
        pick.add(cell)

    arabic_width, now_width, width = (s.width[x] for x in ('Arabic', NOW, QUESTION))
    text = max(25 * lines(strip(str(arabic)), arabic_width, 14.5), 16 * lines(left + options[0] + right, now_width - 2))
    suggestions = 16 * (lines(ask, width - 5) + sum(lines(o, width - 6) for o in options) + 1) + (
        16 * lines(before, width - 2) if before else 0
    )
    if crop:
        text += place(s.ws, crop, s.row, 3, text + 6, 560) + 14
    s.close(max(text, suggestions) + 10)


def place(ws, file, row, column, down, width):
    """puts a picture below the text of a cell -> its height in points"""
    im = Picture(file)
    f = min(1, width / im.width)
    w, h = im.width * f, im.height * f
    mark = AnchorMarker(col=column - 1, colOff=60000, row=row - 1, rowOff=int(down * 12700))
    im.anchor = OneCellAnchor(_from=mark, ext=XDRPositiveSize2D(int(w * 9525), int(h * 9525)))
    ws.add_image(im)
    return h * 0.75


def write_glossary(ws, hidden, book, where, title, group):
    help_ = [
        'These words are translated in the same way in the whole book.',
        'If a word is right, do nothing. If not, write the better English in the yellow column, and it is changed everywhere.',
    ]
    columns = [('Arabic', 26), *[GAP] * bool(group), (WORD, 34), ('Used', 24), ('Explanation', 46), GAP]
    columns += [(CHANGE, 34), ('Name', 12), ('Note', 22)]
    s = Sheet(ws, f'{title}: glossary', help_, columns)
    first = s.row
    B = [b for b in book.blocks() if b.ar and b.en]
    for g in book.glossary():
        form = re.compile(form_of(g))
        H = [(b, len(form.findall(norm(b.ar)))) for b in B]
        H = [(b, k) for b, k in H if k]
        if not H:
            continue
        times = sum(k for _, k in H)
        at = where.get(H[0][0].id, H[0][0].page) if where else H[0][0].page
        used = f'{times} times, from page {at}' if times > 1 else f'once, on page {at}'
        s.put('Arabic', g['ar'], 'ar', middle=True)
        s.put(WORD, g['en'], bold=True, middle=True)
        s.put('Used', used, quiet=True, middle=True)
        s.put('Explanation', g.get('note') or None, quiet=True, middle=True)
        s.put(CHANGE, None, 'input', bold=True, middle=True)
        s.put('Name', None, 'free', middle=True)
        s.put('Note', None, 'free', middle=True)
        hidden.append(['word', s.row, g['ar'], 0, g['en']])
        tall = max(25 * lines(g['ar'], 25, 14.5), 16 * lines(g['en'], 31), 16 * lines(g.get('note') or '', 43))
        s.close(max(30, tall + 12))
    s.colours(CHANGE, first, s.row - 1)
    s.band(NEW, 'that should always be translated in the same way: write the Arabic and the English.', ACCENT)
    s.air()
    for _ in range(8):
        s.put('Arabic', None, 'free', middle=True).font = Font(name=ARABIC, size=16)
        s.put(CHANGE, None, 'input', middle=True)
        for name in ('Name', 'Note'):
            s.put(name, None, 'free', middle=True)
        s.close(30)


# ---------------------------------------------------------------- reading
def about(path):
    """-> name of the book and the packed book, or None if this is not one of our sheets"""
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception:
        return None
    if 'engine' not in wb.sheetnames or 'book' not in wb.sheetnames:
        return None
    name = next(wb['engine'].iter_rows(min_row=1, max_row=1, values_only=True))[1]
    code = ''.join(str(r[0]) for r in wb['book'].iter_rows(values_only=True) if r and r[0])
    return str(name), base64.b64decode(code)


def value(cell):
    if isinstance(cell.value, (datetime.date, datetime.time)):
        return f'{A_DATE}{cell.value}'
    text = re.sub(r'\s+', ' ', str(cell.value if cell.value is not None else '')).strip()
    return text.removesuffix('.0') if re.fullmatch(r'\d+\.0', text) else text


def group_of(path):
    """-> the round of a sheet that a group fills in together (0 if it is for one person), and {key: number} of its questions"""
    wb = load_workbook(path, read_only=True, data_only=True)
    rows = [list(r) + [None] * 3 for r in wb['engine'].iter_rows(values_only=True)]
    number = {r[2]: int(r[1]) for r in rows[1:] if r[0] == 'choice'}
    turn = str(rows[0][2] or '').removesuffix('.0')
    return int(turn) if turn.isdigit() else 0, number


def table(wb, names, title):
    """the rows under the head row that holds this title -> [{head: text of the cell}]. Older sheets had other heads"""
    old = {'The sentence in the book now': 'now', NOW: 'now', 'Note of the reviewer': 'Note'}
    old |= {'PDF page': 'page', 'Arabic page': 'page', 'Page': 'page'}
    ws = next((wb[n] for n in names if n in wb.sheetnames), None)
    if ws is None:
        return []
    head = None
    out = []
    for row in ws.iter_rows():
        if head is None:
            if any(c.value == title for c in row):
                head = {j: old.get(value(c), value(c)) for j, c in enumerate(row) if c.value}
            continue
        out.append({name: value(row[j]) for j, name in head.items() if j < len(row)})
    return out


def votes(row, options):
    """the answers in one row of the sheet -> [(who, answer, note)]. A name alone agrees: with suggestion 1, or as the
    second name with the first answer. The columns of the second exist only in the sheet of a group"""
    choice, name, note, other, second = (row.get(k, '') for k in (CHOICE, 'Name', 'Note', SECOND, SECOND_NAME))
    if not choice and not name:  # somebody has only used the second place
        choice, name, other, second = other, second, '', ''
    two = bool(other or second)

    def vote(who, said, otherwise, note=''):
        answer = understand(said, options) if said else otherwise
        unclear = answer == '?' and same(said) not in ('', same(UNSURE))
        return who, answer, note or (said if unclear else '')

    if not (choice or name or note):
        return []
    if not two:  # a note alone is a doubt
        return [vote(name or 'the reader', choice, '?' if note else '1', note)]
    first = vote(name or 'the reader', choice, '1')
    return [first, vote(second or 'a second reader', other, first[1], note and f'note in this row: {note}')]


def read(path):
    """what people filled in ->
    decisions {key: [(who, answer, note)]}, corrections of whole passages (sheets of the first version),
    words [(Arabic, English, who, note)], anything else [(page, words now, words wanted, who, note)], number of cells,
    the keys of the questions that were left quite empty, and {key: the suggestions as this sheet shows them}.
    A cell that is empty is no answer. What it means is decided when all sheets are read: see answers_from_sheets"""
    wb = load_workbook(path, data_only=True)
    known = [list(r) for r in wb['engine'].iter_rows(min_row=2, values_only=True)]
    Q = {int(r[1]): r for r in known if r[0] == 'choice'}
    decisions, corrections, words, other, count = {}, {}, [], [], 0
    blank, shown = set(), {}

    rest = False
    for row in table(wb, (DECISIONS, 'Choices'), CHOICE):
        no, choice, name, note, second = (row.get(k, '') for k in ('No.', CHOICE, 'Name', 'Note', SECOND))
        rest = rest or no.startswith(ELSE)
        if rest:
            if second:  # there is no place for it in these rows, but nobody may lose what they wrote
                note = '; '.join(x for x in (note, f'{row.get(SECOND_NAME) or "a second reader"}: “{second}”') if x)
            if not no and (row.get('now') or choice or note):
                other.append((row.get('page', ''), row.get('now', ''), choice, name or 'the reader', note))
                count += 1
            continue
        if not no.isdigit() or int(no) not in Q:
            continue
        q = Q[int(no)]
        options = q[4 : 4 + int(q[3])]
        shown[q[2]] = [str(x) for x in options]
        given = votes(row, options)
        count += bool(choice) + bool(second)
        if given:
            decisions.setdefault(q[2], []).extend(given)
        else:
            blank.add(q[2])

    for row in table(wb, (GLOSSARY,), CHANGE):
        ar, new, name, note = (row.get(k, '') for k in ('Arabic', CHANGE, 'Name', 'Note'))
        if ar and not ar.startswith(NEW) and (new or note) and same(new) != same(row.get(WORD, '')):
            words.append((ar, new, name or 'the reader', note))
            count += 1

    T = {same(r[4]): r[2] for r in reversed(known) if r[0] == 'text'}
    for row in table(wb, ('Whole text',), 'Better English, only if needed'):
        new, name, note = (row.get(k, '') for k in ('Better English, only if needed', 'Name', 'Note'))
        key = T.get(same(row.get('English', '')[:200]))
        if key and (new or note):
            corrections.setdefault(key, []).append((name or 'the reader', new, note))
            count += 1
    return decisions, corrections, words, other, count, blank, shown


# ---------------------------------------------------------------- a list of the quotations, for people who want one
def write_quotations(book, rows, out):
    wb = Workbook()
    ws = wb.active
    title = book.cfg['title']['en'] or os.path.basename(book.dir)
    help_ = [
        'Every hadith and saying that stands by itself, and where it was found in Shamela. Click a link to open it. The first column has the page of the Arabic book.'
    ]
    help_ += [
        'Where the wording differs, the book stands first and Shamela second. Editions number their pages differently.'
    ]
    columns = [('Page', 9), ('Arabic', 50), (WORD, 50), ('Found in', 40), ('Volume and page', 18), ('Differences', 46)]
    ws.title = 'Quotations'
    s = Sheet(ws, f'{title}: quotations', help_, columns)
    for b, r in rows:
        start = cut(re.sub(r'﴿[\d:\-]+\|', '﴿', b.ar), 110, False)
        english = cut(clean(b.en), 130, False)
        s.put('Page', b.page, 'no', quiet=True)
        s.put('Arabic', start, 'ar')
        s.put(WORD, english)
        known = bool(r) and r['found'] >= 0.5
        s.put('Found in', r['work'] if known else 'not found' if r else 'not looked up', 'ar' if known else 'text')
        if known and r['link']:
            s.link('Volume and page', r['link'], r['place'])
        s.put('Differences', (r['differs'] if known else '') or None, 'ar')
        s.close(
            max(
                25 * lines(strip(start), 50, 14.5),
                16 * lines(english, 48),
                25 * lines(r['differs'] if known else '', 46, 14.5),
            )
            + 12
        )
    os.makedirs(os.path.dirname(out), exist_ok=True)
    wb.save(out)
    return out
