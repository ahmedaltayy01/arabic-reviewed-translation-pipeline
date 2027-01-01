"""Runs the whole pipeline on the small example, as an AI in a chat would. Start with: python -m pytest tests

Needs Tesseract, Poppler, and the packages pillow, numpy, opencv-python-headless, openpyxl, python-docx, weasyprint."""

import csv
import datetime
import json
import os
import itertools
import re
import shutil
import subprocess
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from openpyxl import load_workbook
from PIL import Image

SKILL = Path(__file__).resolve().parent.parent / 'skills' / 'arabic-reviewed-translation'
EXAMPLE = SKILL / 'example'
sys.path.insert(0, str(SKILL))
os.environ['SHAMELA_ADDRESS'] = 'http://127.0.0.1:9'  # nothing answers there, so that no test asks the real library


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
        ('Muslim reported it.', 'And Muslim reported it. And verily it is sound.', '21'),  # the build of the Arabic
        ('Muslim reported it.', 'As for Muslim, then he reported it.', '21'),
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


# ---------------------------------------------------------------- long titles
LONG = (
    'فَصْلٌ فِي بَيَانِ أَنَّ مَا يَجْرِي عَلَى الْعَبْدِ مِنَ الْبَلَاءِ وَالْمِحَنِ وَالْمَصَائِبِ لَا يُنَافِي كَمَالَ التَّوَكُّلِ وَالرِّضَا بِقَضَاءِ اللَّهِ وَقَدَرِهِ',
    'Section Showing That What Befalls the Servant of Trials, Tribulations and Calamities Does Not Contradict the '
    'Perfection of Reliance and Contentment with the Decree of Allah',
)


@pytest.fixture
def long_titles(started):
    to = put_text(started)
    settings = (to / 'book.toml').read_text(encoding='utf-8')
    for key, value in ('ar_1', f'"{LONG[0]}"'), ('en', f'"{LONG[1]}"'), ('en_lines', f'["{LONG[1]}"]'):
        settings = re.sub(rf'(?m)^{key} = .*$', lambda _, k=key, v=value: f'{k} = {v}', settings)
    (to / 'book.toml').write_text(settings, encoding='utf-8')
    kinds = '\n\n'.join(
        f'[{k} p1]\nar: {LONG[0]}\nen: {LONG[1]}\n\n[body p1]\nar: كلام\nen: Text.' for k in ('section', 'item')
    )
    text = f'#header: {LONG[1]}\n\n[chapter p1]\nar: {LONG[0]}\nen: {LONG[1]}\n\n{kinds}\n'
    (to / 'text' / '00-long.txt').write_text(text, encoding='utf-8')
    return to


def test_long_titles_stay_inside_the_artwork(long_titles):
    from core.arabic import Quran, surah_names
    from core.book import Book
    from core.fit import Fit
    from core.pdf import Pdf
    from core.word import Word

    b = Book(str(long_titles))
    fit = Fit(b)
    assert all(('Sch', w) in fit.known for w in LONG[0].split()), 'the words were not measured'
    size, lines, width = fit.choose('Sch', LONG[0], 96, (27, 24, 21, 18))
    assert size < 27 and width <= 96
    head = fit.short('Gen', LONG[1], 9.5, 103)
    assert head.endswith(' ...') and fit.lines('Gen', head, 103 / 9.5)[0] == 1
    assert fit.short('Gen', 'Patience', 9.5, 103) == 'Patience'

    Pdf(b, Quran(), surah_names()).build(str(long_titles / 'long.pdf'))
    Word(b, Quran(), surah_names(), '').build(str(long_titles / 'long.docx'))
    xml = subprocess.run(
        ['pdftotext', '-bbox', str(long_titles / 'long.pdf'), '-'], capture_output=True, text=True
    ).stdout
    pages = re.split('<page ', xml)[1:]
    for page in pages:
        wide, high = map(float, re.match(r'width="([\d.]+)" height="([\d.]+)"', page).groups())
        words = re.findall(r'xMin="([\d.-]+)" yMin="([\d.-]+)" xMax="([\d.-]+)" yMax="([\d.-]+)">([^<]*)<', page)
        assert all(20 < float(a) and float(z) < wide - 20 for a, _, z, _, w in words if w.strip()), page[:300]


def test_vowel_signs_never_touch_the_next_line(long_titles):
    from core.book import Book
    from core.fit import MM, Fit

    fit = Fit(Book(str(long_titles)))
    title = fit.arabic(LONG[0], 96, (24, 22, 20, 18))
    assert len(title.rows) > 1 and ' '.join(title.rows) == LONG[0]
    assert all(x in fit.inks for x in title.rows), 'the ink was not measured'
    for above, below in zip(title.rows, title.rows[1:]):
        assert title.lead >= fit.apart(above, title.size, below, title.size, 0.1)
    # a sign deep under one line and one high over the next need more room than plain letters
    deep, high, plain = 'فِي هَدْيِهِ', 'الْأَمْرُ أَنَّهُ', 'سمر'
    assert fit.apart(deep, 20, high, 20) > fit.apart(plain, 20, plain, 20) + 0.5 * 20 * MM


def test_the_artwork_grows_with_the_title(long_titles):
    from xml.etree import ElementTree

    from core import ornament as O
    from core.arabic import Quran, surah_names
    from core.book import Book
    from core.word import Word

    drawings = [O.frame('#2a6b5a', h, h / 2) for h in (20, 47.5, 110)] + [O.plate('#2a6b5a', h) for h in (12, 40)]
    heights = [float(ElementTree.fromstring(x).get('height')[:-2]) for x in drawings]
    assert heights[:3] == pytest.approx([h + 2 * O.BAND + O.CREST + O.DROP for h in (20, 47.5, 110)])
    for name in ('crest', 'drop', 'rule', 'tile', 'box', 'side', 'mark', 'end', 'band', 'headpiece'):
        ElementTree.fromstring(getattr(O, name)('#2a6b5a'))

    b = Book(str(long_titles))
    word = Word(b, Quran(), surah_names(), '')
    word.build(str(long_titles / 'art.docx'))
    tall = lambda x: float(ElementTree.fromstring(x['art']).get('height')[:-2])
    assert max(map(tall, word.set.values())) > min(map(tall, word.set.values())) + 20
    with zipfile.ZipFile(long_titles / 'art.docx') as z:
        xml = z.read('word/document.xml').decode()
    assert xml.count('behindDoc="1"') == len(word.set) + 1  # and the front page


# ---------------------------------------------------------------- Shamela, with a small imitation of it on this computer
class Library(BaseHTTPRequestHandler):
    """answers like the public service. It is busy the first time, as the real one sometimes is"""

    pages = {
        (1, 10): (
            'صحيح البخاري',
            'البخاري',
            '١/ ٦',
            'قال إنما الأعمال بالنيات وإنما لكل امرئ ما نوى فمن كانت هجرته إلى دنيا يصيبها أو إلى امرأة ينكحها فهجرته إلى ما هاجر إليه',
        ),
        (2, 20): (
            'صحيح مسلم',
            'مسلم',
            '٢/ ٧٠٣',
            'إن الله طيب لا يقبل إلا طيبا وإن الله أمر المؤمنين بما أمر به المرسلين فقال وقال ثم ذكر الرجل يطيل السفر أشعث أغبر يمد يديه إلى السماء يا رب يا رب ومطعمه حرام ومشربه حرام ومسكنه حرام وغذي بالحرام فأنى يستجاب لذلك',
        ),
    }
    busy = 1

    def log_message(self, *args):
        pass

    def do_POST(self):
        ask = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if 'id' not in ask:
            self.send_response(202)
            self.end_headers()
            return
        result = {'serverInfo': {'name': 'imitation'}}
        if ask['method'] == 'tools/call':
            if Library.busy:
                Library.busy -= 1
                text = {'error': 'busy', 'details': {'retry_after_seconds': 1}}
            else:
                text = {
                    'evidence': {
                        'sources': [
                            {'book_id': b, 'page_id': p, 'title': t, 'author': a, 'text': words}
                            | {'citation': {'markdown': f'[{t} ({place})](https://shamela.ws/book/{b}/{p})'}}
                            for (b, p), (t, a, place, words) in Library.pages.items()
                        ]
                    }
                }
            result = {'content': [{'type': 'text', 'text': json.dumps(text)}], 'isError': 'error' in text}
        body = json.dumps({'jsonrpc': '2.0', 'id': ask['id'], 'result': result}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def library(monkeypatch):
    server = ThreadingHTTPServer(('127.0.0.1', 0), Library)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv('SHAMELA_ADDRESS', f'http://127.0.0.1:{server.server_port}')
    Library.busy = 1
    yield
    server.shutdown()


def test_quotations_are_looked_up(started, library):
    put_text(started)
    said = engine(started, 'check', 'print')
    assert 'https://shamela.ws/book/2/20' in said and 'صحيح مسلم (2/703)' in said
    assert 'وَمَلْبَسُهُ' in said and 'ومسكنه' in said  # the one word that differs
    accept_all(started)
    engine(started, 'review', 'print')
    ws = load_workbook(sheet(started))['Review decisions']
    links = [c.hyperlink.target for row in ws.iter_rows() for c in row if c.hyperlink]
    assert 'https://shamela.ws/book/1/10' in links and 'https://shamela.ws/book/2/20' in links
    assert 'print-quotations.xlsx' in engine(started, 'quotes', 'print')


def test_words_can_be_looked_up(tmp_path, library):
    said = engine(tmp_path, 'find', 'فأنى يستجاب لذلك')
    assert 'صحيح مسلم, مسلم (2/703)  https://shamela.ws/book/2/20' in said and 'word for word' in said
    assert 'Give Arabic words' in engine(tmp_path, 'find', 'mercy', fails=True)


def test_without_shamela_the_ai_is_told(started):
    put_text(started)
    said = engine(started, 'check', 'print')
    assert 'Shamela cannot be reached from here' in said
    assert 'shamela_find' in engine(started, 'find', 'فأنى يستجاب لذلك')


def test_the_start_asks_for_shamela_only_if_it_is_missing(tmp_path, library):
    link = 'https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=Shamela'
    said = engine(tmp_path, 'start', EXAMPLE / 'scan' / 'print.pdf')
    assert 'Shamela is connected' in said and link not in said
    os.environ['SHAMELA_ADDRESS'] = 'http://127.0.0.1:9'  # the fixture puts the old value back
    (tmp_path / 'other').mkdir()
    said = engine(tmp_path / 'other', 'start', EXAMPLE / 'scan' / 'print.pdf')
    assert 'SHAMELA IS NOT CONNECTED' in said and link in said


def test_the_connector_can_do_the_looking_up(started):
    put_text(started)
    engine(started, 'check', 'print')
    said = engine(started, 'lookups', 'print')
    (first, second) = re.findall(r'(?m)^  ([0-9a-f]{12})  page', said)
    assert 'إنما الأعمال بالنيات وإنما لكل امرئ' in said
    page = 'https://shamela.ws/book/2/20'
    words = Library.pages[(2, 20)][3]
    assert '1 left' in engine(started, 'found', 'print', second, 'صحيح مسلم', '2/703', page, words)
    assert 'last one' in engine(started, 'found', 'print', first, 'none')
    assert 'no quotation' in engine(started, 'found', 'print', 'f' * 12, 'none', fails=True)
    assert 'It has to be' in engine(
        started, 'found', 'print', first, 'a', '1/1', 'https://other.example', 'ب', fails=True
    )
    said = engine(started, 'check', 'print')
    assert 'صحيح مسلم (2/703)' in said and 'ومسكنه' in said and 'not found in Shamela' in said
    assert 'cannot be reached' not in said
    assert 'Every quotation is looked up' in engine(started, 'lookups', 'print')


@pytest.mark.parametrize(
    'ours, theirs, same',
    [
        ('قال الله تعالى فيه', 'قال الله فيه كلاما', True),  # words of praise
        ('جهاد أولياءهم حق', 'جهاد أولياؤهم حق', True),  # only the seat of the hamza
        ('السنة وحي يتلى عندنا', 'السنة وحي لا يتلى عندنا', False),  # a small word that turns the meaning
        ('من أعيان المكلفين بعد أن', 'من أعيان المتكلمين بعد أن', False),
    ],
)
def test_only_real_differences_are_named(ours, theirs, same):
    from core.shamela import compare, tokens

    assert (compare(tokens(ours), theirs)[1] == []) == same


# ---------------------------------------------------------------- things that went wrong once
def answer_first(folder, answer):
    """fills in the first question and uses the sheet in another place"""
    wb = load_workbook(sheet(folder), rich_text=True)
    ws = wb['Review decisions']
    head, first = cells(ws, 'Your choice')
    r = next(r for r in range(first, ws.max_row) if isinstance(ws.cell(r, 1).value, int))
    ws.cell(r, head['Your choice']).value = answer
    wb.save(folder / 'filled.xlsx')
    other = folder / 'other'
    other.mkdir()
    return other, engine(other, 'answer', folder / 'filled.xlsx')


def test_a_bar_in_an_answer_does_not_break_the_book(reviewed):
    other, said = answer_first(reviewed, 'either | or')
    assert 'either / or' in said
    engine(other, 'check', 'print')


def test_a_remark_does_not_end_up_in_the_book_unseen(reviewed):
    _, said = answer_first(reviewed, 'use mercy everywhere')
    assert 'If they are a remark or an instruction, put the old words back' in said


def test_a_date_made_by_excel_stays_open(reviewed):
    _, said = answer_first(reviewed, datetime.date(2026, 2, 1))
    assert 'still open' in said and 'Excel made a date' in said


def test_a_damaged_sheet_is_explained(reviewed):
    wb = load_workbook(sheet(reviewed))
    wb['book'].delete_rows(1, 1)
    wb.save(reviewed / 'damaged.xlsx')
    (reviewed / 'other').mkdir()
    assert 'is damaged' in engine(reviewed / 'other', 'answer', reviewed / 'damaged.xlsx', fails=True)


@pytest.mark.parametrize(
    'old, new, said',
    [('23:51|', '23:999|', 'there is no verse 23:999'), ('23:51|', 'x|', 'the number of the verse has to stand as')]
    + [('[body p2]', '[body p99]', 'there is no page 99')],
)
def test_slips_in_the_text_file_are_named(started, old, new, said):
    put_text(started, change=lambda t: t.replace(old, new, 1))
    assert said in engine(started, 'check', 'print')


def test_two_books_with_the_same_short_name_are_kept_apart(reviewed):
    settings = reviewed / 'books' / 'print' / 'book.toml'
    settings.write_text(settings.read_text(encoding='utf-8').replace('en = "', 'en = "Another ', 1), encoding='utf-8')
    said = engine(reviewed, 'answer', sheet(reviewed), '--unfinished')
    assert (reviewed / 'books' / 'print-2').exists() and 'print-2' in said


# ---------------------------------------------------------------- version 1.6: faults found in an audit
def fill(source, to, name, answers):
    """a copy of the sheet in which one person answered some questions: {number: answer}"""
    wb = load_workbook(source, rich_text=True)
    ws = wb['Review decisions']
    head, first = cells(ws, 'Your choice')
    for r in range(first, ws.max_row + 1):
        no = ws.cell(r, 1).value
        if isinstance(no, int) and no in answers:
            ws.cell(r, head['Your choice']).value = answers[no]
            ws.cell(r, head['Name']).value = name
    wb.save(to)
    return to


def options(folder):
    """{number of a question: its suggestions} for the questions that have more than one"""
    rows = load_workbook(sheet(folder))['engine'].iter_rows(values_only=True)
    return {r[1]: list(r[4 : 4 + r[3]]) for r in rows if r[0] == 'choice' and r[3] > 1}


def all_text(folder, book='print'):
    return ''.join(f.read_text(encoding='utf-8') for f in sorted((folder / 'books' / book / 'text').glob('*.txt')))


def with_footnotes(t):
    """footnote 1 on page 1 and footnote 1 again on page 2, as a printed book numbers them"""
    t = t.replace('en: From the Commander of the Believers,', 'en: From the Commander of the Believers{{fn:1}},', 1)
    t = t.replace('en: From Abū Hurayrah,', 'en: From Abū Hurayrah{{fn:1}},', 1)
    at = t.index('[chapter p2]')
    one = '[footnote p1]\nid: 1\nar: حاشية الصفحة الأولى\nen: NOTEONE of the first page.\n\n'
    return t[:at] + one + t[at:] + '\n[footnote p2]\nid: 1\nar: حاشية الصفحة الثانية\nen: NOTETWO of the second page.\n'


def test_footnotes_begin_again_on_every_page(started):
    book = put_text(started, change=with_footnotes)
    assert 'footnote' not in engine(started, 'check', 'print')
    engine(started, 'build', 'print')
    pdf = subprocess.run(['pdftotext', book / 'output' / 'print.pdf', '-'], capture_output=True, text=True).stdout
    assert pdf.index('Commander') < pdf.index('NOTEONE') < pdf.index('Hurayrah') < pdf.index('NOTETWO')
    notes = zipfile.ZipFile(book / 'output' / 'print.docx').read('word/footnotes.xml').decode()
    assert notes.index('NOTEONE') < notes.index('NOTETWO')


def test_a_footnote_without_its_mark_is_named(started):
    put_text(started, change=lambda t: with_footnotes(t).replace('Abū Hurayrah{{fn:1}}', 'Abū Hurayrah', 1))
    assert 'footnote 1 of page 2 has no mark in the text' in engine(started, 'check', 'print')
    put_text(started, change=lambda t: with_footnotes(t).replace('[footnote p2]\nid: 1', '[body p2]', 1))
    assert 'no footnote with id 1 is left for it' in engine(started, 'check', 'print')


def test_an_empty_cell_is_no_vote(reviewed):
    (one, first), (two, second) = list(options(reviewed).items())[:2]
    fill(sheet(reviewed), reviewed / 'omar.xlsx', 'Omar', {one: first[1]})
    fill(sheet(reviewed), reviewed / 'yusuf.xlsx', 'Yusuf', {two: second[1]})
    said = engine(reviewed, 'answer', 'omar.xlsx', 'yusuf.xlsx')
    assert 'still open' not in said and '(Omar)' in said and '(Yusuf)' in said
    assert first[1] in all_text(reviewed) and second[1] in all_text(reviewed)


def test_people_who_really_differ_still_leave_it_open(reviewed):
    no, shown = next(iter(options(reviewed).items()))
    fill(sheet(reviewed), reviewed / 'omar.xlsx', 'Omar', {no: shown[1]})
    fill(sheet(reviewed), reviewed / 'yusuf.xlsx', 'Yusuf', {no: shown[0]})  # he picked the first suggestion himself
    assert f'still open: No. {no}' in engine(reviewed, 'answer', 'omar.xlsx', 'yusuf.xlsx')


def test_a_later_answer_that_differs_is_reported(reviewed):
    no, shown = next((k, v) for k, v in options(reviewed).items() if len(v) > 2)
    fill(sheet(reviewed), reviewed / 'omar.xlsx', 'Omar', {no: shown[1]})
    fill(sheet(reviewed), reviewed / 'yusuf.xlsx', 'Yusuf', {no: shown[2]})
    fill(sheet(reviewed), reviewed / 'bilal.xlsx', 'Bilal', {no: shown[1]})
    engine(reviewed, 'answer', 'omar.xlsx')
    said = engine(reviewed, 'answer', 'yusuf.xlsx')
    assert f'No. {no} was settled' in said and 'by Omar' in said and f'Yusuf: “{shown[2]}”' in said
    assert shown[1] in all_text(reviewed)  # the text stays as it was decided first
    assert 'was settled' not in engine(reviewed, 'answer', 'bilal.xlsx')  # the same answer again is no news


def test_an_answer_survives_a_repair_of_the_arabic(reviewed):
    no, shown = next(iter(options(reviewed).items()))
    fill(sheet(reviewed), reviewed / 'old.xlsx', 'Omar', {no: shown[1]})
    file = next((reviewed / 'books' / 'print' / 'text').glob('*.txt'))
    text = file.read_text(encoding='utf-8')
    block = next(b for b in text.split('\n\n') if f'used: {shown[0]}' in b)
    arabic = next(line for line in block.split('\n') if line.startswith('ar: '))
    file.write_text(text.replace(arabic, arabic + ' وكلمة', 1), encoding='utf-8')  # a word was added to the Arabic
    said = engine(reviewed, 'answer', 'old.xlsx')
    assert '(Omar)' in said and f'en: ' in all_text(reviewed) and shown[1] in all_text(reviewed)


def test_an_answer_that_fits_nowhere_is_not_lost_in_silence(reviewed):
    no, shown = next(iter(options(reviewed).items()))
    fill(sheet(reviewed), reviewed / 'old.xlsx', 'Omar', {no: shown[1]})
    file = next((reviewed / 'books' / 'print' / 'text').glob('*.txt'))
    text = file.read_text(encoding='utf-8')
    assert shown[0] in text
    file.write_text(text.replace(shown[0], shown[0].upper()), encoding='utf-8')  # the English of the question changed
    said = engine(reviewed, 'answer', 'old.xlsx')
    assert 'An answer was not used' in said and f'Omar: “{shown[1]}”' in said


def test_a_page_that_only_continues_a_passage(started):
    def one_passage_over_two_pages(t):
        t = re.sub(r' p2\]', ' p1]', t)
        return t.replace('[body p1]', '[body p1-2]', 1)

    put_text(started, change=lambda t: re.sub(r' p2\]', ' p1]', t))
    assert 'translated up to page 1,' in engine(started, 'status', 'print')
    put_text(started, change=one_passage_over_two_pages)
    assert 'translated up to page 2,' in engine(started, 'status', 'print')
    assert 'pages 1 to 2 of 2' in engine(started, 'check', 'print')


def test_the_pages_of_a_passage_are_written_back():
    from core.book import Block

    assert Block('body', 12, {'ar': 'ا', 'en': 'a'}, [], '', 1, 13).text().startswith('[body p12-13]')
    assert list(Block('body', 12, {}, [], '', 1, 14).pages) == [12, 13, 14]
    assert Block('body', 12, {}, [], '', 1).text().startswith('[body p12]')


def test_the_finished_word_file_has_no_working_glossary(reviewed, tmp_path_factory):
    empty = tmp_path_factory.mktemp('finished')
    engine(empty, 'answer', sheet(reviewed))
    xml = zipfile.ZipFile(empty / 'books' / 'print' / 'output' / 'print.docx').read('word/document.xml').decode()
    assert 'Working Glossary' not in xml and 'The First Hadith' in xml


def test_small_faults():
    from core.book import Flag, form_of

    f = Flag.parse('? A | كلمة | used: word | ask: Which one? | why: the dictionary has both | see 3/15')
    assert f.why == 'the dictionary has both / see 3/15' and f.ask == 'Which one?'
    with pytest.raises(ValueError):
        Flag.parse('? A | كلمة | used: word | something else')
    two = re.compile(form_of({'ar': 'السلف / السلفي', 'forms': ''}))
    assert two.search('قال السلف') and two.search('هذا السلفي') and not two.search('الخلف')
    assert form_of({'ar': 'x', 'forms': 'abc'}) == 'abc'


def test_an_answer_in_the_chat_needs_its_sign(reviewed):
    assert 'was not understood: 12' in engine(reviewed, 'answer', 'print', '12', fails=True)


# ---------------------------------------------------------------- version 1.7: the front page, and English that reads as English
def test_both_files_open_with_the_same_front_page(reviewed):
    out = reviewed / 'books' / 'print' / 'output'
    first = subprocess.run(['pdftotext', '-f', '1', '-l', '1', out / 'print-working.pdf', '-'], capture_output=True, text=True).stdout
    assert 'Two Hadiths from the Forty' in first and 'al-Nawawī' in first  # the name can be found and copied
    engine(reviewed, 'build', 'print')
    with zipfile.ZipFile(out / 'print.docx') as z:
        xml = z.read('word/document.xml').decode()
        assert any(n.startswith('word/media/') and n.endswith(('.jpg', '.jpeg')) for n in z.namelist())
    assert 'relativeFrom="page"' in xml and 'Two Hadiths from the Forty' in xml
    # the basmala opens both of them, on the page behind the front page
    from core.pdf import BASMALA

    second = subprocess.run(['pdftotext', '-f', '2', '-l', '2', out / 'print.pdf', '-'], capture_output=True, text=True).stdout
    assert 'ٱلرَّحِيمِ' in BASMALA and BASMALA in xml and 'A small example' in second and second.index('ر') < second.index('A small example')


def test_without_outlines_the_plain_title_page_is_used(started, monkeypatch):
    from core import cover
    from core.arabic import Quran, surah_names
    from core.book import Book
    from core.pdf import Pdf

    pdf = Pdf(Book(str(put_text(started))), Quran(), surah_names())
    assert 'class="cover"' in pdf.title_page()

    def no_library(*_):
        raise OSError('the HarfBuzz library was not found')

    monkeypatch.setattr(cover, 'front_page', no_library)
    plain = pdf.title_page()
    assert 'class="cover"' not in plain and 'class="band"' in plain


def test_plain_english_is_counted(started):
    from core import audit
    from core.arabic import Quran
    from core.book import Book

    def point(change):
        b = Book(str(put_text(started, change=change)))
        return next(p for p in audit.run(b, Quran(), tracing=False) if p.id == '21')

    clean = point(lambda t: t)
    assert not clean.finds and clean.value == 0
    stiff = point(lambda t: t.replace('en: Muslim reported it.', 'en: Indeed Muslim reported it. Indeed it is upon the reader to know that.'))
    said = ' '.join(what for _, what, _ in stiff.finds)
    assert '“it is upon … to”' in said and '2 sentences begin with “Indeed”' in said and stiff.value > 0
    # a verse or a hadith may open as its Arabic opens
    hadith = point(lambda t: t.replace('en: “Actions are only', 'en: “And indeed actions are only', 1))
    assert not hadith.finds


# ---------------------------------------------------------------- version 1.8: the front page as a binding
FONTS = str(SKILL / 'fonts')
THULUTH = str(SKILL / 'fonts' / 'AMoshrefThulth_400Regular.ttf')
TITLES = (
    'الْإِعْلَامُ بِتَوْضِيحِ نَوَاقِضِ الْإِسْلَامِ', 'كِتَابُ التَّوْحِيدِ', 'الْعَقِيدَةُ الْوَاسِطِيَّةُ', 'رِيَاضُ الصَّالِحِينَ', 'صَحِيحُ الْبُخَارِيِّ',
    'كَشْفُ الشُّبُهَاتِ', 'لُمْعَةُ الِاعْتِقَادِ', 'زَادُ الْمَعَادِ فِي هَدْيِ خَيْرِ الْعِبَادِ', 'تَفْسِيرُ الْقُرْآنِ الْعَظِيمِ', 'سِيَرُ أَعْلَامِ النُّبَلَاءِ',
)


def book(ar_1, ar_2='', en='A Clear Exposition', author='Yaḥyā ibn Sharaf al-Nawawī', author_ar='يَحْيَى بْنِ شَرَفٍ النَّوَوِيِّ', **design):
    return {'title': {'ar_1': ar_1, 'ar_2': ar_2, 'en': en}, 'people': {'author': author, 'author_ar': author_ar}, 'edition': {}, 'design': design}


BOOKS = {
    'one word': book('الْإِعْلَامُ', 'بِتَوْضِيحِ نَوَاقِضِ الْإِسْلَامِ', 'A Clear Exposition of the Nullifiers of Islam'),
    'long': book(LONG[0], 'حَدِيثَانِ لِلتَّجْرِبَةِ', LONG[1]),
    'long author': book(
        'الْأَدَبُ الْمُفْرَدُ', '', 'Explanation of Kitāb al-Tawḥīd', 'Abū ʿAbd Allāh Muḥammad ibn Ismāʿīl ibn Ibrāhīm al-Bukhārī',
        'أَبِي عَبْدِ اللَّهِ مُحَمَّدِ بْنِ إِسْمَاعِيلَ بْنِ إِبْرَاهِيمَ الْبُخَارِيِّ',
    ),
    'no author': book('مَجْمُوعُ الرَّسَائِلِ', 'الْجُزْءُ الْأَوَّلُ', 'A Collection of Short Treatises', '', ''),
    'no Arabic title': book('', '', 'Notes on the Creed of the Early Muslims'),
    'Urdu letters': book('سیرت النبی', 'پہلا حصہ', 'The Life of the Prophet', 'Shiblī Nuʿmānī', 'شبلی نعمانی'),
}


@pytest.mark.parametrize('hand', ['thuluth', 'naskh', 'kufi'])
@pytest.mark.parametrize('name', list(BOOKS))
def test_nothing_on_the_front_page_touches_a_frame(name, hand):
    """it is measured on the finished page: no cell of the lettering lies on the gold or the silver of a frame"""
    import numpy as np

    from core.cover import Front
    from core.khatt import bare

    cfg = {**BOOKS[name], 'design': {'title_hand': hand}}
    front = Front(cfg, 'English translation', FONTS, '', 90)
    flat, raised = front.sheets()
    frames = np.maximum(flat[..., 0], flat[..., 2])
    assert (np.minimum(frames, raised) > 0.5).sum() == 0
    # and every word of the title and of the name is there, in its order
    said = ' '.join(bare(line.text) for line, *_ in front.lettering).replace('تَأْلِيفُ', ' ').split()
    wanted = ' '.join((cfg['title']['ar_1'], cfg['title']['ar_2'], cfg['people']['author_ar'])).split()
    assert said == wanted
    assert raised.max() == 1


def test_the_title_fills_its_field(monkeypatch):
    """a short title is stacked and stretched until its field is full. One that leaves much of it free stands between two
    crests"""
    from core import cover
    from core.khatt import bare

    crests = []
    draw = cover.A.crest
    monkeypatch.setattr(cover.A, 'crest', lambda *a: (crests.append(a), draw(*a)))

    def rows(*title, **design):
        crests.clear()
        front = cover.Front(book(*title, author='', author_ar='', **design), '', FONTS, '', 40)
        front.compose()
        return [bare(line.text) for line, *_ in front.lettering], min(front.free), len(crests), front.lettering

    said, free, drawn, lines = rows('كِتَابُ الْعِلْمِ')
    assert said == ['كِتَابُ', 'الْعِلْمِ'] and free < 8 and drawn == 2
    assert all(line.strokes for line, *_ in lines)
    said, free, drawn, lines = rows('تَحَدِّي أَهْلِ الْإِلْحَادِ', 'وَالطُّغْيَانِ')
    assert said == ['تَحَدِّي', 'أَهْلِ الْإِلْحَادِ', 'وَالطُّغْيَانِ'] and free < 8 and drawn == 2
    assert lines[0][1] == lines[1][1] > 1.3 * lines[2][1]  # the first part is the large one
    said, free, drawn, lines = rows('الشَّرِيعَةُ', title_hand='kufi')
    assert said == ['الشَّرِيعَةُ'] and free > 11 and drawn == 4


def test_rows_end_where_it_reads_well():
    from core.cover import rows_of

    def rows(text, n):
        return rows_of(text.split(), n, lambda w: len(w) + 1)

    assert rows('ʿAbdullāh ibn ʿAbd al-Raḥmān al-Saʿd', 2) == ['ʿAbdullāh', 'ibn ʿAbd al-Raḥmān al-Saʿd']
    assert rows('Aḥmad ibn ʿAbd al-Ḥalīm Ibn Taymiyyah', 2) == ['Aḥmad ibn ʿAbd al-Ḥalīm', 'Ibn Taymiyyah']
    assert rows('The Book of Knowledge', 2) == ['The Book', 'of Knowledge']
    assert rows('سُنَنُ أَبِي دَاوُدَ', 2) == ['سُنَنُ', 'أَبِي دَاوُدَ']
    assert rows('One', 1) == ['One'] and rows('One', 2) is None


@pytest.mark.parametrize(('hand', 'titles'), [('thuluth', (*TITLES, 'سُنَنُ أَبِي دَاوُدَ')), ('naskh', (*TITLES[1:4], 'بُلُوغُ الْمَرَامِ')), ('kufi', (*TITLES[1:4], 'تَحَدِّي أَهْلِ الْإِلْحَادِ'))])
def test_no_vowel_sign_is_lost_on_the_front_page(hand, titles):
    """on the page a row has neighbours and the edge of its field. All its signs have to be there all the same, inside the
    field, each by its own letter, not between the letter and its dots or hamza, and without two strokes that look like
    tanwin"""
    import numpy as np

    from core import khatt
    from core.cover import INNER, UPPER, Front, Room

    for title in titles:
        words = title.split()
        one, two = (' '.join(words[:2]), ' '.join(words[2:])) if len(words) > 2 else (title, '')
        front = Front(book(one, two, author='', author_ar='', title_hand=hand), '', FONTS, '', 40)
        front.compose()
        page = Room([(0, 0), (1, 0), (1, 1)], 0)
        inks = [page.ink(*row) for row in front.lettering]
        for a, b in itertools.combinations(inks, 2):
            assert not (a & b).any(), f'{title}: two rows touch'
        rows = np.nonzero(np.any(inks, axis=(0, 2)))[0] * Room.STEP
        assert INNER + 2 < rows[0] and rows[-1] < UPPER - 2, f'{title}: ink outside the field'
        assert sum(len(line.signs) for line, *_ in front.lettering) == sum(c in khatt.SIGNS for c in title), title
        for line, *_ in front.lettering:
            for p in line.signs:
                mine = [q for q in line.letters if q.at == p.at and q.kind == 'letter']
                own, b = [q.box() for q in mine], p.box()
                assert min(x[0] for x in own) - 0.06 < b[2] and b[0] < max(x[2] for x in own) + 0.06, f'{title}: {p.name} is not by its letter'
                for q, x in zip(mine, own):
                    for edge, _, small in q.islands():
                        t = khatt.limits(edge)
                        if (small or max(x[2] - x[0], x[3] - x[1]) < 0.3) and min(b[2], t[2]) - max(b[0], t[0]) > 0.25 * min(b[2] - b[0], t[2] - t[0]):
                            assert (b[1] + b[3] > t[1] + t[3]) == p.over, f'{title}: {p.name} is between its letter and the dots or the hamza'
            strokes = [p for p in line.signs if line.single(p)]
            for p, q in itertools.combinations(strokes, 2):
                a, b = p.box(), q.box()
                shared = min(a[2], b[2]) - max(a[0], b[0])
                over_each_other = shared > 0.3 * min(a[2] - a[0], b[2] - b[0]) and abs(a[1] + a[3] - b[1] - b[3]) / 2 < 0.28
                assert not (p.over == q.over and over_each_other), f'{title}: {p.name} and {q.name} look like tanwin'


def test_a_title_that_suits_no_sign_still_gives_a_page(monkeypatch):
    """if no arrangement has room for every sign, the page is made all the same, and the search for one has an end"""
    from core.cover import Front

    seat = Front.seat
    monkeypatch.setattr(Front, 'seat', staticmethod(lambda rows, room: (seat(rows, room)[0], False)))
    front = Front(book('كِتَابُ الْعِلْمِ', author='', author_ar=''), '', FONTS, '', 40)
    front.compose()
    assert len(front.lettering) in (1, 2) and front.tries < 170


def test_a_stroke_is_drawn_out_in_its_middle():
    """its two ends stay as they are in the font, so that they meet the letters without a step"""
    import numpy as np

    from core import khatt

    line = khatt.Line(THULUTH, 'الْإِلْحَادِ', want=3.2)
    (stroke, long), = line.strokes
    edge = khatt.outline(THULUTH, stroke.name)[0][0]
    drawn = stroke.drawn(edge)
    assert stroke.wide > 1.5 and len(drawn) > len(edge)
    assert abs(np.ptp(drawn[:, 0]) - np.ptp(edge[:, 0]) - long * (stroke.wide - 1)) < 0.01
    for end, sign in ((edge[:, 0].min(), 1), (edge[:, 0].max(), -1)):
        there = drawn[:, 0].min() if sign == 1 else drawn[:, 0].max()
        natural = {round(float(y), 3) for x, y in edge if abs(x - end) < 0.012}
        kept = {round(float(y), 3) for x, y in drawn if abs(x - there) < 0.014}
        assert natural <= kept


def test_a_title_too_full_for_its_signs_is_made_smaller():
    """the kasra under the last letters needs room under the row. It once stood in the English field instead"""
    from core.cover import Front

    front = Front(book('صَحِيحُ الْبُخَارِيِّ', author='', author_ar=''), '', FONTS, '', 40)
    front.compose()
    line, em, _, base = front.lettering[-1]
    under = [p for p in line.signs if not p.over]
    assert len(under) == 2 and all(base - p.box()[1] * em < 110 for p in under)


def test_a_word_is_stretched_where_a_calligrapher_would_do_it():
    from core import khatt

    def between(text):
        place = khatt.joints(text)[0][0]
        base = [c for c in text[:place] if c not in khatt.SIGNS]
        return base[-1] + text[place]

    assert between('الْإِسْلَامِ') == 'سل'  # after the teeth of the seen
    assert between('الْأُصُولِيَّةُ') == 'صو'  # after the loop of the sad
    assert between('الْعَقِيدَةُ') == 'يد'  # before a last dal
    assert between('كِتَابُ') == 'تا'  # before an alif
    assert between('الْإِعْلَامُ') == 'عل'  # before lam alif
    assert khatt.joints('اللَّهُ') == [] and khatt.joints('دَارُ') == []  # the name of Allah is not taken apart
    assert between('الْعِـلْمِ') == 'عـ'  # a kashida in the settings decides it
    natural = khatt.Line(THULUTH, 'الْإِعْلَامُ')
    assert not natural.strokes
    for want in (1.9, 2.2, 2.5):
        line = khatt.Line(THULUTH, 'الْإِعْلَامُ', want=want)
        assert abs(line.right - line.left - want) < 0.03 and len(line.strokes) == 1
    # it is never drawn out beyond what looks natural, and the text stays what it was
    far = khatt.Line(THULUTH, 'الْإِعْلَامُ', want=9)
    assert far.right - far.left < 3.4 and far.text == 'الْإِعْلَامُ'


@pytest.mark.parametrize('hand', ['thuluth', 'naskh', 'kufi'])
def test_every_sign_stays_with_its_letter(hand):
    """a sign on the wrong side of its letter, or by another letter, would be another word"""
    from core import khatt, letters

    path = str(SKILL / 'fonts' / khatt.HANDS[hand].font)
    under = {n for c, n in letters.font(path).chars.items() if c in (0x650, 0x64D)}
    look = khatt.HANDS[hand].look
    count = 0
    for text in TITLES:
        line = khatt.Line(path, text, khatt.Look(**{**look, 'fill': False}), stroke=khatt.HANDS[hand].stroke)
        before = [p.middle() for p in line.signs]
        line.finish()
        ink = line.grid.lay(line.letters, line.look.pen)
        for p, (x0, y0) in zip(line.signs, before):
            count += 1
            x, y = p.middle()
            if not line.look.seat:
                assert (x, y) == (x0, y0), f'{text}: {p.name} is not where the font has it'
                continue
            own = [q.box() for q in line.letters if q.at == p.at]
            assert own, f'{text}: a sign without a letter'
            away = max(0, min(b[0] for b in own) - x, x - max(b[2] for b in own))
            assert away < 0.25, f'{text}: {p.name} stands {away:.2f} away from its letter'
            assert p.over == (p.name not in under), f'{text}: {p.name} is on the wrong side'
            assert p.over or y < y0 + 0.06, f'{text}: {p.name} was moved up'
            me = line.grid.lay([p], line.look.sign_pen)
            others = line.grid.lay([q for q in line.signs if q is not p], line.look.sign_pen)
            assert not (me & (ink | others)).any(), f'{text}: {p.name} touches other ink'
        # no two signs have changed places
        for (p, a), (q, b) in itertools.combinations(zip(line.signs, before), 2):
            if line.look.seat and p.over == q.over and 0.05 < abs(a[0] - b[0]) < 0.9:
                assert (p.middle()[0] - q.middle()[0]) * (a[0] - b[0]) > 0, f'{text}: {p.name} and {q.name} changed places'
    assert count > 90


def test_the_dots_of_a_letter_never_move():
    """some fonts keep the dots as marks, like the vowel signs. A dot that moves makes another letter"""
    from core import khatt, letters

    path = str(SKILL / 'fonts' / 'Qahiri_400Regular.ttf')
    F = letters.font(path)
    line = khatt.Line(path, 'بَيْتٌ', khatt.Look(pull=0.0, gap=0.0)).finish()
    dots = [p for p in line.letters if p.name in F.marks]
    assert dots, 'this font has its dots as marks'
    raw = {(n, at): (x / F.upem, y / F.upem) for n, x, y, at, _ in letters.shape(path, 'بَيْتٌ')}
    for p in dots:
        x, y = raw[p.name, p.at]
        assert abs(p.y - y) < 1e-6 and abs(p.x - x) < 1e-6


def test_ornaments_fill_a_large_title_and_leave_small_lines_alone():
    from core.cover import Front

    front = Front(BOOKS['one word'], '', FONTS, '', 60)
    front.compose()
    title, second = front.lettering[0][0], front.lettering[1][0]
    assert 12 < len(title.ornaments) < 60 and not second.ornaments
    line = title
    for p in line.ornaments:  # between the two straight lines, and on nothing else
        x0, y0, x1, y1 = p.box()
        assert y1 < line.top + 0.02 and y0 > line.foot - 0.02
        assert not (line.grid.lay([p]) & (line.ink | line.grid.lay(line.signs, line.look.sign_pen))).any()
    assert any(p.name == 'NameMe.715' for p in line.ornaments), 'the ain has no small ain under it'


def test_the_title_can_stand_in_a_font_of_the_person(started, tmp_path, monkeypatch):
    import tempfile

    from core.book import Book
    from core.cover import front_page

    monkeypatch.setattr(tempfile, 'tempdir', str(tmp_path))
    to = put_text(started)
    draw = lambda: front_page(Book(str(to)).cfg, '', FONTS, str(to), 60)
    usual = draw()
    assert usual[:3] == b'\xff\xd8\xff'  # a JPEG picture
    assert len(list((tmp_path / 'arabic-front-pages').iterdir())) == 1 and draw() == usual  # it is kept for the next time
    settings = (to / 'book.toml').read_text(encoding='utf-8')
    (to / 'book.toml').write_text(re.sub(r'(?m)^title_font = .*$', 'title_font = "mine.ttf"', settings), encoding='utf-8')
    assert draw() == usual  # the file is not there
    shutil.copy(SKILL / 'fonts' / 'ScheherazadeNew_700Bold.ttf', to / 'mine.ttf')
    own = draw()
    assert own != usual
    (to / 'mine.ttf').write_bytes(b'this is not a font')
    assert draw() == usual  # a file that cannot be used
    for line in 'title_hand = "naskh"', 'front_colour = "#0E3B2E"':
        key = line.split(' ')[0]
        (to / 'book.toml').write_text(re.sub(rf'(?m)^{key} = .*$', line, settings), encoding='utf-8')
        assert draw() != usual
    (to / 'book.toml').write_text(re.sub(r'(?m)^front_colour = .*$', 'front_colour = "green"', settings), encoding='utf-8')
    assert draw()[:3] == b'\xff\xd8\xff'  # a word that is no colour: the usual red
