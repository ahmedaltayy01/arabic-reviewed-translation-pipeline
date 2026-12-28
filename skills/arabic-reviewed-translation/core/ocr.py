"""Reading a book that exists only as a scan."""
import os, re, shutil, subprocess
from .arabic import compare, plain_words, strip

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'tessdata')
def pdf_pages(src):
    """how many pages a PDF has, with whatever is installed"""
    if shutil.which('pdfinfo'):
        m = re.search(r'Pages:\s+(\d+)', subprocess.run(['pdfinfo', src], capture_output=True, text=True).stdout)
        if m: return int(m[1])
    for f in (lambda: len(__import__('pypdfium2').PdfDocument(src)), lambda: len(__import__('fitz').open(src)), lambda: len(__import__('pypdf').PdfReader(src).pages)):
        try: return f()
        except Exception: pass
    raise SystemExit('This PDF cannot be opened here. Ask for photographs of the pages.')
def picture(src, k, dpi):
    """page k of a PDF as a picture"""
    from PIL import Image
    if shutil.which('pdftoppm'):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            subprocess.run(['pdftoppm', '-r', str(dpi), '-f', str(k), '-l', str(k), '-gray', '-png', '-singlefile', src, os.path.join(t, 'p')], check=True); im = Image.open(os.path.join(t, 'p.png')).convert('L'); im.load(); return im
    try: return __import__('pypdfium2').PdfDocument(src)[k - 1].render(scale=dpi / 72).to_pil().convert('L')
    except ImportError: pass
    try: x = __import__('fitz').open(src)[k - 1].get_pixmap(dpi=dpi); return Image.frombytes('RGB', (x.width, x.height), x.samples).convert('L')
    except ImportError: raise SystemExit('Nothing here can turn a PDF page into a picture. Read the pages from the uploaded file itself.')
def page_text(src, k):
    """the text inside page k of a PDF, if there is any"""
    if shutil.which('pdftotext'): return subprocess.run(['pdftotext', '-layout', '-f', str(k), '-l', str(k), src, '-'], capture_output=True, text=True).stdout
    try: return __import__('pypdfium2').PdfDocument(src)[k - 1].get_textpage().get_text_range()
    except Exception: return ''
def has_text(src, n):
    """does the PDF hold real Arabic text, and not only pictures or broken letters?"""
    t = ' '.join(plain_words(' '.join(page_text(src, k) for k in range(max(1, n // 3), min(n, n // 3 + 4) + 1)))); w = t.split()
    return len(w) > 150 and sum(x in ('في', 'من', 'علي', 'الي', 'الله', 'قال', 'ان', 'عن', 'لا', 'ما') for x in w) > .06 * len(w)

def pages(book, first=None, last=None, dpi=200):
    """scan -> one clean image for each printed page, in images/"""
    from PIL import Image, ImageFilter, ImageOps
    c = book.cfg['scan']; src = book.path(c['file']); out = book.path('images'); os.makedirs(out, exist_ok=True); off = c.get('offset', 0)
    if not os.path.exists(src): raise SystemExit(f'The scan was not found: {src}')
    for n in range(first or c['first_page'], (last or c['last_page']) + 1):
        to = os.path.join(out, f'p{n:03d}.png')
        if os.path.exists(to): continue
        if os.path.isdir(src):                     # a folder of photographs, in order
            f = sorted(x for x in os.listdir(src) if x.lower().endswith(('.jpg', '.jpeg', '.png', '.tif', '.tiff', '.webp')))[n + off - 1]; im = Image.open(os.path.join(src, f)); im = ImageOps.exif_transpose(im)
        else:
            im = picture(src, n + off, dpi)
        im = clean(im); im.save(to + '.part', 'PNG'); os.replace(to + '.part', to)

def clean(im):
    """even out the light, straighten the page, cut the empty edges"""
    from PIL import Image, ImageFilter, ImageOps
    im = im.convert('L')
    if im.size[0] < 1500: im = im.resize((im.size[0] * 2, im.size[1] * 2), Image.LANCZOS)
    try:
        import cv2, numpy as np
        a = np.array(im); bg = cv2.medianBlur(cv2.dilate(a, np.ones((7, 7), np.uint8)), 31); a = 255 - cv2.absdiff(a, bg); a = cv2.normalize(a, None, 0, 255, cv2.NORM_MINMAX)
        ink = np.column_stack(np.where(a < 110))
        if len(ink) > 500:                         # small tilt only
            best = (0, -1)
            small = cv2.resize(255 - a, None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA); h, w = small.shape
            for t in np.arange(-3, 3.01, .25):
                r = cv2.warpAffine(small, cv2.getRotationMatrix2D((w / 2, h / 2), t, 1), (w, h)); v = float(np.var(r.sum(axis=1).astype(float)))
                if v > best[1]: best = (t, v)
            if abs(best[0]) >= .25: H, W = a.shape; a = cv2.warpAffine(a, cv2.getRotationMatrix2D((W / 2, H / 2), best[0], 1), (W, H), borderValue=255)
        im = Image.fromarray(a)
    except ImportError: im = ImageOps.autocontrast(im)
    w, h = im.size; m = im.crop((int(w * .02), int(h * .02), int(w * .98), int(h * .98))); box = ImageOps.invert(m.filter(ImageFilter.MedianFilter(3))).point(lambda v: 255 if v > 110 else 0).getbbox()
    if box: m = m.crop((max(box[0] - 25, 0), max(box[1] - 25, 0), min(box[2] + 25, m.size[0]), min(box[3] + 25, m.size[1])))
    return m

def read(book, first=None, last=None):
    """two machine readings of every page (Tesseract), in ocr/. -> False if there is no machine reading here"""
    from PIL import Image, ImageFilter
    c = book.cfg['scan']; out = book.path('ocr'); os.makedirs(out, exist_ok=True)
    if not shutil.which('tesseract'): return False
    own = [] if 'ara' in subprocess.run(['tesseract', '--list-langs'], capture_output=True, text=True).stdout.split() else ['--tessdata-dir', DATA]; env = {**os.environ, 'OMP_THREAD_LIMIT': '1'}
    def one(n):
        im = book.path('images', f'p{n:03d}.png'); to = os.path.join(out, f'p{n:03d}')
        if not os.path.exists(im): return
        for name, src, mode in ((to, im, '6'), (to + '_second', None, '4')):       # two readings, the second from a larger, softer picture
            if os.path.exists(name + '.txt'): continue
            if src is None: a = Image.open(im); a = a.resize((round(a.size[0] * 1.5), round(a.size[1] * 1.5)), Image.LANCZOS).filter(ImageFilter.GaussianBlur(.8)); src = name + '.png'; a.save(src)
            subprocess.run(['tesseract', src, name + '_part', *own, '-l', c.get('language', 'ara'), '--psm', mode], check=True, capture_output=True, env=env); os.replace(name + '_part.txt', name + '.txt')
            if src != im: os.remove(src)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(os.cpu_count() or 2) as p: list(p.map(one, range(first or c['first_page'], (last or c['last_page']) + 1)))
    return True

def text_layer(book, first=None, last=None):
    """for a PDF that already holds text: its text is the machine reading"""
    c = book.cfg['scan']; os.makedirs(book.path('ocr'), exist_ok=True)
    for n in range(first or c['first_page'], (last or c['last_page']) + 1): open(book.path('ocr', f'p{n:03d}.txt'), 'w', encoding='utf-8').write(page_text(book.path(c['file']), n + c.get('offset', 0)))

def paragraphs(t):
    """a rough cut of the machine reading into paragraphs, without the running head"""
    L = [l.strip() for l in t.split('\n')]; out = []; cur = ''
    for k, l in enumerate(L):
        if not re.search('[\u0621-\u064a]{2}', l):
            if cur: out.append(cur); cur = ''
            continue
        if k < 2 and len(l) < 45: continue
        cur = (cur + ' ' + l).strip()
        if l.endswith(('.', ':', '؟')) : out.append(cur); cur = ''
    return out + ([cur] if cur else [])

def near(a, b):
    import difflib
    return a == b or (len(a) > 2 and len(b) > 2 and difflib.SequenceMatcher(None, a, b).ratio() >= .6)

def matched(W, B):
    """which words of a machine reading W stand in our Arabic. The footnotes are compared by themselves, because they stand at the foot of the page"""
    import difflib
    ok = [False] * len(W)
    for ours in (plain_words(' '.join(b.ar for b in B if b.type != 'footnote')), plain_words(' '.join(b.ar for b in B if b.type == 'footnote'))):
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, W, ours, autojunk=False).get_opcodes():
            for i in range(i1, i2): ok[i] |= op == 'equal' or (op == 'replace' and j2 - j1 < 40 and any(near(W[i], y) for y in ours[j1:j2]))
    return ok

def missing_lines(book, n):
    """lines of the printed page that are not in our Arabic, in their place. None if the page has no machine reading"""
    found = None; head = plain_words(book.cfg['scan'].get('running_head', '')); B = [b for b in book.blocks() if n - 3 <= b.page <= n + 1]
    for s in ('', '_second'):
        p = book.path('ocr', f'p{n:03d}{s}.txt')
        if not os.path.exists(p): continue
        W = []; L = []
        for i, l in enumerate(x for x in open(p, encoding='utf-8').read().split('\n') if re.search('[\u0621-\u064a]{2}', x)):
            w = plain_words(l); L.append((i, l.strip(), len(W), len(w))); W += w
        ok = matched(W, B); out = []
        for i, l, at, k in L:
            w = W[at:at + k]
            if sum(len(x) > 2 for x in w) < 4 or len(re.findall('[\u064b-\u0652]', l)) > 3 or re.search('[«»﴾﴿]', l): continue      # verses in mushaf script are checked by point 03
            if head and i < 3 and sum(any(near(x, y) for y in head) for x in w) >= .5 * k: continue
            if sum(ok[at:at + k]) < .4 * k: out.append(l[:90])
        found = out if found is None or len(out) < len(found) else found      # the better of the two machine readings
    return found

def vocabulary(book, quran):
    """real words: common ones, those of the mushaf and those of this book. What the machine misreads is mostly not among them"""
    return set(open(os.path.join(DATA, '..', 'words.txt'), encoding='utf-8').read().split()) | set(plain_words(' '.join(quran.bare.values()))) | set(plain_words(' '.join(b.ar for b in book.blocks()))), set(plain_words(' '.join(x['name'] for x in quran.names.values())))

def left_out(book, n, known, surahs):
    """words that the machine reads on the page and that are not in our Arabic, with the word before them"""
    B = [b for b in book.blocks() if n - 3 <= b.page <= n + 1]; head = plain_words(book.cfg['scan'].get('running_head', '')); G = {}
    for s in ('', '_second'):
        p = book.path('ocr', f'p{n:03d}{s}.txt')
        if not os.path.exists(p): continue
        W = plain_words(open(p, encoding='utf-8').read()); ok = matched(W, B); L = []
        for i, w in enumerate(W):
            if ok[i] or (i < 12 and any(near(w, y) for y in head)): continue
            if L and i == L[-1][-1] + 1: L[-1].append(i)
            else: L.append([i])
        for g in L:
            w = [W[i] for i in g if len(W[i]) > 2 and W[i] in known and W[i] not in surahs]
            if w and len(w) >= .5 * len(g): G.setdefault(' '.join(w), [0, W[g[0] - 1] if g[0] else '', len(w)])[0] += 1
    return [(before, w) for w, (seen, before, k) in G.items() if seen > 1 or k > 1]      # one word counts when both readings see it, two together count at once

def double_reading(book):
    """our Arabic against the machine reading, page by page -> [(page, words, confirmed, [words to look at])]"""
    by = {}
    for b in book.blocks():
        if b.ar and b.type != 'ayah': by.setdefault(b.page, []).append(re.sub('﴿[^﴾]*﴾', ' ', b.ar))
    text = {}
    def ocr(n, s):
        if (n, s) not in text:
            p = book.path('ocr', f'p{n:03d}{s}.txt'); text[n, s] = plain_words(open(p, encoding='utf-8').read()) if os.path.exists(p) else []
        return text[n, s]
    out = []
    for n, parts in sorted(by.items()):
        w = plain_words(' '.join(parts)); bad = None
        for s in ('', '_second'):
            o = ocr(n - 1, s)[-60:] + ocr(n, s) + ocr(n + 1, s)[:60]
            if not ocr(n, s): continue
            joined = ''.join(o); miss = {}
            for op, x, y, i in compare(w, o)[1]:
                if op == 'insert': continue
                Y = y.split()
                for j, k in enumerate(x.split()):
                    if not (any(near(k, z) for z in Y) or k in joined): miss[i + j] = k
            bad = miss if bad is None else {i: k for i, k in bad.items() if i in miss}      # enough that one of the two readings has the word
        if bad is not None: out.append((n, len(w), len(w) - len(bad), list(bad.values())))
    return out
