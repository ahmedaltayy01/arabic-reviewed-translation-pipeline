#!/usr/bin/env python3
"""Arabic Reviewed Translation Pipeline. It is made to be run by an AI in a chat: see SKILL.md."""
import csv, glob, hashlib, io, json, os, re, shlex, shutil, subprocess, sys, time, unicodedata, zipfile
if sys.version_info < (3, 11): sys.exit('Python 3.11 or newer is needed.')
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); BOOKS = os.path.join(os.getcwd(), 'books')      # the books stand in the folder from which this is run
PORTION = 12; PICTURES = ('.jpg', '.jpeg', '.png', '.tif', '.tiff', '.webp')
HELP = """
  start FILE [FILES]          a PDF, pictures of pages, a zip of pictures, or an Excel sheet of this pipeline
  add NAME PICTURES           more pictures of pages for the same book
  pages NAME [13-24]          prepares the next pages (or these pages)
  check NAME                  the machine checks, in plain words
  fine NAME KEY [KEYS] "why"  a finding that was looked at and is right
  review NAME                 the working PDF and the Excel sheet that goes with it
  answer FILE.xlsx [FILES]    the sheet came back: the text is changed. With --unfinished, empty cells stay open
  answer NAME 3=2 7="words"   the same for answers that were written in the chat. With "rest", all others are kept
  done NAME                   the work that came out of the answers is finished
  build NAME                  the final PDF, the Word file and the Excel sheet as the book stands now
  status NAME                 where the book stands and what comes next
"""
run_ = lambda c: f'python3 {shlex.quote(sys.argv[0])} {c}'
rel = lambda p: os.path.relpath(p, os.getcwd())

# ---------------------------------------------------------------- small helpers
def book(name):
    from core.book import Book
    p = name if os.path.exists(os.path.join(name, 'book.toml')) else os.path.join(BOOKS, name)
    if not os.path.exists(os.path.join(p, 'book.toml')): sys.exit(f'There is no book called {name}. The books here: ' + ', '.join(sorted(os.path.basename(os.path.dirname(x)) for x in glob.glob(os.path.join(BOOKS, '*', 'book.toml')))))
    return Book(p)
def name(b): return os.path.basename(b.dir)
def quran():
    from core.arabic import Quran
    return Quran(), json.load(open(os.path.join(HERE, 'data', 'surah_names.json'), encoding='utf-8'))
def out(b, end): os.makedirs(b.path('output'), exist_ok=True); return b.path('output', name(b) + end)
def natural(s): return [int(x) if x.isdigit() else x.lower() for x in re.split(r'(\d+)', s)]
def parts():
    """what is missing is installed quietly, if this place has internet. The engine works without it too"""
    miss = []
    for m, p in (('PIL', 'pillow'), ('lxml', 'lxml'), ('docx', 'python-docx'), ('openpyxl', 'openpyxl'), ('numpy', 'numpy'), ('cv2', 'opencv-python-headless'), ('weasyprint', 'weasyprint')):
        try: __import__(m)
        except ImportError: miss.append(p)
        except Exception: pass
    if not shutil.which('pdftoppm'):
        try: __import__('pypdfium2')
        except ImportError: miss.append('pypdfium2')
    for p in miss:
        try: ok = subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', '--disable-pip-version-check', '--timeout', '6', '--retries', '0', '--break-system-packages', p], capture_output=True, timeout=90).returncode == 0
        except subprocess.TimeoutExpired: ok = False
        if not ok: break
def progress(b):
    """-> first and last page of the book, pages that are translated or have nothing on them, the next page"""
    s = b.cfg['scan']; f, l = s['first_page'], s['last_page']; have = {x.page for x in b.blocks()} | set(s.get('no_text', [])); have = {n for n in have if f <= n <= l}; return f, l, have, max(have, default=f - 1) + 1
def todo(b):
    from core.decisions import table
    return table(b.path('checks', 'to-do.csv'))

# ---------------------------------------------------------------- a new book
def start(a):
    F = [os.path.abspath(x) for x in a]; [sys.exit(f'This file was not found: {x}') for x in F if not os.path.exists(x)]
    parts(); tmp = os.path.join(BOOKS, '.work'); shutil.rmtree(tmp, ignore_errors=True); P = []; saved = None
    for f in F:
        if os.path.isdir(f): P += [os.path.join(d, x) for d, _, X in os.walk(f) for x in X]; continue
        if f.lower().endswith('.xlsx'): saved = from_sheet(f) or sys.exit(f'{os.path.basename(f)} is not a sheet of this pipeline.'); continue
        if not zipfile.is_zipfile(f) or f.lower().endswith('.docx'): P.append(f); continue
        z = zipfile.ZipFile(f); T = [n for n in z.namelist() if os.path.basename(n) == 'book.toml' and '/new-book/' not in n and '/example/' not in n]
        if T: saved = restore(z, T[0]); continue
        for k, n in enumerate(sorted((n for n in z.namelist() if not n.endswith('/') and '__MACOSX' not in n and not os.path.basename(n).startswith('.')), key=natural)):
            if n.lower().endswith(('.pdf', *PICTURES)): to = os.path.join(tmp, f'{k:04d}-{re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(n))}'); os.makedirs(tmp, exist_ok=True); open(to, 'wb').write(z.read(n)); P.append(to)
    D = [p for p in P if p.lower().endswith('.pdf')]; I = sorted((p for p in P if p.lower().endswith(PICTURES)), key=natural)
    if saved:
        if D: os.makedirs(saved.path('scan'), exist_ok=True); shutil.copy(D[0], saved.path('scan', 'print.pdf'))
        print(f'The book "{name(saved)}" is open again.'); return status([name(saved)])
    if len(D) > 1: sys.exit('There is more than one PDF. Start one book at a time: ' + ', '.join(map(os.path.basename, D)))
    if not D and not I: sys.exit('No PDF and no pictures were found. The engine needs a PDF, or pictures of the pages (jpg, png, tif, webp). Ask the person for one of these.')
    src = D or I; h = hashlib.sha1(b''.join(open(p, 'rb').read() for p in src)).hexdigest()
    for t in glob.glob(os.path.join(BOOKS, '*', 'checks', 'source.txt')):
        if open(t).read() == h: n = os.path.basename(os.path.dirname(os.path.dirname(t))); print(f'This book was started before. Its name here is: {n}'); return pages([n]) if not glob.glob(os.path.join(BOOKS, n, 'text', '*.txt')) else status([n])
    n = re.sub(r'[^a-z0-9]+', '-', unicodedata.normalize('NFKD', os.path.splitext(os.path.basename(F[0]))[0]).encode('ascii', 'ignore').decode().lower()).strip('-')[:40].strip('-'); n = n if re.search('[a-z]', n) else 'book'; k = 2; base = n
    while os.path.exists(os.path.join(BOOKS, n)): n = f'{base}-{k}'; k += 1
    to = os.path.join(BOOKS, n); [os.makedirs(os.path.join(to, d)) for d in ('scan', 'text', 'checks')]
    for f in ('glossary.csv', 'sources.csv'): shutil.copy(os.path.join(HERE, 'data', 'new-book', f), to)
    from core import ocr
    if D: shutil.copy(D[0], os.path.join(to, 'scan', 'print.pdf')); last = ocr.pdf_pages(D[0]); text = ocr.has_text(D[0], last); file = 'scan/print.pdf'
    else:
        os.makedirs(os.path.join(to, 'scan', 'pages')); [shutil.copy(p, os.path.join(to, 'scan', 'pages', f'{i:04d}{os.path.splitext(p)[1].lower()}')) for i, p in enumerate(I, 1)]; last = len(I); text = False; file = 'scan/pages'
    s = open(os.path.join(HERE, 'data', 'new-book', 'book.toml'), encoding='utf-8').read()
    s = s.replace('file = "scan/print.pdf"', f'file = "{file}"').replace('last_page = 10 ', f'last_page = {last} ').replace('text_layer = false', f'text_layer = {str(text).lower()}'); open(os.path.join(to, 'book.toml'), 'w', encoding='utf-8').write(s)
    open(os.path.join(to, 'checks', 'source.txt'), 'w').write(h); shutil.rmtree(tmp, ignore_errors=True)
    print(f'The name of this book here is: {n}. It has {last} {"pages" if D else "pictures"}' + (', and the PDF holds text of its own.' if text else '.')); pages([n])
def restore(z, toml):
    from core.book import Book
    top = os.path.dirname(toml); n = re.sub(r'[^A-Za-z0-9._-]+', '-', os.path.basename(top)).strip('.') or 'book'; to = os.path.join(BOOKS, n)
    if os.path.exists(to): return Book(to)                                # the book is still here
    for m in z.namelist():
        r = os.path.relpath(m, top) if top else m
        if m.endswith('/') or r.startswith('..') or os.path.isabs(r) or '..' in r.split('/'): continue
        f = os.path.join(to, r); os.makedirs(os.path.dirname(f), exist_ok=True); open(f, 'wb').write(z.read(m))
    for d in ('scan', 'text', 'checks'): os.makedirs(os.path.join(to, d), exist_ok=True)
    return Book(to)
def from_sheet(f):
    from core import excel
    x = excel.about(f)
    if not x: return None
    z = zipfile.ZipFile(io.BytesIO(x[1])); return restore(z, next(n for n in z.namelist() if n.count('/') == 1 and n.endswith('/book.toml')))
def add(a):
    b = book(a[0]); d = b.path('scan', 'pages'); I = [x for x in a[1:] if x.lower().endswith(PICTURES)]
    if b.cfg['scan']['file'] != 'scan/pages' or not I: sys.exit('Pictures can only be added to a book that was started from pictures.')
    os.makedirs(d, exist_ok=True); l = b.cfg['scan']['last_page']; [shutil.copy(p, os.path.join(d, f'{i:04d}{os.path.splitext(p)[1].lower()}')) for i, p in enumerate(I, l + 1)]
    t = open(b.path('book.toml'), encoding='utf-8').read(); open(b.path('book.toml'), 'w', encoding='utf-8').write(re.sub(r'(?m)^last_page = \d+', f'last_page = {l + len(I)}', t)); pages([name(b), f'{l + 1}-{l + len(I)}'])
def pages(a):
    from core import ocr
    b = book(a[0]); f, l, have, nxt = progress(b); s = b.cfg['scan']; m = re.fullmatch(r'(\d+)(?:-(\d+))?', a[1]) if len(a) > 1 else None
    x, y = (int(m[1]), int(m[2] or m[1])) if m else (nxt, l if l - nxt < PORTION + 4 else nxt + PORTION - 1); x = max(x, f); y = min(y, l)
    if x > l: print('Every page is translated.'); return status(a[:1])
    if not os.path.exists(b.path(s['file'])): sys.exit(f'The Arabic file is not here any more. Ask the person to attach it again, then put it at {rel(b.path(s["file"]))}')
    t = time.time(); print(f'Preparing pages {x} to {y}. If this is cut off by a time limit, run "{run_(f"pages {name(b)} {x}-{y}")}" again. It goes on where it stopped.', flush=True); ok = True
    for i in range(x, y + 1, 2):
        ocr.pages(b, i, min(i + 1, y))
        if s.get('text_layer'): ocr.text_layer(b, i, min(i + 1, y))               # the text of the PDF is one reading, Tesseract gives the other
        ok = ocr.read(b, i, min(i + 1, y)) or s.get('text_layer')
    print(f'\nPages {x} to {y} of {l} are ready.\n  pictures          {rel(b.path("images"))}/p{x:03d}.png to p{y:03d}.png\n  ' + ('text of the PDF   ' if s.get('text_layer') else 'machine reading   ') + (f'{rel(b.path("ocr"))}/p{x:03d}.txt to p{y:03d}.txt (it has mistakes: the picture decides)' if ok else 'not possible here, so read the pictures twice'))
    new = not b.chapters
    print('\nWhat to do now' + (f'\n  1. Read {rel(os.path.join(HERE, "how-to-translate.md"))} and {rel(os.path.join(HERE, "example", "text", "01-two-hadiths.txt"))}.' if new else '') + f'\n  {2 if new else 1}. Look at the picture of every page, type the Arabic, translate it, and write it into {rel(b.path("text"))}/, one file for each chapter.' + (f'\n  3. Fill in the title, the author and the running head in {rel(b.path("book.toml"))}, and put pages with nothing to translate into no_text.' if new else f'\n     The text so far ends in {rel(b.chapters[-1].file)}.') + f'\n  {4 if new else 2}. {run_("check " + name(b))}')

# ---------------------------------------------------------------- the checks
def run_audit(b, tracing=True, built=None):
    from core import audit as A
    q, n = quran(); P = A.run(b, q, n, built=built, tracing=tracing); A.write(b, P); return P
def missing(b):
    T, P = b.cfg['title'], b.cfg['people']; L = [k for k, v in (('title.en', T['en']), ('title.en_lines', T['en_lines']), ('title.ar_1', T['ar_1']), ('people.author', P['author']), ('people.author_ar', P['author_ar'])) if not v]
    return [f'{rel(b.path("book.toml"))}: {", ".join(L)} {"is" if len(L) == 1 else "are"} still empty'] if L else []
def findings(b, P):
    out = missing(b) + [f'page {x.page}, {os.path.basename(x.file)} line {x.n}: a question has no "ask:" ({f.ar})' for x, f in b.flags() if f.level in 'AB' and not (f.ask or f.why)]
    return out + [f'{p.id}:{k}  ' + (f'page {x.page}, {os.path.basename(x.file)} line {x.n}: ' if x else '') + w for p in P for x, w, k in p.finds]
def check(a, quiet=False, tracing=True):
    b = book(a[0]); n = name(b)
    if not b.chapters: sys.exit('There is no text yet.')
    P = run_audit(b, tracing); L = findings(b, P); f, l, have, nxt = progress(b)
    if not quiet or L:
        print(f'{len(b.blocks())} passages, pages {f} to {nxt - 1} of {l}.'); [print(f'  {p.name}: {p.result}') for p in P if p.id in ('01', '03', '04', '17')]
    if L:
        print(f'\n{len(L)} to look at. Look at the picture of the page each time.'); [print('  ' + x) for x in L[:60]]; print(f'  ... and {len(L) - 60} more, in {rel(b.path("checks", "audit.csv"))}' if len(L) > 60 else '')
        print(f'Repair the text files where something is wrong. Where the text is right, say why: {run_(f"fine {n} 05:0123abcdef")} "the reason" (several keys may stand in one line).\nThen run: {run_("check " + n)}'); return False
    if not quiet: print(f'\nNothing is left to look at. Now read your English once more against the pictures, as a second reader who looks for faults only (part 5 of how-to-translate.md). Then run: ' + run_(f'review {n}' if nxt > l else f'pages {n}') + ('' if nxt > l else ', and go on with the next pages. When you have to stop here, run instead: ' + run_(f'review {n}')))
    return True
def accept(b, K, why):
    """K: {(point, key)}"""
    from core.decisions import put, table
    F = {(r['point'].zfill(2), r['key']): r for r in table(b.path('checks', 'audit.csv'))}; f = b.path('checks', 'accepted.csv'); R = table(f); have = {(r['point'], r['key']) for r in R}
    for k in K:
        if k in F and k not in have: R.append({'point': k[0], 'key': k[1], 'block': F[k]['block'], 'finding': F[k]['to look at'], 'accepted because': why if isinstance(why, str) else why[k]})
    put(f, ['point', 'key', 'block', 'finding', 'accepted because'], R); return [k for k in K if k not in F]
def fine(a):
    b = book(a[0]); K = [tuple(x.split(':')) for x in a[1:] if re.fullmatch(r'\d\d:[0-9a-f]{10}', x)]; why = ' '.join(x for x in a[1:] if not re.fullmatch(r'\d\d:[0-9a-f]{10}', x)).strip()
    if not K or not why: sys.exit(f'Give the keys and the reason: {run_(f"fine {name(b)} 05:0123abcdef")} "the reason"')
    bad = accept(b, K, why); print(f'{len(K) - len(bad)} noted.' + (' Not known: ' + ', '.join(':'.join(k) for k in bad) if bad else '') + f' Now: {run_("check " + name(b))}')

# ---------------------------------------------------------------- the working PDF, the Excel sheet and the answers
def work(b, T):
    from core.decisions import places
    print(f'\n{len(T)} {"answer needs" if len(T) == 1 else "answers need"} work from you. The person does not have to do anything. Change the text files yourself:')
    for k, t in enumerate(T, 1): print(f'  {k}. {t["what"]}\n     ' + '; '.join(f'{os.path.basename(x.file)} line {x.n}' for x in places(b, t)[:80]))
    print(f'Change only what is asked for, in verses and quotations too where it applies, and the word in {rel(b.path("glossary.csv"))} if it stands there. Then run: {run_("done " + name(b))}')
def excel(b, Q, pages=(), where=(), again=None):
    from core import excel as X
    return X.write(b, Q, dict(pages), dict(where), pack(b), out(b, '-review.xlsx'), again)
def review(a):
    from core import decisions as D; from core.pdf import Pdf
    b = book(a[0]); n = name(b); T = todo(b)
    if T: return work(b, T)
    if not check([n], quiet=True, tracing=False): return print(f'\nThese come first. Then run "{run_("review " + n)}" again.')
    Q = D.questions(b); f, l, have, nxt = progress(b)
    if not Q: return build([n])
    q, names = quran(); f_ = out(b, '-working.pdf'); p = Pdf(b, q, names, D.marks(Q)); P = W = {}
    try: p.build(f_); P, W = p.pages, p.where
    except (ImportError, OSError): f_ = None
    x = excel(b, Q, P, W, {r['key']: r['said'] for r in D.table(b.path('checks', 'not-settled.csv'))}); A = sum(x_.level == 'A' for x_ in Q)
    print('\nGive the person ' + ('these two files: ' + rel(f_) + ' and ' if f_ else 'this file: ') + rel(x) + f'\nSay in two or three sentences: {"pages " + str(f) + " to " + str(nxt - 1) + " of " + str(l) + " are" if nxt <= l else "the book is"} translated. The Excel has two parts: {len(Q)} {"decision" if len(Q) == 1 else "decisions"} to review, {A} important, and the glossary that the book uses. Pick from the yellow list or type your own words, leave a cell empty if the suggestion is right, and upload the Excel here when it is done. It can be shared and filled in together.' + ('' if f_ else ' (No PDF could be made here, so the page numbers are those of the Arabic.)'))
    if nxt <= l: print(f'Say also: write "go on" for the next pages. Then run: {run_("pages " + n)}')
    print(f'When the Excel comes back, in this chat or in another one, run: {run_("answer FILE.xlsx")}')
def answer(a):
    from core import decisions as D, excel as X
    un = '--unfinished' in a; a = [x for x in a if x != '--unfinished']; F = [x for x in a if x.lower().endswith('.xlsx')]; G = {}; C = {}; W = []; O = []
    if F:
        for f in F:
            if not os.path.exists(f): sys.exit(f'This file was not found: {f}')
            i = X.about(f)
            if not i: sys.exit(f'{os.path.basename(f)} is not a sheet of this pipeline. Ask for the Excel file that ends in -review.xlsx')
            b = from_sheet(f); n = name(b); d, c, w, o, k = X.read(f, un); W += w; O += o; print(f'{os.path.basename(f)}: {k} cells filled in'); [G.setdefault(x, []).extend(y) for x, y in d.items()]; [C.setdefault(x, []).extend(y) for x, y in c.items()]
    else:
        b = book(a[0]); n = name(b); Q = {q.no: q for q in D.questions(b)}; rest = any(x.lower().strip('.') in ('rest', 'fine') for x in a[1:]); V = {}
        for x in a[1:]:
            if x.lower().strip('.') in ('rest', 'fine'): continue
            m = re.fullmatch(r'(\d+)\s*[=:]?\s*(.+?)', x.strip(), re.S)
            if not m or int(m[1]) not in Q: sys.exit(f'This answer was not understood: {x}. Write 3=2, 5=? or 7="own words". Open are: ' + ', '.join(map(str, sorted(Q))))
            if m[2].isdigit() and int(m[2]) > len(Q[int(m[1])].options) + 1: sys.exit(f'No. {m[1]} has no suggestion {m[2]}.')
            V[int(m[1])] = m[2].strip()
        if not V and not rest: sys.exit('Give the Excel sheet, or the answers: 3=2 7="own words" 5=? rest')
        G = {q.key: [('the reader', V.get(k, '1'), '')] for k, q in Q.items() if k in V or rest}
    old = {(r['point'], r['block'], r['finding']): r['accepted because'] for r in D.table(b.path('checks', 'accepted.csv'))}
    more, said = D.words(b, W, O); M, ok, op, T, hard, kept = D.apply(b, G, C, more); M += said; [print(' ', m) for m in M]; print(f'{len(ok) - bool(kept) + kept} settled'); [print('  ' + x) for x in ok]; [print('  still open: ' + x) for x in hard]
    b = book(n); P = run_audit(b, tracing=False); same = {(p.id, k): old[p.id, x.id, w] for p in P for x, w, k in p.finds if x and (p.id, x.id, w) in old}; accept(b, list(same), same)      # what was found right before stays right
    if hard: print('Read the notes of the open ones. Look into the sources again, improve the question or the suggestions in the text file, and tell the person in two plain sentences what you would take and why.')
    if T: return work(b, T)
    review([n])
def done(a):
    b = book(a[0]); f = b.path('checks', 'to-do.csv')
    if todo(b) and len(a) < 2 and max(os.path.getmtime(c.file) for c in b.chapters) <= os.path.getmtime(f): return print(f'The text files have not changed since the answers came, so the work is still there. Do it first. If the text is right as it stands, run: {run_("done " + name(b))} "the reason"')
    if os.path.exists(f): os.remove(f)
    review([name(b)])

# ---------------------------------------------------------------- the finished files
def word_pages(docx, pdf=None):
    """on which page each heading stands, worked out with LibreOffice if it is installed. With pdf, the same PDF is kept"""
    import tempfile
    so = shutil.which('soffice') or shutil.which('libreoffice')
    if not so: return {}
    with tempfile.TemporaryDirectory() as t:
        try: subprocess.run([so, f'-env:UserInstallation=file://{t}/profile', '--headless', '--convert-to', 'pdf:writer_pdf_Export:{"ExportBookmarksToPDFDestination":{"type":"boolean","value":"true"},"IsSkipEmptyPages":{"type":"boolean","value":"false"}}', '--outdir', t, docx], capture_output=True, timeout=240); f = glob.glob(os.path.join(t, '*.pdf'))[0]
        except (subprocess.TimeoutExpired, IndexError, OSError): return {}
        if pdf: shutil.copy(f, pdf)
        if not shutil.which('pdfinfo'): return {}
        return {f'{m[2]}.{m[3]}': int(m[1]) for m in re.finditer(r'^\s*(\d+) .*"b(\d{3})(?:_|5F)(\d+)"', subprocess.run(['pdfinfo', '-dests', f], capture_output=True, text=True).stdout, re.M)}
def pack(b):
    """the whole book without the Arabic file and the pictures. It travels inside the Excel sheet"""
    f = io.BytesIO()
    with zipfile.ZipFile(f, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for d, D, F in os.walk(b.dir):
            r = os.path.relpath(d, b.dir); D[:] = [x for x in D if r != '.' or x in ('text', 'checks', 'ocr')]
            for x in F: z.write(os.path.join(d, x), '/'.join([name(b)] + ([] if r == '.' else r.split(os.sep)) + [x]))
    return f.getvalue()
def build(a):
    from core.word import Word
    b = book(a[0]); q, n = quran(); pdf = out(b, '.pdf'); docx = out(b, '.docx'); made = True
    if not b.chapters: sys.exit('There is no text yet.')
    openq = any(f.level in 'AB' for _, f in b.flags()); W = {}
    try:
        from core.pdf import Pdf
        p = Pdf(b, q, n); p.build(pdf); W = p.where
    except (ImportError, OSError): made = False; os.path.exists(pdf) and os.remove(pdf)
    Word(b, q, n, '').build(docx); P = word_pages(docx)
    if P or not made: Word(b, q, n, '', P).build(docx)                   # a second time, now with the page numbers of the contents list
    if not made: word_pages(docx, pdf); made = os.path.exists(pdf)
    A = run_audit(b, tracing=False, built=[x for x in (pdf, docx) if os.path.exists(x) and (x == docx or shutil.which('pdffonts'))]); bad = [w for p in A if p.id == '19' for _, w, _ in p.finds]
    if openq: x = None
    else:
        x = excel(b, [], where=W); w = out(b, '-working.pdf')
        if os.path.exists(w): os.remove(w)
    f, l, have, nxt = progress(b); print('\nGive the person these files: ' + ', '.join(rel(i) for i in (pdf, docx, x) if i and os.path.exists(i)))
    if bad: print('First look at this, something in the files is not right:'); [print('  ' + i) for i in bad[:20]]
    if not made: print('No PDF could be made here. Say that the Word file can be saved as a PDF in Word.')
    if not P: print('Say that the page numbers of the contents list appear in Word after Ctrl+A and F9.')
    if openq: return print(f'Some choices are still open: {run_("review " + name(b))}')
    if nxt <= l: print(f'Say: pages {f} to {nxt - 1} of {l} are finished. Write "go on" for the next pages. Then run: {run_("pages " + name(b))}')
    else: print('Say that the book is finished.')
    print('Say also: to change something later, write it into this Excel and upload it again, in any chat.')
def status(a):
    b = book(a[0]); n = name(b); f, l, have, nxt = progress(b); o = [x for _, x in b.flags() if x.level in 'AB']; print(f'{b.cfg["title"]["en"] or n}: pages {f} to {l}, translated up to page {nxt - 1}, {len({x.group or id(x) for x in o})} questions open.')
    print('Next: ' + run_(f'done {n}' if todo(b) else f'pages {n}' if not b.chapters else f'pages {n}' if nxt <= l else f'review {n}'))
    if todo(b): work(b, todo(b))

class Out:
    """goes on working when the reader of the output has stopped reading (for example | head)"""
    def __init__(self, s): self.s = s; self.on = True
    def write(self, t):
        try: self.on and self.s.write(t)
        except BrokenPipeError: self.off()
    def flush(self):
        try: self.on and self.s.flush()
        except BrokenPipeError: self.off()
    def off(self): self.on = False; os.dup2(os.open(os.devnull, os.O_WRONLY), 1)

if __name__ == '__main__':
    for x in (sys.stdout, sys.stderr): x.reconfigure(encoding='utf-8', errors='replace')
    sys.stdout = Out(sys.stdout)
    C = dict(start=start, add=add, pages=pages, check=check, fine=fine, review=review, answer=answer, done=done, build=build, status=status); A = sys.argv[1:]
    if not A or A[0] not in C: print(__doc__ + '\n' + HELP); sys.exit(0 if not A else 1)
    if len(A) < 2: sys.exit('Which file?' if A[0] == 'start' else f'Which book? {run_(A[0] + " NAME")}')
    C[A[0]](A[1:])
