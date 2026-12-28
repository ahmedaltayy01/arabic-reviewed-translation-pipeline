"""Reading and writing the text files of a book.

A block looks like this (blank line between blocks):

    [body p31]
    ar: the Arabic exactly as printed
    show: (only if needed) the Arabic to set in the book where a slip of the print is corrected
    en: the English
    ? A | Arabic words | used: English used | or: other English // another | ask: the question | why: the evidence

Block types: chapter section item body matn ayah hadith saying footnote date ornament
Inline marks in English: *italic*  **bold lead**  ^^coloured lead^^  [[small reference]]  {{fn:1}}
"""
import glob, os, re, tomllib
TYPES = 'chapter section item body matn ayah hadith saying footnote date ornament'.split()
QUOTES = ('matn', 'hadith', 'saying')

class Flag:
    """A question about some words. level A: please decide, B: a second look, C: only a note, D: settled.
    options: other English that can stand in place of "used", word for word. An option that begins with ! is an instruction and not a wording.
    ask: the question in one or two plain sentences. why: the evidence. group: questions that get one answer together"""
    def __init__(self, level, ar, used, alt='', why='', options=(), ask='', group=''): self.level, self.ar, self.used, self.note, self.why, self.options, self.ask, self.group = level, ar, used, alt, why, list(options), ask, group
    @property
    def alt(self): return '; '.join(o.lstrip('!') for o in self.options) or self.note
    def line(self):
        P = [f'? {self.level}', self.ar, f'used: {self.used}'] + ([f'or: {" // ".join(self.options)}'] if self.options else []) + ([f'alt: {self.note}'] if self.note else []) + ([f'ask: {self.ask}'] if self.ask else []) + ([f'why: {self.why}'] if self.why else []) + ([f'group: {self.group}'] if self.group else []); return ' | '.join(P)
    @classmethod
    def parse(cls, l):
        P = l.split(' | '); m = re.match(r'\? ([A-D])$', P[0]); F = {}
        for x in P[2:]:
            k = re.match(r'(used|or|alt|ask|why|group): ?(.*)$', x)
            if not k: raise ValueError('flag not in the right form: ' + l[:90])
            F[k[1]] = k[2]
        if not m or 'used' not in F: raise ValueError('flag not in the right form: ' + l[:90])
        return cls(m[1], P[1], F['used'], F.get('alt', ''), F.get('why', ''), [o.strip() for o in F['or'].split(' // ')] if 'or' in F else [], F.get('ask', ''), F.get('group', ''))

class Block:
    def __init__(self, type, page, f, flags, file, n): self.type, self.page, self.f, self.flags, self.file, self.n = type, page, f, flags, file, n; self.id = ''
    def __getattr__(self, k):
        if k in ('ar', 'show', 'en', 'who', 'sub', 'q', 'plain'): return self.__dict__['f'].get(k, '')
        raise AttributeError(k)
    def text(self):
        L = [f'[{self.type}' + (f' p{self.page}' if self.page else '') + ']'] + [f'{k}: {v}' for k, v in self.f.items()] + [x.line() for x in self.flags]
        return '\n'.join(L)

class Chapter:
    def __init__(self, file, header, blocks): self.file, self.header, self.blocks = file, header, blocks
    def save(self): open(self.file, 'w', encoding='utf-8').write((f'#header: {self.header}\n\n' if self.header else '') + '\n\n'.join(b.text() for b in self.blocks) + '\n')

def read_file(path):
    header = ''; blocks = []; cur = None
    for n, l in enumerate(open(path, encoding='utf-8').read().split('\n'), 1):
        l = l.rstrip()
        if l.startswith('#header:'): header = l[8:].strip(); continue
        if not l.strip() or l.startswith('#'): continue
        m = re.match(r'\[(\w+)(?: p(\d+))?\]$', l)
        if m:
            if m[1] not in TYPES: raise SystemExit(f'{os.path.basename(path)} line {n}: unknown block type "{m[1]}"')
            cur = Block(m[1], int(m[2]) if m[2] else None, {}, [], path, n); blocks.append(cur); continue
        if l.startswith('? '):
            try: cur.flags.append(Flag.parse(l))
            except ValueError as e: raise SystemExit(f'{os.path.basename(path)} line {n}: {e}')
            continue
        m = re.match(r'(ar|show|en|who|sub|q|plain|id): ?(.*)$', l)
        if not m: raise SystemExit(f'{os.path.basename(path)} line {n}: this line is not understood: {l[:80]}')
        cur.f[m[1]] = m[2]
    return Chapter(path, header, blocks)

class Book:
    def __init__(self, folder):
        self.dir = os.path.abspath(folder)
        self.cfg = tomllib.load(open(os.path.join(self.dir, 'book.toml'), 'rb'))
        self.chapters = [read_file(f) for f in sorted(glob.glob(os.path.join(self.dir, 'text', '*.txt')))]
        last = 0; count = {}
        for b in self.blocks():
            b.page = b.page or last; last = b.page; count[b.page] = count.get(b.page, 0) + 1; b.id = f'{b.page:03d}.{count[b.page]:02d}'
    def blocks(self): return [b for c in self.chapters for b in c.blocks]
    def flags(self): return [(b, f) for b in self.blocks() for f in b.flags]
    def path(self, *p): return os.path.join(self.dir, *p)
    def glossary(self):
        import csv
        p = self.path('glossary.csv')
        return list(csv.DictReader(open(p, encoding='utf-8-sig'))) if os.path.exists(p) else []

def clean(en):
    """English without marks"""
    en = re.sub(r'\{\{fn:\w+\}\}', '', en); en = re.sub(r'\[\[(.*?)\]\]', r'[\1]', en)
    return en.replace('**', '').replace('^^', '').replace('*', '')

def verse_marks(ar):
    """inline verses in Arabic: ﴿2:102|wording﴾ or ﴿wording﴾ -> (ref or None, wording)"""
    return [(m[1], m[2]) for m in re.finditer(r'﴿(?:([\d:\-]+)\|)?([^﴾]*)﴾', ar)]
