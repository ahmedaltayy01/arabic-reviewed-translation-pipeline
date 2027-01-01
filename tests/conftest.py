"""What all tests share: the engine, run as an AI in a chat would run it, and a small book at two stages of the work."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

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


def finish(folder, said, book='print'):
    """the review is done: the person is shown the front pages and takes the usual one"""
    assert f'{book}-covers.jpg' in said and 'finished' not in said
    return engine(folder, 'cover', book, 'red', 'thuluth')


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
