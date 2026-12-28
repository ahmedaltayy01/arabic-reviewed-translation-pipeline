"""The choices of words: which are open, and how an answer goes into the text."""
import csv, datetime, hashlib, os, re, shutil
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from .arabic import norm, strip
from .book import clean
FN = 'Arial'; H = lambda *a: hashlib.sha1('|'.join(a).encode()).hexdigest()[:12]
def fkey(b, f): return 'g:' + f.group if f.group else H(norm(b.ar), norm(f.ar), clean(f.used))
def ekey(b): return H(norm(b.ar), b.en)
def table(f): return list(csv.DictReader(open(f, encoding='utf-8-sig'))) if os.path.exists(f) else []
def put(f, head, rows):
    os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f, 'w', encoding='utf-8-sig', newline='') as o: w = csv.DictWriter(o, head, extrasaction='ignore'); w.writeheader(); w.writerows(rows)

def curl(t):
    """what people type, in the style of the book: curly quotation marks and no long dashes"""
    t = re.sub(r'\s*—\s*', ', ', t).replace('–', ' to '); t = re.sub(r'(^|[\s(\[“])"', r'\1“', t).replace('"', '”'); return re.sub(r"(^|[\s(\[“])'", r'\1‘', t).replace("'", '’')
def say_(o): return clean(o.lstrip('!').split('=>')[0].strip())
class Question:
    def __init__(self, key, level): self.key, self.level, self.items = key, level, []; self.no = 0
    ask = property(lambda s: s.items[0][1].ask or s.items[0][1].why or 'Is this the right English?')
    options = property(lambda s: s.items[0][1].options)
def questions(book):
    """the open questions, with numbers that stay the same as long as the book lives"""
    Q = {}
    for b, f in book.flags():
        if f.level in 'AB': Q.setdefault(fkey(b, f), Question(fkey(b, f), f.level)).items.append((b, f))
    p = book.path('checks', 'questions.csv'); old = table(p); no = {r['key']: int(r['no']) for r in old}; nxt = max(no.values(), default=0) + 1
    for q in sorted(Q.values(), key=lambda q: q.level):
        if q.key not in no: no[q.key] = nxt; nxt += 1; old.append({'no': no[q.key], 'key': q.key, 'level': q.level, 'question': q.ask})
        q.no = no[q.key]
    put(p, ['no', 'key', 'level', 'question'], old); return sorted(Q.values(), key=lambda q: (q.level, q.no))
def marks(Q):
    m = {}
    for q in Q:
        for b, f in q.items: m.setdefault(b.id, []).append((q.no, q.level, f.used))
    return m

def cut(t, n, end):
    if len(t) <= n: return t
    return '... ' + t[-n:].split(' ', 1)[-1] if end else t[:n].rsplit(' ', 1)[0] + ' ...'
def spot(b, f):
    """the Arabic around the words of a question, with these words in red"""
    W = re.sub(r'﴿[\d:\-]+\|', '﴿', b.show or b.ar).split(); N = [norm(w) for w in W]; k = [norm(w) for w in f.ar.split() if norm(w)]; red = InlineFont(rFont=FN, sz=14, b=True, color='C00000'); std = InlineFont(rFont=FN, sz=14)
    at = next((i for i in range(len(W)) if k and [x for x in N[i:i + len(k) + 3] if x][:len(k)] == k), None)
    if at is None and k:                                  # not word for word: the place where most of the words stand
        n = len(k); S = [(sum(any(x == y or (len(y) > 3 and x.endswith(y)) for x in N[i:i + n + 1]) for y in k), -i) for i in range(len(W)) if any(N[i] == y or (len(y) > 3 and N[i].endswith(y)) for y in k)]; m = max(S, default=(0, 0)); at = -m[1] if m[0] >= max(1, .6 * n) else None
        if at is not None: e = min(len(W), at + n)
    elif at is not None:
        e = at; c = 0
        while c < len(k): c += bool(N[e]); e += 1
    if at is None: return CellRichText(TextBlock(red, f.ar))
    a, z = max(0, at - 9), min(len(W), e + 9); P = [TextBlock(std, ('... ' if a else '') + ' '.join(W[a:at]) + ' ')] if at else []
    return CellRichText(*P, TextBlock(red, ' '.join(W[at:e])), *([TextBlock(std, ' ' + ' '.join(W[e:z]) + (' ...' if z < len(W) else ''))] if e < len(W) else []))
def apply(book, D, C, more=()):
    """the answers go into the text. D: choices {key: [(who, answer, note)]}. C: corrections of whole passages {key: [(who, English, note)]}. more: other work that came with the answers"""
    M = []; R = {}; today = f'{datetime.date.today():%d %B %Y}'; Q = {q.key: q for q in questions(book)}; settled = []; todo = list(more); op = {}; hard = []; same_ = []; hist = table(book.path('checks', 'decisions.csv')); known = {r['key'] for r in hist}; tidy = curl
    by = {ekey(b): b for b in book.blocks() if b.en}; reads = {r['key']: r['who'] for r in table(book.path('checks', 'read-by.csv'))}; keep = book.path('history', datetime.datetime.now().strftime('%Y-%m-%d %H%M%S')); shutil.copytree(book.path('text'), keep)
    for k, who in R.items(): reads[k] = who
    for k, L in C.items():
        b = by.get(k); T = {t for _, t, _ in L if t}
        if not b: M.append(f'a correction by {L[0][0]} was already used, or its passage has changed since'); continue
        for w, _, rem in L:
            if rem: todo.append({'block': b.id, 'what': f'Note by {w} on this passage: {rem}', 'scope': 'block'})
        if len(T) > 1: M.append(f'passage {b.id}: ' + ' and '.join(w for w, t, _ in L if t) + ' wrote different English. Settle it between them.'); continue
        if T:
            new = tidy(T.pop()); new += ''.join(' ' + x for x in re.findall(r'\{\{fn:\w+\}\}', b.en) if x not in new); was = b.en; b.f['en'] = new
            if re.search(r'\*|\^\^|\[\[|\{\{', was): todo.append({'block': b.id, 'scope': 'block', 'what': f'This passage was written again by {L[0][0]} without the marks. Put the marks back where the words still stand (*, **, ^^, [[ ]], {{{{fn: }}}}) and change nothing else. Before, it read: {was}'})
            settled.append(f'passage {b.id}: new English by {L[0][0]}')
            for f in b.flags:
                if f.level in 'AB' and f.used not in new: f.level = 'D'; f.why += f' The passage was written again by {L[0][0]}, {today}.'
            if k in reads: reads[ekey(b)] = reads[k]
    for key, L in D.items():
        q = Q.get(key)
        if not q or not any(f.level in 'AB' for _, f in q.items): continue          # answered before
        A = {a for _, a, _ in L}; say = '; '.join(w + (' is not sure' if a == '?' else f' chose {a}') + (f': {r}' if r else '') for w, a, r in L); names = ' and '.join(dict.fromkeys(w for w, _, _ in L)); rem = '; '.join(r for _, _, r in L if r)
        if len(A) > 1 or '?' in A: op[key] = say; hard.append(f'No. {q.no}: {say}'); continue
        a = A.pop(); n = int(a) if re.fullmatch(r'[1-9]', a) else 0; same = len({f.used for _, f in q.items}) == 1
        if n > 1 and n > len(q.options) + 1: op[key] = say + ' (there is no such choice)'; hard.append(f'No. {q.no}: {op[key]}'); continue
        if n > 1 and '=>' in q.options[n - 2]:                      # the same words changed everywhere, by the engine itself
            new = q.options[n - 2].split('=>', 1)[1].strip(); old = q.items[0][1].used; k = 0
            for b in book.blocks():
                for x in ('en', 'who', 'sub'):
                    if old in b.f.get(x, ''): b.f[x] = b.f[x].replace(old, new).strip(); k += 1
            for _, f in q.items: f.level = 'D'; f.used = new or f.ar; f.why = f'{f.why} Decided by {names}, {today}: {say_(q.options[n - 2])}.'
            settled.append(f'No. {q.no}: {say_(q.options[n - 2])}, {k} places ({names})'); hist.append({'no': q.no, 'key': key, 'level': q.level, 'answer': a, 'who': names, 'remark': rem, 'date': today}); continue
        if n > 1 and q.options[n - 2][0] == '!': ins = q.options[n - 2][1:]
        elif n == 0 and not same: ins = f'In place of the words in the question: {a}'
        else: ins = ''
        for b, f in q.items:
            fld = next((x for x in ('en', 'who', 'sub') if f.used in b.f.get(x, '')), None); new = '' if ins or n == 1 else (f.options[n - 2] if n > 1 and len(f.options) >= n - 1 else tidy(a)); r = ekey(b)
            if new and fld:
                if n == 0 and '[[' in f.used and '[' not in new: new += ' ' + re.search(r'\[\[.*?\]\]', f.used)[0]
                b.f[fld] = b.f[fld].replace(f.used, new, 1); f.used = new
                if r in reads: reads[ekey(b)] = reads[r]
                if b.show and norm(b.show) != norm(b.ar) and b.type in ('matn', 'hadith', 'saying', 'ayah'): todo.append({'block': b.id, 'ar': f.ar, 'scope': 'block', 'what': f'The question was: {q.ask} The answer: {clean(new)}. The Arabic that is printed (show) was corrected to fit the English before. Make it agree with the new English, with full vowel marks. ar is what the original book prints'})
            f.level = 'D'; f.why = (f.why + f' Decided by {names}, {today}: ' + (ins or ('changed' if new else 'kept')) + '.' + (f' Remark: {rem}' if rem else '')).strip()
        if ins: todo.append({'block': q.items[0][0].id, 'ar': q.items[0][1].ar, 'what': ins + '. The question was: ' + q.ask, 'scope': 'book' if 'whole book' in ins else 'chapter' if 'chapter' in ins else 'block'})
        if n == 1: same_.append(q.no)
        else: settled.append(f'No. {q.no}: ' + (f'work for you: {ins}' if ins else f'now "{clean(q.items[0][1].used)}"') + f' ({names})')
        if rem and not ins: todo.append({'block': q.items[0][0].id, 'what': f'Note by {names} on the words "{clean(q.items[0][1].used)}": {rem}', 'scope': 'block'})
        if key not in known: hist.append({'no': q.no, 'key': key, 'level': q.level, 'answer': a, 'who': names, 'remark': rem, 'date': today})
    for c in book.chapters: c.save()
    P = lambda *x: book.path('checks', *x); put(P('decisions.csv'), ['no', 'key', 'level', 'answer', 'who', 'remark', 'date'], hist); put(P('read-by.csv'), ['key', 'who'], [{'key': k, 'who': w} for k, w in reads.items()]); put(P('not-settled.csv'), ['key', 'said'], [{'key': k, 'said': v} for k, v in op.items()])
    put(P('to-do.csv'), ['block', 'scope', 'ar', 'what'], table(P('to-do.csv')) + todo); 
    if same_: settled.insert(0, 'kept as it was: No. ' + ', '.join(map(str, sorted(same_))))
    return M, settled, op, table(P('to-do.csv')), hard, len(same_)

def places(book, t):
    """the passages that a piece of work is about"""
    B = [b for b in book.blocks() if b.en]; home = next((b for b in B if b.id == t['block']), None)
    if t['scope'] == 'word':
        g = next((g for g in book.glossary() if g['ar'] == t['ar']), None); return [b for b in B if re.search((g and g['forms']) or re.escape(norm(t['ar'])), norm(b.ar))]
    if t['scope'] == 'block' or not home: return [home] if home else []
    if t['scope'] == 'chapter': return [b for b in next(c for c in book.chapters if home in c.blocks).blocks if b.en]
    a = norm(t.get('ar', '')); F = [g['forms'] or norm(g['ar']) for g in book.glossary() if re.search(g['forms'] or norm(g['ar']), a)]
    return [b for b in B if any(re.search(f, norm(b.ar)) for f in F)] if F else B

def words(book, W, X):
    """changes of the glossary, and anything else that people wrote -> (work for the AI, messages)"""
    f = book.path('glossary.csv'); G = book.glossary(); T = []; M = []; today = f'{datetime.date.today():%d %B %Y}'; by = {}
    for ar, en, who, note in W: by.setdefault(ar, []).append((en, who, note))
    for ar, L in by.items():
        E = list(dict.fromkeys(curl(e) for e, _, _ in L if e)); who = ' and '.join(dict.fromkeys(w for _, w, _ in L)); note = '; '.join(n for _, _, n in L if n); g = next((g for g in G if g['ar'] == ar), None)
        if len(E) > 1: M.append(f'glossary, {ar}: different answers ({", ".join(E)}). It was not changed. Ask which one it should be'); continue
        if not E: T.append({'block': '', 'scope': 'word', 'ar': ar, 'what': f'Note by {who} on the glossary word {ar} ("{g["en"] if g else ""}"): {note}'}); continue
        if g: was = g['en']; g.update(en=E[0], also='', note=f'Decided by {who}, {today}. Before: {was}.')
        else: was = ''; G.append({'ar': ar, 'forms': '', 'en': E[0], 'also': '', 'note': f'Added by {who}, {today}.'})
        T.append({'block': '', 'scope': 'word', 'ar': ar, 'what': f'The glossary word {ar} is now "{E[0]}"' + (f' and no longer "{was}"' if was else ' in the whole book (give it its forms in the glossary)') + '. Use it in every passage below, in the right form for each sentence, in headings, verses and questions too. Where the Arabic word has another meaning in a passage, leave that passage as it is. The glossary is changed already' + (f'. Note by {who}: {note}' if note else '')}); M.append(f'glossary, {ar}: now "{E[0]}" ({who})')
    if by: put(f, ['ar', 'forms', 'en', 'also', 'note'], G)
    flat = lambda t: re.sub(r'\W+', ' ', clean(t)).strip().casefold()
    for page, now, new, who, note in X:
        b = next((b for b in book.blocks() if now and any(flat(now) in flat(b.f.get(k, '')) for k in ('en', 'who', 'sub'))), None)
        T.append({'block': b.id if b else '', 'scope': 'block', 'ar': '', 'what': f'{who} wants a change' + (f' on page {page} of the working PDF' if page else '') + (f'. Now: “{now}”' if now else '') + (f'. It should be: “{new}”' if new else '') + (f'. Note: {note}' if note else '') + '. Compare it with the Arabic before you change it'})
    return T, M
