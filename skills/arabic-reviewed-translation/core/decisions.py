"""The choices of words: which are open, and how an answer goes into the text."""

import csv
import datetime
import hashlib
import os
import re
import shutil

from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont

from .arabic import norm
from .book import OPEN, clean, form_of, without_marks

HISTORY = ['no', 'key', 'level', 'answer', 'who', 'remark', 'date']
WORK = ['block', 'scope', 'ar', 'what']
GAP = '[…]'
A_DATE = 'a date: '
KEEP = {
    'ok',
    'okay',
    'yes',
    'keep',
    'keep it',
    'keep as is',
    'keep as it is',
    'keep it as it is',
    'leave it',
    'as it is',
}
KEEP |= {'leave as is', 'leave as it is', 'leave it as it is', 'no change', 'i agree'}
OPEN_STILL = {'', 'no', 'not sure', 'unsure', 'im not sure', 'i am not sure', 'not certain', 'dont know', 'i dont know'}
OPEN_STILL |= {
    'do not know',
    'i do not know',
    'no idea',
    'ask again',
    'not sure ask again',
    'لا أدري',
    'لا أعلم',
    'لا أعرف',
}


# ---------------------------------------------------------------- small helpers
def short_hash(*parts):
    return hashlib.sha1('|'.join(parts).encode()).hexdigest()[:12]


def flag_key(b, f):
    return 'g:' + f.group if f.group else short_hash(norm(b.ar), norm(f.ar), clean(f.used))


def passage_key(b):
    return short_hash(norm(b.ar), b.en)


def table(file):
    return list(csv.DictReader(open(file, encoding='utf-8-sig'))) if os.path.exists(file) else []


def put(file, head, rows):
    os.makedirs(os.path.dirname(file), exist_ok=True)
    with open(file, 'w', encoding='utf-8-sig', newline='') as out:
        w = csv.DictWriter(out, head, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)


def curl(t):
    """what people type, in the style of the book: curly quotation marks and no long dashes"""
    t = re.sub(r'\s*—\s*', ', ', t).replace('–', ' to ')
    t = re.sub(r'\s*\|\s*', ' / ', t)
    t = re.sub(r'(^|[\s(\[“])"', r'\1“', t).replace('"', '”')
    return re.sub(r"(^|[\s(\[“])'", r'\1‘', t).replace("'", '’')


def say_(option):
    """an option as people see it"""
    return clean(option.lstrip('!').split('=>')[0].strip())


def understand(typed, options):
    """what a person typed or picked -> the number of a suggestion, "?" if nothing is decided, or the words themselves"""
    plain = lambda t: re.sub(r'[^\w?]+', ' ', t.replace('’', "'").replace("'", '')).strip().casefold()
    t = plain(typed)
    straight = lambda t: ' '.join(t.translate(str.maketrans('’‘“”', '\'\'""')).split()).casefold()
    for form in (straight, plain):  # letter for letter, or without punctuation if only one suggestion fits
        known = [form(str(o)) for o in options]
        if form(typed) and known.count(form(typed)) == 1:
            return str(known.index(form(typed)) + 1)
    if m := re.fullmatch(r'(?:no|nr|number|option|suggestion)? ?([1-9])', t):
        return m[1]
    if t in KEEP:
        return '1'
    return '?' if t.strip('? ') in OPEN_STILL else typed


def names_of(answers):
    return ' and '.join(dict.fromkeys(who for who, _, _ in answers))


def notes_of(answers):
    return '; '.join(note for _, _, note in answers if note)


def words_of(answer, options):
    """an answer as people read it: the words of the suggestion in place of its number"""
    number = int(answer) if re.fullmatch(r'[1-9]', answer) else 0
    return options[number - 1] if options and 0 < number <= len(options) else answer


def said_by(answers, options):
    """who said what, in one line"""
    return '; '.join(
        (f'{who} is not sure' if a == '?' else f'{who}: “{words_of(a, options)}”') + (f' ({note})' if note else '')
        for who, a, note in answers
    )


def cut(t, n, end):
    """the end or the beginning of a long text"""
    if len(t) <= n:
        return t
    return '... ' + t[-n:].split(' ', 1)[-1] if end else t[:n].rsplit(' ', 1)[0] + ' ...'


# ---------------------------------------------------------------- the open questions
class Question:
    def __init__(self, key, level):
        self.key, self.level, self.items, self.no = key, level, [], 0

    @property
    def ask(self):
        f = self.items[0][1]
        return f.ask or f.why or 'Is this the right English?'

    @property
    def options(self):
        return self.items[0][1].options


def questions(book):
    """the open questions, with numbers that stay the same as long as the book lives"""
    Q = {}
    for b, f in book.flags():
        if f.open:
            k = flag_key(b, f)
            Q.setdefault(k, Question(k, f.level)).items.append((b, f))
    file = book.path('checks', 'questions.csv')
    old = table(file)
    number = {r['key']: int(r['no']) for r in old}
    following = max(number.values(), default=0) + 1
    in_order = lambda q: (OPEN.index(q.level), q.no)
    for q in sorted(Q.values(), key=in_order):
        if q.key not in number:
            number[q.key] = following
            old.append({'no': following, 'key': q.key, 'level': q.level, 'question': q.ask})
            following += 1
        q.no = number[q.key]
    put(file, ['no', 'key', 'level', 'question'], old)
    return sorted(Q.values(), key=in_order)


def marks(Q):
    """{id of a passage: [(number, level, English words)]}, for the working PDF"""
    m = {}
    for q in Q:
        for b, f in q.items:
            m.setdefault(b.id, []).append((q.no, q.level, f.used))
    return m


def find_words(text, part):
    """where the words of `part` stand in the word list `text` -> (from, to) or None"""
    N = [norm(w) for w in text]
    want = [norm(w) for w in part.split() if norm(w)]
    if not want:
        return None
    for i in range(len(text)):
        if [x for x in N[i : i + len(want) + 3] if x][: len(want)] == want:
            end, count = i, 0
            while count < len(want):
                count += bool(N[end])
                end += 1
            return i, end
    alike = lambda x, y: x == y or (len(y) > 3 and x.endswith(y))  # not word for word: where most of the words stand
    best = (0, 0)
    for i in range(len(text)):
        if any(alike(N[i], y) for y in want):
            hit = sum(any(alike(x, y) for x in N[i : i + len(want) + 1]) for y in want)
            best = max(best, (hit, -i))
    if best[0] < max(1, 0.6 * len(want)):
        return None
    return -best[1], min(len(text), -best[1] + len(want))


def around(b, f, before=9, after=9):
    """the Arabic around the words of a question -> (before, the words, after)"""
    text = re.sub(r'﴿[\d:\-]+\|', '﴿', without_marks(b.show or b.ar)).split()
    words = without_marks(f.ar)
    at = find_words(text, words)
    if GAP in words:  # words that cannot be read stand as a gap in the text
        gaps = [k for k, w in enumerate(text) if GAP in w]
        if at:
            gaps = [k for k in gaps if at[0] - 1 <= k <= at[1]]
            at = (min([at[0], *gaps]), max([at[1], *(k + 1 for k in gaps)]))
        elif gaps:
            at = (gaps[0], gaps[0] + 1)
    if not at:
        return '', words, ''
    i, j = at
    a, z = max(0, i - before), min(len(text), j + after)
    left = ('... ' if a else '') + ' '.join(text[a:i])
    right = ' '.join(text[j:z]) + (' ...' if z < len(text) else '')
    return left if i else '', ' '.join(text[i:j]), right if j < len(text) else ''


def spot(b, f, colour='C00000', font='Arial', size=14):
    """the same for a cell of the Excel, with the words of the question in colour"""
    left, words, right = around(b, f)
    plain = InlineFont(rFont=font, sz=size)
    strong = InlineFont(rFont=font, sz=size, b=True, color=colour)
    parts = [TextBlock(plain, left + ' ')] if left else []
    parts.append(TextBlock(strong, words))
    if right:
        parts.append(TextBlock(plain, ' ' + right))
    return CellRichText(*parts)


# ---------------------------------------------------------------- the answers go into the text
class Answers:
    """takes what people decided, changes the text, and keeps a list of what is left for the AI to do"""

    def __init__(self, book, work=()):
        self.book = book
        self.today = f'{datetime.date.today():%d %B %Y}'
        self.messages, self.settled, self.kept, self.still_open = [], [], [], []
        self.not_settled = {}
        self.work = list(work)
        self.history = table(book.path('checks', 'decisions.csv'))
        now = datetime.datetime.now().strftime('%Y-%m-%d %H%M%S')
        shutil.copytree(book.path('text'), book.path('history', now))  # the text as it was before

    def todo(self, b, what, scope='block', ar=''):
        self.work.append({'block': b.id if b else '', 'scope': scope, 'ar': ar, 'what': what})

    def correct(self, corrections):
        """whole passages that people wrote again (sheets of the first version)"""
        by = {passage_key(b): b for b in self.book.blocks() if b.en}
        for key, L in corrections.items():
            b = by.get(key)
            if not b:
                self.messages.append(f'a correction by {L[0][0]} was already used, or its passage has changed since')
                continue
            for who, _, note in L:
                if note:
                    self.todo(b, f'Note by {who} on this passage: {note}')
            texts = {t for _, t, _ in L if t}
            if len(texts) > 1:
                self.messages.append(f'passage {b.id}: {names_of(L)} wrote different English. Settle it between them.')
            elif texts:
                self.rewrite(b, curl(texts.pop()), L[0][0])

    def rewrite(self, b, new, who):
        was = b.en
        new += ''.join(' ' + x for x in re.findall(r'\{\{fn:\w+\}\}', was) if x not in new)
        b.f['en'] = new
        if re.search(r'\*|\^\^|\[\[|\{\{', was):
            self.todo(
                b,
                f'This passage was written again by {who} without the marks. Put the marks back where the words still '
                f'stand (*, **, ^^, [[ ]], {{{{fn: }}}}) and change nothing else. Before, it read: {was}',
            )
        for f in b.flags:
            if f.open and f.used not in new:
                f.level = 'D'
                f.why += f' The passage was written again by {who}, {self.today}.'
        self.settled.append(f'passage {b.id}: new English by {who}')

    def decide(self, decisions, shown=None, nobody=()):
        """decisions {key: [(who, answer, note)]}. An answer is the number of a suggestion, own words, or ?
        shown: {key: the suggestions as the sheet shows them}. nobody: keys that no person answered, where the
        suggestion is simply kept"""
        shown = shown or {}
        Q = {q.key: q for q in questions(self.book)}
        before = {r['key']: r for r in self.history}
        for key, L in decisions.items():
            q = Q.get(key)
            if not q and key in nobody:
                continue  # it is not open any more, and nobody says anything about it
            if not q:  # the passage was changed after the sheet was made, or the question is settled already
                q = self.same_question(shown.get(key), Q, decisions)
            if not q:
                self.too_late(L, before.get(key), shown.get(key))
                continue
            answers = {a for _, a, _ in L}
            said = said_by(L, shown.get(key) or [clean(q.items[0][1].used)] + [say_(o) for o in q.options])
            if len(answers) > 1 or '?' in answers:
                self.leave_open(q, said)
                continue
            answer = answers.pop()
            if answer.startswith(A_DATE):
                self.leave_open(q, said + ' (Excel made a date of this answer. Ask what was meant)')
                continue
            number = int(answer) if re.fullmatch(r'[1-9]', answer) else 0
            if number > len(q.options) + 1:
                self.leave_open(q, said + ' (there is no such suggestion)')
                continue
            self.settle(q, number, answer, L)

    @staticmethod
    def same_question(options, Q, decisions):
        """the open question that has just these suggestions, if there is exactly one. A sheet goes on fitting when
        only the Arabic around a question was repaired since it was made"""
        if not options:
            return None
        same = [
            q
            for q in Q.values()
            if q.key not in decisions and [clean(q.items[0][1].used)] + [say_(o) for o in q.options] == list(options)
        ]
        return same[0] if len(same) == 1 else None

    def too_late(self, L, row, options):
        """an answer for a question that is not open: nobody may lose their answer without being told"""
        answers = {a for _, a, _ in L}
        said = said_by(L, options)
        if row:
            if answers == {row['answer']}:
                return  # the same as what was decided
            self.messages.append(
                f'No. {row["no"]} was settled on {row["date"]} by {row["who"]} as “{words_of(row["answer"], options)}”. Now there is '
                f'another answer, {said}. The text was left as it is. Tell the person that the two differ, and ask '
                'which one should stand'
            )
        elif answers - {'1'}:
            about = f' It was about the words “{options[0]}”.' if options else ''
            self.messages.append(
                f'An answer was not used, because its question is not in the book any more: {said}.{about} The passage '
                'has changed since this Excel was made. Look whether the same place is still open under another number, '
                'and tell the person what happened to the answer'
            )

    def leave_open(self, q, said):
        self.not_settled[q.key] = said
        self.still_open.append(f'No. {q.no}: {said}')

    def settle(self, q, number, answer, L):
        names, note = names_of(L), notes_of(L)
        option = q.options[number - 2] if number > 1 else ''
        first_block, first = q.items[0]
        if '=>' in option:
            self.replace_everywhere(q, option, names)
        else:
            order = self.instruction(q, number, answer, option)
            for i, (b, f) in enumerate(q.items):
                new = '' if order or number == 1 else self.wording(f, number, answer)
                was = f.used
                if new:
                    self.exchange(q, b, f, new, number)
                    if number == 0 and i == 0:
                        self.todo(
                            b,
                            f'{names} wrote own words for No. {q.no}: "{answer}". They stand in the text now, in place of '
                            f'"{clean(was)}". Read the whole sentence with them. If they are a wording, make them fit the '
                            'sentence and compare it with the Arabic. If they are a remark or an instruction, put the old '
                            'words back and do what is asked',
                        )
                if f.level == 'R':
                    self.unmark(b, f, changed=bool(new))
                f.level = 'D'
                f.why = (
                    f'{f.why} Decided by {names}, {self.today}: {order or ("changed" if new else "kept")}.'
                    + (f' Note: {note}' if note else '')
                ).strip()
            if order:
                scope = 'book' if 'whole book' in order else 'chapter' if 'chapter' in order else 'block'
                self.todo(first_block, f'{order}. The question was: {q.ask}', scope, first.ar)
            elif note:
                self.todo(first_block, f'Note by {names} on the words "{clean(first.used)}": {note}')
            if number == 1:
                self.kept.append(q.no)
            else:
                now = f'work for you: {order}' if order else f'now "{clean(first.used)}"'
                self.settled.append(f'No. {q.no}: {now} ({names})')
        self.history.append(
            {
                'no': q.no,
                'key': q.key,
                'level': q.level,
                'answer': answer,
                'who': names,
                'remark': note,
                'date': self.today,
            }
        )

    @staticmethod
    def instruction(q, number, answer, option):
        """an answer that is an order for the AI and not a wording that can stand in the sentence"""
        if option.startswith('!'):
            return option[1:]
        if number == 0 and q.level == 'R' and re.search('[\u0621-\u064a]', answer):
            return f'The page says: {answer}. Correct the Arabic, take away the marks ⟦ ⟧, and translate it again'
        if number == 0 and len({f.used for _, f in q.items}) > 1:
            return f'In place of the words in the question: {answer}'
        return ''

    @staticmethod
    def wording(f, number, answer):
        return f.options[number - 2] if number > 1 and len(f.options) >= number - 1 else curl(answer)

    def exchange(self, q, b, f, new, number):
        """one wording takes the place of another in one passage"""
        field = next((x for x in ('en', 'who', 'sub') if f.used in b.f.get(x, '')), None)
        if not field:
            return
        if number == 0 and '[[' in f.used and '[' not in new:
            new += ' ' + re.search(r'\[\[.*?\]\]', f.used)[0]
        b.f[field] = b.f[field].replace(f.used, new, 1)
        f.used = new
        if b.show and norm(b.show) != norm(b.ar) and b.type in ('matn', 'hadith', 'saying', 'ayah'):
            self.todo(
                b,
                f'The question was: {q.ask} The answer: {clean(new)}. The Arabic that is printed (show) was corrected to '
                'fit the English before. Make it agree with the new English, with full vowel marks. ar is what the '
                'original book prints',
                ar=f.ar,
            )

    def unmark(self, b, f, changed):
        """a word of a poor scan is settled: its marks go, and the Arabic has to agree with the answer"""
        asked = norm(f.ar)
        settled = lambda m: m[1] if norm(m[1]) and norm(m[1]) in asked else m[0]
        for field in ('ar', 'show'):
            if field in b.f:
                b.f[field] = re.sub('⟦([^⟧]*)⟧', settled, b.f[field])
        if changed:
            self.todo(
                b,
                f'The scan was hard to read here ({f.ar}), and the answer is not what you read. Look at the picture '
                'again, correct the Arabic (ar:) so that it agrees with the answer, and take away the marks ⟦ ⟧',
                ar=f.ar,
            )

    def replace_everywhere(self, q, option, names):
        """the same words changed in the whole book, by the engine itself"""
        new, old, places = option.split('=>', 1)[1].strip(), q.items[0][1].used, 0
        for b in self.book.blocks():
            for x in ('en', 'who', 'sub'):
                if old in b.f.get(x, ''):
                    b.f[x] = b.f[x].replace(old, new).strip()
                    places += 1
        for _, f in q.items:
            f.level = 'D'
            f.used = new or f.ar
            f.why = f'{f.why} Decided by {names}, {self.today}: {say_(option)}.'
        self.settled.append(f'No. {q.no}: {say_(option)}, {places} places ({names})')

    def save(self):
        for c in self.book.chapters:
            c.save()
        file = lambda name: self.book.path('checks', name)
        put(file('decisions.csv'), HISTORY, self.history)
        put(file('not-settled.csv'), ['key', 'said'], [{'key': k, 'said': v} for k, v in self.not_settled.items()])
        put(file('to-do.csv'), WORK, table(file('to-do.csv')) + self.work)
        if self.kept:
            self.settled.insert(0, 'kept as it was: No. ' + ', '.join(map(str, sorted(self.kept))))


# ---------------------------------------------------------------- the glossary, and anything else that people wrote
def change_words(book, words, other):
    """-> (work for the AI, messages). words: [(Arabic, English, who, note)]. other: [(page, now, wanted, who, note)]"""
    G = book.glossary()
    work, messages, by = [], [], {}
    today = f'{datetime.date.today():%d %B %Y}'

    def todo(what, ar='', block='', scope='word'):
        work.append({'block': block, 'scope': scope, 'ar': ar, 'what': what})

    for ar, en, who, note in words:
        by.setdefault(ar, []).append((who, en, note))
    for ar, L in by.items():
        wanted = list(dict.fromkeys(curl(en) for _, en, _ in L if en))
        who, note = names_of(L), notes_of(L)
        g = next((g for g in G if g['ar'] == ar), None)
        if len(wanted) > 1:
            messages.append(
                f'glossary, {ar}: different answers ({", ".join(wanted)}). It was not changed. Ask which one it should be'
            )
            continue
        if not wanted:
            todo(f'Note by {who} on the glossary word {ar} ("{g["en"] if g else ""}"): {note}', ar)
            continue
        new = wanted[0]
        if g:
            was = f' and no longer "{g["en"]}"'
            g.update(en=new, also='', note=f'Decided by {who}, {today}. Before: {g["en"]}.')
        else:
            was = ' in the whole book (give it its forms in the glossary)'
            G.append({'ar': ar, 'forms': '', 'en': new, 'also': '', 'note': f'Added by {who}, {today}.'})
        todo(
            f'The glossary word {ar} is now "{new}"{was}. Use it in every passage below, in the right form for each '
            'sentence, in headings, verses and questions too. Where the Arabic word has another meaning in a passage, '
            'leave that passage as it is. The glossary is changed already'
            + (f'. Note by {who}: {note}' if note else ''),
            ar,
        )
        messages.append(f'glossary, {ar}: now "{new}" ({who})')
    if by:
        put(book.path('glossary.csv'), ['ar', 'forms', 'en', 'also', 'note'], G)

    flat = lambda t: re.sub(r'\W+', ' ', clean(t)).strip().casefold()
    for page, now, wanted, who, note in other:
        in_block = lambda b: any(flat(now) in flat(b.f.get(k, '')) for k in ('en', 'who', 'sub'))
        b = next((b for b in book.blocks() if in_block(b)), None) if now else None
        what = f'{who} wants a change' + (f' on page {page} of the working PDF' if page else '')
        what += (f'. Now: “{now}”' if now else '') + (f'. It should be: “{wanted}”' if wanted else '')
        what += (f'. Note: {note}' if note else '') + '. Compare it with the Arabic before you change it'
        todo(what, block=b.id if b else '', scope='block')
    return work, messages


def places(book, t):
    """the passages that a piece of work is about"""
    B = [b for b in book.blocks() if b.en]
    home = next((b for b in B if b.id == t['block']), None)
    if t['scope'] == 'word':
        g = next((g for g in book.glossary() if g['ar'] == t['ar']), None)
        form = form_of(g or {'ar': t['ar']})
        return [b for b in B if re.search(form, norm(b.ar))]
    if t['scope'] == 'block' or not home:
        return [home] if home else []
    if t['scope'] == 'chapter':
        chapter = next(c for c in book.chapters if home in c.blocks)
        return [b for b in chapter.blocks if b.en]
    ar = norm(t.get('ar', ''))
    forms = [form_of(g) for g in book.glossary()]
    forms = [f for f in forms if re.search(f, ar)]
    return [b for b in B if any(re.search(f, norm(b.ar)) for f in forms)] if forms else B
