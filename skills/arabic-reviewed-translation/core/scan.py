"""From the uploaded file to pictures of the pages, and a judgement of how well each page can be read.

Two kinds of cleaning are kept apart. The picture that is read by eye is only straightened and evened out,
because stronger cleaning can remove the dots of Arabic letters. The stronger ways of cleaning at the end of
this file are for the machine reading alone, which is a second witness and never decides.
"""

import glob
import os
import re
import shutil
import subprocess
import tempfile

from .arabic import plain_words

PICTURES = ('.jpg', '.jpeg', '.png', '.tif', '.tiff', '.webp')
WIDTH = 1500  # a page picture is made at least this wide
COMMON = 'في من علي الي الله قال ان عن لا ما'.split()


# ---------------------------------------------------------------- opening a PDF with whatever is installed
def pdf_pages(src):
    """how many pages a PDF has"""
    if shutil.which('pdfinfo'):
        out = subprocess.run(['pdfinfo', src], capture_output=True, text=True).stdout
        found = re.search(r'Pages:\s+(\d+)', out)
        if found:
            return int(found[1])
    ways = (
        lambda: len(__import__('pypdfium2').PdfDocument(src)),
        lambda: len(__import__('fitz').open(src)),
        lambda: len(__import__('pypdf').PdfReader(src).pages),
    )
    for way in ways:
        try:
            return way()
        except Exception:
            pass
    raise SystemExit('This PDF cannot be opened here. Ask for photographs of the pages.')


def pdf_picture(src, page, dpi=200):
    """one page of a PDF as a grey picture"""
    from PIL import Image

    if shutil.which('pdftoppm'):
        with tempfile.TemporaryDirectory() as folder:
            to = os.path.join(folder, 'p')
            size = ['-r', str(dpi), '-f', str(page), '-l', str(page)]
            subprocess.run(['pdftoppm', *size, '-gray', '-png', '-singlefile', src, to], check=True)
            im = Image.open(to + '.png').convert('L')
            im.load()
            return im
    try:
        return __import__('pypdfium2').PdfDocument(src)[page - 1].render(scale=dpi / 72).to_pil().convert('L')
    except ImportError:
        pass
    try:
        x = __import__('fitz').open(src)[page - 1].get_pixmap(dpi=dpi)
        return Image.frombytes('RGB', (x.width, x.height), x.samples).convert('L')
    except ImportError:
        raise SystemExit(
            'Nothing here can turn a PDF page into a picture. Read the pages from the uploaded file itself.'
        )


def pdf_text(src, page):
    """the text inside one page of a PDF, if there is any"""
    if shutil.which('pdftotext'):
        cmd = ['pdftotext', '-layout', '-f', str(page), '-l', str(page), src, '-']
        return subprocess.run(cmd, capture_output=True, text=True).stdout
    try:
        return __import__('pypdfium2').PdfDocument(src)[page - 1].get_textpage().get_text_range()
    except Exception:
        return ''


def has_text(src, count):
    """does the PDF hold real Arabic text, and not only pictures or broken letters?"""
    first = max(1, count // 3)
    words = plain_words(' '.join(pdf_text(src, k) for k in range(first, min(count, first + 4) + 1)))
    return len(words) > 150 and sum(w in COMMON for w in words) > 0.06 * len(words)


# ---------------------------------------------------------------- the pictures of the book
def original(book, page):
    """the page as it was uploaded"""
    from PIL import Image, ImageOps

    c = book.cfg['scan']
    better = glob.glob(book.path('scan', 'better', f'{page:04d}.*'))  # a clearer picture that was sent later
    if better:
        return ImageOps.exif_transpose(Image.open(better[0])).convert('L')
    src = book.path(c['file'])
    k = page + c.get('offset', 0)
    if not os.path.isdir(src):
        return pdf_picture(src, k)
    files = sorted(x for x in os.listdir(src) if x.lower().endswith(PICTURES))
    return ImageOps.exif_transpose(Image.open(os.path.join(src, files[k - 1]))).convert('L')


def picture_file(book, page, part=''):
    return book.path('images', f'p{page:03d}{part}.png')


def save(im, to):
    """written in two steps, so that a command that is cut off never leaves half a picture"""
    os.makedirs(os.path.dirname(to), exist_ok=True)
    im.save(to + '.part', 'PNG')
    os.replace(to + '.part', to)


def make_pictures(book, first, last):
    """one straightened picture for each page, in images/"""
    for page in range(first, last + 1):
        if not os.path.exists(picture_file(book, page)):
            save(straighten(original(book, page))[0], picture_file(book, page))


def straighten(im):
    """even out the light, straighten the page, cut the empty edges -> (picture, how much it was enlarged)"""
    from PIL import Image, ImageFilter, ImageOps

    im = im.convert('L')
    grown = 1
    while im.size[0] * grown < WIDTH and grown < 8:
        grown *= 2
    if grown > 1:
        im = im.resize((im.size[0] * grown, im.size[1] * grown), Image.LANCZOS)
    try:
        import cv2
        import numpy as np

        a = np.array(im)
        paper = cv2.medianBlur(cv2.dilate(a, np.ones((7, 7), np.uint8)), 31)
        a = cv2.normalize(255 - cv2.absdiff(a, paper), None, 0, 255, cv2.NORM_MINMAX)
        turn = tilt(a)
        if abs(turn) >= 0.25:
            h, w = a.shape
            m = cv2.getRotationMatrix2D((w / 2, h / 2), turn, 1)
            a = cv2.warpAffine(a, m, (w, h), borderValue=255)
        im = Image.fromarray(a)
    except ImportError:
        im = ImageOps.autocontrast(im)
    w, h = im.size
    m = im.crop((int(w * 0.02), int(h * 0.02), int(w * 0.98), int(h * 0.98)))
    ink = ImageOps.invert(m.filter(ImageFilter.MedianFilter(3))).point(lambda v: 255 if v > 110 else 0)
    box = ink.getbbox()
    if box:
        x1, y1, x2, y2 = box
        m = m.crop((max(x1 - 25, 0), max(y1 - 25, 0), min(x2 + 25, m.size[0]), min(y2 + 25, m.size[1])))
    return m, grown


def tilt(a):
    """by how many degrees the page has to be turned. Straight lines of text give the strongest stripes"""
    import cv2
    import numpy as np

    if (a < 110).sum() < 500:
        return 0
    small = cv2.resize(255 - a, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    h, w = small.shape

    def stripes(t):
        m = cv2.getRotationMatrix2D((w / 2, h / 2), t, 1)
        return float(np.var(cv2.warpAffine(small, m, (w, h)).sum(axis=1).astype(float)))

    rough = max(np.arange(-8, 8.01, 1), key=stripes)
    return float(max(np.arange(rough - 1, rough + 1.01, 0.25), key=stripes))


def parts(book, page, stronger=None):
    """a page that is hard to read, cut into three enlarged parts that overlap by about two lines"""
    from PIL import Image

    im = Image.open(picture_file(book, page)).convert('L')
    if stronger:
        im = Image.fromarray(CLEANING[stronger][0](as_array(im))).convert('L')
        im = im.resize(Image.open(picture_file(book, page)).size, Image.LANCZOS)
    w, h = im.size
    out = []
    for k in range(3):
        top, end = max(0, int(h * (k / 3 - 0.04))), min(h, int(h * ((k + 1) / 3 + 0.04)))
        piece = im.crop((0, top, w, end))
        grow = max(1, 2000 / w)
        to = picture_file(book, page, f'-part{k + 1}')
        save(piece.resize((round(piece.size[0] * grow), round(piece.size[1] * grow)), Image.LANCZOS), to)
        out.append(to)
    return out


# ---------------------------------------------------------------- how good is the page?
def as_array(im):
    import numpy as np

    return np.array(im.convert('L'))


def measure(im, grown):
    """-> distance between two lines in the uploaded picture (pixels), sharpness of the letters.
    Both are 0 if they cannot be measured here"""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return 0, 0
    a = as_array(im)
    rows = (255 - a.astype(float)).sum(axis=1)
    rows -= rows.mean()
    wave = np.correlate(rows, rows, 'full')[len(rows) - 1 :]
    wave = wave / max(wave[0], 1)
    pitch = 0
    for i in range(20, len(wave) // 3):
        if wave[i] > 0.12 and wave[i] == wave[i - 12 : i + 13].max():
            pitch = i
            break
    if not pitch:
        return 0, 0
    f = 60 / pitch
    x = cv2.resize(a, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_CUBIC)
    x = cv2.GaussianBlur(x, (0, 0), 0.7).astype(np.float32)
    dark, light = np.percentile(x, 2), np.percentile(x, 80)
    edge = np.hypot(cv2.Sobel(x, cv2.CV_32F, 1, 0), cv2.Sobel(x, cv2.CV_32F, 0, 1)) / 8
    return round(pitch / grown), round(float(np.percentile(edge, 98) / max(light - dark, 1)), 3)


# ---------------------------------------------------------------- stronger cleaning, for the machine reading only
def grow(a, f=1.5):
    import cv2

    return cv2.GaussianBlur(cv2.resize(a, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC), (0, 0), 0.8)


def darken(a):
    """only the darkest ink stays: against faint print, and against ink that shows through from the other side"""
    import numpy as np

    ink = np.percentile(a, 2)
    white = ink + 0.45 * (255 - ink)
    return np.clip((a.astype(float) - ink) * 255 / max(white - ink, 1), 0, 255).astype(np.uint8)


def without_specks(a, area=7):
    """dirt of a photocopy: dark specks that are smaller than a dot of a letter"""
    import cv2
    import numpy as np

    n, label, stat, _ = cv2.connectedComponentsWithStats(((a < 140) * 255).astype(np.uint8), connectivity=8)
    small = stat[:, 4] < area * max(1, a.shape[1] / 1700) ** 2
    small[0] = False
    out = a.copy()
    out[small[label]] = 255
    return out


def black_white(a, window=41, k=0.25):
    """black and white by the light around each point (Sauvola), then without specks"""
    import cv2
    import numpy as np

    x = cv2.resize(cv2.GaussianBlur(a, (0, 0), 1), None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
    x = x.astype(np.float64)
    mean = cv2.boxFilter(x, -1, (window, window))
    spread = np.sqrt(np.maximum(cv2.boxFilter(x * x, -1, (window, window)) - mean * mean, 0))
    bw = ((x > mean * (1 + k * (spread / 128 - 1))) * 255).astype(np.uint8)
    return cv2.GaussianBlur(without_specks(bw, 22), (0, 0), 0.8)


# name -> (what is done to the picture, how Tesseract cuts the page). The first two are tried on every page
CLEANING = {
    'plain': (lambda a: a, 6),
    'soft': (grow, 4),
    'dark': (darken, 6),
    'dark soft': (lambda a: grow(darken(a)), 6),
    'no specks': (lambda a: grow(without_specks(a)), 4),
    'black and white': (black_white, 6),
}
