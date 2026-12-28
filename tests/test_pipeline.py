"""Runs the whole pipeline on the small example, as an AI in a chat would. Start with: python -m pytest tests

Needs Tesseract, Poppler, and the packages pillow, numpy, opencv-python-headless, openpyxl, python-docx, weasyprint."""

import csv
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from openpyxl import load_workbook
from PIL import Image

SKILL = Path(__file__).resolve().parent.parent / 'skills' / 'arabic-reviewed-translation'
EXAMPLE = SKILL / 'example'
sys.path.insert(0, str(SKILL))


def engine(folder, *args, fails=False):
    r = subprocess.run(
        [sys.executable, str(SKILL / 'engine.py'), *map(str, args)], cwd=folder, capture_output=True, text=True
    )
    assert bool(r.returncode) == fails, r.stdout + r.stderr
    return r.stdout + r.stderr


def keys(text):
    return re.findall(r'(?m)^  (\d\d:[0-9a-f]{10})', text)


def put_text(folder, book='print', change=lambda t: t):
    to = folder / 'books' / book
    for f in (EXAMPLE / 'text').glob('*.txt'):
        (to / 'text' / f.name).write_text(change(f.read_text(encoding='utf-8')), encoding='utf-8')
    shutil.copy(EXAMPLE / 'glossary.csv', to)
    settings = (EXAMPLE / 'book.toml').read_text(encoding='utf-8')
    file = re.search(r'(?m)^file = .*$', (to / 'book.toml').read_text(encoding='utf-8'))[0]
    (to / 'book.toml').write_text(re.sub(r'(?m)^file = .*$', file, settings), encoding='utf-8')
    return to


def accept_all(folder, book='print'):
    found = keys(engine(folder, 'check', book))
    if found:
        engine(folder, 'fine', book, *found, 'looked at in the test')
    assert 'Nothing is left to look at' in engine(folder, 'check', book)


@pytest.fixture(scope='session')
def started_once(tmp_path_factory):
    folder = tmp_path_factory.mktemp('started')
    engine(folder, 'start', EXAMPLE / 'scan' / 'print.pdf')
    return folder


@pytest.fixture(scope='session')
def reviewed_once(started_once, tmp_path_factory):
    folder = tmp_path_factory.mktemp('reviewed')
    shutil.copytree(started_once, folder, dirs_exist_ok=True)
    put_text(folder)
    accept_all(folder)
    engine(folder, 'review', 'print')
    return folder


@pytest.fixture
def started(started_once, tmp_path):
    shutil.copytree(started_once, tmp_path, dirs_exist_ok=True)
    return tmp_path


@pytest.fixture
def reviewed(reviewed_once, tmp_path):
    shutil.copytree(reviewed_once, tmp_path, dirs_exist_ok=True)
    return tmp_path


def sheet(folder, book='print'):
    return folder / 'books' / book / 'output' / f'{book}-review.xlsx'


def cells(ws, title):
    """{head: column} and the first row under the head row"""
    for row in ws.iter_rows():
        if any(c.value == title for c in row):
            return {c.value: c.column for c in row if c.value}, row[0].row + 1
    raise AssertionError(title)


# ---------------------------------------------------------------- reading
def test_start_from_pdf(started):
    book = started / 'books' / 'print'
    assert (book / 'images' / 'p001.png').exists() and (book / 'ocr' / 'p001_second.txt').exists()
    assert (book / 'notes.md').exists()


def test_start_again_goes_on(started):
    assert 'was started before' in engine(started, 'start', EXAMPLE / 'scan' / 'print.pdf')


def test_start_refuses_other_files(tmp_path):
    (tmp_path / 'a.docx').write_text('x')
    assert 'No PDF and no pictures' in engine(tmp_path, 'start', tmp_path / 'a.docx', fails=True)


@pytest.fixture
def pictures(tmp_path):
    from core import scan

    out = []
    for k in (1, 2):
        im = scan.pdf_picture(str(EXAMPLE / 'scan' / 'print.pdf'), k)
        if k == 2:  # a very small picture, in which the dots of the letters are lost
            im = im.resize((im.size[0] // 8, im.size[1] // 8), Image.BILINEAR)
        out.append(tmp_path / f'page {k}.png')
        im.save(out[-1])
    return out


def test_poor_page_is_noticed(tmp_path, pictures):
    said = engine(tmp_path, 'start', *pictures)
    book = next((tmp_path / 'books').iterdir())
    rows = {r['page']: r for r in csv.DictReader(open(book / 'checks' / 'pages.csv', encoding='utf-8-sig'))}
    assert rows['1']['quality'] == 'good' and rows['2']['quality'] == 'poor'
    assert 'clearer scan' in said and (book / 'images' / 'p002-part3.png').exists()


def test_better_picture_takes_its_place(tmp_path, pictures):
    from core import scan

    engine(tmp_path, 'start', *pictures)
    better = tmp_path / 'better.png'
    scan.pdf_picture(str(EXAMPLE / 'scan' / 'print.pdf'), 2).save(better)
    name = next((tmp_path / 'books').iterdir()).name
    assert 'hard to read' not in engine(tmp_path, 'add', name, f'2={better}')


def test_zip_of_pictures(tmp_path, pictures):
    with zipfile.ZipFile(tmp_path / 'pages.zip', 'w') as z:
        for f in pictures:
            z.write(f, f.name)
    assert 'It has 2 pictures' in engine(tmp_path, 'start', tmp_path / 'pages.zip')


# ---------------------------------------------------------------- checks
@pytest.mark.parametrize(
    'old, new, point',
    [
        ('accepts only what is good', 'accepts what is good', '08'),  # an "only" is lost
        ('Actions are only by intentions', 'Actions are only by intentions — truly', '16'),  # a long dash
    ],
)
def test_planted_mistakes_are_found(started, old, new, point):
    put_text(started)
    before = {k[:2] for k in keys(engine(started, 'check', 'print'))}

    def spoil(t):
        assert old in t
        return t.replace(old, new, 1)

    put_text(started, change=spoil)
    after = [k[:2] for k in keys(engine(started, 'check', 'print'))]
    assert point in after and point not in before


def test_text_is_written_as_it_was_read():
    from core.book import read_file

    for f in (EXAMPLE / 'text').glob('*.txt'):
        c = read_file(str(f))
        again = (f'#header: {c.header}\n\n' if c.header else '') + '\n\n'.join(b.text() for b in c.blocks) + '\n'
        lines = lambda t: [x.rstrip() for x in t.split('\n') if x.strip() and not re.match(r'#(?!header:)', x)]
        assert lines(again) == lines(f.read_text(encoding='utf-8'))


# ---------------------------------------------------------------- the Excel, and back into the text
def test_excel_has_two_parts(reviewed):
    wb = load_workbook(sheet(reviewed))
    assert [s.title for s in wb if s.sheet_state == 'visible'] == ['Review decisions', 'Glossary']
    assert wb['Review decisions'].protection.sheet


def test_answers_change_the_text_in_another_place(reviewed, tmp_path_factory):
    wb = load_workbook(sheet(reviewed), rich_text=True)
    ws = wb['Review decisions']
    head, first = cells(ws, 'Your choice')
    choices = {r[1]: r for r in wb['engine'].iter_rows(values_only=True) if r[0] == 'choice'}
    picked = None
    for r in range(first, ws.max_row + 1):
        no = ws.cell(r, 1).value
        if isinstance(no, int) and len(choices[no]) > 6 and not picked:
            picked = choices[no][5]  # the second suggestion
            ws.cell(r, head['Your choice']).value = picked
            ws.cell(r, head['Name']).value = 'Omar'
    gl = wb['Glossary']
    ghead, gfirst = cells(gl, 'Change it to')
    gl.cell(gfirst, ghead['Change it to']).value = 'a quite different word'
    wb.save(reviewed / 'filled.xlsx')

    empty = tmp_path_factory.mktemp('another')  # nothing is here but the Excel
    said = engine(empty, 'answer', reviewed / 'filled.xlsx')
    assert picked in said and '(Omar)' in said and 'a quite different word' in said
    text = ''.join(f.read_text(encoding='utf-8') for f in (empty / 'books' / 'print' / 'text').glob('*.txt'))
    assert picked in text
    assert 'have not changed since' in engine(empty, 'done', 'print')
    assert 'a quite different word' in (empty / 'books' / 'print' / 'glossary.csv').read_text(encoding='utf-8-sig')


def test_empty_sheet_keeps_everything_and_finishes(reviewed, tmp_path_factory):
    empty = tmp_path_factory.mktemp('another')
    said = engine(empty, 'answer', sheet(reviewed))
    out = empty / 'books' / 'print' / 'output'
    assert 'the book is finished' in said and (out / 'print.pdf').exists() and (out / 'print.docx').exists()
    assert not (out / 'print-working.pdf').exists()


def test_two_people_who_differ_leave_it_open(reviewed):
    for name, answer in (('a', 'one wording'), ('b', 'another wording')):
        wb = load_workbook(sheet(reviewed), rich_text=True)
        ws = wb['Review decisions']
        head, first = cells(ws, 'Your choice')
        r = next(r for r in range(first, ws.max_row) if isinstance(ws.cell(r, 1).value, int))
        ws.cell(r, head['Your choice']).value = answer
        ws.cell(r, head['Name']).value = name
        wb.save(reviewed / f'{name}.xlsx')
    said = engine(reviewed, 'answer', 'a.xlsx', 'b.xlsx')
    assert 'still open' in said and 'one wording' in said and 'another wording' in said


def test_other_files_are_refused(tmp_path):
    from openpyxl import Workbook

    Workbook().save(tmp_path / 'x.xlsx')
    assert 'not a sheet of this pipeline' in engine(tmp_path, 'answer', 'x.xlsx', fails=True)


# ---------------------------------------------------------------- words that cannot be read
def hard(text):
    """the example, with one word that the scan does not show clearly"""
    word = 'بِالنِّيَّاتِ'
    assert word in text
    return text.replace(word, f'⟦{word}⟧', 1)


QUESTION = (
    '? R | ⟦بالنيات⟧ | used: by intentions | or: by the intention | '
    'ask: The last word is not clear. Is it “intentions” or “intention”?'
)


def test_unclear_word_needs_a_question(started):
    put_text(started, change=hard)
    assert 'no level R question' in engine(started, 'check', 'print')


def test_unclear_word_goes_through_the_excel(started):
    def change(t):
        t = hard(t)
        first = t.index('\n? ', t.index('⟦'))  # the question stands before the others of this passage
        return t[:first] + '\n' + QUESTION + t[first:]

    put_text(started, change=change)
    accept_all(started)
    assert 'hard to read' in engine(started, 'review', 'print')
    wb = load_workbook(sheet(started))
    assert len(wb['Review decisions']._images) == 1  # the picture of the printed line
    no = next(r[1] for r in wb['engine'].iter_rows(values_only=True) if r[0] == 'choice' and r[4] == 'by intentions')
    said = engine(started, 'answer', 'print', f'{no}=1', 'rest')
    text = ''.join(f.read_text(encoding='utf-8') for f in (started / 'books' / 'print' / 'text').glob('*.txt'))
    arabic = [x for x in text.split('\n') if x.startswith('ar:')]
    assert not any('⟦' in x for x in arabic)  # the marks are gone
    assert 'the book is finished' in said


def test_a_gap_shows_its_sentence_and_its_picture(started):
    def change(t):
        for a, b in (
            ('وَغُذِيَ بِالْحَرَامِ', 'وَغُذِيَ ⟦…⟧'),
            ('has been nourished with the unlawful', 'has been nourished with […]'),
            ('? A | فأنى', '? R | وغذي ⟦…⟧ | used: nourished with […] | ask: What stands in the print?\n? A | فأنى'),
        ):
            assert t.count(a) == 1
            t = t.replace(a, b)
        return t

    put_text(started, change=change)
    accept_all(started)
    engine(started, 'review', 'print')
    ws = load_workbook(sheet(started), rich_text=True)['Review decisions']
    head, first = cells(ws, 'Your choice')
    r = next(r for r in range(first, ws.max_row) if isinstance(ws.cell(r, 1).value, int))
    assert 'فَأَنَّى' in str(ws.cell(r, head['Arabic']).value) and len(ws._images) == 1
    another = started / 'another'
    another.mkdir()
    said = engine(another, 'answer', sheet(started))  # nobody could read it either: the gap stays, and is named
    assert 'the book is finished' in said and 'words that nobody could read' in said
    said = engine(started, 'answer', 'print', '1=بالحرام', 'rest')
    assert 'The page says: بالحرام' in said and '1 answer needs work' in said


@pytest.mark.parametrize(
    'typed, meant',
    [
        ('2', '2'),
        ('no. 2', '2'),
        ('Option 2', '2'),
        ('ok', '1'),
        ('Yes.', '1'),
        ('Not sure', '?'),
        ('I don’t know', '?'),
    ]
    + [
        ('no', '?'),
        ('"his" clothing', '1'),
        ('His dwelling.', '2'),
        ('his garment', 'his garment'),
        ('ملبسه', 'ملبسه'),
    ],
)
def test_everyday_answers_are_understood(typed, meant):
    from core.decisions import understand

    assert understand(typed, ['“his” clothing', 'his dwelling']) == meant


def test_clearer_picture_of_a_translated_page(started, tmp_path):
    from core import scan

    put_text(started)
    better = tmp_path / 'clear.png'
    scan.pdf_picture(str(EXAMPLE / 'scan' / 'print.pdf'), 2).save(better)
    said = engine(started, 'add', 'print', f'2={better}')
    assert 'compare it word by word' in said and '01-two-hadiths.txt line' in said
    assert 'There is no page 9' in engine(started, 'add', 'print', f'9={better}', fails=True)
