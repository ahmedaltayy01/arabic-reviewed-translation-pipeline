"""The front page: every word and every vowel sign at its place whatever the title is, and the choice that the person has."""

import itertools
import re
import shutil
import tempfile
import zipfile

import numpy as np
import pytest
from openpyxl import load_workbook
from PIL import Image

from conftest import SKILL, accept_all, engine, put_text, sheet
from core import cover, khatt, letters
from core.cover import INNER, LOWER, UPPER, Front, Room

FONTS = str(SKILL / 'fonts')
HANDS = list(khatt.HANDS)
PATH = {hand: str(SKILL / 'fonts' / khatt.HANDS[hand].font) for hand in HANDS}
THULUTH = PATH['thuluth']
TITLES = (
    'الْإِعْلَامُ بِتَوْضِيحِ نَوَاقِضِ الْإِسْلَامِ', 'كِتَابُ التَّوْحِيدِ', 'الْعَقِيدَةُ الْوَاسِطِيَّةُ', 'رِيَاضُ الصَّالِحِينَ', 'صَحِيحُ الْبُخَارِيِّ',
    'كَشْفُ الشُّبُهَاتِ', 'لُمْعَةُ الِاعْتِقَادِ', 'زَادُ الْمَعَادِ فِي هَدْيِ خَيْرِ الْعِبَادِ', 'تَفْسِيرُ الْقُرْآنِ الْعَظِيمِ', 'سِيَرُ أَعْلَامِ النُّبَلَاءِ',
)
NAMES = (
    'مُحَمَّدِ بْنِ عَبْدِ الْوَهَّابِ', 'عَبْدِ الْعَزِيزِ بْنِ مَرْزُوقٍ الطَّرِيفِيِّ', 'عَبْدِ اللَّهِ بْنِ عَبْدِ الرَّحْمَنِ السَّعْدِ', 'تَقِيِّ الدِّينِ أَحْمَدَ بْنِ تَيْمِيَّةَ',
    'شَمْسِ الدِّينِ الذَّهَبِيِّ', 'أَبِي عَبْدِ اللَّهِ مُحَمَّدِ بْنِ إِسْمَاعِيلَ بْنِ إِبْرَاهِيمَ الْبُخَارِيِّ',
)
LONG = (
    'فَصْلٌ فِي بَيَانِ أَنَّ مَا يَجْرِي عَلَى الْعَبْدِ مِنَ الْبَلَاءِ وَالْمِحَنِ وَالْمَصَائِبِ لَا يُنَافِي كَمَالَ التَّوَكُّلِ وَالرِّضَا بِقَضَاءِ اللَّهِ وَقَدَرِهِ',
    'Section Showing That What Befalls the Servant of Trials, Tribulations and Calamities Does Not Contradict the Perfection of '
    'Reliance and Contentment with the Decree of Allah',
)


def book(ar_1='', ar_2='', en='A Clear Exposition', author='Yaḥyā ibn Sharaf al-Nawawī', author_ar='يَحْيَى بْنِ شَرَفٍ النَّوَوِيِّ', note=(), **design):
    return {'title': {'ar_1': ar_1, 'ar_2': ar_2, 'en': en, 'note': note}, 'people': {'author': author, 'author_ar': author_ar}, 'edition': {}, 'design': design}


def page(cfg, state='', dpi=40, **design):
    front = Front({**cfg, 'design': {**cfg['design'], **design}}, state, FONTS, '', dpi)
    front.compose()
    return front


BOOKS = {
    'one word': book('الْإِعْلَامُ', 'بِتَوْضِيحِ نَوَاقِضِ الْإِسْلَامِ', 'A Clear Exposition of the Nullifiers of Islam'),
    'long': book(LONG[0], 'حَدِيثَانِ لِلتَّجْرِبَةِ', LONG[1]),
    'long author': book('الْأَدَبُ الْمُفْرَدُ', '', 'Explanation of Kitāb al-Tawḥīd', 'Abū ʿAbd Allāh Muḥammad ibn Ismāʿīl ibn Ibrāhīm al-Bukhārī', NAMES[-1]),
    'no author': book('مَجْمُوعُ الرَّسَائِلِ', 'الْجُزْءُ الْأَوَّلُ', 'A Collection of Short Treatises', '', ''),
    'no Arabic title': book('', '', 'Notes on the Creed of the Early Muslims'),
    'Urdu letters': book('سیرت النبی', 'پہلا حصہ', 'The Life of the Prophet', 'Shiblī Nuʿmānī', 'شبلی نعمانی'),
}
# odd titles, with the words that have to stand on the page if they are not the same
ODD = {
    'a sign of respect': (book('صِفَةُ صَلَاةِ النَّبِيِّ ﷺ', '', 'The Prophet’s ﷺ Prayer'), None),
    'a number': (book('الْأَرْبَعُونَ', 'الْجُزْءُ 25', 'Forty Hadiths, Part 25'), None),
    'a year': (book('فَتَاوَى عَامِ 1445هـ', '', 'Rulings of the Year 1445', 'Ibn Kathīr (d. 774 AH)', 'ابْنِ كَثِيرٍ (ت 774هـ)'), 'فَتَاوَى عَامِ 1445ه‍ ابْنِ كَثِيرٍ (ت 774ه‍)'),
    'brackets': (book('الْعَقِيدَةُ (الْجُزْءُ الْأَوَّلُ)', 'شَرْحُ «الْوَاسِطِيَّةِ»: دُرُوسٌ', 'The Creed (Part One): “Lessons”'), None),
    'no vowels': (book('شرح العقيدة الواسطية', 'لشيخ الإسلام ابن تيمية'), None),
    'some vowels': (book('شَرح العقيدَة', 'لشيخِ الإسلام'), None),
    'one letter': (book('ق', '', 'Qāf'), None),
    'one long word': (book('فَسَيَكْفِيكَهُمُ', 'الِاسْتِذْكَارُ', 'He Will Suffice You against Them'), None),
    'tanwin': (book('رِسَالَةٌ فِي جُزْءٍ', 'مُخْتَصَرًا مُفِيدًا', 'A Treatise in One Part'), None),
    'a small alif': (book('هَٰذَا ذَٰلِكَ', 'عَلَىٰ مُوسَىٰ', 'This and That'), None),
    'alif wasla': (book('ٱلْإِعْلَامُ بِٱسْمِ ٱللَّهِ'), None),
    'hamzas': (book('مَسَائِلُ شَيْءٍ وَضَوْءٍ', 'بَدْءُ مِلْءِ الْمُؤْمِنِ وَقِرَاءَةُ الْآدَابِ'), None),
    'the name of Allah': (book('تَوْحِيدُ اللَّهِ', 'وَالْحَمْدُ لِلَّهِ وَبِاللَّهِ', 'The Oneness of Allah'), None),
    'a Persian keyboard': (book('کتاب النبی', 'علی بن ابی طالب', author_ar='غلام احمد'), 'كتاب النبى على بن ابى طالب غلام احمد'),
    'joined forms': (book('ﻛﺘﺎﺏ ﺍﻟﺘﻮﺣﻴﺪ', 'ﷲ ﺍﻟﻌﻈﻴﻢ', author_ar=''), 'كتاب التوحيد الله العظيم'),
    'spaces and hidden signs': (book('  كِتَابُ\u00a0  التَّوْحِيدِ\u200f \n', '\u202bحَقُّ  اللَّهِ\u202c ', '  The Book\u00a0 of Tawḥīd\u200e ', author_ar=''), 'كِتَابُ التَّوْحِيدِ حَقُّ اللَّهِ'),
    'kashidas': (book('الْإِعْـــلَامُ', 'دارـ العلم', author_ar=''), 'الْإِعْلَامُ دار العلم'),
    'only the second line': (book('', 'بِتَوْضِيحِ نَوَاقِضِ الْإِسْلَامِ'), None),
    'no English': (book('كِتَابُ التَّوْحِيدِ', '', ''), None),
    'nothing but English': (book('', '', 'A Title Alone', '', ''), None),
    'an Arabic name alone': (book('الْمُوَطَّأُ', author='', author_ar='مَالِكٍ'), None),
    'an English name alone': (book('الْمُوَطَّأُ', author_ar=''), None),
    'a very long name': (
        book('الْمُسْنَدُ', '', 'The Musnad', 'Taqī al-Dīn Abū al-ʿAbbās Aḥmad ibn ʿAbd al-Ḥalīm ibn ʿAbd al-Salām ibn Taymiyyah al-Ḥarrānī al-Dimashqī', 'تَقِيِّ الدِّينِ أَبِي الْعَبَّاسِ أَحْمَدَ بْنِ عَبْدِ الْحَلِيمِ بْنِ عَبْدِ السَّلَامِ بْنِ تَيْمِيَّةَ الْحَرَّانِيِّ'),
        None,
    ),
    'English in the Arabic': (book('كِتَابُ Sahih al-Bukhari', '', 'The Book of التوحيد in Two Parts'), None),
    'letters of no font': (book('كِتَابُ الْعِلْمِ 知識', '', 'Knowledge 知識 😀', author_ar='😀'), 'كِتَابُ الْعِلْمِ'),
    'nothing that can be written': (book('知識', '\u064e \u200f', 'Knowledge', '', '😀'), ' '),
}


# ---------------------------------------------------------------- nothing is lost, and nothing is outside
@pytest.mark.parametrize('hand', HANDS)
@pytest.mark.parametrize('name', list(BOOKS))
def test_nothing_on_the_front_page_touches_a_frame(name, hand):
    """it is measured on the finished page: no cell of the lettering lies on the gold or the silver of a frame"""
    front = Front({**BOOKS[name], 'design': {'title_hand': hand}}, 'English translation', FONTS, '', 90)
    flat, raised = front.sheets()
    frames = np.maximum(flat[..., 0], flat[..., 2])
    assert (np.minimum(frames, raised) > 0.5).sum() == 0
    assert raised.max() == 1


def check_lines(front, title, lost=0):
    """all signs are there, inside the field, each by its own letter, not between the letter and its dots or hamza, and without
    two strokes that look like tanwin. The rows do not touch"""
    inks = [Room([(0, 0), (1, 0), (1, 1)], 0).ink(*row) for row in front.lettering]
    for a, b in itertools.combinations(inks, 2):
        assert not (a & b).any(), f'{title}: two rows touch'
    for ink in inks:
        rows, cols = np.nonzero(ink.any(1))[0] * Room.STEP, np.nonzero(ink.any(0))[0] * Room.STEP
        top, foot = (INNER, UPPER) if rows[0] < UPPER else (LOWER, cover.H - INNER)
        assert top + 2 < rows[0] and rows[-1] < foot - 2, f'{title}: ink above or below the field'
        assert INNER + 2 < cols[0] and cols[-1] < cover.W - INNER - 2, f'{title}: ink beside the field'
    for line, *_ in front.lettering:
        # the thuluth font writes some small alifs together with a stroke of the line
        drawn = len(line.signs) + sum(p.name == khatt.SMALL_ALIF for p in line.letters)
        assert drawn == sum(c in khatt.SIGNS for c in line.text), f'{title}: a sign is missing in {line.text}'
        if not line.look.seat:
            continue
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


@pytest.mark.parametrize(('hand', 'titles'), [('thuluth', (*TITLES, 'سُنَنُ أَبِي دَاوُدَ')), ('naskh', (*TITLES[1:4], *TITLES[7:9], 'بُلُوغُ الْمَرَامِ'))])
def test_no_vowel_sign_is_lost_on_the_front_page(hand, titles):
    for title in titles:
        words = title.split()
        one, two = (' '.join(words[:2]), ' '.join(words[2:])) if len(words) > 2 else (title, '')
        check_lines(page(book(one, two, author='', author_ar='', title_hand=hand)), title)


@pytest.mark.parametrize('hand', HANDS)
@pytest.mark.parametrize('name', list(ODD))
def test_odd_titles_are_set_as_well(name, hand):
    cfg, wanted = ODD[name]
    front = page(cfg, title_hand=hand)
    check_lines(front, name)
    said = ' '.join(khatt.bare(line.text) for line, *_ in front.lettering).replace('تَأْلِيفُ', ' ').split()
    wanted = wanted or ' '.join((cfg['title']['ar_1'], cfg['title']['ar_2'], cfg['people']['author_ar']))
    assert said == wanted.split()
    assert {line.path for line, *_ in front.lettering} <= {PATH[hand]}, 'another hand than the one that was chosen'
    assert front.high.out or not cfg['title']['en'], 'the English is missing'


def test_letters_of_other_languages_come_from_the_spare_font():
    """a line with a letter that the hand does not have is not mixed from two hands, and the name keeps its own"""
    front = page(BOOKS['Urdu letters'])
    title, name = front.lettering[:-1], front.lettering[-1]
    assert {line.path.rsplit('/')[-1] for line, *_ in title[:-1]} == {khatt.SPARE.font} and name[0].path == THULUTH


def test_a_title_that_suits_no_sign_still_gives_a_page(monkeypatch):
    """if no arrangement has room for every sign, the page is made all the same, and the search for one has an end"""
    seat = Front.seat
    monkeypatch.setattr(Front, 'seat', staticmethod(lambda rows, room: (seat(rows, room)[0], False)))
    front = page(book('كِتَابُ الْعِلْمِ', author='', author_ar=''))
    assert len(front.lettering) in (1, 2) and front.tries < 170


# ---------------------------------------------------------------- the words
def test_characters_that_are_not_written():
    for typed, meant in (
        ('الإعـــلام', 'الإعـلام'), ('دارـ', 'دار'), ('ـكتاب', 'كتاب'), ('1445هـ', '1445ه\u200d'), ('شيـء', 'شي\u200dء'),
        ('\u202bكتاب\u202c\u200f', 'كتاب'), ('\ufeffكتاب\u00a0 العلم', 'كتاب العلم'), ('مَسْـُٔولًا', 'مَسْئُولًا'), ('ا\u0655يمان', 'إيمان'),
        ('ﷲ ﷺ', 'الله ﷺ'), ('ﻻ', 'لا'), ('', ''),
    ):
        assert khatt.clean(typed) == meant, typed
    assert khatt.usual('علی گیلانی کتاب') == 'على گيلانى كتاب'


@pytest.mark.parametrize('hand', HANDS)
def test_numbers_are_read_from_left_to_right(hand):
    line = khatt.Line(PATH[hand], 'الْجُزْءُ 25')
    x = {c: p.middle()[0] for p in line.letters for c in line.text[p.at]}
    assert x['2'] < x['5'] < x['ء'] < x['ا']
    line = khatt.Line(PATH[hand], '٤٠ حديثا')
    x = {c: p.middle()[0] for p in line.letters for c in line.text[p.at]}
    assert x['ح'] < x['٤'] < x['٠']
    # the other way round in an English line
    shaped = letters.written('The التوحيد 2', str(SKILL / 'fonts' / 'Cinzel_700Bold.ttf'), False)
    x = {at: x for _, _, x, _, at, _, _ in shaped}
    assert x[0] < x[10] < x[4] < x[12]  # The, dal, alif, 2


@pytest.mark.parametrize('hand', HANDS)
def test_a_font_adds_nothing_to_the_letters(hand):
    """the thuluth font fills holes with small letters, and one of them over a ha looks like a damma. The naskh font writes a
    small alif over every ى. What is not in the text is left out"""
    plain = 'سصطعحملهدروى'  # no dots and no hamza
    for a, b, c in itertools.product(plain, plain, plain):
        for text in (a + b + c, a + khatt.KASHIDA * 3 + b + c):
            for path, name, *_ in letters.written(text, PATH[hand], True):
                assert len(khatt.outline(path, name)) == 1, f'{text}: {name} has a loose part'
    for text, signs in (('هُوَ', 2), ('طه', 0), ('فِيهِ', 2), ('فَتَاوَى', 3), ('عَلَىٰ', 3)):
        line = khatt.Line(PATH[hand], text, want=3)
        assert len(line.signs) == signs, text


def test_a_small_alif_at_the_end_of_a_word_has_no_stroke_under_it():
    for text, name in ('عَلَىٰ', khatt.ALONE), ('اللَّٰهِ', khatt.ALONE), ('ذَٰلِكَ', khatt.ALONE), ('هَٰذَا', khatt.SMALL_ALIF):
        line = khatt.Line(THULUTH, text)
        assert name in [p.name for p in line.letters + line.signs], text
        assert (khatt.SMALL_ALIF in [p.name for p in line.letters]) == (name == khatt.SMALL_ALIF), text


def test_the_marks_of_a_letter_never_move():
    """some fonts keep a hamza as a mark, like the vowel signs. One that moves makes another letter"""
    path = str(SKILL / 'fonts' / 'ScheherazadeNew_700Bold.ttf')
    F = letters.font(path)
    line = khatt.Line(path, 'أدَبُ إِمَامٍ آمَنَ').copy()
    marks = [p for p in line.letters if p.name in F.marks]
    assert len(marks) == 3 and len(line.signs) == 7
    before = [(p.x, p.y) for p in marks]
    line.sit()
    assert before == [(p.x, p.y) for p in marks]


@pytest.mark.parametrize('hand', HANDS)
def test_every_sign_stays_with_its_letter(hand):
    """a sign on the wrong side of its letter, or by another letter, would be another word"""
    under = {n for c, n in letters.font(PATH[hand]).chars.items() if c in (0x650, 0x64D)}
    count = 0
    for text in (*TITLES, 'الْإِبَانَةُ', 'زَادَ رَاحَةً'):
        line = khatt.Line(PATH[hand], text, khatt.Look(**khatt.HANDS[hand].look), stroke=khatt.HANDS[hand].stroke)
        before = [p.middle() for p in line.signs]
        line.finish()
        ink = line.grid.lay(line.letters, line.look.pen)
        for p, (x0, y0) in zip(line.signs, before):
            count += 1
            x, y = p.middle()
            own = [q.box() for q in line.letters if q.at == p.at]
            assert own, f'{text}: a sign without a letter'
            away = max(0, min(b[0] for b in own) - x, x - max(b[2] for b in own))
            assert away < 0.25, f'{text}: {p.name} stands {away:.2f} away from its letter'
            assert p.over == (p.name not in under), f'{text}: {p.name} is on the wrong side'
            assert p.over or y < y0 + 0.06, f'{text}: {p.name} was moved up'
            me = line.grid.lay([p], line.look.sign_pen)
            others = line.grid.lay([q for q in line.signs if q is not p], line.look.sign_pen)
            assert not (me & (ink | others)).any(), f'{text}: {p.name} touches other ink'
            # not past the next letter, as the sukun of a ra once stood on the far side of the alif after it
            after = line.bodies.get(p.group + 1)
            assert not after or x > min(after[1], line.head(p)[0]) - 0.08, f'{text}: {p.name} is beyond the next letter'
            if p.over:  # nor over the head of a leaning lam alif beside it, as the fatha of the ba in al-Ibānah
                row = round(float(line.ceiling - y) / khatt.STEP)
                left, right = line.sides.get(p.group - 1, ([1e9] * 999, 0))[0][row], line.sides.get(p.group + 1, (0, [-1e9] * 999))[1][row]
                assert right - 0.12 < x < left + 0.12, f'{text}: {p.name} stands over a neighbour'
        for (p, a), (q, b) in itertools.combinations(zip(line.signs, before), 2):
            if p.over == q.over and 0.05 < abs(a[0] - b[0]) < 0.9:
                assert (p.middle()[0] - q.middle()[0]) * (q.of - p.of or a[0] - b[0]) > 0, f'{text}: {p.name} and {q.name} changed places'
    assert count > 90


@pytest.mark.parametrize('hand', HANDS)
@pytest.mark.parametrize('text', (
    'مُحَمَّدِ', 'مُحَمَّدٍ', 'مُحَمَّدِ بْنِ عَبْدِ الْوَهَّابِ', 'أَحْمَدَ بْنِ مُحَمَّدٍ', 'الَّذِي هُوَ حَقُّ اللَّهِ', 'النُّسُكُ', 'سِيَرُ أَعْلَامِ النُّبَلَاءِ', 'دَلَائِلُ النُّبُوَّةِ',
    'شَمْسِ الدِّينِ الذَّهَبِيِّ', 'مِنْهَاجُ السُّنَّةِ النَّبَوِيَّةِ', 'حَتَّى', 'لَعَلَّكُمْ', 'مِنْ أَدِلَّةِ الْأَحْكَامِ',
))  # fmt: skip
def test_a_shadda_is_read_on_its_own_letter_with_its_own_vowel(text, hand):
    """a fatha under its shadda would be a kasra, and beside the shadda of the next letter it would go with that one"""
    front = Front(book(title_hand=hand), '', FONTS, '', 40)
    for look in front.EVEN, front.SECOND, front.NAME:
        line = front.line(text, **look).finish()
        over = [p for p in line.signs if p.over]
        for s in filter(line.shadda, over):
            (x, y), a = s.middle(), s.box()
            for v in over:
                b, higher = v.box(), v.middle()[1] - y
                shared = min(a[2], b[2]) - max(a[0], b[0])
                if line.mates(s, v):
                    assert higher > (0.04 if shared > 0 else -0.09), f'{text}: a vowel under its shadda'
                elif v is not s and v.at != s.at:
                    assert shared < 0.2 * min(a[2] - a[0], b[2] - b[0]) or abs(higher) > 0.27, f'{text}: a shadda with the vowel of another letter'
            if line.text[s.of] == 'ل' and line.text[s.of - 1] == 'ا':
                assert x < line.head(s)[1] + 0.05, f'{text}: the shadda seems to stand on the alif'
        for word, signs in itertools.groupby(sorted(over, key=lambda p: (p.group, -p.middle()[0])), lambda p: p.group):
            assert 'حم' not in text or (own := [p.of for p in signs]) == sorted(own), f'{text}: the signs are in another order than the letters'


def test_a_sign_knows_its_letter_also_where_several_are_one_shape():
    line = khatt.Line(THULUTH, 'الْحَمْدُ')
    assert [line.text[i] for i in sorted(p.of for p in line.signs)] == ['ل', 'ح', 'م', 'د']
    assert len({p.at for p in line.signs}) < 4


def test_the_signs_of_a_low_word_stand_over_their_letters():
    """without a tall letter in the line they once were pressed down and aside"""
    for text in 'عُمَرَ', 'تَحَدِّي', 'شَرْحُ', 'تَقِيِّ':
        line = khatt.Line(PATH['naskh'], text, khatt.Look(**khatt.HANDS['naskh'].look)).finish()
        for p in line.signs:
            own = [q.box() for q in line.letters if q.at == p.at]
            assert min(b[0] for b in own) - 0.03 < p.middle()[0] < max(b[2] for b in own) + 0.03, f'{text}: {p.name}'


# ---------------------------------------------------------------- spacing and size
@pytest.mark.parametrize('hand', HANDS)
def test_the_distance_between_words_is_the_larger_one(hand):
    """in every line. The nearest ink of two neighbours is measured, in any direction"""

    def near(a, b):
        a, b = (np.stack(np.nonzero(x), 1)[::3] for x in (a, b))
        return min(np.sqrt(((a[i : i + 400, None] - b[None]) ** 2).sum(2)).min() for i in range(0, len(a), 400)) / 100

    front = Front(book(title_hand=hand), '', FONTS, '', 40)
    for look, texts in (front.BOLD, TITLES), (front.EVEN, TITLES), (front.SECOND, TITLES), (front.NAME, NAMES):
        for text in texts:
            line = front.line(text, **look)
            g, by = khatt.Grid(line.left - 0.1, line.foot - 0.1, line.right + 0.1, line.top + 0.1, 0.01), {}
            for p in line.letters:
                by.setdefault(p.group, []).append(p)
            inks = [(by[k][0].word, g.lay(by[k], line.look.pen)) for k in sorted(by)]
            gaps = [(v != w, near(a, b)) for (v, a), (w, b) in itertools.pairwise(inks)]
            assert min(d for new, d in gaps if new) > 0.16, f'{text}: two words run together'
            inside, between = sorted(d for new, d in gaps if not new), min(d for new, d in gaps if new)
            assert not inside or inside[len(inside) // 2] < min(0.16, between), f'{text}: the letters of a word stand apart'
            # as the alif in the middle of Ibrāhīm once stood behind the whole tail of the ra
            assert not inside or texts is TITLES or inside[-1] < between, f'{text}: a word falls into two'


@pytest.mark.parametrize('hand', HANDS)
def test_in_a_name_no_tail_passes_under_the_next_word(hand):
    """as the tail of the last zay in al-Azīz under the next word, so that the two seemed to be one"""
    front = Front(book(title_hand=hand), '', FONTS, '', 40)
    for look, texts in (front.NAME, (*NAMES, 'عُمَرَ بْنِ كَثِيرٍ')), (front.SECOND, ('فِي هَدْيِ خَيْرِ الْعِبَادِ', 'مِنْ كَلَامِ سَيِّدِ الْمُرْسَلِينَ')):
        for text in texts:
            line, ends = front.line(text, **look), {}
            for p in line.letters:
                for edge, _, small in p.islands():
                    low = edge[edge[:, 1] < khatt.LINE[1] - 0.02][:, 0]
                    if not small and len(low):
                        a, b = ends.get(p.word, (1e9, -1e9))
                        ends[p.word] = min(a, low.min()), max(b, low.max())
            for v, w in itertools.pairwise(sorted(ends)):
                assert ends[v][0] - ends[w][1] > look['strip'] - 0.03, f'{text}: word {v + 1} passes under the next'


def test_a_letter_may_stand_over_the_tail_of_the_one_before_it():
    line = khatt.Line(PATH['naskh'], 'نَوَاقِضُ')
    waw = next(p for p in line.letters if line.text[p.at] == 'و').box()
    alif = next(p for p in line.letters if line.text[p.at] == 'ا').box()
    assert waw[0] < alif[2] < waw[2]


@pytest.mark.parametrize('hand', HANDS)
def test_the_name_of_the_author_takes_its_field(hand):
    for name in NAMES:
        front = page(book('', '', author_ar=name, title_hand=hand))
        by, *rows = front.lettering
        wide = [(line.right - line.left) * em for line, em, _, _ in rows]
        assert max(wide) > 94, f'{name}: {max(wide):.0f} mm of 106'
        assert min(em for _, em, _, _ in rows) > 1.35 * by[1]


def test_the_title_fills_its_field(monkeypatch):
    """a short title is stacked and stretched until its field is full. It stands there alone: the two crests belong to the
    English"""
    crests, draw = [], cover.A.crest
    monkeypatch.setattr(cover.A, 'crest', lambda *a: (crests.append(a), draw(*a)))

    def rows(*title):
        crests.clear()
        front = page(book(*title, author='', author_ar=''))
        assert len(crests) == 2
        inks = np.any([Room([(0, 0), (1, 0), (1, 1)], 0).ink(*row) for row in front.lettering], 0)
        high, wide = (np.nonzero(inks.any(k))[0] * Room.STEP for k in (1, 0))
        return [khatt.bare(line.text) for line, *_ in front.lettering], high[-1] - high[0], wide[-1] - wide[0], front.lettering

    said, high, wide, lines = rows('كِتَابُ الْعِلْمِ')
    assert said == ['كِتَابُ', 'الْعِلْمِ'] and high > 64 and wide > 70
    assert all(line.strokes for line, *_ in lines)
    said, high, wide, lines = rows('تَحَدِّي أَهْلِ الْإِلْحَادِ', 'وَالطُّغْيَانِ')
    assert said == ['تَحَدِّي', 'أَهْلِ الْإِلْحَادِ', 'وَالطُّغْيَانِ'] and high > 64 and wide > 95
    assert lines[0][1] == lines[1][1] > 1.3 * lines[2][1]  # the first part is the large one


def test_a_title_too_full_for_its_signs_is_made_smaller():
    """the kasra under the last letters needs room under the row. It once stood in the English field instead"""
    front = page(book('صَحِيحُ الْبُخَارِيِّ', author='', author_ar=''))
    line, em, _, base = front.lettering[-1]
    under = [p for p in line.signs if not p.over]
    assert len(under) == 2 and all(base - p.box()[1] * em < 110 for p in under)


def test_rows_end_where_it_reads_well():
    def rows(text, n):
        return cover.rows_of(text.split(), n, lambda w: len(w) + 1)

    assert rows('ʿAbdullāh ibn ʿAbd al-Raḥmān al-Saʿd', 2) == ['ʿAbdullāh', 'ibn ʿAbd al-Raḥmān al-Saʿd']
    assert rows('Aḥmad ibn ʿAbd al-Ḥalīm Ibn Taymiyyah', 2) == ['Aḥmad ibn ʿAbd al-Ḥalīm', 'Ibn Taymiyyah']
    assert rows('The Book of Knowledge', 2) == ['The Book', 'of Knowledge']
    assert rows('سُنَنُ أَبِي دَاوُدَ', 2) == ['سُنَنُ', 'أَبِي دَاوُدَ']
    assert rows('The Pilgrimage of the Prophet ﷺ', 3)[-1] == 'the Prophet ﷺ'
    assert rows('The Creed (Part One) Explained', 2) == ['The Creed', '(Part One) Explained']
    assert rows('One', 1) == ['One'] and rows('One', 2) is None
    many = rows('word ' * 90, 9)  # a very long title is no reason to wait
    assert [len(r.split()) for r in many] == [10] * 9


# ---------------------------------------------------------------- strokes
def test_a_stroke_is_drawn_out_in_its_middle():
    """its two ends stay as they are in the font, so that they meet the letters without a step"""
    line = khatt.Line(THULUTH, 'الْإِلْحَادِ', want=3.6)
    (stroke,) = line.strokes
    edge = khatt.outline(THULUTH, stroke.name)[0][0]
    drawn = stroke.drawn(edge)
    assert stroke.wide > 1.5 and len(drawn) > len(edge)
    assert abs(np.ptp(drawn[:, 0]) - np.ptp(edge[:, 0]) - stroke.long * (stroke.wide - 1)) < 0.01
    for end, sign in ((edge[:, 0].min(), 1), (edge[:, 0].max(), -1)):
        there = drawn[:, 0].min() if sign == 1 else drawn[:, 0].max()
        natural = {round(float(y), 3) for x, y in edge if abs(x - end) < 0.012}
        kept = {round(float(y), 3) for x, y in drawn if abs(x - there) < 0.014}
        assert natural <= kept


@pytest.mark.parametrize('hand', HANDS)
def test_a_short_stroke_is_one_of_the_font(hand):
    """a calligrapher draws a short stroke in another form than a long one, and so do these fonts"""
    used = set()
    for want in np.arange(1.5, 2.7, 0.05):
        line = khatt.Line(PATH[hand], 'الْإِلْحَادِ', want=want, stroke=khatt.HANDS[hand].stroke)
        assert abs(line.right - line.left - want) < 0.05 or not line.strokes
        used |= {p.name for p in line.strokes if 0.6 < p.wide < 1.6}
    assert len(used) >= 3


def test_a_word_is_stretched_where_a_calligrapher_would_do_it():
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
    assert khatt.joints('مِلْءُ') == [(2, 3)] and khatt.joints('ق:') == []  # nor is a stroke drawn out to a hamza or a colon
    assert between('الْعِـلْمِ') == 'عـ'  # a kashida in the settings decides it
    natural = khatt.Line(THULUTH, 'الْإِعْلَامُ')
    assert not natural.strokes
    for want in (2.0, 2.3, 2.6):
        line = khatt.Line(THULUTH, 'الْإِعْلَامُ', want=want)
        assert abs(line.right - line.left - want) < 0.03 and len(line.strokes) == 1
    # it is never drawn out beyond what looks natural, and the text stays what it was
    far = khatt.Line(THULUTH, 'الْإِعْلَامُ', want=9)
    assert far.right - far.left < 3.4 and far.text == 'الْإِعْلَامُ'


# ---------------------------------------------------------------- the English
def test_long_notes_are_broken_and_short_ones_are_not():
    said = '*A commentary on the book of* Shaykh al-Islām Muḥammad ibn ʿAbd al-Wahhāb *with the notes of several scholars of the past century*'
    front = page(book('', note=[said]))
    rows, size = front.notes()
    assert len(rows) == 2 and all(wide < 106 for _, wide in rows) and size >= 10.5
    assert ''.join(p.text for parts, _ in rows for p in parts).replace(' ', '') == said.replace('*', '').replace(' ', '')
    slanted = {p.text.strip() for parts, _ in rows for p in parts if 'Italic' in p.shaped[0][0]}
    assert 'commentary' in slanted and 'Muḥammad' not in slanted
    assert len(page(book('', note='one line that is no list')).notes()[0]) == 1
    full = page(book('', note=['a line of it'] * 14, en=LONG[1]))
    assert len(full.notes()[0]) == 14 and full.high.out and len(full.flat.out) > 14 * 3


def test_the_plate_at_the_foot_stays_inside_the_border(monkeypatch):
    fields, draw = [], cover.A.field
    monkeypatch.setattr(cover.A, 'field', lambda *a: (fields.append(a), draw(*a))[1])
    for state in 'English translation', 'Draft of the English translation for the second review by the committee of the centre, not for sale ' * 2:
        fields.clear()
        page(book(''), state)
        x, y, half, *_ = fields[-1]
        assert y == cover.H - cover.EDGE and 15 < half < 57  # the corners begin 22 mm from the edge of the page


# ---------------------------------------------------------------- colours, and a font of the person
def test_the_colours_have_names():
    def colour(said):
        return Front(book('', front_colour=said), '', FONTS).accent

    assert colour('green') == colour(' Green ') == cover.COLOURS['green'] != cover.COLOURS['red']
    assert colour('') == colour(None) == colour('purple') == colour(['green']) == colour('red') == cover.COLOURS['red'] == '#5E141B'
    assert colour('#0E3B2E') == '#0E3B2E'
    hand = lambda said: Front(book('', title_hand=said), '', FONTS).hand[1]
    assert hand('Naskh ') == PATH['naskh'] and hand('kufi') == hand('') == hand(None) == THULUTH  # kufi was there until 1.8


def test_the_title_can_stand_in_a_font_of_the_person(started, tmp_path, monkeypatch):
    from core.book import Book

    monkeypatch.setattr(tempfile, 'tempdir', str(tmp_path))
    to = put_text(started)
    settings = (to / 'book.toml').read_text(encoding='utf-8')
    draw = lambda: cover.front_page(Book(str(to)).cfg, '', FONTS, str(to), 60)
    change = lambda key, value: (to / 'book.toml').write_text(re.sub(rf'(?m)^{key} = .*$', f'{key} = {value}', settings), encoding='utf-8')
    usual = draw()
    assert usual[:3] == b'\xff\xd8\xff'  # a JPEG picture
    assert len(list((tmp_path / 'arabic-front-pages').iterdir())) == 1 and draw() == usual  # it is kept for the next time
    change('title_font', '"mine.ttf"')
    assert draw() == usual  # the file is not there
    spare = SKILL / 'fonts' / 'ScheherazadeNew_700Bold.ttf'
    shutil.copy(spare, to / 'mine.ttf')
    own = draw()
    assert own != usual
    web = letters.TTFont(spare)
    web.flavor = 'woff'
    web.save(to / 'mine.ttf')
    assert draw() == own  # a font as it lies on a web page
    (to / 'mine.ttf').write_bytes(b'this is not a font')
    assert draw() == usual  # a file that cannot be used
    change('title_font', '"text"')
    assert draw() == usual  # a folder
    seen = {usual}
    for key, value in ('title_hand', '"naskh"'), ('front_colour', '"green"'), ('front_colour', '"brown"'), ('front_colour', '"#13284F"'):
        change(key, value)
        seen.add(draw())
    assert len(seen) == 5


# ---------------------------------------------------------------- the choice, when the review is done
def test_the_picture_of_the_choices(tmp_path):
    cfg = BOOKS['one word']
    picture, hands = cover.choices(cfg, 'English translation', FONTS)
    (tmp_path / 'six.jpg').write_bytes(picture)
    im = Image.open(tmp_path / 'six.jpg').convert('RGB')
    assert hands and im.size == (1912, 1836)
    # the red, the green and the brown, in both rows
    at = lambda x, y: im.resize((im.width // 8, im.height // 8), Image.Resampling.BOX).getpixel((x // 8, y // 8))
    for y in 200, 1110:
        red, green, brown = (at(28 + 628 * k + 130, y) for k in range(3))
        assert red[0] > 2 * red[1] and green[1] > 1.3 * green[0] and brown[0] > 1.3 * brown[2] and brown[1] > 1.3 * red[1]
    shutil.copy(SKILL / 'fonts' / 'ScheherazadeNew_700Bold.ttf', tmp_path / 'mine.ttf')
    picture, hands = cover.choices({**cfg, 'design': {'title_font': 'mine.ttf'}}, '', FONTS, str(tmp_path))
    (tmp_path / 'three.jpg').write_bytes(picture)
    assert not hands and Image.open(tmp_path / 'three.jpg').size == (1912, 925)


def test_the_front_page_is_chosen_when_the_review_is_done(reviewed, tmp_path_factory):
    """the whole way in a chat that has nothing but the Excel: the answers, the picture with the choices, the choice, the
    files. Later changes do not ask again"""
    empty = tmp_path_factory.mktemp('choice')
    out = empty / 'books' / 'print' / 'output'
    said = engine(empty, 'answer', sheet(reviewed))
    assert 'Show the person this picture: books/print/output/print-covers.jpg' in said and 'red, green or brown' in said
    assert 'thuluth or naskh' in said and 'is finished' not in said
    assert [f.name for f in out.iterdir()] == ['print-covers.jpg']  # no file is final before the choice
    for wrong, why in (('purple naskh', 'Not known: purple'), ('green red', 'one colour'), ('', 'one colour'), ('kufi', 'Not known: kufi')):
        assert why in engine(empty, 'cover', 'print', *wrong.split(), fails=True)
    said = engine(empty, 'cover', 'print', 'Green,', 'naskh')
    assert 'The front page is green, in naskh' in said and 'the book is finished' in said and 'has not chosen' not in said
    assert {f.name for f in out.iterdir()} == {'print-covers.jpg', 'print.pdf', 'print.docx', 'print-review.xlsx'}
    settings = (empty / 'books' / 'print' / 'book.toml').read_text(encoding='utf-8')
    assert 'front_colour = "green"' in settings and 'title_hand = "naskh"' in settings
    with zipfile.ZipFile(out / 'print.docx') as z:
        green = z.read('word/media/image1.jpg')
    # the choice travels in the Excel, and one part of it can be changed alone
    other = tmp_path_factory.mktemp('later')
    said = engine(other, 'answer', out / 'print-review.xlsx')
    assert 'the book is finished' in said and 'covers' not in said
    with zipfile.ZipFile(other / 'books' / 'print' / 'output' / 'print.docx') as z:
        assert z.read('word/media/image1.jpg') == green
    assert 'The front page is brown, in naskh' in engine(other, 'cover', 'print', 'brown')
    with zipfile.ZipFile(other / 'books' / 'print' / 'output' / 'print.docx') as z:
        assert z.read('word/media/image1.jpg') != green
    assert load_workbook(other / 'books' / 'print' / 'output' / 'print-review.xlsx')


def test_a_choice_before_the_end_waits_for_it(started, reviewed):
    """a person can say what they want at any time. Nothing is built while questions are open"""
    assert 'used when the book is finished' in engine(started, 'cover', 'print', 'brown')
    assert 'used when the book is finished' in engine(reviewed, 'cover', 'print', 'green', 'thuluth')
    assert not (reviewed / 'books' / 'print' / 'output' / 'print.docx').exists()
    said = engine(reviewed, 'answer', 'print', 'rest')
    assert 'the book is finished' in said and 'picture' not in said


def test_a_part_of_a_book_is_no_time_to_choose(reviewed):
    """a long book is reviewed in portions. The question comes once, at the end"""
    settings = reviewed / 'books' / 'print' / 'book.toml'
    text = settings.read_text(encoding='utf-8')
    last = int(re.search(r'(?m)^last_page = (\d+)', text)[1])
    settings.write_text(re.sub(r'(?m)^last_page = \d+', f'last_page = {last + 3}', text), encoding='utf-8')
    said = engine(reviewed, 'answer', 'print', 'rest')
    assert 'Write "go on"' in said and 'covers' not in said
    assert (reviewed / 'books' / 'print' / 'output' / 'print.docx').exists()


def test_without_outlines_nothing_is_asked(reviewed, monkeypatch, capsys):
    """where the front page cannot be drawn, there is nothing to choose, and the files are made at once"""
    import engine as commands

    monkeypatch.setattr(commands.project, 'BOOKS', str(reviewed / 'books'))
    monkeypatch.setattr(letters, 'harfbuzz', lambda: (_ for _ in ()).throw(OSError('not here')))
    monkeypatch.setattr(letters, 'loaded', lambda *a: (_ for _ in ()).throw(OSError('not here')))
    built = []
    monkeypatch.setattr(commands, 'build', built.append)
    commands.covers(['print'])
    assert built == [['print']] and 'picture' not in capsys.readouterr().out


@pytest.mark.parametrize(
    ('before', 'after'),
    [
        ('[design]\nfront_colour = ""   # a remark\ntitle_hand = \'kufi\'\n', '[design]\nfront_colour = "green" # a remark\ntitle_hand = "naskh"\n'),
        ('[design]\ncolour = "#000"\n\n[scan]\nfront_colour = "red"\n', '[design]\ntitle_hand = "naskh"\nfront_colour = "green"\ncolour = "#000"\n\n[scan]\nfront_colour = "red"\n'),
        ('[title]\nen = "x"', '[title]\nen = "x"\n[design]\ntitle_hand = "naskh"\nfront_colour = "green"\n'),
        ('[ design ]\r\ntitle_hand="thuluth"#x\r\n', '[ design ]\nfront_colour = "green"\ntitle_hand="naskh"  #x\n'),
    ],
)
def test_settings_are_changed_and_the_rest_stays(tmp_path, before, after):
    from types import SimpleNamespace

    from core import project

    (tmp_path / 'book.toml').write_bytes(before.encode())
    b = SimpleNamespace(path=lambda *parts: str(tmp_path.joinpath(*parts)))
    project.settle(b, front_colour='green', title_hand='naskh')
    assert (tmp_path / 'book.toml').read_text(encoding='utf-8') == after


def test_the_first_page_of_both_files_is_the_one_that_was_chosen(reviewed):
    accept_all(reviewed)
    engine(reviewed, 'cover', 'print', 'brown', 'naskh')
    said = engine(reviewed, 'answer', 'print', 'rest')
    assert 'the book is finished' in said
    from core.book import Book

    b = Book(str(reviewed / 'books' / 'print'))
    wanted = cover.front_page(b.cfg, b.cfg['edition'].get('state', ''), FONTS, b.dir)
    with zipfile.ZipFile(reviewed / 'books' / 'print' / 'output' / 'print.docx') as z:
        assert z.read('word/media/image1.jpg') == wanted
