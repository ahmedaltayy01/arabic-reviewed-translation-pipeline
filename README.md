# Arabic Reviewed Translation Pipeline

A skill for Claude that translates an Arabic book, even a scan, into English. The words that matter are decided by people, in an Excel sheet. There is a one page guide to print or send on: [GUIDE.pdf](GUIDE.pdf).

![The Excel with the choices of words](excel.png)

## Add it to Claude, once

1. Download [`arabic-reviewed-translation.zip`](arabic-reviewed-translation.zip).
2. In Claude on the web or in the desktop app, open **Plugins**, then **Add**, then **Upload plugin**, and choose the zip.

Code execution and file creation has to be switched on in the settings under Capabilities.

In Claude Code: `/plugin install arabic-reviewed-translation --marketplace ahmedaltayy01/arabic-reviewed-translation-pipeline`

## Use it

1. **Upload the book.** Attach a PDF, or pictures of the pages, to a new chat and write "Translate this book." If it stops partway through a long book, write "go on".
2. **Fill in the Excel.** You get a working PDF and an Excel with two parts. *Review decisions* has the doubtful words, with the same numbers as in the PDF and suggestions to pick from. *Glossary* has the words that are translated in the same way in the whole book. Leave a yellow cell empty if the English is right. You can share the Excel and fill it in together.
3. **Upload the Excel.** The text is changed, and you get the final PDF and Word file. This works in any chat that has the skill, because the Excel holds the whole book.

## ChatGPT

Attach the same zip to the chat together with the book, and write "Follow SKILL.md in the zip and translate this book." It was built and tested in the workspace of Claude and has not been tried in ChatGPT. Send a scan as pictures there, because most accounts can only read the text of a PDF.

## Before you rely on a translation

Have someone who knows Arabic read it. The checks can show that nothing is missing. They cannot show that the meaning is right.

Fonts and data by others are listed in [LICENCES.md](skills/arabic-reviewed-translation/LICENCES.md).
