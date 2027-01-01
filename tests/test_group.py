"""A book that a group reviews together in Google Drive. Nothing here reaches Google: the engine makes the files and says
what belongs into the folder, and the sheet comes back as a file."""

import hashlib
import io
import re
import shutil
import zipfile

import pytest
from openpyxl import load_workbook

from conftest import cells, engine, finish, sheet

SHEET = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


@pytest.fixture(scope='module')
def shared_once(reviewed_once, tmp_path_factory):
    """the small book, shared with a group -> its folder and what the engine said"""
    folder = tmp_path_factory.mktemp('shared')
    shutil.copytree(reviewed_once, folder, dirs_exist_ok=True)
    return folder, engine(folder, 'share', 'print')


@pytest.fixture
def shared(shared_once, tmp_path):
    shutil.copytree(shared_once[0], tmp_path, dirs_exist_ok=True)
    return tmp_path


def group_sheet(folder):
    return folder / 'books' / 'print' / 'output' / 'print-group.xlsx'


def options(file):
    """{number of a question: its suggestions}"""
    rows = load_workbook(file)['engine'].iter_rows(values_only=True)
    return {int(r[1]): list(r[4 : 4 + int(r[3])]) for r in rows if r[0] == 'choice'}


def fill(source, to, rows):
    """a copy of the sheet with these cells filled in: {number of a question: {head: text}}"""
    wb = load_workbook(source, rich_text=True)
    ws = wb['Review decisions']
    head, first = cells(ws, 'Your choice')
    for r in range(first, ws.max_row + 1):
        no = ws.cell(r, 1).value
        for name, text in rows.get(no if isinstance(no, int) else 0, {}).items():
            ws.cell(r, head[name]).value = text
    wb.save(to)
    return to


def all_text(folder):
    return ''.join(f.read_text(encoding='utf-8') for f in sorted((folder / 'books' / 'print' / 'text').glob('*.txt')))


# ---------------------------------------------------------------- what goes into the folder
def test_every_file_is_named_with_what_drive_needs(shared_once):
    folder, said = shared_once
    assert 'The book has its own folder in there: Two Hadiths from the Forty' in said
    assert 'title: Two Hadiths from the Forty, working PDF 1.pdf' in said
    assert re.search(r'(?m)title: Two Hadiths from the Forty, review 1$', said)
    for file, kind, keep in (
        ('print-working.pdf', 'application/pdf', 'true'),
        ('print-group.xlsx', SHEET, 'false'),  # Google makes a sheet of it that several people can open
    ):
        part = said[said.index('output/' + file) :]
        assert f'contentMimeType: {kind}\n' in part
        assert re.search(r'disableConversionToGoogleType: (\w+)', part)[1] == keep
        digest, path = re.search(r'base64Content: sha256:([0-9a-f]{64}):(/.*)', part).groups()
        with open(path, 'rb') as f:
            assert path.endswith(file) and hashlib.sha256(f.read()).hexdigest() == digest


def test_the_group_gets_a_message(shared_once):
    said = shared_once[1]
    n = len(options(group_sheet(shared_once[0])))
    assert f'is ready for us to check. {n} places need a decision.' in said
    assert 'LINK OF THE SHEET' in said and 'LINK OF THE PDF' in said and 'Second opinion' in said
    assert 'upload the Excel here' not in said  # this is what one person alone does


def test_the_sheet_has_room_for_a_second_opinion(shared_once, reviewed_once):
    from core import excel

    alone, together = sheet(reviewed_once), group_sheet(shared_once[0])
    heads = [cells(load_workbook(f)['Review decisions'], 'Your choice')[0] for f in (alone, together)]
    assert 'Second opinion' not in heads[0] and {'Second opinion', 'Name 2'} <= set(heads[1])
    assert excel.group_of(alone)[0] == 0 and excel.group_of(together)[0] == 1
    ws = load_workbook(together)['Review decisions']
    lists = ' '.join(str(v.sqref) for v in ws.data_validations.dataValidation)
    letter = ws.cell(1, heads[1]['Second opinion']).column_letter
    assert re.search(rf'\b{letter}\d+', lists)  # the same suggestions to pick from


def test_a_link_never_gets_into_the_book(shared):
    from core import excel

    engine(shared, 'share', 'print', 'https://drive.google.com/drive/folders/SECRET')  # not needed, but it can happen
    packed = zipfile.ZipFile(io.BytesIO(excel.about(group_sheet(shared))[1]))
    assert not any(b'SECRET' in packed.read(x) for x in packed.namelist())


def test_a_large_file_is_left_to_the_person(tmp_path, monkeypatch):
    from core import group

    (tmp_path / 'a.pdf').write_bytes(b'0' * 2000)
    (tmp_path / 'b.xlsx').write_bytes(b'0' * 20)
    monkeypatch.setattr(group, 'LIMIT', 1000)
    lines, large = group.uploads([(str(tmp_path / 'a.pdf'), 'A'), (str(tmp_path / 'b.xlsx'), 'B')])
    assert large == [str(tmp_path / 'a.pdf')]
    assert sum('base64Content' in x for x in lines) == 1 and any('too large' in x for x in lines)


@pytest.mark.parametrize(
    'english, name',
    [
        ('The Book of Faith', 'The Book of Faith'),
        ('Questions / Answers\n on  Faith.', 'Questions Answers on Faith'),
        ('A very long title ' * 9, 'A very long title A very long title A very long title A very long title A very'),
        ('', 'print'),
    ],
)
def test_the_title_is_a_name_for_a_folder(english, name):
    from core import group

    class Book:
        dir, cfg = '/x/books/print', {'title': {'en': english}}

    assert group.title(Book) == name and len(name) <= 80


# ---------------------------------------------------------------- what people write into it
@pytest.mark.parametrize(
    'row, meant',
    [
        ({}, []),
        ({'Name': 'Omar'}, [('Omar', '1', '')]),  # a name alone: suggestion 1 is right
        ({'Your choice': 'two'}, [('the reader', '2', '')]),
        ({'Note': 'what of the hadith?'}, [('the reader', '?', 'what of the hadith?')]),  # a note alone is a doubt
        ({'Your choice': 'Not sure, ask again', 'Name': 'Omar'}, [('Omar', '?', '')]),
        ({'Your choice': 'two', 'Name': 'Omar', 'Name 2': 'Yusuf'}, [('Omar', '2', ''), ('Yusuf', '2', '')]),
        ({'Name': 'Omar', 'Name 2': 'Yusuf'}, [('Omar', '1', ''), ('Yusuf', '1', '')]),
        (
            {'Your choice': 'one', 'Name': 'Omar', 'Second opinion': 'my words', 'Name 2': 'Yusuf'},
            [('Omar', '1', ''), ('Yusuf', 'my words', '')],
        ),
        ({'Name': 'Omar', 'Second opinion': 'two'}, [('Omar', '1', ''), ('a second reader', '2', '')]),
        # only the second place was used, so it is the first answer, and the note is theirs
        ({'Second opinion': 'two', 'Name 2': 'Yusuf', 'Note': 'why'}, [('Yusuf', '2', 'why')]),
        # one note beside two people: nobody is said to have written it
        (
            {'Name': 'Omar', 'Second opinion': 'two', 'Name 2': 'Yusuf', 'Note': 'why'},
            [('Omar', '1', ''), ('Yusuf', '2', 'note in this row: why')],
        ),
    ],
)
def test_a_row_of_the_sheet_is_understood(row, meant):
    from core.excel import votes

    assert votes(row, ['one', 'two']) == meant


def test_the_numbers_are_listed_in_short():
    from engine import listed

    assert listed([1, 2, 3, 5]) == '1 to 3, 5' and listed([4, 5]) == '4, 5' and listed([3, 9]) == '3, 9'


# ---------------------------------------------------------------- the rounds
def test_a_round_of_a_group(shared, tmp_path_factory):
    shown = options(group_sheet(shared))
    one, two, three = list(shown)[:3]
    filled = fill(
        group_sheet(shared),
        shared / 'from-drive.xlsx',
        {
            one: {'Your choice': shown[one][1], 'Name': 'Omar', 'Second opinion': shown[one][0], 'Name 2': 'Yusuf'},
            two: {'Name': 'Omar', 'Name 2': 'bilal'},
            three: {'Your choice': 'quite other words', 'Name': 'Bilal'},
        },
    )
    said = engine(shared, 'status', filled)
    assert '3 of 3 decisions looked at' in said and f'two people agree: No. {two}' in said
    assert f'bilal: No. {min(two, three)}, {max(two, three)}' in said  # the same person, written in two ways
    assert f'not settled, No. {one}: Omar: “{shown[one][1]}”; Yusuf: “{shown[one][0]}”' in said

    chat = tmp_path_factory.mktemp('another')  # a new chat, in which there is only the sheet
    said = engine(chat, 'answer', filled)
    assert f'still open: No. {one}' in said and 'quite other words' in all_text(chat)
    said = engine(chat, 'done', 'print', 'looked at in the test')
    assert 'review 2' in said and 'working PDF 2.pdf' in said and 'round 2. 1 place needs a decision' in said
    ws = load_workbook(group_sheet(chat))['Review decisions']
    text = ' '.join(str(c.value) for r in ws.iter_rows() for c in r if c.value)
    assert f'Not settled last time: Omar: “{shown[one][1]}”; Yusuf: “{shown[one][0]}”' in text

    said = engine(chat, 'answer', filled, '--unfinished')  # the first sheet comes once more: no round is skipped
    assert 'review 3' not in said and 'review 2' in said


def test_rows_that_nobody_has_looked_at_are_asked_about(shared):
    shown = options(group_sheet(shared))
    one = next(iter(shown))
    part = fill(group_sheet(shared), shared / 'part.xlsx', {one: {'Your choice': shown[one][1], 'Name': 'Omar'}})
    before = all_text(shared)
    said = engine(shared, 'answer', part)
    assert 'Nobody has looked at No.' in said and 'Nothing was changed' in said and all_text(shared) == before
    assert 'nobody yet' in engine(shared, 'status', part)

    said = engine(shared, 'answer', part, '--unfinished')  # what is there is used, and the rest is asked again
    assert '(Omar)' in said and 'review 2' in said and shown[one][1] in all_text(shared)
    assert len(options(group_sheet(shared))) == len(shown) - 1


def test_the_finished_book_goes_into_the_folder(shared):
    said = finish(shared, engine(shared, 'answer', group_sheet(shared), '--rest'))
    for title in ('.pdf', '.docx', ', later changes'):
        assert re.search(rf'(?m)title: Two Hadiths from the Forty{re.escape(title)}$', said)
    assert 'is finished. Thank you for your help.' in said and 'the book is finished' in said
    assert 'write it into the sheet in the folder' in said and 'upload it again' not in said

    later = sheet(shared)
    wb = load_workbook(later, rich_text=True)
    ws = wb['Review decisions']
    head, _ = cells(ws, 'Your choice')
    assert 'give Claude the link of this sheet' in str(ws['A2'].value)
    r = next(r for r in range(1, ws.max_row) if str(ws.cell(r, 1).value).startswith('ANYTHING ELSE')) + 2
    ws.cell(r, head['English in the book now']).value = 'Muslim reported it.'
    ws.cell(r, head['Your choice']).value = 'It was reported by Muslim.'
    ws.cell(r, head['Name']).value = 'Yusuf'
    wb.save(shared / 'later.xlsx')
    assert 'It was reported by Muslim.' in engine(shared, 'answer', 'later.xlsx')


def test_a_second_opinion_at_the_bottom_is_not_lost(shared):
    from core import excel

    wb = load_workbook(group_sheet(shared), rich_text=True)
    ws = wb['Review decisions']
    head, _ = cells(ws, 'Your choice')
    r = next(r for r in range(1, ws.max_row) if str(ws.cell(r, 1).value).startswith('ANYTHING ELSE')) + 2
    for name, text in {'Your choice': 'one', 'Name': 'Omar', 'Second opinion': 'two', 'Name 2': 'Yusuf'}.items():
        ws.cell(r, head[name]).value = text
    wb.save(shared / 'x.xlsx')
    assert excel.read(shared / 'x.xlsx')[3] == [('', '', 'one', 'Omar', 'Yusuf: “two”')]


def test_the_glossary_of_a_group_is_read(shared):
    from core import excel

    wb = load_workbook(group_sheet(shared), rich_text=True)
    ws = wb['Glossary']
    head, first = cells(ws, 'Change it to')
    ws.cell(first, head['Change it to']).value = 'another word'
    ws.cell(first, head['Name']).value = 'Omar'
    wb.save(shared / 'x.xlsx')
    [(arabic, *rest)] = excel.read(shared / 'x.xlsx')[2]
    assert arabic and rest == ['another word', 'Omar', '']
    assert '1 in the glossary' in engine(shared, 'status', 'x.xlsx')


def test_one_person_can_go_on_alone(shared):
    said = engine(shared, 'share', 'print', 'off')
    assert 'by one person again' in said and 'upload the Excel here' in said and 'Google Drive' not in said
    assert sheet(shared).exists()


def test_a_file_that_is_not_ours(tmp_path):
    from openpyxl import Workbook

    Workbook().save(tmp_path / 'x.xlsx')
    assert 'not a sheet of this pipeline' in engine(tmp_path, 'status', 'x.xlsx', fails=True)
    assert 'was not found' in engine(tmp_path, 'status', 'y.xlsx', fails=True)
