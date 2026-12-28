"""Tracing quotations: finds each quotation in the book it was taken from.

sources.csv in the book folder lists the works to search: name, link. The links point to OpenITI, an open corpus of
classical Arabic books (https://github.com/OpenITI). The texts are downloaded to cache/ and are not passed on with the engine.
"""

import csv, hashlib, os, re, urllib.error, urllib.request
from .arabic import plain_words

N = 4


def sources(book):
    p = book.path('sources.csv')
    if not os.path.exists(p):
        return {}
    out = {}
    os.makedirs(book.path('cache'), exist_ok=True)
    online = True
    for r in csv.DictReader(open(p, encoding='utf-8-sig')):
        f = book.path('cache', re.sub(r'\W+', '_', r['name']) + '.txt')
        if not os.path.exists(f):
            if not online:
                continue
            try:
                with urllib.request.urlopen(r['link'], timeout=20) as u:
                    d = u.read()
                open(f + '.part', 'wb').write(d)
                os.replace(f + '.part', f)
            except urllib.error.HTTPError:
                continue
            except OSError:
                online = False
                continue  # no internet here: the works are not searched
        w = f[:-4] + '.words'  # the bare words are kept, because working them out takes time
        if not os.path.exists(w):
            t = open(f, encoding='utf-8').read().split('#META#Header#End#')[-1]
            open(w + '.part', 'w', encoding='utf-8').write(
                ' '.join(plain_words(re.sub(r'PageV\d+P\d+|ms\d+|~~|[#|$]', ' ', t)))
            )
            os.replace(w + '.part', w)
        out[r['name']] = open(w, encoding='utf-8').read().split()
    return out


def quotation(b):
    a = re.sub(r'﴿[^﴾]*﴾', ' ', b.ar)
    a = re.split(r'انْتَهَى|انتهى|أ\.هـ', a)[0]
    return plain_words(a)


def trace(book):
    """-> [(block, how much of it was found, where)]. What was looked up once is remembered in checks/quotations.csv"""
    f = book.path('checks', 'quotations.csv')
    Q = [(b, quotation(b)) for b in book.blocks() if b.type in ('hadith', 'saying')]
    key = lambda w: hashlib.sha1(' '.join(w).encode()).hexdigest()[:12]
    R = {}
    if os.path.exists(f):
        R = {
            r['key']: (float(r['found']), r['work'])
            for r in csv.DictReader(open(f, encoding='utf-8-sig'))
            if r.get('key')
        }
    new = {key(w): w for _, w in Q if len(w) >= N and key(w) not in R}
    S = sources(book) if new else {}
    if S:
        G = {}
        H = {}
        for i, w in new.items():
            for j in range(len(w) - N + 1):
                G.setdefault(tuple(w[j : j + N]), set()).add(i)
        for k, w in S.items():
            for j, g in enumerate(zip(*(w[x:] for x in range(N)))):
                if g in G:
                    for i in G[g]:
                        H.setdefault(i, {}).setdefault(k, []).append(j)
        for i, w in new.items():
            tot = {tuple(w[j : j + N]) for j in range(len(w) - N + 1)}
            best = (0, '')
            for k, js in H.get(i, {}).items():
                for c in js[:: max(1, len(js) // 200)]:
                    best = max(
                        best,
                        (len({tuple(S[k][x : x + N]) for x in js if c - len(w) <= x <= c + 1.2 * len(w)}), k),
                    )
            R[i] = (min(1, best[0] / len(tot)), best[1])
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, 'w', encoding='utf-8-sig', newline='') as o:
            x = csv.writer(o)
            x.writerow(['key', 'found', 'work'])
            [x.writerow([k, round(r, 3), w]) for k, (r, w) in R.items()]
    return [(b, *R.get(key(w), (None, ''))) for b, w in Q]
