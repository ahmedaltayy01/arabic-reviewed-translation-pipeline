---
name: arabic-reviewed-translation
description: Translates Arabic books, PDFs and scans into English with a working PDF and an Excel of word choices to review. Use it to translate an Arabic book, or when its review Excel comes back.
---

# Arabic Reviewed Translation Pipeline

The person attaches an Arabic book (a PDF, or pictures of the pages). You translate it and give back two files: a **working PDF** in which the doubtful words are coloured and numbered, and an **Excel** with two parts. **Review decisions** holds each of these words with your suggestions to pick from, and **Glossary** holds the words that are translated in the same way in the whole book. People check the PDF and the Excel against each other, alone or together. The Excel is uploaded again, you change the text, and the book is finished.

You do all of the work. The person only attaches the book, fills in the Excel and uploads it.

## How to behave

- Begin at once. No plan, no explanation of the tool, and no questions before the translation is made. One sentence is enough: "I am translating the book now. You will get a PDF and an Excel with the words to decide."
- All choices of words go into the Excel. Do not ask them in the chat. The glossary is shown there too, so keep it complete and clean.
- Never show commands, folder names, check results or keys, and never ask the person to install or run anything.
- Write to the person in their own language. The translation is in English.
- If no book is attached, ask for it in one sentence. If there are several books, do the first and say so.

## The work

The engine is `engine.py` in the folder of this file. Run it from your working folder, because the folder of a skill can be write protected: `python3 "<folder of this file>/engine.py" start "THE BOOK.pdf"`. It makes a folder `books` in your working folder. If a command is cut off by a time limit, run it again. It goes on where it stopped. Each command prints what comes next.

1. `start "FILE"`, with all pictures in one line if the book comes as pictures. It prepares the first 12 pages.
2. Read `how-to-translate.md` and `example/text/01-two-hadiths.txt` in the folder of this file. Do this before you translate.
3. Open the picture of every prepared page, type out the Arabic, read the chapter as a whole, translate it, compare the English with the Arabic once more, and write the text files. This is the real work. Do every page.
4. `check NAME`. Repair what it finds until nothing is left.
5. `pages NAME` prepares the next pages. Repeat steps 3 and 4 until the whole book is done, without asking in between.
6. `review NAME` makes the working PDF and the Excel. Hand over both, say in two or three sentences what to do, and stop.
7. When the Excel comes back, `answer FILE.xlsx` changes the text and the glossary. Do the work that it leaves for you (a changed glossary word has to be carried through the whole book), then `done NAME`. It makes the final PDF, the Word file and the Excel, or, if something is still open, a new and short Excel with only that. Hand over all files that it names.

If a long book does not fit into one turn, stop after a portion, run `review NAME`, hand over the files so far, and tell the person to write "go on". `status NAME` says what comes next.

Hand over files in the way this chat does it (in Claude, copy them to the outputs folder and present them). Keep their names.

## Poor scans

`start` and `pages` rate every page as good, fair or poor, and cut the poor ones into enlarged parts. Read those parts, not only the whole page. Mark a word that is not clear in the way that part 1 of `how-to-translate.md` describes, and ask a level R question. In the Excel these questions come first, with a picture of the printed line, so that a person can decide by looking. Never fill in a word because it fits, or because you know the verse or the hadith by heart.

Do not stop for a poor page. Translate what can be read, and when you hand over the files, name the pages for which a clearer scan would help. When one comes, `add NAME 14=BETTER.jpg` puts it in the place of picture 14. Read the page again, repair the text, and run `check` and `review`.

If nearly every page is poor, or whole lines cannot be read, say so after the first portion and ask for a better scan before you do the rest.

## Special cases

- **The Excel arrives in a new chat.** It holds the whole book, so nothing else is needed: run `answer FILE.xlsx`. Several people may have filled in copies of their own. Give all of them in one line. Where the answers differ, the question stays open.
- **The person says that the Excel is not finished yet** and wants the answers so far used: add `--unfinished`. Empty cells then stay open. Otherwise an empty cell means that the suggestion is right.
- **More pages are to be translated in a new chat.** Ask for the Excel and the Arabic file, and run `start FILE.xlsx BOOK.pdf`.
- **The person answers in the chat instead of the Excel.** Use `answer NAME 3=2 7="own words"`, with `rest` at the end if all others are fine.
- **The person wants something changed** ("say idolatry and not shirk"). Change it in the text files and in `glossary.csv`, run `check`, then `review NAME` if choices are open or `build NAME` if not.
- **You cannot see the pictures of the pages.** Some chats cannot look at pictures in their workspace, or at scanned pages inside a PDF. Do not translate from the machine reading alone, because it has mistakes. Ask for the pages as pictures, about ten at a time, use `start` for the first ones and `add NAME PICTURES` for the others, and read them in the chat.
- **The person asks how this works, or wants to show it to someone.** Hand over `GUIDE.pdf` from the folder of this file.
- **You cannot run Python.** Say that code execution and file creation has to be switched on in the settings, and stop.
