# Arabic Reviewed Translation Pipeline

A skill for Claude that translates an Arabic book, even a scan, into English. Its quotations are looked up in Shamela, and the words that matter are decided by people, in an Excel sheet. There is a one page guide to print or send on: [GUIDE.pdf](GUIDE.pdf).

![A page of a scan, and the same page in English](pages.png)

![The Excel with the choices of words](excel.png)

## Add it to Claude, once

1. Download [`arabic-reviewed-translation.zip`](arabic-reviewed-translation.zip).
2. In Claude on the web or in the desktop app, open **Plugins**, then **Add**, then **Upload plugin**, and choose the zip. If you have an older version, remove it first.
3. [Connect Shamela](https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName=Shamela&connectorUrl=https%3A%2F%2Fmcp.shamela.ws) with one click and confirm the window that opens. It is free and needs no account. If you forget it, Claude gives you the same link when you attach your first book. The plugin also brings **quran**, which is optional.

Code execution and file creation has to be switched on in the settings under Capabilities.

In Claude Code: `/plugin install arabic-reviewed-translation --marketplace ahmedaltayy01/arabic-reviewed-translation-pipeline`

## Use it

1. **Upload the book.** Attach a PDF, or pictures of the pages, to a new chat and write "Translate this book." If it stops partway through a long book, write "go on".
2. **Fill in the Excel.** You get a working PDF and an Excel with two parts. *Review decisions* has the doubtful words, with the same numbers as in the PDF and suggestions to pick from. *Glossary* has the words that are translated in the same way in the whole book. Leave a yellow cell empty if the English is right. You can share the Excel and fill it in together: each person can do a part, because an empty cell counts as no opinion, and only real answers that differ leave a question open.
3. **Upload the Excel.** The text is changed, and you get the final PDF and Word file. This works in any chat that has the skill, because the Excel holds the whole book.

## Checked in Shamela

Every hadith and every saying that stands in a passage of its own is looked up in the [library of Shamela](https://shamela.ws/mcp-guide/) while the book is translated. Where the wording of your book differs from the source, the scan is looked at again. If your book really has it so and the meaning changes, you are asked, and the Excel has a link to the page in Shamela. You can also ask for a list of all quotations with their volume and page.

In a test with a book of 88 pages, all 115 quotations were found, 106 of them word for word. If Shamela has the very book that you are translating, hard pages of a poor scan are compared with that copy as well. It is a witness and no more: the printed page decides what the translation says.

At the start of a book the skill looks whether Shamela can be reached. If not, it gives you a link that connects it with one click. Claude lets nobody but you confirm a connection, so this click cannot be done for you, but it is needed only once. If you go on without it, the translation still works, and you are told at the end that the quotations were not checked.

On a paid plan the engine can also ask Shamela directly, which is quicker. For this, add `mcp.shamela.ws` to the allowed websites (Settings, Capabilities).

## Poor scans

Every page is rated before it is read. Poor pages are straightened and enlarged, and the machine reading that is used as a cross check tries several ways of cleaning them. A word that cannot be read for certain is never filled in quietly. It goes to the top of the Excel in red, with a picture of the printed line, and you decide. If a page is too poor, attach a clearer picture of it and say which page it is.

A sharp photo or a scan at 300 dpi is best. In a test with printed pages that were spoiled on purpose, the machine reading stayed good down to about 50 dpi and lost about half of the words near 25 dpi and under heavy blur. Dots that are gone from the picture cannot be brought back by any program.

## The front page

![The front page of a translation, black and gold, with the title in Arabic and in English](front.png)

The PDF and the Word file open with the same front page: black and gold, with the title and the author in Arabic and in English. The Arabic title is drawn from the outlines of the letters in the Amiri typeface and given a gold finish, so it looks the same in every program. Every vowel sign is set by its own letter, and the names keep clear room to the rims of their fields. It is a typeface and not the hand of a calligrapher. If you own a thuluth font, attach the font file and say that it is for the title, and the front page is drawn with it. You can also name another colour for the field behind the title.

## English that reads as English

The checks count where the English still follows the build of the Arabic sentence: sentence after sentence that begins with "And" or "Indeed", "it is upon him to", "the like of", "As for …, then …", and words such as "verily". Each place is shown to the AI, which either writes plain English or says why the wording has to stay. A verse and a hadith keep their own wording.

## ChatGPT

Attach the same zip to the chat together with the book, and write "Follow SKILL.md in the zip and translate this book." It was built and tested in the workspace of Claude and has not been tried in ChatGPT. Send a scan as pictures there, because most accounts can only read the text of a PDF.

## What leaves the chat

For a check in Shamela, the Arabic words to look for (and, if needed, the name of a book or author) are sent to `mcp.shamela.ws`, and nothing else. If you connect **quran**, Claude sends its questions on verses to `mcp.quran.ai`. Where Shamela cannot be reached, a few classical works are downloaded from GitHub and searched on the spot. The skill has no server of its own and stores nothing outside of your chat and your files.

## Before you rely on a translation

Have someone who knows Arabic read it. The checks can show that nothing is missing. They cannot show that the meaning is right.

## Free to use and adapt

The code and the instructions are under the [MIT licence](LICENSE). You can use them, change them, share them and build on them, for any purpose, as long as the licence text stays with them. A translation that you make with it is yours, and the rights in the Arabic book stay with its owner. The fonts and the data were made by others and keep their own terms, which are listed in [LICENCES.md](skills/arabic-reviewed-translation/LICENCES.md).

## If you change the code

`SKILL.md` and `how-to-translate.md` tell the AI what to do. `engine.py` has the commands, and `core` has one file for each job: `scan.py` for pictures, `ocr.py` for the machine reading, `shamela.py` and `trace.py` for looking things up, `book.py` for the text files, `audit.py` for the checks, `decisions.py` and `excel.py` for the questions and answers, `pdf.py` and `word.py` for the finished book, `cover.py` and `letters.py` for the front page. `python -m pytest tests` runs everything on a small example, which takes about six minutes.
