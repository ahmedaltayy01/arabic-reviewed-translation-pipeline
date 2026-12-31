"""The machine reading of the pages (Tesseract). It is a second witness beside the reading by eye.

Every page is read twice. If the machine recognises too few real words, other ways of cleaning the picture are
tried, and the two best readings are kept. The share of real words also tells how hard the page is to read.
"""

import csv
import difflib
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

from . import scan
from .arabic import compare, plain_words

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data')
GOOD = 0.70  # share of real words on a page that the machine reads without trouble
QUALITY = ['page', 'quality', 'why', 'real words', 'line height', 'sharpness', 'cleaning']


# ---------------------------------------------------------------- reading
def real_words():
    """common words and the words of the mushaf. What the machine misreads is mostly not among them"""
    from .arabic import Quran

    common = open(os.path.join(DATA, 'words.txt'), encoding='utf-8').read().split()
    return set(common) | set(plain_words(' '.join(Quran().text.values())))


def tesseract(a, mode, language='ara'):
    """one reading of one picture (an array or a file)"""
    import tempfile

    langs = subprocess.run(['tesseract', '--list-langs'], capture_output=True, text=True).stdout.split()
    own = [] if language in langs else ['--tessdata-dir', os.path.join(DATA, 'tessdata')]
    with tempfile.TemporaryDirectory() as folder:
        src = a
        if not isinstance(a, str):
            from PIL import Image

            src = os.path.join(folder, 'a.png')
            Image.fromarray(a).save(src)
        cmd = ['tesseract', src, 'stdout', *own, '-l', language, '--psm', str(mode)]
        env = {**os.environ, 'OMP_THREAD_LIMIT': '1'}
        return subprocess.run(cmd, check=True, capture_output=True, env=env).stdout.decode('utf-8', 'replace')


def score(text, known):
    """-> number of real words, their share of all words with more than two letters"""
    w = [x for x in plain_words(text) if len(x) > 2]
    k = sum(x in known for x in w)
    return k, k / len(w) if w else 0


def read(book, pages):
    """two machine readings of every page, in ocr/, and the quality of the page. -> what is known of the pages"""
    os.makedirs(book.path('ocr'), exist_ok=True)
    machine = bool(shutil.which('tesseract'))
    known = real_words() if machine else set()
    had = quality(book)

    def one(page):
        if page in had or not os.path.exists(scan.picture_file(book, page)):
            return None
        return judge(book, page, known, machine)

    with ThreadPoolExecutor(os.cpu_count() or 2) as pool:
        for row in pool.map(one, pages):
            if row:
                had[row['page']] = row
    keep_quality(book, had)
    return {k: v for k, v in had.items() if k in pages}


def quality(book):
    """{page: row of checks/pages.csv}"""
    f = book.path('checks', 'pages.csv')
    if not os.path.exists(f):
        return {}
    return {int(r['page']): {**r, 'page': int(r['page'])} for r in csv.DictReader(open(f, encoding='utf-8-sig'))}


def keep_quality(book, rows):
    os.makedirs(book.path('checks'), exist_ok=True)
    with open(book.path('checks', 'pages.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, QUALITY)
        w.writeheader()
        w.writerows(rows[k] for k in sorted(rows))


def forget(book, pages):
    """these pages got a better picture, so they are judged again"""
    keep_quality(book, {k: v for k, v in quality(book).items() if k not in pages})


def judge(book, page, known, machine):
    """reads one page in the best way that can be found, and says how hard it is to read"""
    from PIL import Image

    c = book.cfg['scan']
    im = Image.open(scan.picture_file(book, page)).convert('L')
    before = scan.original(book, page).size[0]
    grown = 1
    while before * grown < scan.WIDTH and grown < 8:
        grown *= 2
    height, sharp = scan.measure(im, grown)
    to = book.path('ocr', f'p{page:03d}')
    share, words, best = 0, 0, 'plain'
    if machine:
        R = readings(im, known, c.get('language', 'ara'))
        first, second = R[0], R[1] if len(R) > 1 else R[0]
        (words, share), best = first[0], first[1]
        if c.get('text_layer'):  # the text inside the PDF is one reading, the machine gives the other
            second = first
        else:
            write(to + '.txt', first[2])
        write(to + '_second.txt', second[2])
    if c.get('text_layer'):
        write(to + '.txt', scan.pdf_text(book.path(c['file']), page + c.get('offset', 0)))
    rating, why = rate(height, sharp, share, words, machine)
    row = [page, rating, why, f'{share:.2f}' if machine else '', height or '', sharp or '', best]
    if rating != 'good':
        dark = best if best.startswith('dark') else None
        scan.parts(book, page, dark)
    return dict(zip(QUALITY, row))


def readings(im, known, language):
    """-> [((real words, share), name of the cleaning, text)], the best first"""
    try:
        import cv2  # noqa: F401

        ways = list(scan.CLEANING)
    except ImportError:
        ways = ['plain']
    a = scan.as_array(im)
    R = []
    for k, name in enumerate(ways):
        if k == 2 and max(r[0][1] for r in R) >= GOOD:
            break
        change, mode = scan.CLEANING[name]
        text = tesseract(change(a), mode, language)
        R.append((score(text, known), name, text))
    return sorted(R, key=lambda r: -r[0][0])


def rate(height, sharp, share, words, machine):
    """good: read it as usual. fair: read it in enlarged parts. poor: letters or dots are lost in places.
    The limits come from good pages of a printed book that were made worse step by step"""
    small, blurred = 0 < height < 26, 0 < sharp < 0.24
    if not (machine and words > 15 and share >= GOOD):  # the machine cannot vouch for this page
        if 0 < height < 15:
            return 'poor', 'the letters are too small in this picture'
        if 0 < sharp < 0.18:
            return 'poor', 'the picture is blurred'
        if machine and words > 15 and share < (0.42 if small or blurred else 0.30):
            return 'poor', 'the machine recognises hardly any words'
    if small:
        return 'fair', 'the letters are small'
    if blurred:
        return 'fair', 'the picture is not sharp'
    if machine and words > 15 and share < 0.68:
        return 'fair', 'the machine reads it badly (faint, dirty, or many verses in mushaf script)'
    return 'good', ''


def write(to, text):
    with open(to + '.part', 'w', encoding='utf-8') as f:
        f.write(text)
    os.replace(to + '.part', to)


# ---------------------------------------------------------------- where some words stand on the page
def line_of(book, page, words):
    """the box (x1, y1, x2, y2) of the printed line that holds these words, on the picture of the page. None if not found"""
    im = scan.picture_file(book, page)
    if not shutil.which('tesseract') or not os.path.exists(im):
        return None
    langs = subprocess.run(['tesseract', '--list-langs'], capture_output=True, text=True).stdout.split()
    own = [] if 'ara' in langs else ['--tessdata-dir', os.path.join(DATA, 'tessdata')]
    out = subprocess.run(
        ['tesseract', im, 'stdout', *own, '-l', 'ara', '--psm', '6', 'tsv'], capture_output=True, text=True
    ).stdout
    lines = {}
    for row in csv.DictReader(out.split('\n'), delimiter='\t', quoting=csv.QUOTE_NONE):
        if row.get('level') == '5' and (row.get('text') or '').strip():
            lines.setdefault((row['block_num'], row['par_num'], row['line_num']), []).append(row)
    want = [w for w in plain_words(words) if len(w) > 2]
    best = (0, None)
    for L in lines.values():
        have = [x for r in L for x in plain_words(r['text'])]
        hit = sum(any(near(w, x) for x in have) for w in want)
        if hit > best[0]:
            x1, y1 = min(int(r['left']) for r in L), min(int(r['top']) for r in L)
            x2 = max(int(r['left']) + int(r['width']) for r in L)
            y2 = max(int(r['top']) + int(r['height']) for r in L)
            best = (hit, (x1, y1, x2, y2))
    return best[1] if best[0] >= max(2, 0.4 * len(want)) else None


# ---------------------------------------------------------------- our Arabic against the machine reading
def near(a, b):
    return a == b or (len(a) > 2 and len(b) > 2 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.6)


def matched(W, B):
    """which words of a machine reading W stand in our Arabic. The footnotes are compared by themselves, because they stand at the foot of the page"""
    ok = [False] * len(W)
    for ours in (
        plain_words(' '.join(b.ar for b in B if b.type != 'footnote')),
        plain_words(' '.join(b.ar for b in B if b.type == 'footnote')),
    ):
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, W, ours, autojunk=False).get_opcodes():
            for i in range(i1, i2):
                ok[i] |= op == 'equal' or (op == 'replace' and j2 - j1 < 40 and any(near(W[i], y) for y in ours[j1:j2]))
    return ok


def near_page(book, n):
    """the passages whose words can stand on page n: those of the pages around it, and any that runs on to it"""
    return [b for b in book.blocks() if b.page <= n + 1 and b.pages[-1] >= n - 3]


def missing_lines(book, n):
    """lines of the printed page that are not in our Arabic, in their place. None if the page has no machine reading"""
    found = None
    head = plain_words(book.cfg['scan'].get('running_head', ''))
    B = near_page(book, n)
    for s in ('', '_second'):
        p = book.path('ocr', f'p{n:03d}{s}.txt')
        if not os.path.exists(p):
            continue
        W = []
        L = []
        for i, l in enumerate(
            x for x in open(p, encoding='utf-8').read().split('\n') if re.search('[\u0621-\u064a]{2}', x)
        ):
            w = plain_words(l)
            L.append((i, l.strip(), len(W), len(w)))
            W += w
        ok = matched(W, B)
        out = []
        for i, l, at, k in L:
            w = W[at : at + k]
            if sum(len(x) > 2 for x in w) < 4 or len(re.findall('[\u064b-\u0652]', l)) > 3 or re.search('[«»﴾﴿]', l):
                continue  # verses in mushaf script are checked by point 03
            if head and i < 3 and sum(any(near(x, y) for y in head) for x in w) >= 0.5 * k:
                continue
            if sum(ok[at : at + k]) < 0.4 * k:
                out.append(l[:90])
        found = out if found is None or len(out) < len(found) else found  # the better of the two machine readings
    return found


def vocabulary(book, quran):
    """real words: common ones, those of the mushaf and those of this book. What the machine misreads is mostly not among them"""
    return set(open(os.path.join(DATA, 'words.txt'), encoding='utf-8').read().split()) | set(
        plain_words(' '.join(quran.bare.values()))
    ) | set(plain_words(' '.join(b.ar for b in book.blocks()))), set(
        plain_words(' '.join(x['name'] for x in quran.names.values()))
    )


def left_out(book, n, known, surahs):
    """words that the machine reads on the page and that are not in our Arabic, with the word before them"""
    B = near_page(book, n)
    head = plain_words(book.cfg['scan'].get('running_head', ''))
    G = {}
    for s in ('', '_second'):
        p = book.path('ocr', f'p{n:03d}{s}.txt')
        if not os.path.exists(p):
            continue
        W = plain_words(open(p, encoding='utf-8').read())
        ok = matched(W, B)
        L = []
        for i, w in enumerate(W):
            if ok[i] or (i < 12 and any(near(w, y) for y in head)):
                continue
            if L and i == L[-1][-1] + 1:
                L[-1].append(i)
            else:
                L.append([i])
        for g in L:
            w = [W[i] for i in g if len(W[i]) > 2 and W[i] in known and W[i] not in surahs]
            if w and len(w) >= 0.5 * len(g):
                G.setdefault(' '.join(w), [0, W[g[0] - 1] if g[0] else '', len(w)])[0] += 1
    return [
        (before, w) for w, (seen, before, k) in G.items() if seen > 1 or k > 1
    ]  # one word counts when both readings see it, two together count at once


def double_reading(book):
    """our Arabic against the machine reading, page by page -> [(page, words, confirmed, [words to look at])]"""
    by, until = {}, {}
    for b in book.blocks():
        if b.ar and b.type != 'ayah':
            by.setdefault(b.page, []).append(re.sub('﴿[^﴾]*﴾', ' ', b.ar))
            until[b.page] = max(until.get(b.page, b.page), b.pages[-1])  # a passage can run on over several pages
    text = {}

    def ocr(n, s):
        if (n, s) not in text:
            p = book.path('ocr', f'p{n:03d}{s}.txt')
            text[n, s] = plain_words(open(p, encoding='utf-8').read()) if os.path.exists(p) else []
        return text[n, s]

    out = []
    for n, parts in sorted(by.items()):
        w = plain_words(' '.join(parts))
        bad = None
        for s in ('', '_second'):
            last = until[n]
            o = ocr(n - 1, s)[-60:] + [x for k in range(n, last + 1) for x in ocr(k, s)] + ocr(last + 1, s)[:60]
            if not ocr(n, s):
                continue
            joined = ''.join(o)
            miss = {}
            for op, x, y, i in compare(w, o)[1]:
                if op == 'insert':
                    continue
                Y = y.split()
                for j, k in enumerate(x.split()):
                    if not (any(near(k, z) for z in Y) or k in joined):
                        miss[i + j] = k
            bad = (
                miss if bad is None else {i: k for i, k in bad.items() if i in miss}
            )  # enough that one of the two readings has the word
        if bad is not None:
            out.append((n, len(w), len(w) - len(bad), list(bad.values())))
    return out
