# Application viewer

Local tools for reading PhD application PDFs exported from CollegeNET (set up for Cornell's graduate application).

![Viewer with a mock application](docs/screenshot.png)
<sub>Mock application.</sub>

## Files

- `outline_application.py`: reads an application PDF, writes `<name>_outline.json` (section page ranges, letters with writer and ratings, short bio).
- `application_viewer.html`: browse a folder of PDFs + outlines; highlight, make notes, mark done.
- `highlight_example.py`: toy example that marks a few keywords.

The scripts run locally and the viewer reads files from a folder you pick. The viewer loads [pdf.js](https://mozilla.github.io/pdf.js/) (Apache 2.0) from cdnjs, which does require an internet connection.

## Outlines

```
pip install pymupdf
python outline_application.py path/to/applications/*.pdf
```

Writes `<name>_outline.json` next to each PDF and prints a summary.

Detected:
- **Bio** (pages 1–3 plus `>> … (Cont.)` pages): name, area(s) of specialization, faculty preferences, schools.
- **Uploads**: research statement, CV, paper, transcripts, previous admission letter. Not labelled in the export, so pages are classified by content and by where one upload seems to end and the next start (page size, fonts, scanned vs. text). All optional.
- **Test scores**: "Self-reported Test Scores" pages and any official reports after them.
- **Letters**: one per "Graduate Recommendation Form". Writer name and "Please compare the applicant…" ratings come from the form.

Debugging:

```
python outline_application.py app.pdf --debug       # per-page section scores (numbers only)
python outline_application.py app.pdf --debug-bio   # where each bio field came from
python outline_application.py app.pdf --dump 1-3    # raw page text, two reading orders
```

`--debug-bio` and `--dump` print applicant details. Form wording (anchors, rating labels, bio labels) is configured near the top of the script.

## Viewer

Open `application_viewer.html` in a browser, click **Choose folder**, pick the folder with the PDFs and outlines.

Saving:
- **Chrome / Edge**: allow folder access when asked; changes autosave to `reviews.json` in that folder.
- **Firefox / Safari**: can't write to folders. Changes are backed up in the browser; **Save reviews.json** downloads the file. Put it in the applications folder to load it next time.

Shortcuts (`?` in the viewer shows all):

| Keys | |
|---|---|
| `[` `]` | previous / next applicant |
| `g` | applicant list |
| `Shift`+`D` | done / not done |
| `←` `→` `Home` `End` | pages |
| `b` `r` `c` `p` `t` `a` `s` | bio, statement, CV, paper, transcripts, admission letter, test scores |
| `1`–`9` | letters |
| `+` `−` `0` `f` | zoom in / out, fit page, fit width |
| `/`, Ctrl/Cmd+`F` | search |
| `n` | notes |
| `m` | highlight selection |
| Ctrl/Cmd+`Z` | undo highlight removal |
| `h` | show / hide key passages |
| `,` `.` | toggle left / right panel |

## Data files

All in the applications folder.

| File | From | Contents |
|---|---|---|
| `<name>_outline.json` | `outline_application.py` | sections, letters, bio |
| `<name>_highlights.json` | optional, e.g. `highlight_example.py` | key passages (format in `highlight_example.py`) |
| `reviews.json` | viewer | done flags, notes, your highlights |

## Disclaimer

- This project was generated with Claude, Anthropic's AI assistant, for personal use. 
- Output (section boundaries, names, ratings, highlights) can be wrong or incomplete and should be checked against the PDF.
- It is provided "as is", without warranty of any kind, express or implied, including fitness for a particular purpose. The authors are not liable for any claim, damages or other liability arising from its use.
