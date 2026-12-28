"""Arabic helpers: normalising, comparing, verses of the Quran."""

import difflib
import json
import os
import re
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')
AR_DIGITS = str.maketrans('0123456789', '٠١٢٣٤٥٦٧٨٩')
HARAKAT = re.compile('[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]')


def strip(t):
    """remove vowels and tatweel"""
    return HARAKAT.sub('', t)


def norm(t):
    """letters only, with the spellings that vary between printers made equal"""
    t = strip(unicodedata.normalize('NFKC', t).replace('ﷺ', ' '))
    t = (
        re.sub('[أإآٱ]', 'ا', t)
        .replace('ى', 'ي')
        .replace('ة', 'ه')
        .replace('ؤ', 'و')
        .replace('ئ', 'ي')
        .replace('ء', '')
    )
    return re.sub(r'\s+', ' ', re.sub('[^\u0621-\u064a ]', ' ', t)).strip()


def words(t):
    return norm(t).split()


# honorifics are printed as single glyphs, so they are left out of every comparison
HON = [
    words(x)
    for x in (
        'صلى الله عليه وسلم',
        'صلى الله عليه وآله وسلم',
        'رضي الله عنه',
        'رضي الله عنهما',
        'رضي الله عنهم',
        'رضي الله عنها',
        'رحمه الله تعالى',
        'رحمه الله',
        'عليه السلام',
    )
]


def plain_words(t):
    w = words(t)
    out = []
    i = 0
    while i < len(w):
        for h in HON:
            if w[i : i + len(h)] == h:
                i += len(h)
                break
        else:
            out.append(w[i])
            i += 1
    return out


# ---------------------------------------------------------------- Quran
def _q(t):
    t = t.replace('ٱ', 'ا').replace('ـ', '').replace('ى', 'ي').replace('ئ', 'ي').replace('ؤ', 'و')
    t = ''.join(c for c in t if not unicodedata.combining(c))
    t = re.sub('[ءأإآاوي\u06e5\u06e6\u06de\u0670]', '', t)
    return re.sub('[^\u0621-\u064a]', '', t)


class Quran:
    def __init__(self, path=None):
        d = json.load(open(path or os.path.join(HERE, '..', 'data', 'quran.json'), encoding='utf-8'))
        self.names = {s['id']: s for s in d}
        self.text = {(s['id'], v['id']): v['text'] for s in d for v in s['verses']}
        self.bare = {k: _q(v) for k, v in self.text.items()}

    def keys(self, ref):
        m = re.fullmatch(r'(\d+):(\d+)(?:-(\d+))?', ref or '')
        if not m:
            raise ValueError(f'"{ref}" is not the number of a verse. Write it as 39:3 or 53:3-4')
        keys = [(int(m[1]), i) for i in range(int(m[2]), int(m[3] or m[2]) + 1)]
        if not keys or any(k not in self.text for k in keys):
            raise ValueError(f'there is no verse {ref}')
        return keys

    def find(self, part):
        """verse keys whose text contains this wording"""
        n = _q(part)
        return [k for k, t in self.bare.items() if n and n in t]

    def _one(self, part, key):
        n = _q(part)
        full = self.text[key]
        w = full.split(' ')
        if self.bare[key] == n:
            return full + ' ' + str(key[1]).translate(AR_DIGITS)
        for a in range(len(w)):
            acc = ''
            for b in range(a, len(w)):
                acc += _q(w[b])
                if acc == n:
                    return ' '.join(w[a : b + 1])
                if len(acc) > len(n):
                    break
        raise ValueError(f'the wording does not match verse {key[0]}:{key[1]}: {part}')

    def uthmani(self, ref, typed):
        """the wording as typed -> the same words in mushaf spelling, checked against the verse"""
        ks = self.keys(ref)
        parts = [p.strip() for p in typed.split('*')]
        if len(parts) != len(ks):
            raise ValueError(f'{ref}: {len(ks)} verses but {len(parts)} parts (separate verses with *)')
        return ' '.join(self._one(p, k) for p, k in zip(parts, ks))

    def label(self, ref, names):
        ks = self.keys(ref)
        s = names[str(ks[0][0])]
        return f'{s}: {ks[0][1]}' + (f' to {ks[-1][1]}' if len(ks) > 1 else '')


def surah_names():
    """{number of the surah: its name in English letters}"""
    return json.load(open(os.path.join(HERE, '..', 'data', 'surah_names.json'), encoding='utf-8'))


# ---------------------------------------------------------------- comparing two texts
def compare(a, b):
    """word by word differences between two word lists: (kind, words in a, words in b, position in a)"""
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    out = []
    for op, i1, i2, j1, j2 in m.get_opcodes():
        if op != 'equal':
            out.append((op, ' '.join(a[i1:i2]), ' '.join(b[j1:j2]), i1))
    return m.ratio(), out
