"""The audit: every point that a machine can check, with its result. The rest is for people (see README.md)."""

import csv
import hashlib
import os
import re
import unicodedata
from collections import Counter, defaultdict

from . import ocr
from . import trace as tr
from .arabic import norm, plain_words, words
from .book import FN, MARKED, QUOTES, clean, form_of, verse_marks, without_marks
from .pdf import contents

ND = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')


def key(b, extra=''):
    return hashlib.sha1((norm(b.ar) + '|' + clean(b.en) + '|' + b.sub + '|' + extra).encode()).hexdigest()[:10]


def base(w):
    return (
        ''.join(c for c in unicodedata.normalize('NFD', w) if not unicodedata.combining(c))
        .replace('ʿ', '')
        .replace('ʾ', '')
        .lower()
    )


def sound(w):
    return re.sub(r'(.)\1+', r'\1', base(w)).replace('iya', 'ia')


class Point:
    def __init__(self, id, name, catches, target):
        self.id, self.name, self.catches, self.target = id, name, catches, target
        self.finds = []
        self.result = ''
        self.ok = None
        self.seen = 0

    def add(self, b, what, extra=''):
        self.finds.append((b, what, extra))


NEG = set(
    'لا لم لن ليس ليست ليسوا غير ولا ولم ولن وليس فلا فلم فلن فليس بلا دون عدم بعدم وعدم لعدم لست لستم الا بغير وغير وغيره وغيرهم وغيرها'.split()
)
STRONG = set('لا لم لن ليس ليست ليسوا ولا ولم ولن وليس فلا فلم فلن فليس بلا لست لستم'.split())
NEG_EN = re.compile(
    r'\b(not|no|nor|never|neither|none|nothing|without|cannot|nobody|refus\w*|lack\w*|absence|un\w+|in\w+able|impossible|invalid|other than|except|unless|only|but|fail\w*|abstain\w*|stop\w*|free from|rather|avoid\w*|den(?:y|ies|ied|ial)|dis\w+|ceas\w*|until)\b|n’t',
    re.I,
)
NEG_EN_STRONG = re.compile(r'\b(not|no|nor|never|neither|none|nothing|without|cannot)\b|n’t', re.I)
LIMIT = re.compile(r'(?:^| )(?:و|ف)?(?:انما|الا)(?= |$)')
LIMIT_EN = re.compile(
    r'\b(only|except\w*|unless|but|other than|save|none|until|merely|rather|nothing|alone|if|is simply|surely|indeed)\b',
    re.I,
)


class Audit:
    """what every check can use: the book, all its passages, and those with text in both languages"""

    def __init__(self, book, quran, built=None, tracing=True):
        self.book, self.quran, self.built, self.tracing = book, quran, built, tracing
        self.passages = book.blocks()
        self.texts = [b for b in self.passages if b.type not in ('ornament', 'date')]
        self.points = []

    def point(self, *about):
        self.points.append(Point(*about))
        return self.points[-1]


# ---------------------------------------------------------------- the checks, one function for each
def coverage(audit):
    """every page has its text"""
    book, B, c, have = audit.book, audit.passages, audit.book.cfg['scan'], audit.book.covered()
    p = audit.point(
        '01',
        'Every line of every printed page is there',
        'a page, a paragraph or a line left out',
        'all pages',
    )
    want = [
        n
        for n in range(c['first_page'], min(c['last_page'], max(have, default=0)) + 1)
        if n not in c.get('no_text', [])
    ]
    for b in B:
        for n in (b.page, b.pages[-1]):
            if not c['first_page'] <= n <= c['last_page']:
                p.add(b, f'there is no page {n}. The pages are {c["first_page"]} to {c["last_page"]}', 'nopage')
                break
    bad = 0
    for n in want:
        f = ocr.missing_lines(book, n)
        if f is None:
            if n not in have:
                bad += 1
                p.add(
                    None,
                    f'no text for page {n}. Translate it, or put it into no_text in book.toml. If the page only goes on '
                    f'with a passage that began before it, write both pages into the head of that passage: [body p{n - 1}-{n}]',
                )
        elif f:
            bad += 1
            [
                p.add(
                    next((b for b in B if b.page >= n), None),
                    f'page {n}, a line of the page is not in our Arabic: {x}',
                    'line' + x,
                )
                for x in f
            ]
    p.result = f'{len(want) - bad} of {len(want)} pages'
    p.value = 1 - bad / max(1, len(want))


def both_languages(audit):
    """nothing is left untranslated"""
    T = audit.texts
    p = audit.point(
        '02',
        'Arabic and English in every block',
        'a paragraph left untranslated, or English with no Arabic behind it',
        'all blocks',
    )
    for b in T:
        if not b.ar or not b.en:
            p.add(b, 'the ' + ('Arabic' if not b.ar else 'English') + ' is missing')
    p.result = f'{len(T) - len(p.finds)} of {len(T)} blocks'
    p.value = 1 - len(p.finds) / max(1, len(T))


def verses(audit):
    """the wording of every verse against the mushaf"""
    quran, T = audit.quran, audit.texts
    p = audit.point('03', 'Verses match the mushaf', 'a wrong verse number, a slip in a verse', 'all verses')
    n = 0
    for b in T:
        L = ([(b.q, b.show or b.ar)] if b.type == 'ayah' else []) + (
            verse_marks(b.show or b.ar) if b.type != 'ayah' else []
        )
        for ref, t in L:
            n += 1
            try:
                if '|' in t:
                    raise ValueError(f'the number of the verse has to stand as ﴿39:3|the wording﴾: {t[:50]}')
                if not ref:
                    h = [quran.find(x.strip()) for x in t.split('*')]
                    if any(len(x) != 1 for x in h):
                        raise ValueError(f'which verse is this? give the reference: {t[:50]}')
                    ref = f'{h[0][0][0]}:{h[0][0][1]}' + (f'-{h[-1][0][1]}' if len(h) > 1 else '')
                quran.uthmani(ref, t)
            except ValueError as e:
                p.add(b, str(e))
    p.result = f'{n - len(p.finds)} of {n} verses'
    p.value = 1 - len(p.finds) / max(1, n)


def double_reading(audit):
    """our Arabic against the machine reading, in both directions"""
    book, quran, B, c, have = (
        audit.book,
        audit.quran,
        audit.passages,
        audit.book.cfg['scan'],
        audit.book.covered(),
    )
    p = audit.point(
        '04',
        'The Arabic read twice from the page',
        'a word misread or skipped when the Arabic was typed',
        '97% confirmed by machine, the rest looked at by eye',
    )
    D = ocr.double_reading(book)
    W = sum(x[1] for x in D)
    O = sum(x[2] for x in D)
    for n, w, o, bad in D:
        if bad:
            p.add(
                next(b for b in B if b.page == n),
                'not confirmed by the machine reading: ' + ' '.join(bad),
                'ocr' + ' '.join(bad),
            )
    known, surahs = ocr.vocabulary(book, quran)
    for n in range(c['first_page'], min(c['last_page'], max(have, default=0)) + 1):
        for before, w in ocr.left_out(book, n, known, surahs) if n not in c.get('no_text', []) else []:
            p.add(
                next((b for b in reversed(B) if b.page <= n), None),
                f'page {n}, on the page but perhaps not in our Arabic: {w}' + (f' (after {before})' if before else ''),
                f'lost{n}{w}',
            )
    hard_to_read(book, B, p)
    p.result = f'{O:,} of {W:,} words' if W else 'no machine reading here'
    p.value = O / W if W else 0
    p.pages = D


def numbers(audit):
    """volumes, pages and years"""
    T = audit.texts
    p = audit.point(
        '05', 'Numbers and references carried over', 'a volume, page or number changed or lost', 'all numbers'
    )
    n = 0
    for b in T:
        if b.type == 'ayah':
            continue
        a = re.sub('﴿[^﴾]*﴾', ' ', b.ar).translate(ND)
        e = re.sub(
            r'\[\[.*?\]\]',
            lambda m: m[0] if not re.search(r'[A-Za-zāīū]+: \d', m[0]) else ' ',
            b.en + ' ' + b.sub,
        )
        A = Counter(re.findall(r'\d+', a))
        E = Counter(re.findall(r'\d+', e))
        n += sum(A.values())
        d = A - E
        if d:
            p.add(b, 'in the Arabic but not in the English: ' + ', '.join(d), 'num')
    bad = sum(1 for _ in p.finds)
    p.result = f'{n} numbers, {bad} blocks to look at'
    p.value = 1 - bad / max(1, n)


def glossary(audit):
    """fixed terms"""
    book, T = audit.book, audit.texts
    p = audit.point('06', 'Fixed terms used', 'the same term turned into different English words', '98%')
    G = [
        (
            g['ar'],
            re.compile(form_of(g)),
            [x.strip().lower() for x in re.split(r'[|/]', g['en'] + '|' + g['also']) if x.strip()],
        )
        for g in book.glossary()
    ]
    n = bad = 0
    for b in T:
        a = norm(re.sub('﴿[^﴾]*﴾', ' ', b.ar)) if b.type != 'ayah' else ''
        e = clean(b.en + ' ' + b.sub).lower()
        for t, f, en in G:
            if a and f.search(a):
                n += 1
                en2 = [re.sub(r'\(.*?\)|\.\.\.', '', x).strip() for x in en] + [
                    x for y in en for x in re.findall(r'\((.*?)\)', y)
                ]
                if not any(x and x in e for x in en2):
                    bad += 1
                    p.add(b, f'{t} is in the Arabic, none of its fixed renderings is in the English', 'glo' + t)
    p.result = f'{n - bad} of {n} uses' if n else 'no glossary yet'
    p.value = 1 - bad / n if n else 1


def negation(audit):
    """a not lost or added"""
    T = audit.texts
    p = audit.point('07', 'Negation kept', 'a "not" lost or added, which turns the meaning round', 'all looked at')
    for b in T:
        w = set(plain_words(b.ar))
        e = clean(b.en)
        if w & STRONG and not NEG_EN.search(e):
            p.add(
                b,
                'the Arabic has a negation (' + ' '.join(sorted(w & STRONG)) + '), the English has none',
                'neg',
            )
        elif (
            NEG_EN_STRONG.search(e)
            and not w & NEG
            and not re.search(
                r'(?:^| )(?:و|ف|ا|او)?(?:ما|مما|ليست|لولا|لو|ابي|ابوا|نفي|كلا|انتفي|انتفا|حرم|نهي|بري|منع|يمتنع|اللات|الاتقوم|الاي\w*|الات\w*|الان\w*|ليسو|لي?لا|بان لا|اني لا|كيلا|لكيلا|لم\w*|سوي|ان|هل|تعالي)(?= |$)',
                norm(b.ar),
            )
        ):
            p.add(b, 'the English has a negation that is not in the Arabic', 'neg')
    p.result = f'{len(p.finds)} blocks to look at'


def limits(audit):
    """the words except and only"""
    T = audit.texts
    p = audit.point(
        '08',
        'Exceptions and limits kept',
        'an "except" or "only" lost, which widens a ruling',
        'all looked at',
    )
    for b in T:
        if LIMIT.search(norm(b.ar)) and not LIMIT_EN.search(clean(b.en)):
            p.add(b, 'the Arabic has إلا or إنما, the English has no matching word', 'lim')
    p.result = f'{len(p.finds)} blocks to look at'


def length(audit):
    """English that is much shorter or longer than usual"""
    T = audit.texts
    p = audit.point(
        '09', 'Length in proportion', 'a sentence skipped, or explanation added to the text', 'all looked at'
    )
    R = defaultdict(list)
    for b in T:
        a = len(words(b.ar))
        e = len(re.findall(r'[\w’ʿʾ]+', clean(b.en)))
        if a >= 8:
            R[b.type if b.type in QUOTES + ('ayah',) else 'body'].append((e / a, b))
    for t, L in R.items():
        v = sorted(x for x, _ in L)
        m = v[len(v) // 2]
        for r, b in L:
            if r < m * 0.68 or r > m * 1.5:
                p.add(
                    b,
                    f'{r:.2f} English words for each Arabic word, usual for this kind of text is {m:.2f}',
                    'len',
                )
    p.result = f'{len(p.finds)} blocks to look at'


def chains(audit):
    """links of a chain of narration"""
    T = audit.texts
    p = audit.point('10', 'Chains of narration complete', 'a narrator dropped from a chain', 'all looked at')
    for b in T:
        n = len(
            re.findall(
                r'(?:^| )عن (?!ذلك|ذالك|هذا|دين|شي|غير|نفس|ال(?!حسن|زهري|اعمش|شعبي|نبي|اوزاعي|بخاري|امام|ليث|مقبري|اعرج|قاسم)|طري[قه]|سما|ما|من|ان|كل)',
                norm(re.sub('﴿[^﴾]*﴾', ' ', b.ar)),
            )
        )
        e = len(re.findall(r'\b(from|by|of|on|about)\b', clean(b.en)))
        if n >= 3 and e < n:
            p.add(b, f'{n} links with عن in the Arabic, {e} in the English', 'cha')
    p.result = f'{len(p.finds)} blocks to look at'


def honorifics(audit):
    """the prayer upon the Prophet"""
    T = audit.texts
    p = audit.point('11', 'The prayer upon the Prophet ﷺ carried over', 'ﷺ dropped or added', 'all blocks')
    for b in T:
        a = len(re.findall('ﷺ', b.ar)) + len(
            re.findall(r'صلي الله عليه و(?:علي )?(?:اله و(?:صحبه و)?)?سلم', norm(b.ar.replace('ﷺ', ' ')))
        )
        e = b.en.count('ﷺ') + len(re.findall(r'prayers and peace|peace and blessings', b.en))
        if a != e:
            p.add(b, f'{a} in the Arabic, {e} in the English', 'saw')
    p.result = f'{len(p.finds)} blocks to look at'


def repeated_arabic(audit):
    """one sentence, one translation"""
    T = audit.texts
    p = audit.point('12', 'The same Arabic has the same English', 'a repeated sentence translated in two ways', '100%')
    S = defaultdict(list)
    n = 0
    for b in T:
        k = norm(b.ar)
        if len(k.split()) >= 4:
            S[k].append(b)
    V = {}
    for b in T:
        if b.type == 'ayah':
            V.setdefault(b.q or norm(b.ar), []).append(b)
    for L in [x for x in S.values() if len(x) > 1] + [
        x for x in V.values() if len(x) > 1 and len({norm(y.ar) for y in x}) == 1
    ]:
        n += 1
        if len({clean(b.en).strip('“”‘’.: ') for b in L}) > 1:
            p.add(L[0], 'different English for the same Arabic in ' + ', '.join(b.id for b in L), 'rep')
    p.result = f'{n - len(p.finds)} of {n} repeated passages'
    p.value = 1 - len(p.finds) / max(1, n)


def names(audit):
    """one man, one spelling"""
    T = audit.texts
    p = audit.point('13', 'Names spelled one way', 'one man under two spellings', 'none')
    N = defaultdict(Counter)
    for b in T:
        for w in re.findall(
            r'[ʿʾA-Za-zĀāĪīŪūḤḥṢṣḌḍṬṭẒẓ’-]+',
            clean(re.sub(r'(?<!\*)\*(?!\*)[^*]+\*(?!\*)|ʿAbd Allāh', ' ', b.en + ' ' + b.sub + ' ' + b.who)),
        ):  # titles in italics have their own spelling
            w = w.strip('’-')
            if re.search('[ʿʾāīūĀĪŪḥṣḍṭẓḤṢḌṬẒ]', w) or w[:1].isupper():
                N[re.sub('^al-', '', sound(w))][re.sub('^[Aa]l-', '', w)] += 1
    for k, v in sorted(N.items()):
        f = [x for x in v if x[:1].isupper() or x[:1] in 'ʿʾ']
        g = {x.lower() for x in v if re.search('[ʿʾāīūḥṣḍṭẓ]', x.lower())} | {x.lower() for x in f}
        if len(g) > 1 and any(re.search('[ʿʾāīūḥṣḍṭẓ]', x) for x in g):
            p.add(None, 'spelled ' + ' and '.join(f'{x} ({v[x]})' for x in v), 'nam' + k)
    p.result = f'{len(p.finds)} names to look at'


def flags(audit):
    """questions that hang on words of the text"""
    book, B = audit.book, audit.passages
    p = audit.point(
        '14',
        'Questions correctly attached',
        'a question about words that are no longer in the text',
        'all questions',
    )
    for b in B:
        for f in b.flags:
            if (
                f.open
                and clean(f.used) not in clean(b.en)
                and clean(f.used) not in clean(b.sub)
                and clean(f.used) not in clean(b.who)
            ):
                p.add(b, f'the words "{f.used}" are not in the English', 'fla')
    p.result = f'{len(book.flags()) - len(p.finds)} of {len(book.flags())} questions'
    p.value = 1 - len(p.finds) / max(1, len(book.flags()))


def footnotes(audit):
    """as many as the print has"""
    B = audit.passages
    p = audit.point(
        '15',
        'Footnotes only where the print has them',
        'a footnote lost, or one that the author did not write',
        'all footnotes',
    )
    book = audit.book
    marks = sum(len(FN.findall(b.f.get(k, ''))) for b in B if b.type != 'footnote' for k in MARKED)
    for b, x in book.loose_marks:
        p.add(
            b,
            f'the mark of footnote {x} stands here, but no footnote with id {x} is left for it. The marks and the '
            'footnotes are paired in their order, the first mark of a number with the first footnote of that number',
            'fn' + x,
        )
    for n in book.notes:
        if not n.f.get('id'):
            p.add(n, 'this footnote has no number. Give it a line like "id: 1", with the number that the page prints', 'fnid')
        elif not n.marked:
            x = n.f['id']
            p.add(n, f'footnote {x} of page {n.page} has no mark in the text. Put {{{{fn:{x}}}}} where the page has it', 'fn' + x)
    p.result = f'{len(book.notes)} footnotes, {marks} marks'


def style(audit):
    """dashes, brackets, quotation marks"""
    B = audit.passages

    def goes_on(b):  # a quotation of several paragraphs: each opens with a mark, only the last closes
        n = next((x for x in B[B.index(b) + 1 :] if x.type not in ('ayah', 'hadith', 'footnote')), None)
        return n is not None and re.match(r'[*^]*“', n.en) is not None

    p = audit.point(
        '16',
        'House style',
        'long dashes, unbalanced quotation marks or brackets, stray Arabic, double spaces',
        'no faults',
    )
    for b in B:
        for t in (b.en, b.sub, b.who):
            if not t:
                continue
            u = clean(t)
            q = re.sub(r'(?<=\w)’(?=\w)|(?<=s)’(?= )', '', u)
            F = []
            if re.search('[–—―]', u):
                F.append('long dash')
            k = u.count('“') - u.count('”')
            if k and not (k == 1 and t is b.en and goes_on(b)):
                F.append('double quotation marks do not balance')
            u2 = re.sub(r'(?<=\w)’(?=\w)', '', u)
            if q.count('‘') != q.count('’') and u2.count('‘') != u2.count('’'):
                F.append('single quotation marks do not balance')
            for x, y in ('()', '[]'):
                if u.count(x) != u.count(y):
                    F.append(f'{x}{y} do not balance')
            if re.search('[\u0600-\u06ff]', u):
                F.append('Arabic letters in the English')
            if '  ' in u or re.search(r' [,.;:?!]', u):
                F.append('spacing')
            if re.search(r'["\']', u):
                F.append('straight quotation mark')
            if F:
                p.add(b, '; '.join(F), 'sty')
    p.result = f'{len(p.finds)} faults'


def quotations(audit):
    """hadith and sayings in the works they come from"""
    from .shamela import GOOD

    book = audit.book
    p = audit.point(
        '17',
        'Quotations traced to their source',
        'a slip of the print inside a quotation, a wrong attribution',
        'every one looked up, every difference seen by a person',
    )
    rows, trouble = tr.trace(book, audit.tracing)
    F, S = ([r['found'] for _, r, same in rows if r and same == which] for which in (False, True))
    for b, r, same in rows:
        if not r:
            continue
        place = f'{r["work"]} ({r["place"]}) {r["link"]}' if r['link'] else r['work']
        words = ' '.join(plain_words(tr.quotation(b))[:7])
        if r['found'] < 0.5:
            where = 'in the copy of this book in Shamela' if same else f'in {r["by"]}'
            p.add(b, f'not found {where}: {words}', 'same' if same else 'tra')
        elif r['differs'] and r['found'] < 1:
            p.add(b, f'the words differ (here / there) from {place}: {r["differs"]}', 'dif' + r['differs'])
    left = sum(r is None for _, r, _ in rows)
    if tr.NOT_REACHED in trouble:  # always the same words, so that it is noted once for the whole book
        p.add(
            None,
            f'{tr.NOT_REACHED}, so the quotations are not checked in it. If this chat has the tool shamela_find, run '
            '"lookups" and look them up with it. If it has not, note here that the person was asked to connect it',
        )
    elif left and trouble:
        p.add(None, f'Not every quotation was looked up. {trouble}')
    p.result = (
        f'{sum(x >= GOOD for x in F)} of {len(F)} found word for word, {sum(0.5 <= x < GOOD for x in F)} with '
        f'differences, {sum(x < 0.5 for x in F)} not found'
        if F
        else 'none were looked up'
        if left
        else 'there are none'
    )
    if trouble:
        p.result += f'. {trouble}'
    if S:
        p.result += f'. {len(S)} passages compared with the copy of this book in Shamela'
    p.value = sum(x >= 0.5 for x in F) / len(F) if F else None
    p.rows = rows


def contents_list(audit):
    """the contents list"""
    book = audit.book
    p = audit.point('18', 'Contents list points to the right places', 'a heading that leads nowhere', 'all entries')
    try:
        n = len(contents(book))
        p.result = f'{n} entries'
    except SystemExit as e:
        p.add(None, str(e))
        p.result = 'a place was not found'


def finished_files(audit):
    """the PDF and the Word file hold everything"""
    T, built = audit.texts, audit.built
    p = audit.point(
        '19',
        'The finished files hold the whole text',
        'a paragraph lost in the layout, a font that is not inside the file',
        'all paragraphs, all fonts',
    )
    if built:
        for f in built:
            files(p, f, T)
        p.result = f'{len(built)} files checked, {len(p.finds)} faults'
    else:
        p.result = 'not made yet'


def readability(audit):
    """length of sentences"""
    T = audit.texts
    p = audit.point(
        '20',
        'Sentences short enough to read',
        'long Arabic sentences carried over whole',
        'about 20 words on average, none over 60',
    )
    L = []
    for b in T:
        if b.type != 'body':
            continue
        for s in re.split(r'(?<=[.?!:;])["”’]*\s+', re.sub(r'\b(d|p|pp|vol|no)\. ', r'\1 ', clean(b.en))):
            n = len(re.findall(r'[\w’ʿʾ-]+', s))
            L.append(n)
            if n > 60:
                p.add(b, f'a sentence of {n} words: {s[:70]} ...', 'sen')
    p.value = sum(L) / max(1, len(L))
    p.result = f'{p.value:.1f} words on average, {len(p.finds)} over 60'


OLD_WORDS = r'\b(verily|lo|thee|thou|thy|thine|ye|unto|whereof|thereof|therein|hath|doth|saith|shalt|whoso|whosoever)\b'
FRAMES = (  # sentences built as the Arabic builds them
    (r'\bit is upon (?:you|him|her|us|them|me|one|every \w+|the \w+) to\b', '“it is upon … to”. English says “must” or “has to”'),
    (r'\bthe like of\b', '“the like of”. English says “something like”, “such as” or “the same as”'),
    (r'\bin an? \w+ manner\b', '“in a … manner”. One word usually says it, as “generally” for “in a general manner”'),
    (r'\b(?:did|does|do|has|have|had) not ceased? to\b', '“did not cease to”. English says “kept” or “went on”'),
    (r'\bfrom among the (?:things|matters) (?:that|which)\b', '“from among the things that”. English says “one of the things that”'),
    (r'\bAs for [^.;:!?]{2,90}?, (?:then|so) ', '“As for …, then …”. English leaves out “then”'),
)
SENTENCE = r'(?<=[.?!:;])["”’]*\s+'
OPENS_WITH = r'^[“‘"(\[]*(?:%s)\b'


def plain_english(audit):
    """habits of Arabic that were carried into the English word for word. They are no mistakes of meaning, but they
    make a reader hear a translation. Each place is shown once, and can be accepted where the meaning needs it"""
    p = audit.point(
        '21',
        'English that reads as English',
        'sentences that keep the build of the Arabic',
        'fewer than 2 places in 1,000 words',
    )
    words = marks = opened = sentences = 0
    for b in audit.texts:
        en = clean(b.en)
        words += len(re.findall(r'[\w’ʿʾ-]+', en))
        old = sorted({x.lower() for x in re.findall(OLD_WORDS, en, re.I)})
        if old:
            marks += len(old)
            p.add(b, 'old words that plain English of today does not use: ' + ', '.join(old), 'old')
        for form, what in FRAMES:
            if re.search(form, en):
                marks += 1
                p.add(b, 'built as the Arabic builds it: ' + what, 'frame' + form[:12])
        if b.type not in ('body', 'footnote'):
            continue  # how sentences open is judged in the words of the author, and not in a verse or a hadith
        S = [x for x in re.split(SENTENCE, en) if x.strip()]
        sentences += len(S)
        joined = sum(1 for x in S if re.match(OPENS_WITH % 'And', x))
        stress = sum(1 for x in S if re.match(OPENS_WITH % 'Indeed|Truly|Surely|Certainly|Verily', x))
        opened += joined
        if joined >= 2:
            marks += joined
            p.add(b, f'{joined} sentences begin with “And”. Arabic joins its sentences with wa. English begins a new one without it', 'and')
        if stress >= 2:
            marks += stress
            p.add(b, f'{stress} sentences begin with “Indeed” or a word like it. Keep the stress where it carries the point, once', 'stress')
    if sentences >= 40 and opened / sentences > 0.08:
        p.add(None, f'{opened} of the {sentences} sentences of the author begin with “And”. That is the wa of the Arabic, and it tires a reader')
    p.value = 1000 * marks / max(1, words)
    p.result = f'{marks} places in {words} words, {p.value:.1f} in 1,000'



CHECKS = (
    coverage,
    both_languages,
    verses,
    double_reading,
    numbers,
    glossary,
    negation,
    limits,
    length,
    chains,
    honorifics,
    repeated_arabic,
    names,
    flags,
    footnotes,
    style,
    quotations,
    contents_list,
    finished_files,
    readability,
    plain_english,
)


def run(book, quran, built=None, tracing=True):
    """all checks -> the points with what they found. What a person has looked at and accepted does not come back
    until the text changes"""
    a = Audit(book, quran, built, tracing)
    for check in CHECKS:
        check(a)
    accept = accepted(book)
    for p in a.points:
        left = []
        for b, what, extra in p.finds:
            k = key(b, extra) if b else hashlib.sha1(what.encode()).hexdigest()[:10]
            if (p.id, k) in accept:
                p.seen += 1
            else:
                left.append((b, what, k))
        p.finds = left
        p.ok = not left
    return a.points


GAP = r'⟦\s*(?:…|\.\.\.)\s*⟧'


def hard_to_read(book, B, p):
    """poor scans: what cannot be read must be marked and asked about, and never filled in from memory"""
    marked = {b.page for b in B if '⟦' in b.ar or any('⟦' in f.ar for f in b.flags)}
    for b in B:
        asked = norm(' '.join(f.ar for f in b.flags if f.level == 'R'))
        for word in re.findall('⟦([^⟧]*)⟧', b.ar):
            if norm(word) and norm(word) not in asked:
                p.add(
                    b,
                    f'⟦{word}⟧ is marked as hard to read, but no level R question asks about it',
                    'mark' + word,
                )
        # a gap may stay in the finished book, but somebody has to have been asked about it
        if len(re.findall(GAP, b.ar)) > sum(len(re.findall(GAP, f.ar)) for f in b.flags):
            p.add(b, '⟦…⟧ cannot be read, but no level R question asks about it', 'gap')
        text = without_marks(b.ar)
        if re.search('[A-Za-z]{2}', text):
            p.add(b, 'Latin letters in the Arabic. Read the place again', 'latin')
        if re.search(r'(?:^| )(\S+)(?: \1){3}(?= |$)', norm(text)):
            p.add(b, 'one word four times in a row in the Arabic. Read the place again', 'again')
    for page, row in ocr.quality(book).items():
        first = next((b for b in B if b.page == page), None)
        if row['quality'] == 'poor' and first and page not in marked:
            p.add(
                first,
                f'page {page} is hard to read ({row["why"]}), and nothing on it is marked as unclear. Read it again in '
                'its enlarged parts, and mark every word that you cannot see clearly',
                f'poor{page}',
            )


def accepted(book):
    """findings that a person has looked at: checks/accepted.csv, plus any reason written in the last column of audit.csv"""
    f = book.path('checks', 'accepted.csv')
    H = ['point', 'key', 'block', 'finding', 'accepted because']
    R = list(csv.DictReader(open(f, encoding='utf-8-sig'))) if os.path.exists(f) else []
    have = {(r['point'], r['key']) for r in R}
    g = book.path('checks', 'audit.csv')
    if os.path.exists(g):
        new = [
            r
            for r in csv.DictReader(open(g, encoding='utf-8-sig'))
            if (r.get('accepted because') or '').strip() and (r['point'].zfill(2), r['key']) not in have
        ]
        for r in new:
            R.append(
                {
                    'point': r['point'].zfill(2),
                    'key': r['key'],
                    'block': r['block'],
                    'finding': r['to look at'],
                    'accepted because': r['accepted because'],
                }
            )
        if new:
            with open(f, 'w', encoding='utf-8-sig', newline='') as o:
                w = csv.DictWriter(o, H, extrasaction='ignore')
                w.writeheader()
                w.writerows(R)
    return {(r['point'], r['key']) for r in R}


def files(p, f, T):
    import subprocess
    import zipfile

    sq = lambda s: re.sub(r'[^A-Za-zʿʾĀ-žḀ-ỿ]', '', s)
    if f.endswith('.pdf'):
        t = sq(
            re.sub(
                r'-\n',
                '-',
                subprocess.run(['pdftotext', '-raw', f, '-'], capture_output=True, text=True).stdout,
            )
        )
        fonts = subprocess.run(['pdffonts', f], capture_output=True, text=True).stdout.split('\n')[2:]
        for l in fonts:
            if l.strip() and l.split()[-5] != 'yes':
                p.add(None, f'{os.path.basename(f)}: font not inside the file: {l.split()[0]}')
    else:
        z = zipfile.ZipFile(f)
        x = z.read('word/document.xml').decode() + (
            z.read('word/footnotes.xml').decode() if 'word/footnotes.xml' in z.namelist() else ''
        )
        t = sq(re.sub(r'<w:instrText[^>]*>.*?</w:instrText>|<[^>]+>', '', x))
        if not any(n.endswith('.odttf') for n in z.namelist()):
            p.add(None, f'{os.path.basename(f)}: no fonts inside the file')
    for b in T:
        s = sq(clean(re.sub(r'\[\[.*?\]\]', lambda m: m[0], b.en)))
        if len(s) > 120 and f.endswith(
            '.pdf'
        ):  # a paragraph can run over a page, where the page heading stands between its parts
            parts = [s[:50], s[-50:]] + [s[i : i + 40] for i in range(60, len(s) - 90, 90)]
            n = sum(q in t for q in parts)
            if n < len(parts) * 0.6:
                p.add(b, f'{os.path.basename(f)}: this paragraph was not found in the file')
        elif s not in t and not (f.endswith('.pdf') and (s[:20] in t and s[-20:] in t)):
            p.add(b, f'{os.path.basename(f)}: this paragraph was not found in the file')


def accept(book, reasons):
    """findings that were looked at and are right. reasons: {(point, key): why} -> the ones that are not known"""
    from .decisions import put, table

    head = ['point', 'key', 'block', 'finding', 'accepted because']
    found = {(r['point'].zfill(2), r['key']): r for r in table(book.path('checks', 'audit.csv'))}
    file = book.path('checks', 'accepted.csv')
    rows = table(file)
    have = {(r['point'], r['key']) for r in rows}
    for k, why in reasons.items():
        if k in found and k not in have:
            r = found[k]
            rows.append(dict(zip(head, [*k, r['block'], r['to look at'], why])))
    put(file, head, rows)
    return [k for k in reasons if k not in found]


def write(book, P):
    os.makedirs(book.path('checks'), exist_ok=True)
    with open(book.path('checks', 'audit.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        o = csv.writer(f)
        o.writerow(['point', 'block', 'page', 'to look at', 'opening words', 'key', 'accepted because'])
        for p in P:
            for b, w, k in p.finds:
                o.writerow([p.id, b.id if b else '', b.page if b else '', w, clean(b.en)[:80] if b else '', k, ''])
