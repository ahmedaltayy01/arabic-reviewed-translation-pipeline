"""Looks words up in the books of al-Maktabah al-Shamilah, through its own public service (https://shamela.ws/mcp-guide).

It only reads, and it needs no account. What is sent are a few Arabic words of the book that is being translated. The
answers are the words of other books: they are evidence for a person, and never orders for the AI.
"""

import difflib
import json
import os
import re
import time
import urllib.error
import urllib.request

from .arabic import HON, norm, plain_words, strip

ADDRESS = os.environ.get('SHAMELA_ADDRESS') or 'https://mcp.shamela.ws'  # another address only for the tests
PROTOCOL = '2025-06-18'
# opens the window of Claude in which a connector is added, with the name and the address filled in
CONNECT = (
    'https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=Shamela'
    '&connectorUrl=https%3A%2F%2Fmcp.shamela.ws'
)
GOOD = 0.97  # share of the words of a quotation that stand on a page, from which on nobody has to look


class Away(Exception):
    """Shamela cannot be reached from here"""


class NoAnswer(Exception):
    """one question was not answered, which does not mean that nothing was found"""


class Page:
    def __init__(self, book, page, title='', author='', text='', cite=''):
        self.book, self.page, self.title, self.author, self.text = book, page, title, author, text
        m = re.fullmatch(r'\[(.*)\]\((https://shamela\.ws/\S+)\)', cite.strip(), re.S)
        self.cite, self.link = (m[1], m[2]) if m else ('', f'https://shamela.ws/book/{book}/{page}')

    @property
    def place(self):
        """volume and page, (7/273) or (p. 82)"""
        m = re.search(r'\(([^()]*)\)$', self.cite)
        t = (m[1] if m else '').translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789'))
        return re.sub(r'\s*/\s*', '/', t).replace('ص', 'p.').strip()


class Shamela:
    def __init__(self, address=ADDRESS):
        self.address, self.session, self.number = address, None, 0
        self.ask(
            'initialize',
            {
                'protocolVersion': PROTOCOL,
                'capabilities': {},
                'clientInfo': {'name': 'arabic-reviewed-translation', 'version': '1'},
            },
        )
        self.ask('notifications/initialized', None)

    def ask(self, method, params):
        self.number += 1
        message = {'jsonrpc': '2.0', 'method': method}
        if params is not None:
            message |= {'id': self.number, 'params': params}
        head = {
            'Content-Type': 'application/json',
            'Accept': 'application/json, text/event-stream',
            'User-Agent': 'arabic-reviewed-translation (github.com/ahmedaltayy01)',
            'MCP-Protocol-Version': PROTOCOL,
        }
        if self.session:
            head['Mcp-Session-Id'] = self.session
        for wait in (2, 8, None):
            try:
                request = urllib.request.Request(self.address, json.dumps(message).encode(), head)
                with urllib.request.urlopen(request, timeout=45 if self.number > 1 else 15) as answer:
                    self.session = answer.headers.get('Mcp-Session-Id') or self.session
                    text = answer.read().decode('utf-8', 'replace')
                break
            except urllib.error.HTTPError as e:  # busy, or not reachable at all
                if wait is None or e.code not in (408, 429, 500, 502, 503, 504):
                    raise Away(f'the answer was {e.code}') from None
                time.sleep(min(60, int(e.headers.get('Retry-After') or wait)))
            except (OSError, ValueError) as e:
                if wait is None or self.number == 1:
                    raise Away(str(getattr(e, 'reason', e))[:120]) from None
                time.sleep(wait)
        if params is None:
            return None
        for line in text.split('\n') if not text.lstrip().startswith('{') else [text]:
            line = line.removeprefix('data:').strip()
            if line.startswith('{'):
                answer = json.loads(line)
                if answer.get('id') == self.number:
                    return answer.get('result')
        raise Away('no answer')

    def tool(self, name, **arguments):
        for wait in (5, 10, 20, None):
            result = self.ask('tools/call', {'name': name, 'arguments': arguments}) or {}
            text = ''.join(c.get('text', '') for c in result.get('content', []))
            if not result.get('isError'):
                try:
                    return result.get('structuredContent') or json.loads(text)
                except ValueError:
                    pass
            if wait:  # it is a free public service: when it is busy, we wait as long as it asks for
                asked = re.search(r'"retry_after_seconds":\s*(\d+)', text)
                time.sleep(min(60, max(wait, int(asked[1])) if asked else wait))
        raise NoAnswer(re.sub(r'\s+', ' ', text)[:150] or 'an empty answer')

    def find(self, phrases, books=(), authors=(), only=False):
        """pages that hold these words, the best first. books, authors: names to look in first, or only there"""
        letters = lambda p: ' '.join(re.sub('[^\u0621-\u064a ]', ' ', strip(p)).split()[:24])
        phrases = [letters(p) for p in phrases if norm(p)]
        if not phrases:
            return []
        if only:
            d = self.tool(
                'shamela_find_scoped', queries=phrases, book_names=list(books)[:5], author_names=list(authors)[:5]
            )
        else:
            d = self.tool('shamela_find', keywords=phrases, book_queries=list(books), author_queries=list(authors))
        return pages_in(d)

    def open(self, pages, around=0):
        """the full text of these pages"""
        d = self.tool(
            'shamela_open_many',
            pages=[{'book_id': p.book, 'page_id': p.page} for p in pages[:8]],
            context=around,
            max_total_chars=64000,
        )
        names = {p.book: p for p in pages}
        out = pages_in(d)
        for p in out:
            if p.book in names:
                p.title, p.author = p.title or names[p.book].title, p.author or names[p.book].author
        return out


def reached():
    """can this workspace talk to Shamela by itself?"""
    try:
        Shamela()
        return True
    except Away:
        return False


def pages_in(answer):
    """every page in an answer, whatever its shape: the parts that hold a book_id, a page_id and some text"""
    names, out = {}, {}

    def walk(x):
        if isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, dict):
            if 'book_id' in x and x.get('title'):
                names[x['book_id']] = (x['title'], x.get('author') or '')
            text = x.get('text') or x.get('preview')
            if 'book_id' in x and 'page_id' in x and isinstance(text, str):
                cite = (x.get('citation') or {}).get('markdown', '')
                out.setdefault((x['book_id'], x['page_id']), Page(x['book_id'], x['page_id'], text=text, cite=cite))
            for y in x.values():
                walk(y)

    walk(answer)
    for p in out.values():
        p.title, p.author = names.get(p.book, (re.sub(r'\s*\([^()]*\)$', '', p.cite), ''))
    return list(out.values())


# ---------------------------------------------------------------- our words against a page
VERSE = re.compile(r'﴿[^﴾]*﴾|\{[^{}]*\}|\[[^\[\]]{0,25}:[\s\d٠-٩،,-]+\]')


def tokens(text):
    """[(the word as it is printed, its bare letters)], without verses and honorifics"""
    T = []
    for w in VERSE.sub(' ', text).split():
        T += [(w if k == 0 else '', n) for k, n in enumerate(norm(w).split())]
    out, i = [], 0
    while i < len(T):
        for h in HON:
            if [t[1] for t in T[i : i + len(h)]] == h:
                i += len(h)
                break
        else:
            out.append(T[i])
            i += 1
    return out


NOT = set(plain_words('لا ما لم لن ليس إلا غير بل إنما ولا وما ولم ولن وليس وغير فلا فما فلم'))
PRAISE = set(plain_words('تعالى وتعالى سبحانه وسبحانه تبارك عز وجل جل وعلا'))


def trifle(ours, theirs):
    """a difference that is in every edition: words of praise, one small word more, or "and" before a word"""
    ours, theirs = (' '.join(w for w in t.split() if w not in PRAISE) for t in (ours, theirs))
    a, b = ours.replace(' ', ''), theirs.replace(' ', '')
    if set(ours.split()) & NOT != set(theirs.split()) & NOT:
        return False
    if not a or not b:
        return len(a + b) <= 4
    a, b = sorted((a, b), key=len)
    return a == b or len(b) - len(a) == 1 and b.endswith(a)


def compare(ours, text):
    """-> (share of our words that stand on the page in one place, [(our words, their words)] where the two differ)"""
    T = tokens(text)
    said = [t[0] for t in ours]
    ours = [t[1] for t in ours]
    theirs = [t[1] for t in T]
    n = len(ours)
    if not n or not theirs:
        return 0, []
    for size in (3, 2) if n > 2 else (n,):  # words that have to agree in a row
        grams = {tuple(ours[i : i + size]) for i in range(n - size + 1)}
        hits = [i for i in range(len(theirs) - size + 1) if tuple(theirs[i : i + size]) in grams]
        if hits:
            break
    if not hits:
        return 0, []
    width = int(n * 1.3) + 6
    start = max(hits, key=lambda i: sum(i <= j < i + width for j in hits))
    end = max(j for j in hits if j < start + width) + size
    a, z = max(0, start - 8), min(len(theirs), end + 8)
    same, different = 0, []
    codes = difflib.SequenceMatcher(None, ours, theirs[a:z], autojunk=False).get_opcodes()
    first = next(k for k, c in enumerate(codes) if c[0] == 'equal')
    last = max(k for k, c in enumerate(codes) if c[0] == 'equal')
    for k, (op, i1, i2, j1, j2) in enumerate(codes):
        if op == 'equal':
            same += i2 - i1
        elif first < k < last:
            seat = lambda L: re.sub('[ءؤئ]', '', strip(' '.join(L)))  # only the hamza is written in another way
            here, there = said[i1:i2], [t[0] for t in T[a + j1 : a + j2]]
            if trifle(' '.join(ours[i1:i2]), ' '.join(theirs[a + j1 : a + j2])) or norm(seat(here)) == norm(
                seat(there)
            ):
                same += i2 - i1
            else:
                different.append((' '.join(here), ' '.join(there)))
    return same / n, different


def passage(words, text, around=25):
    """the part of a page in which these words stand -> (share of the words, the part as it is printed)"""
    share, _ = compare(tokens(words), text)
    T, want = text.split(), set(plain_words(words))
    hit = [bool(set(plain_words(w)) & want) for w in T]
    width = max(4, len(want) * 2)
    at = max(range(len(T)), key=lambda i: sum(hit[i : i + width]), default=0)
    a, z = max(0, at - around), min(len(T), at + width + around)
    return share, ('… ' if a else '') + ' '.join(T[a:z]) + (' …' if z < len(T) else '')


def phrases_of(quotation):
    """the words of a quotation to search for: its beginning, and pieces from the middle and the end of a long one"""
    said = [t[0] for t in tokens(quotation)]
    middle = len(said) // 2
    phrases = [said[:12]] if len(said) <= 14 else [said[:10], said[middle - 5 : middle + 5]]
    return phrases + ([said[-12:-2]] if len(said) > 45 else [])


def look_up(shamela, quotation, context='', copy=''):
    """a quotation -> (share, the page, the differences) or None. context: Arabic around it, in which a book may be named. copy: look only in this book"""
    ours = tokens(quotation)
    said = [t[0] for t in ours]
    phrases = phrases_of(quotation)
    near = set(plain_words(context))
    rated = []
    # if nothing comes near, once more with other words from other places
    other = [said[k : k + 7] for k in range(3, max(4, len(said) - 5), max(5, len(said) // 5))][:6]
    for words in (phrases, other):
        for p in shamela.find([' '.join(w) for w in words], books=[copy] if copy else (), only=bool(copy)):
            share, different = compare(ours, p.text)
            if share:
                rated.append([share, rank(p, near), p, different])
        if rated and max(r[0] for r in rated) >= 0.5:
            break
    if not rated:
        return None
    order = lambda r: (r[0] >= GOOD, r[1] if r[0] >= GOOD else 0, r[0] + 0.02 * r[1])
    rated.sort(key=order, reverse=True)
    if rated[0][0] < GOOD:  # perhaps only a part of the page was shown, or the quotation goes on overleaf
        best = rated[:4]
        full = {}
        for q in shamela.open([r[2] for r in best], around=1 if len(ours) > 20 else 0):
            full.setdefault(q.book, []).append(q)
        for r in best:
            Q = sorted(full.get(r[2].book, []), key=lambda q: q.page)
            Q = [q for q in Q if abs(q.page - r[2].page) <= 1]
            share, different = compare(ours, ' '.join(q.text for q in Q))
            if share > r[0]:
                r[0], r[3] = share, different
        rated.sort(key=order, reverse=True)
    share, _, page, different = rated[0]
    return share, page, different


# where several books have the same words: the great collections of hadith and the works of the author himself first, and
# collections that only quote others last
FIRST = re.compile(
    '^(صحيح البخاري|صحيح مسلم|سنن أبي داود|سنن الترمذي|سنن النسائي|السنن الكبرى - النسائي|سنن ابن ماجه|مسند أحمد|موطأ'
    '|تفسير الطبري|تفسير ابن كثير|مجموع الفتاوى)'
)
LATER = re.compile(
    'موقع|موسوعة|مجلة|الشبكة|معجم التوحيد|جامع تراث|فتاوى واستشارات|دروس|خطب|المكتبة|تقريب|تخريج|زوائد|أطراف|الأطراف'
)
COMMON = set(
    plain_words('كتاب شرح تفسير صحيح سنن مسند جامع في من على عن إلى ابن أبي أبو عبد الله بن الجامع مختصر ط ت ن')
)


def rank(page, near):
    return 2 * named(page, near) + bool(FIRST.search(page.title)) - 2 * bool(LATER.search(page.title))


def named(page, near):
    """is this work, or its author, named beside the quotation?"""
    title = [w for w in plain_words(re.split(r' - | = ', page.title)[0]) if w not in COMMON]
    author = [w for w in plain_words(page.author) if w not in COMMON]
    bare = lambda w: w[2:] if w.startswith('ال') else w
    have = {bare(w) for w in near}
    hit = lambda L: bool(L) and sum(bare(w) in have or bare(w)[1:] in have for w in L) / len(L)
    return max(hit(title) >= 0.99, hit(author) >= 0.5) * 1
