"""Starting, saving and opening a book. The books stand in the folder `books` where the engine is run from."""

import binascii
import glob
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import zipfile

import tomllib

from . import scan
from .book import Book
from .decisions import table

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
BOOKS = os.path.join(os.getcwd(), 'books')
NOTES = """# Notes for whoever translates the next pages

Keep this under one page. It is read before every new portion, so that the book stays of one piece.

- What the book is about, who speaks, and to whom:
- How the author writes, and how it sounds in this translation:
- Abbreviations and names, and how they are written here:
- What was decided on the way, and why:
"""


# ---------------------------------------------------------------- where things are
def rel(path):
    return os.path.relpath(path, os.getcwd())


def name(b):
    return os.path.basename(b.dir)


def output(b, end):
    os.makedirs(b.path('output'), exist_ok=True)
    return b.path('output', name(b) + end)


def find(what):
    """a book by its name or its folder"""
    folder = what if os.path.exists(os.path.join(what, 'book.toml')) else os.path.join(BOOKS, what)
    if not os.path.exists(os.path.join(folder, 'book.toml')):
        here = sorted(os.path.basename(os.path.dirname(x)) for x in glob.glob(os.path.join(BOOKS, '*', 'book.toml')))
        raise LookupError(f'There is no book called {what}. The books here: {", ".join(here) or "none"}')
    return Book(folder)


def progress(b):
    """-> first and last page of the book, the pages that are done (translated, or with nothing on them), the next page"""
    c = b.cfg['scan']
    first, last = c['first_page'], c['last_page']
    done = b.covered() | set(c.get('no_text', []))
    done = {n for n in done if first <= n <= last}
    return first, last, done, max(done, default=first - 1) + 1


def settle(b, **design):
    """writes settings of the part [design] into book.toml. Everything else there stays as it is"""
    with open(b.path('book.toml'), encoding='utf-8-sig') as f:
        lines = f.read().rstrip('\n').split('\n')
    parts = [i for i, x in enumerate(lines) if re.match(r'\s*\[', x)] + [len(lines)]
    start = next((i for i in parts[:-1] if re.match(r'\s*\[\s*design\s*\]', lines[i])), None)
    if start is None:
        start = len(lines)
        lines.append('[design]')
        parts.append(len(lines))
    end = next(i for i in parts if i > start)
    for key, value in design.items():
        said = json.dumps(value, ensure_ascii=False)
        for i in range(start + 1, end):
            if m := re.match(rf'(\s*{key}\s*=\s*)("(?:[^"\\]|\\.)*"|\'[^\']*\'|[^#\s]*)(.*)', lines[i]):
                remark, before = m[3].lstrip(), m[1] + said + (' ' if m[3].strip() else '')
                lines[i] = before.ljust(len(lines[i]) - len(remark)) + remark  # which keeps its column
                break
        else:
            lines.insert(start + 1, f'{key} = {said}')
            end += 1
    text = '\n'.join(lines) + '\n'
    if not design.items() <= tomllib.loads(text)['design'].items():
        raise ValueError('book.toml could not be changed')
    with open(b.path('book.toml'), 'w', encoding='utf-8') as f:
        f.write(text)


def to_do(b):
    """what the answers of people left for the AI to do"""
    return table(b.path('checks', 'to-do.csv'))


def quality(b):
    from .ocr import quality as of

    return of(b)


def install_parts():
    """what is missing is installed quietly, if this place has internet. The engine works without it too"""
    needed = {
        'PIL': 'pillow',
        'lxml': 'lxml',
        'docx': 'python-docx',
        'openpyxl': 'openpyxl',
        'numpy': 'numpy',
        'cv2': 'opencv-python-headless',
        'weasyprint': 'weasyprint',
    }
    if not shutil.which('pdftoppm'):
        needed['pypdfium2'] = 'pypdfium2'
    missing = []
    for module, package in needed.items():
        try:
            __import__(module)
        except ImportError:
            missing.append(package)
        except Exception:
            pass  # it is there, but something that it needs is not
    pip = [sys.executable, '-m', 'pip', 'install', '-q', '--disable-pip-version-check', '--break-system-packages']
    for package in missing:
        try:
            r = subprocess.run([*pip, '--timeout', '6', '--retries', '0', package], capture_output=True, timeout=90)
        except subprocess.TimeoutExpired:
            return
        if r.returncode:
            return


# ---------------------------------------------------------------- a new book
def natural(text):
    """page 2 before page 10"""
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r'(\d+)', text)]


def is_picture(file):
    return file.lower().endswith(scan.PICTURES)


def unpack_pictures(z, folder):
    """the PDF or the pictures inside a zip"""
    out = []
    names = [n for n in z.namelist() if not n.endswith('/') and '__MACOSX' not in n]
    for k, n in enumerate(sorted(names, key=natural)):
        base = os.path.basename(n)
        if base.startswith('.') or not (is_picture(n) or n.lower().endswith('.pdf')):
            continue
        to = os.path.join(folder, f'{k:04d}-' + re.sub(r'[^A-Za-z0-9._-]+', '_', base))
        os.makedirs(folder, exist_ok=True)
        with open(to, 'wb') as f:
            f.write(z.read(n))
        out.append(to)
    return out


def start(files):
    """-> the book, and a line that says what happened. ValueError if the files cannot be used"""
    work = os.path.join(BOOKS, '.work')
    shutil.rmtree(work, ignore_errors=True)
    found, saved = [], None
    for f in files:
        if os.path.isdir(f):
            found += [os.path.join(d, x) for d, _, F in os.walk(f) for x in F]
        elif f.lower().endswith('.xlsx'):
            saved = from_sheet(f)
            if not saved:
                raise ValueError(f'{os.path.basename(f)} is not a sheet of this pipeline.')
        elif zipfile.is_zipfile(f) and not f.lower().endswith('.docx'):
            z = zipfile.ZipFile(f)
            inside = [n for n in z.namelist() if os.path.basename(n) == 'book.toml']
            inside = [n for n in inside if '/new-book/' not in n and '/example/' not in n]
            if inside:
                saved = restore(z, inside[0])
            else:
                found += unpack_pictures(z, work)
        else:
            found.append(f)
    pdfs = [f for f in found if f.lower().endswith('.pdf')]
    pictures = sorted((f for f in found if is_picture(f)), key=natural)
    if saved:
        if pdfs:
            os.makedirs(saved.path('scan'), exist_ok=True)
            shutil.copy(pdfs[0], saved.path('scan', 'print.pdf'))
        return saved, f'The book "{name(saved)}" is open again.'
    if len(pdfs) > 1:
        raise ValueError(
            'There is more than one PDF. Start one book at a time: ' + ', '.join(map(os.path.basename, pdfs))
        )
    if not pdfs and not pictures:
        raise ValueError(
            'No PDF and no pictures were found. The engine needs a PDF, or pictures of the pages (jpg, png, tif, webp). '
            'Ask the person for one of these.'
        )
    try:
        return new_book(files[0], pdfs, pictures)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def new_book(first_file, pdfs, pictures):
    h = hashlib.sha1()
    for f in pdfs or pictures:
        with open(f, 'rb') as x:
            h.update(x.read())
    source = h.hexdigest()
    for f in glob.glob(os.path.join(BOOKS, '*', 'checks', 'source.txt')):
        if open(f).read() == source:
            b = Book(os.path.dirname(os.path.dirname(f)))
            return b, f'This book was started before. Its name here is: {name(b)}'

    to = os.path.join(BOOKS, free_name(first_file))
    for d in ('scan', 'text', 'checks'):
        os.makedirs(os.path.join(to, d))
    new = os.path.join(ROOT, 'data', 'new-book')
    for f in ('glossary.csv', 'sources.csv'):
        shutil.copy(os.path.join(new, f), to)
    if pdfs:
        file = 'scan/print.pdf'
        shutil.copy(pdfs[0], os.path.join(to, file))
        last = scan.pdf_pages(pdfs[0])
        text = scan.has_text(pdfs[0], last)
    else:
        file, last, text = 'scan/pages', len(pictures), False
        os.makedirs(os.path.join(to, file))
        for i, f in enumerate(pictures, 1):
            shutil.copy(f, os.path.join(to, file, f'{i:04d}{os.path.splitext(f)[1].lower()}'))
    settings = open(os.path.join(new, 'book.toml'), encoding='utf-8').read()
    settings = settings.replace('file = "scan/print.pdf"', f'file = "{file}"')
    settings = settings.replace('last_page = 10 ', f'last_page = {last} ')
    settings = settings.replace('text_layer = false', f'text_layer = {str(text).lower()}')
    for f, text_ in (('book.toml', settings), ('notes.md', NOTES), ('checks/source.txt', source)):
        with open(os.path.join(to, f), 'w', encoding='utf-8') as x:
            x.write(text_)
    b = Book(to)
    news = f'The name of this book here is: {name(b)}. It has {last} {"pages" if pdfs else "pictures"}'
    return b, news + (', and the PDF holds text of its own.' if text else '.')


def free_name(file):
    """a short name in plain letters, made from the name of the file"""
    base = os.path.splitext(os.path.basename(file))[0]
    base = unicodedata.normalize('NFKD', base).encode('ascii', 'ignore').decode().lower()
    base = re.sub(r'[^a-z0-9]+', '-', base).strip('-')[:40].strip('-')
    base = base if re.search('[a-z]', base) else 'book'
    n, k = base, 2
    while os.path.exists(os.path.join(BOOKS, n)):
        n, k = f'{base}-{k}', k + 1
    return n


def add_pictures(b, items):
    """more pages at the end, or a better picture in place of a poor one (14=FILE) -> the numbers of the pages"""
    folder = b.path('scan', 'pages')
    better = {int(m[1]): m[2] for x in items if (m := re.fullmatch(r'(\d+)=(.+)', x))}
    more = [x for x in items if not re.fullmatch(r'\d+=.+', x) and is_picture(x)]
    for f in [*better.values(), *more]:
        if not os.path.exists(f) or not is_picture(f):
            raise ValueError(f'This is not a picture that can be used: {f}')
    if better:
        first, last = b.cfg['scan']['first_page'], b.cfg['scan']['last_page']
        if wrong := [str(page) for page in better if not first <= page <= last]:
            raise ValueError(f'There is no page {", ".join(wrong)}. The pages of the pictures are {first} to {last}.')
        for page, f in better.items():
            for old in glob.glob(b.path('images', f'p{page:03d}*')) + glob.glob(b.path('ocr', f'p{page:03d}*')):
                os.remove(old)
            for old in glob.glob(b.path('scan', 'better', f'{page:04d}.*')):
                os.remove(old)
            os.makedirs(b.path('scan', 'better'), exist_ok=True)
            shutil.copy(f, b.path('scan', 'better', f'{page:04d}{os.path.splitext(f)[1].lower()}'))
        from .decisions import flag_key
        from .ocr import forget

        forget(b, better)
        for x, f in b.flags():  # the picture of the line in the Excel is cut again
            if x.page in better and os.path.exists(line_picture(b, flag_key(x, f))):
                os.remove(line_picture(b, flag_key(x, f)))
        return sorted(better)
    if b.cfg['scan']['file'] != 'scan/pages' or not more:
        raise ValueError(
            'Pictures can only be added to a book that was started from pictures. Or replace a page: 14=FILE.jpg'
        )
    os.makedirs(folder, exist_ok=True)
    last = b.cfg['scan']['last_page']
    for i, f in enumerate(more, last + 1):
        shutil.copy(f, os.path.join(folder, f'{i:04d}{os.path.splitext(f)[1].lower()}'))
    settings = open(b.path('book.toml'), encoding='utf-8').read()
    settings = re.sub(r'(?m)^last_page = \d+', f'last_page = {last + len(more)}', settings)
    with open(b.path('book.toml'), 'w', encoding='utf-8') as f:
        f.write(settings)
    return list(range(last + 1, last + len(more) + 1))


# ---------------------------------------------------------------- a book travels inside its Excel sheet
def pack(b):
    """the whole book as a zip, without the Arabic file and the pictures of the pages"""
    f = io.BytesIO()
    with zipfile.ZipFile(f, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for folder, below, files in os.walk(b.dir):
            part = os.path.relpath(folder, b.dir)
            below[:] = [x for x in below if part != '.' or x in ('text', 'checks', 'ocr')]
            for x in files:
                inside = [name(b)] + ([] if part == '.' else part.split(os.sep)) + [x]
                z.write(os.path.join(folder, x), '/'.join(inside))
    return f.getvalue()


KINDS = ('.toml', '.csv', '.md', '.txt', '.png', '.jpg', '.jpeg', '.json')


def restore(z, settings):
    """opens a packed book. One that is still here is kept as it is"""
    top = os.path.dirname(settings)
    n = re.sub(r'[^A-Za-z0-9._-]+', '-', os.path.basename(top)).strip('.') or 'book'
    to, k = os.path.join(BOOKS, n), 2
    title = lambda text: tomllib.loads(text).get('title', {}).get('en')
    packed = title(z.read(settings).decode('utf-8-sig'))
    while os.path.exists(to):
        with open(os.path.join(to, 'book.toml'), encoding='utf-8-sig') as f:
            if title(f.read()) == packed:
                return Book(to)
        to, k = os.path.join(BOOKS, f'{n}-{k}'), k + 1  # another book with the same short name
    room = 200_000_000  # a sheet can come from somebody else, so only what belongs to a book is taken out
    for info in z.infolist():
        m = info.filename
        room -= info.file_size
        if room < 0:
            raise ValueError('The book in this Excel is far too large. It was not opened')
        if not m.endswith(KINDS):
            continue
        part = os.path.relpath(m, top) if top else m
        if m.endswith('/') or os.path.isabs(part) or '..' in part.split('/'):
            continue
        f = os.path.join(to, part)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, 'wb') as x:
            x.write(z.read(m))
    for d in ('scan', 'text', 'checks'):
        os.makedirs(os.path.join(to, d), exist_ok=True)
    if not os.path.exists(os.path.join(to, 'notes.md')):
        with open(os.path.join(to, 'notes.md'), 'w', encoding='utf-8') as x:
            x.write(NOTES)
    return Book(to)


def from_sheet(file):
    """the book inside an Excel sheet, or None if the sheet is not one of ours"""
    from . import excel

    try:
        found = excel.about(file)
        if not found:
            return None
        z = zipfile.ZipFile(io.BytesIO(found[1]))
        settings = next(n for n in z.namelist() if n.count('/') == 1 and n.endswith('/book.toml'))
    except (zipfile.BadZipFile, binascii.Error, StopIteration, TypeError):
        raise ValueError(
            f'The hidden part of {os.path.basename(file)} is damaged. Ask for the original file, or for a copy that was '
            'saved as .xlsx with all its tabs'
        ) from None
    return restore(z, settings)


def line_picture(b, key):
    return b.path('checks', 'lines', re.sub(r'\W+', '-', key) + '.png')


def printed_lines(b, Q):
    """{key: picture of the printed line}, for the questions about words that are hard to read. The pictures are kept
    with the book, so that they are still there when the book is opened without its scan"""
    from .decisions import around

    out = {}
    for q in Q:
        if q.level != 'R':
            continue
        file = line_picture(b, q.key)
        if not os.path.exists(file):
            x, f = q.items[0]
            box = [int(v) for v in re.findall(r'\d+', f.box)] if f.box else None
            if not box:
                from .ocr import line_of

                box = line_of(b, x.page, ' '.join(around(x, f, 5, 5)))
            if not box or len(box) != 4 or not os.path.exists(scan.picture_file(b, x.page)):
                continue
            cut_line(scan.picture_file(b, x.page), box, file)
        out[q.key] = file
    return out


def cut_line(picture, box, to):
    from PIL import Image

    im = Image.open(picture).convert('L')
    x1, y1, x2, y2 = box
    room = max(12, int((y2 - y1) * 0.45))
    im = im.crop((max(0, x1 - 20), max(0, y1 - room), min(im.size[0], x2 + 20), min(im.size[1], y2 + room)))
    if im.size[0] > 1100:
        im = im.resize((1100, round(im.size[1] * 1100 / im.size[0])), Image.LANCZOS)
    im = im.point(lambda v: (v + 14) // 17)  # sixteen shades show the line as well, in far less room
    small = Image.frombytes('P', im.size, im.tobytes())
    small.putpalette([shade * 17 for shade in range(16) for _ in 'rgb'])
    os.makedirs(os.path.dirname(to), exist_ok=True)
    small.save(to, optimize=True, bits=4)
