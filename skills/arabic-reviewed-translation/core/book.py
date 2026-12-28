"""Reading and writing the text files of a book.

A block looks like this (blank line between blocks):

    [body p31]
    ar: the Arabic exactly as printed
    show: (only if needed) the Arabic to set in the book where a slip of the print is corrected
    en: the English
    ? A | Arabic words | used: English used | or: other English // another | ask: the question | why: the evidence

Block types: chapter section item body matn ayah hadith saying footnote date ornament
Marks in the English: *italic*  **bold lead**  ^^coloured lead^^  [[small reference]]  {{fn:1}}
Marks in the Arabic: ﴿2:102|wording﴾ a verse, ⟦word⟧ a word that the scan does not show clearly, ⟦…⟧ cannot be read
"""

import csv
import glob
import os
import re

import tomllib

TYPES = 'chapter section item body matn ayah hadith saying footnote date ornament'.split()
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
        fields = {}
        for x in parts[2:]:
            m = re.match(rf'({cls.FIELDS}): ?(.*)$', x)
            if not m:
                raise ValueError('question not in the right form: ' + line[:90])
            fields[m[1]] = m[2]
        if not level or 'used' not in fields:
            raise ValueError('question not in the right form: ' + line[:90])
        options = [o.strip() for o in fields['or'].split(' // ')] if fields.get('or') else []
        get = lambda k: fields.get(k, '')
        rest = [get(k) for k in ('ask', 'group', 'box', 'src')]
        return cls(level[1], parts[1], fields['used'], get('alt'), get('why'), options, *rest)


class Block:
    """one passage. Its fields (ar, show, en, who, sub, q) are read as attributes; a field that is missing is empty"""

    def __init__(self, type, page, fields, flags, file, n):
        self.type, self.page, self.f, self.flags, self.file, self.n = type, page, fields, flags, file, n
        self.id = ''

    def __getattr__(self, k):
        if k in ('ar', 'show', 'en', 'who', 'sub', 'q', 'plain'):
            return self.__dict__['f'].get(k, '')
        raise AttributeError(k)

    @property
    def printed(self):
        """the Arabic as it is set in the finished book"""
        return without_marks(self.show or self.ar)

    def text(self):
        head = f'[{self.type}' + (f' p{self.page}' if self.page else '') + ']'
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
        head = re.match(r'\[(\w+)(?: p(\d+))?\]$', line)
        if head:
            if head[1] not in TYPES:
                stop(n, f'unknown kind of passage "{head[1]}"')
            blocks.append(Block(head[1], int(head[2]) if head[2] else None, {}, [], path, n))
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


def clean(en):
    """English without marks"""
    en = re.sub(r'\{\{fn:\w+\}\}', '', en)
    en = re.sub(r'\[\[(.*?)\]\]', r'[\1]', en)
    return en.replace('**', '').replace('^^', '').replace('*', '')


def without_marks(ar):
    """Arabic without the marks for what is hard to read"""
    return re.sub(r'⟦\s*(?:…|\.\.\.)\s*⟧', '[…]', ar).replace('⟦', '').replace('⟧', '')


def verse_marks(ar):
    """verses inside Arabic text: ﴿2:102|wording﴾ or ﴿wording﴾ -> (reference or None, wording)"""
    return [(m[1], m[2]) for m in re.finditer(r'﴿(?:([\d:\-]+)\|)?([^﴾]*)﴾', ar)]
