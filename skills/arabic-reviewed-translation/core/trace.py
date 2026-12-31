"""Looks every quotation up in the book it was taken from, and remembers what was found in checks/quotations.csv.

Shamela is asked first (core/shamela.py). Where it cannot be reached, the works in sources.csv of the book are searched.
They come from OpenITI, an open corpus of classical Arabic books (https://github.com/OpenITI), are downloaded once to
books/.cache and are not passed on with a book.
"""

import csv
import hashlib
import os
import re
import time
import urllib.error
import urllib.request

from .arabic import plain_words, strip
from .shamela import Away, NoAnswer, Shamela, compare, look_up, phrases_of, tokens

HEAD = ['key', 'found', 'work', 'author', 'place', 'link', 'differs', 'by']
SAFE = 'https://raw.githubusercontent.com/'  # a book can come from somebody else, so its links are not followed blindly
N = 4  # words that have to agree in a row (OpenITI)
NOT_REACHED = 'Shamela cannot be reached from here'
PATIENCE = 100  # seconds that one command may spend on this. The rest is looked up by the next one


def quotation(b):
    """the words of a quotation, without verses and without the "end of quotation" of the author"""
    a = re.sub(r'﴿[^﴾]*﴾|⟦\s*…\s*⟧|\[…\]', ' ', b.show or b.ar)  # show: a slip of the print is corrected there
    return re.split(r'انْتَهَى|انتهى|أ\.هـ', a)[0].replace('⟦', '').replace('⟧', '')


def key_of(text, kind=''):
    return kind + hashlib.sha1(' '.join(plain_words(text)).encode()).hexdigest()[:12]


def remembered(book):
    f = book.path('checks', 'quotations.csv')
    if not os.path.exists(f):
        return {}
    rows = csv.DictReader(open(f, encoding='utf-8-sig'))
    return {r['key']: {k: r.get(k) or '' for k in HEAD} | {'found': float(r['found'])} for r in rows if r.get('key')}


def remember(book, R):
    f = book.path('checks', 'quotations.csv')
    os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f + '.part', 'w', encoding='utf-8-sig', newline='') as out:
        w = csv.DictWriter(out, HEAD)
        w.writeheader()
        w.writerows(R.values())
    os.replace(f + '.part', f)


def wanted(book):
    """[(passage, key, its words, what stands around it, the book to look in or '')]"""
    from .ocr import quality

    B = [b for b in book.blocks() if b.ar]
    out = []
    for i, b in enumerate(B):
        if b.type in ('hadith', 'saying') and len(plain_words(quotation(b))) >= 3:
            around = ' '.join([b.f.get('who', '')] + [x.ar for x in B[max(0, i - 6) : i + 3] if x is not b])
            out.append((b, key_of(quotation(b)), quotation(b), around, ''))
    copy = book.cfg.get('library', {}).get('same_book', '')
    if copy:  # Shamela has this very book: what is hard to read is compared with it
        hard = {p for p, q in quality(book).items() if q['quality'] != 'good'}
        for b in B:
            if (b.page in hard or '⟦' in b.ar) and len(plain_words(quotation(b))) >= 5:
                out.append((b, key_of(quotation(b), 'same-'), quotation(b), '', copy))
    return out


def trace(book, ask=True):
    """-> [(passage, record or None, is it a comparison with the same book)], and why some were not looked up.
    ask=False: only what is remembered"""
    W, R, trouble = wanted(book), remembered(book), ''
    new = {k: (text, around, copy) for _, k, text, around, copy in W if k not in R or R[k]['by'] != 'Shamela'}
    if new and ask:
        trouble, reached = ask_shamela(book, new, R)
        left = {k: v for k, v in new.items() if (k not in R or not R[k]['by']) and not v[2]}
        if left and not reached:
            ask_openiti(book, left, R)
    return [(b, R.get(k), bool(copy)) for b, k, _, _, copy in W], trouble


def ask_shamela(book, new, R):
    """-> ('' or the reason why not everything was looked up, was Shamela reached)"""
    until, silent = time.time() + PATIENCE, []
    try:
        server = Shamela()
    except Away as e:
        return f'{NOT_REACHED} ({e})', False

    def one(k):
        text, around, copy = new[k]
        try:
            r = look_up(server, text, around, copy)
        except NoAnswer as e:
            silent.append(str(e))
            return None
        if not r:
            return {'key': k, 'found': 0.0, 'by': 'Shamela'}
        share, page, different = r
        differs = '; '.join(f'«{a}» / «{z}»' for a, z in different[:8]) if share >= 0.5 else ''
        row = {'found': round(share, 3), 'work': page.title, 'author': page.author, 'place': page.place}
        return {'key': k, **row, 'link': page.link, 'differs': differs, 'by': 'Shamela'}

    keys = list(new)
    try:
        for i, k in enumerate(keys, 1):
            if row := one(k):
                R[k] = {h: '' for h in HEAD} | row
                remember(book, R)
            if time.time() > until and i < len(keys):
                return f'{len(keys) - i} are still to be looked up. Run this command again', True
    except Away as e:
        return f'Shamela stopped answering ({e})', False
    if silent:
        return f'{len(silent)} got no answer ({silent[0]}). Run this command again', True
    return '', True


# ---------------------------------------------------------------- by the AI, with the Shamela connector of the chat
def still_open(book):
    """[(key, passage, words to search for)] of the quotations that Shamela has not answered yet"""
    R, out = remembered(book), {}
    for b, k, text, _, _ in wanted(book):
        if k not in R or R[k]['by'] != 'Shamela':
            out.setdefault(k, (k, b, [' '.join(shamela_words(p)) for p in phrases_of(text)]))
    return list(out.values())


def shamela_words(phrase):
    return re.sub('[^\u0621-\u064a ]', ' ', strip(' '.join(phrase))).split()


def note(book, key, work, place, link, words):
    """what the AI found with the connector: the page, and the words as they stand there -> the record"""
    text = next((t for _, k, t, _, _ in wanted(book) if k == key), None)
    if text is None:
        raise KeyError(key)
    share, different = compare(tokens(text), words)
    differs = '; '.join(f'«{a}» / «{z}»' for a, z in different[:8]) if share >= 0.5 else ''
    row = {'key': key, 'found': round(share, 3), 'work': work, 'place': place, 'link': link, 'differs': differs}
    R = remembered(book)
    R[key] = {h: '' for h in HEAD} | row | {'by': 'Shamela'}
    remember(book, R)
    return R[key]


# ---------------------------------------------------------------- OpenITI, where Shamela cannot be reached
def sources(book):
    """{name of a work: its bare words}, for the works in sources.csv"""
    p = book.path('sources.csv')
    if not os.path.exists(p):
        return {}
    out, online = {}, True
    cache = os.path.join(os.path.dirname(book.dir), '.cache')  # one copy for all books that are worked on here
    os.makedirs(cache, exist_ok=True)
    for r in csv.DictReader(open(p, encoding='utf-8-sig')):
        f = os.path.join(cache, re.sub(r'\W+', '_', r['name']) + '.txt')
        if not os.path.exists(f):
            if not online or not r['link'].startswith(SAFE):
                continue
            try:
                with urllib.request.urlopen(r['link'], timeout=20) as u:
                    d = u.read()
                with open(f + '.part', 'wb') as part:
                    part.write(d)
                os.replace(f + '.part', f)
            except urllib.error.HTTPError:
                continue
            except OSError:
                online = False
                continue
        w = f[:-4] + '.words'  # the bare words are kept, because working them out takes time
        if not os.path.exists(w):
            t = open(f, encoding='utf-8').read().split('#META#Header#End#')[-1]
            with open(w + '.part', 'w', encoding='utf-8') as part:
                part.write(' '.join(plain_words(re.sub(r'PageV\d+P\d+|ms\d+|~~|[#|$]', ' ', t))))
            os.replace(w + '.part', w)
        out[r['name']] = open(w, encoding='utf-8').read().split()
    return out


def ask_openiti(book, new, R):
    S = sources(book)
    W = {k: plain_words(v[0]) for k, v in new.items()}
    W = {k: w for k, w in W.items() if len(w) >= N}
    if not S or not W:
        return
    grams, hits = {}, {}
    for k, w in W.items():
        for j in range(len(w) - N + 1):
            grams.setdefault(tuple(w[j : j + N]), set()).add(k)
    for name, w in S.items():
        for j, g in enumerate(zip(*(w[x:] for x in range(N)))):
            for k in grams.get(g, ()):
                hits.setdefault(k, {}).setdefault(name, []).append(j)
    for k, w in W.items():
        total = {tuple(w[j : j + N]) for j in range(len(w) - N + 1)}
        best = (0, '')
        for name, J in hits.get(k, {}).items():
            for c in J[:: max(1, len(J) // 200)]:
                here = {tuple(S[name][x : x + N]) for x in J if c - len(w) <= x <= c + 1.2 * len(w)}
                best = max(best, (len(here), name))
        found = round(min(1, best[0] / len(total)), 3)
        R[k] = {h: '' for h in HEAD} | {'key': k, 'found': found, 'work': best[1], 'by': 'OpenITI'}
    remember(book, R)


# ---------------------------------------------------------------- for the Excel and for people
def source_of(R, b, f):
    """(link, place) of the page that a question can be checked on, or None"""
    if f.src:
        link, _, place = f.src.partition(' ')
        return (link, place) if link.startswith('https://') else None
    r = R.get(key_of(quotation(b))) if b.type in ('hadith', 'saying') else None
    return (r['link'], r['place']) if r and r['link'] and r['found'] >= 0.5 else None
