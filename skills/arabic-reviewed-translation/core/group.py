"""A book that a group reviews together, in a folder of Google Drive that the group shares.

The engine does not reach Google Drive itself. It makes the files, says under which titles they go into the folder, and
writes the message for the group. The AI puts them there with the connector of Google Drive, as SKILL.md describes.

No link and no address is stored in the book, because the book travels on with its Excel.
"""

import hashlib
import os
import re

# opens the window of Claude in which Google Drive is connected
CONNECT = 'https://claude.ai/directory/b89f7865-a755-4f86-8062-c3bd651740ce'
LIMIT = 7_000_000  # bytes: what the connector takes in one file
SHEET = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
KINDS = {
    '.pdf': 'application/pdf',
    '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    '.xlsx': SHEET,
}


# ---------------------------------------------------------------- the rounds
def turn(b):
    """the number of the round in which the group is, or 0 if the book is not reviewed by a group"""
    try:
        with open(b.path('checks', 'group.txt'), encoding='utf-8') as f:
            return max(0, int(f.read()))
    except (OSError, ValueError):
        return 0


def set_turn(b, number):
    file = b.path('checks', 'group.txt')
    if not number:
        return os.path.exists(file) and os.remove(file)
    os.makedirs(os.path.dirname(file), exist_ok=True)
    with open(file, 'w', encoding='utf-8') as f:
        f.write(str(number))


# ---------------------------------------------------------------- the titles in the folder
def title(b):
    """the title of the book as the name of a folder"""
    text = b.cfg['title']['en'] or os.path.basename(b.dir)
    text = re.sub(r'\s+', ' ', re.sub(r'[\\/\x00-\x1f]', ' ', text)).strip(' .')
    return text if len(text) <= 80 else text[:80].rsplit(' ', 1)[0].rstrip(' ,;:')


def review_titles(b, number):
    """the titles of the working PDF and of the sheet in this round"""
    return f'{title(b)}, working PDF {number}.pdf', f'{title(b)}, review {number}'


def final_titles(b):
    return {'.pdf': f'{title(b)}.pdf', '.docx': f'{title(b)}.docx', '.xlsx': f'{title(b)}, later changes'}


# ---------------------------------------------------------------- what the AI is told
def reference(file):
    """the name of a file for a tool that takes its content from the workspace"""
    with open(file, 'rb') as f:
        return f'sha256:{hashlib.sha256(f.read()).hexdigest()}:{os.path.abspath(file).replace(os.sep, "/")}'


def uploads(items):
    """items: [(file, title)] -> lines that say how each file goes into the folder, and the files that are too large"""
    out, large = [], []
    for k, (file, name) in enumerate(items, 1):
        size, end = os.path.getsize(file), os.path.splitext(file)[1].lower()
        out += [f'  {k}. {os.path.relpath(file)} ({size / 1e6:.1f} MB)', f'     title: {name}']
        if size > LIMIT:
            large.append(file)
            out.append('     This file is too large for the connector.')
            continue
        out.append(f'     contentMimeType: {KINDS[end]}')
        if end == '.xlsx':
            out.append('     disableConversionToGoogleType: false (Google has to make a Google Sheet of it)')
        else:
            out.append('     disableConversionToGoogleType: true')
        out.append(f'     base64Content: {reference(file)}')
    return out, large


def message(b, number, n, pdf=True):
    """what the person sends to the group when a sheet is ready. n: how many decisions are open"""
    return [
        f'“{title(b)}” is ready for us to check'
        + (f', round {number}' if number > 1 else '')
        + f'. {n} {"place needs" if n == 1 else "places need"} a decision.',
        '1. Open this sheet: LINK OF THE SHEET (sign in to Google if it asks you to).',
        '2. In a yellow cell, pick an answer from the list or type your own words, and put your name beside it. If '
        'suggestion 1 is right, your name alone is enough.',
        '3. If you see it differently from somebody else, leave that answer and write yours under “Second opinion”.',
        ('The PDF has the same numbers: LINK OF THE PDF. ' if pdf else '')
        + 'We can all work at the same time, and everything is saved by itself. It is easiest on a computer.',
    ]


def last_message(b, files):
    """what the person sends to the group when the book is finished"""
    ends = {os.path.splitext(f)[1].lower() for f in files}
    links = [
        f'{kind}: LINK OF {what}.'
        for end, kind, what in (('.pdf', 'The PDF', 'THE PDF'), ('.docx', 'The Word file', 'THE WORD FILE'))
        if end in ends
    ]
    return [
        f'“{title(b)}” is finished. Thank you for your help. ' + ' '.join(links),
        'If you find something later, write it into this sheet: LINK OF THE SHEET.',
    ]
