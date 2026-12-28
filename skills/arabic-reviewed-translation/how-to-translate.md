# How to translate

Accuracy to what the author said comes before everything else. Readability comes second, and it is never bought by changing the meaning. People who read Arabic will check this.

## 1. Read the page

Open the picture of each page (`images/p001.png` and so on, in the folder of the book). If a word is small or unclear, cut out that part and enlarge it.

1. Type exactly what is printed, with every word, number and punctuation mark. Do not correct, modernise or complete anything, even where you are sure that the print is wrong or where a verse or hadith is worded differently from what you know.
2. Then compare your typing with the machine reading of the page (`ocr/p001.txt`). Wherever they differ, look at the picture again. The picture decides.
3. Leave out the running head, the page number and ornaments. Type vowel marks only where the print has them. Write ﷺ for the symbol. In a heading, put full vowel marks.
4. Footnotes only where the page has them. Never add one of your own.
5. Covers, empty pages, the publisher's page and the printed contents list are not translated. Put their numbers into `no_text` in `book.toml`.

## 2. Translate twice, then compare

For every passage make two versions in your mind before you write one down: the first as close to the Arabic as good English allows, the second as a careful English author would say it to a reader who has no Arabic. Where the two differ only in style, take the clearer one. Where they differ in meaning, take the one that the Arabic and the context support, and ask a question (part 4).

1. Translate everything and add nothing. Every sentence, chain of narration, reference, volume and page number is kept. A word that the reader needs and that is not in the Arabic stands in [square brackets].
2. Keep the strength of every statement. "It is said", "perhaps", "most scholars", "by consensus", "obligatory", "disliked" and "forbidden" are never exchanged for one another. Never soften a ruling and never make it harder.
3. Take special care with negations, exceptions (إلا، إنما، ما لم), conditions, and the person a pronoun refers to.
4. Use the words of `glossary.csv` every time, and add every fixed term of this book to it as you go. The person sees the glossary in the Excel and can change it there. `ar` is the Arabic, `forms` a search pattern without vowel marks that finds its forms (or empty), `en` the English as it stands in the book, `also` other English that is allowed (with `|` between), and `note` one short sentence for the reader if it is needed.
5. Verses: the meaning in plain English, in double quotation marks. Hadith and sayings: in full, in the wording the author gives.
6. Names with ʿ ʾ ā ī ū ḥ ṣ ḍ ṭ ẓ, and "ibn" in the middle of a name. Allah, Muhammad, Sharia, Hajj, Imam, Shaykh and surah without marks. Titles of books in *italics*, with volume and page as the author gives them: (7/273).
7. ﷺ stands wherever the Arabic has it. Other formulas are translated: "may Allah be pleased with him", "may Allah have mercy on him".
8. Plain, modern, complete sentences in British spelling, about 20 words on average. A long Arabic sentence may become two or three, as long as no condition is separated from its ruling. No long dashes, no ornament that is not in the Arabic. Curly quotation marks: “ ” and ‘ ’.
9. If the print seems wrong (a slip, a lost word, a wrong reference), translate what is printed and ask a level A question with the reading you suspect. Never correct in silence.

If you have web search, look up what you are not sure of: the source of a hadith, a name, a technical term. Do not trust your memory for a reference.

## 3. Write the text file

One file for each chapter in the folder `text`, named so that they sort in order: `01-introduction.txt`, `02-first-chapter.txt`. A blank line between passages. Every field on one line, however long.

    #header: The Second Chapter

    [chapter p30]
    ar: الْفَصْلُ الثَّانِي
    en: The Second Chapter
    sub: a subtitle, if the book has one

    [body p30]
    ar: the Arabic as it is printed
    en: the English
    ? B | الكلمات العربية | used: the English words | or: another wording // a third wording | ask: the question | why: the evidence

    [ayah p30]
    q: 39:3
    ar: ما نعبدهم إلا ليقربونا إلى الله زلفى
    en: “We worship them only so that they may bring us nearer to Allah.”

- The number after `p` is the number of the picture, and it is the page on which the passage begins.
- Kinds of passage: `chapter`, `section` (a heading inside a chapter), `item` (a small heading), `body` (an ordinary paragraph), `matn` (words of the text that the book explains, with `who:` for the line before it), `ayah` (a verse on its own line, with `q: surah:verse`, or `53:3-4` with `*` between the verses in the Arabic), `hadith`, `saying` (a quotation from a scholar), `footnote` (with `id: 1`), `date`, `ornament` (the sign at the end of the book, with no other line).
- A verse, hadith or saying of a few words in the middle of a sentence stays inside its paragraph. A verse inside Arabic text is written `﴿39:3|the wording﴾`.
- In the English: `*italics*`, `**bold lead words**`, `^^First:^^` for coloured lead words, `[[small reference]]`, `{{fn:1}}` where the Arabic has the mark of footnote 1.
- `show:` gives the Arabic to print, only where it has to differ from `ar:`.

## 4. The questions

A question is for a person who has little time. Ask only if the book would really change after the answer. Whatever the Arabic, the context or the sources can settle, settle it and write it down as a C.

- **A**: the meaning or a ruling changes with the choice, or the Arabic itself is in doubt.
- **B**: two good wordings that a reader would understand differently, and every important term of the book when it comes up for the first time.
- **C**: only a note. Nobody has to answer it.

Every A and B goes into the Excel, where a person picks one of your suggestions. Expect about three to eight in ten pages. Each one has:

- the Arabic words exactly as they stand in `ar:`
- `used:` the English words exactly as they stand in `en:`, letter for letter, long enough that another wording can take their place. This is always the wording you recommend
- `or:` one to three other wordings with ` // ` between them. Each must fit into the sentence as it is, because it is put there when it is picked. No comments here, and never "keep"
- `ask:` one or two short sentences in plain words, at most 30 words, with no terms of grammar
- `why:` what the print, the source or the dictionary has, with references

An option that begins with `!` is an instruction for you and not a wording: `!Use “loyalty” in the whole chapter`. If the same question comes up in several places, give each of them the same `| group: name` at the end, and it is asked once.

## 5. The second reader

When the checks are clear, go through everything once more as someone who did not make the translation and looks for faults only. Is every word of the Arabic in the English, and nothing more? Are the negations, exceptions, conditions and degrees the same? Do the pronouns point to the right person, is the right person speaking, and does each quotation end in the right place? Are names, numbers and references right? Would a reader without Arabic understand something that the author did not say? Repair every real fault, and turn every real doubt into a question.
