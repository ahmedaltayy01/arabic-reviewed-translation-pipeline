"""Reading and writing the text files of a book.

A block looks like this (blank line between blocks):

    [body p31]            (or [body p31-32] if it runs on to page 32)
    ar: the Arabic exactly as printed
    show: (only if needed) the Arabic to set in the book where a slip of the print is corrected
    en: the English
    ? A | Arabic words | used: English used | or: other English // another | ask: the question | why: the evidence

Block types: chapter section item body matn ayah hadith saying footnote date ornament
Marks in the English: *italic*  **bold lead**  ^^coloured lead^^  [[small reference]]  {{fn:1}}
Marks in the Arabic: ﴿2:102|wording﴾ a verse, ⟦word⟧ a word that the scan does not show clearly, ⟦…⟧ cannot be read

Footnotes are numbered as in the print, which begins again with 1 on every page. So a mark does not name its footnote
by the number alone: the first mark {{fn:1}} of the book belongs to the first footnote with id 1, the second to the second.
"""

import csv
import glob
import os
import re

import tomllib

TYPES = 'chapter section item body matn ayah hadith saying footnote date ornament'.split()
FN = re.compile(r'\{\{fn:(\w+)\}\}')  # the mark of a footnote in the English
NOTE = '\ue010{}\ue011'  # the same mark, tied to its footnote: the number of that footnote in the whole book
NOTE_MARK = re.compile('\ue010(\\d+)\ue011')
MARKED = ('who', 'en', 'sub')  # the fields that can hold a mark, in the order in which they are read
QUOTES = ('matn', 'hadith', 'saying')
OPEN = 'RAB'  # the levels of a question that people answer


class Flag:
    """A question about some words.

    level    R: the scan is hard to read, A: please decide, B: a second look, C: only a note, D: settled
    options  other English that can stand in place of "used", word for word. One that begins with ! is an instruction
    ask      the question in one or two plain sentences
    why      the evidence
    group    questions with the same group get one answer together
    box      where the words stand on the picture of the page: x1 y1 x2 y2 (level R, only if the engine cannot find them)
    src      a page on which the question can be checked: the link, a space, volume and page
    """

    FIELDS = 'used|or|alt|ask|why|group|box|src'

    def __init__(self, level, ar, used, note='', why='', options=(), ask='', group='', box='', src=''):
        self.level, self.ar, self.used = level, ar, used
        self.options = list(options)
        self.note, self.why, self.ask, self.group, self.box, self.src = note, why, ask, group, box, src

    @property
    def open(self):
        return self.level in OPEN

    @property
    def alt(self):
        return '; '.join(o.lstrip('!') for o in self.options) or self.note

    def line(self):
        parts = [f'? {self.level}', self.ar, f'used: {self.used}']
        more = (('or', ' // '.join(self.options)), ('alt', self.note), ('ask', self.ask), ('why', self.why))
        more += (('group', self.group), ('box', self.box), ('src', self.src))
        parts += [f'{k}: {v}' for k, v in more if v]
        return ' | '.join(re.sub(r'\s*[|\n]\s*', ' / ', x) for x in parts)  # the bar stands between the parts

    @classmethod
    def parse(cls, line):
        parts = line.split(' | ')
        level = re.match(r'\? ([RABCD])$', parts[0])
        fields, last = {}, None
        for x in parts[2:]:
            m = re.match(rf'({cls.FIELDS}): ?(.*)$', x)
            if m:
                last = m[1]
                fields[last] = m[2]
            elif last in ('ask', 'why', 'alt'):  # a bar inside a sentence, and not between two parts
                fields[last] += ' / ' + x.strip()
            else:
                raise ValueError('question not in the right form: ' + line[:90])
        if not level or len(parts) < 2 or 'used' not in fields:
            raise ValueError('question not in the right form: ' + line[:90])
        options = [o.strip() for o in fields['or'].split(' // ')] if fields.get('or') else []
        get = lambda k: fields.get(k, '')
        rest = [get(k) for k in ('ask', 'group', 'box', 'src')]
        return cls(level[1], parts[1], fields['used'], get('alt'), get('why'), options, *rest)


class Block:
    """one passage. Its fields (ar, show, en, who, sub, q) are read as attributes; a field that is missing is empty"""

    def __init__(self, type, page, fields, flags, file, n, end=None):
        self.type, self.page, self.f, self.flags, self.file, self.n = type, page, fields, flags, file, n
        self.end = end  # the last page it runs on to, if that is another one
        self.id = ''

    def __getattr__(self, k):
        if k in ('ar', 'show', 'en', 'who', 'sub', 'q', 'plain'):
            return self.__dict__['f'].get(k, '')
        raise AttributeError(k)

    @property
    def printed(self):
        """the Arabic as it is set in the finished book"""
        return without_marks(self.show or self.ar)

    @property
    def pages(self):
        """every page that holds a part of this passage"""
        return range(self.page or 0, max(self.page or 0, self.end or 0) + 1)

    def text(self):
        on = f'-{self.end}' if self.end and self.page and self.end > self.page else ''
        head = f'[{self.type}' + (f' p{self.page}{on}' if self.page else '') + ']'
        return '\n'.join([head] + [f'{k}: {v}' for k, v in self.f.items()] + [x.line() for x in self.flags])


class Chapter:
    """one text file"""

    def __init__(self, file, header, blocks):
        self.file, self.header, self.blocks = file, header, blocks

    def save(self):
        head = f'#header: {self.header}\n\n' if self.header else ''
        with open(self.file, 'w', encoding='utf-8') as f:
            f.write(head + '\n\n'.join(b.text() for b in self.blocks) + '\n')


def read_file(path):
    header, blocks = '', []

    def stop(n, why):
        raise SystemExit(f'{os.path.basename(path)} line {n}: {why}')

    for n, line in enumerate(open(path, encoding='utf-8-sig').read().split('\n'), 1):
        line = line.rstrip()
        if line.startswith('#header:'):
            header = line[8:].strip()
            continue
        if not line.strip() or line.startswith('#'):
            continue
        head = re.match(r'\[(\w+)(?: p(\d+)(?:-(\d+))?)?\]$', line)
        if head:
            if head[1] not in TYPES:
                stop(n, f'unknown kind of passage "{head[1]}"')
            if head[3] and int(head[3]) < int(head[2]):
                stop(n, f'a passage cannot end before it begins: p{head[2]}-{head[3]}')
            page, end = (int(x) if x else None for x in (head[2], head[3]))
            blocks.append(Block(head[1], page, {}, [], path, n, end))
            continue
        if not blocks:
            stop(n, 'the file has to begin with a passage, for example [body p1]')
        if line.startswith('? '):
            try:
                blocks[-1].flags.append(Flag.parse(line))
            except ValueError as e:
                stop(n, e)
            continue
        field = re.match(r'(ar|show|en|who|sub|q|plain|id): ?(.*)$', line)
        if not field:
            stop(n, f'this line is not understood: {line[:80]}')
        blocks[-1].f[field[1]] = field[2]
    return Chapter(path, header, blocks)


class Book:
    """a folder with book.toml, glossary.csv, the text files, and what the engine keeps beside them"""

    def __init__(self, folder):
        self.dir = os.path.abspath(folder)
        with open(self.path('book.toml'), encoding='utf-8-sig') as f:
            try:
                self.cfg = tomllib.loads(f.read())
            except tomllib.TOMLDecodeError as e:
                raise SystemExit(f'book.toml cannot be read: {e}. Words stand between straight quotation marks')
        self.chapters = [read_file(f) for f in sorted(glob.glob(self.path('text', '*.txt')))]
        last, count = 0, {}
        for b in self.blocks():  # every passage gets a name from its page and its place on the page
            b.page = last = b.page or last
            count[b.page] = count.get(b.page, 0) + 1
            b.id = f'{b.page:03d}.{count[b.page]:02d}'
        self.link_notes()

    def link_notes(self):
        """ties every footnote mark to its footnote: the first mark with a number to the first footnote with that
        number, the second to the second. What finds no partner is kept for the checks"""
        self.notes, self.note_of, self.loose_marks = [], {}, []
        waiting = {}
        for b in self.blocks():
            if b.type == 'footnote':
                self.notes.append(b)
                b.serial, b.marked = len(self.notes), False
                waiting.setdefault(b.f.get('id', ''), []).append(b)
        for b in self.blocks():
            if b.type == 'footnote':
                continue
            for field in MARKED:
                for k, m in enumerate(FN.finditer(b.f.get(field, ''))):
                    if waiting.get(m[1]):
                        self.note_of[id(b), field, k] = note = waiting[m[1]].pop(0)
                        note.marked = True
                    else:
                        self.loose_marks.append((b, m[1]))

    def linked(self, b, field, text=None):
        """the text of a field, each footnote mark changed into the number of its footnote in the whole book.
        text: the same field with other marks put into it already"""
        count = iter(range(10**6))

        def tie(m):
            note = self.note_of.get((id(b), field, next(count)))
            return NOTE.format(note.serial) if note else ''

        return FN.sub(tie, b.f.get(field, '') if text is None else text)

    def covered(self):
        """the pages that hold text of ours"""
        return {n for b in self.blocks() for n in b.pages}

    def path(self, *parts):
        return os.path.join(self.dir, *parts)

    def blocks(self):
        return [b for c in self.chapters for b in c.blocks]

    def flags(self):
        return [(b, f) for b in self.blocks() for f in b.flags]

    def glossary(self):
        p = self.path('glossary.csv')
        rows = list(csv.DictReader(open(p, encoding='utf-8-sig'))) if os.path.exists(p) else []
        rows = [{k: (r.get(k) or '').strip() for k in ('ar', 'forms', 'en', 'also', 'note')} for r in rows]
        for r in rows:
            try:
                re.compile(r['forms'])
            except re.error as e:
                raise SystemExit(f'glossary.csv, {r["ar"]}: "forms" is not a search pattern that works ({e})')
        return [r for r in rows if r['ar'] and r['en']]


def form_of(g):
    """the search pattern of a glossary word. One that has none is found by its letters, and "word / other word" by either"""
    from .arabic import norm

    if g.get('forms'):
        return g['forms']
    return '|'.join(re.escape(norm(x)) for x in re.split(r'[/|،,]', g['ar']) if norm(x)) or '$^'


def clean(en):
    """English without marks"""
    en = NOTE_MARK.sub('', re.sub(r'\{\{fn:\w+\}\}', '', en))
    en = re.sub(r'\[\[(.*?)\]\]', r'[\1]', en)
    return en.replace('**', '').replace('^^', '').replace('*', '')


def without_marks(ar):
    """Arabic without the marks for what is hard to read"""
    return re.sub(r'⟦\s*(?:…|\.\.\.)\s*⟧', '[…]', ar).replace('⟦', '').replace('⟧', '')


def verse_marks(ar):
    """verses inside Arabic text: ﴿2:102|wording﴾ or ﴿wording﴾ -> (reference or None, wording)"""
    return [(m[1], m[2]) for m in re.finditer(r'﴿(?:([\d:\-]+)\|)?([^﴾]*)﴾', ar)]
