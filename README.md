# DocLens

DocLens answers questions about your own PDFs and shows the page each answer comes from. It uses the
text, the tables and the figures. It is a personal tool that runs on one Windows PC and uses free AI
services to write the answers.

[![Play the DocLens demo video, 2 minutes 43 seconds, with sound](docs/images/demo.jpg)](docs/demo/doclens-demo.mp4)

The video shows the real page. Its PDFs and dates are invented, its answers are real, and the waiting time
is shortened. Subtitles: [doclens-demo.srt](docs/demo/doclens-demo.srt).

![The question page of DocLens in dark mode, with the question box and the Add PDFs button](docs/images/ask.jpg)

![An answer with numbered citations, and below it the sources with their file names and pages](docs/images/answer.jpg)

![The library, where each PDF is shown as a 3D booklet](docs/images/library.jpg)

![The same page in light mode](docs/images/light.jpg)

> **Do not add sensitive documents.** The question, the passages that match it and the figures are
> sent to Gemini or Groq. Providers may use what is sent to their free services.

**Contents:** [Features](#features) | [How it works](#how-it-works) | [The stack](#the-stack) |
[What stays on your PC](#what-stays-on-your-pc-and-what-is-sent) | [Install](#install) | [Use](#use) |
[Emails with n8n](#automatic-checks-and-emails-n8n) | [Settings](#settings) |
[Project structure](#project-structure) | [Endpoints](#endpoints) | [Tests](#tests) |
[Test scores](#test-scores) | [Known limits](#known-limits) | [Troubleshooting](#troubleshooting) |
[Licence](#licence)

## Features

**Answers**

- Every answer has numbered citations. Each number leads to a source with its file, page and content.
- Tables and figures count as sources too. The page shows the table or the picture that was used.
- When the documents do not contain the answer, DocLens says so.
- The question and the PDF can be in different languages. The answer is in the language of the question.
- **Open page** opens the PDF at the cited page, in a new tab.
- **Ask a follow-up** lets you write a short question such as "and the second one?".
- **Past questions** keeps your questions, answers and sources until you delete them.
- **Search in** limits a question to the PDFs you choose.

**Library**

- Add PDFs with a button, by dropping them on the page, or by copying them into a folder.
- Remove a PDF from the page. The file goes to the Recycle Bin.
- See the library as 3D booklets or as a plain list.

**Page and automation**

- Dark and light modes. Dark is the default, and your choice is remembered. Animation can be turned off.
- The page shows how many free requests were used today.
- With n8n, which is optional, the folder is checked every 5 minutes. You get an email when something
  goes wrong, and a summary every week.

## How it works

DocLens does two jobs: it reads PDFs, and it answers questions.

### Reading a PDF

```mermaid
flowchart TD
    A["New PDF in data/inbox"] --> B["Docling reads the PDF"]
    B --> C["Text and tables, cut into pieces"]
    B --> D["Figures, saved as pictures"]
    D --> E["Queue in SQLite"]
    E --> F["Gemini Flash-Lite describes each figure"]
    C --> G["Search data in Qdrant"]
    F --> G
```

1. **Find new files.** A folder check starts when you add a PDF on the page, click **Check folder now**,
   or have n8n running. DocLens recognises a file by its content, so the same PDF is not read twice. It
   skips a file that is still being copied.
2. **Read the PDF.** Docling finds the text, headings, tables, figures and page numbers on your PC. It
   also recognises text in scanned pages.
3. **Cut it into pieces.** A piece of text has at most 300 words and never crosses a page or a heading.
   That keeps each citation exact. Tables stay whole, so that no row loses its column titles.
4. **Make the pieces searchable.** Each piece is stored twice: by meaning, and by its words. Meaning
   finds the same idea in other words or in another language. Words find exact names and numbers. Text
   and tables can be searched before the figures are described.
5. **Describe the figures.** A search cannot look inside a picture, so Gemini Flash-Lite describes each
   one in words. Figures under 100 pixels are skipped, because they are mostly logos and icons. So are
   exact copies in the same PDF. DocLens describes up to 10 figures at a time, and continues until the
   queue is empty or a limit or problem stops it. At most 80% of Flash-Lite's daily requests go to
   figures, so that some are left for questions.

### Answering a question

```mermaid
flowchart TD
    A["Your question"] --> B{"Is it a follow-up?"}
    B -->|"Yes"| C["A model completes the question"]
    B -->|"No"| D["Search by meaning and by words"]
    C --> D
    D --> E["30 pieces found"]
    E --> F["Re-ranker keeps the best 5"]
    F --> G["Flash-Lite, then Flash, then Groq"]
    G --> H["Citations are checked"]
    H --> I["Answer with its sources"]
```

1. **Complete a follow-up.** "And the second one?" cannot be searched for alone. A model rewrites it with
   the help of up to 3 earlier questions and answers. The page shows the result as "Understood as".
2. **Search.** DocLens looks by meaning and by words, joins the two lists and keeps up to 30 pieces.
3. **Re-rank.** A second local model compares each piece with the question and keeps the best 5. This is
   slower than the search but more precise.
4. **Write the answer.** The 5 pieces go to an AI model with the question. When a piece is a figure, its
   picture goes with it, if the model can see pictures. The model may use only these sources. DocLens
   tries Gemini Flash-Lite first, then Gemini Flash, then Groq. It moves on when a model is busy, has
   reached its limit or gives a reply that cannot be used.
5. **Check the citations.** A reply without citations, or with a source number that does not exist, is
   refused and the next model is tried. This does not prove that the answer is right, so the sources are
   shown for you to check.
6. **Show and keep it.** The page names the model that answered. It warns you when that model could not
   see a figure that was found.

## The stack

| Part | Tool | Why |
|---|---|---|
| Server | Python 3.11, FastAPI, Uvicorn | Serves the page and the endpoints from one program |
| Page | HTML, CSS and JavaScript, with Three.js for the 3D objects | No build step and nothing loaded from other websites |
| PDF reader | Docling, with pypdfium2 for a first check | Finds text, tables, figures and page numbers, and reads scans |
| Search by meaning | EmbeddingGemma 300M (q8), run by FastEmbed | Works across languages, on the PC |
| Search by words | BM25, run by FastEmbed | Finds exact names and numbers. Accents are ignored |
| Search data | Qdrant, built into the app | Joins both searches and needs no separate server |
| Re-ranker | bge-reranker-v2-m3 (int8), run by FastEmbed | Picks the best 5 pieces, in many languages, on the PC |
| Figure descriptions | Gemini Flash-Lite | Can see pictures, and has a free tier |
| Answers | Gemini Flash-Lite, Gemini Flash, Groq gpt-oss-120b | Three free models, so one can stand in for another |
| Records | SQLite | Keeps the library, figure queue, past questions and daily use in one file |
| Recycle Bin | Send2Trash | A removed PDF can still be restored |
| Automation | n8n, run by Node.js | Runs the regular checks and sends the emails |
| Tests | pytest | Quick tests with stand-ins for the AI models, and live tests with the local ones |

There is no Docker. The Python libraries and their exact versions are in
[requirements.txt](requirements.txt).

## What stays on your PC and what is sent

**Stays on your PC:** the PDF files, the search data, the records, past questions and answers, and the
models that search and read PDFs. Everything is kept in the project folder.

**Sent to Gemini or Groq:**

| When | What is sent | To |
|---|---|---|
| A figure is described | The picture and its caption | Gemini only |
| You ask a question | The question, and up to 5 pieces with their text, file name and page | Gemini, or Groq if Gemini does not answer |
| One of those pieces is a figure | Its picture as well | Gemini only. Groq gets the description |
| You ask a follow-up | Your new question, and up to 3 earlier questions and answers | Gemini, or Groq if Gemini does not answer |

Providers may use what is sent to their free services. That is why the warning at the top matters.

If you set up n8n, its emails go through your email provider. They can hold the names of your PDFs and
error messages.

DocLens listens only on `127.0.0.1`, so other computers cannot open it. It has no password.

## Install

You need Windows and Python 3.11. Download or clone this repository. Then run this in PowerShell, in the
project folder:

```powershell
$env:TMP = $env:TEMP = "$PWD\.cache\tmp"; $env:PIP_CACHE_DIR = "$PWD\.cache\pip"
New-Item -ItemType Directory -Force $env:TMP | Out-Null
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

The first two lines keep pip's temporary files and downloads in the project folder. The last line makes
your own `.env` file.

### Get the free keys

1. Gemini (needed): create a key at https://aistudio.google.com/apikey
2. Groq (optional, used when Gemini is busy): create a key at https://console.groq.com/keys
3. Paste them in the `.env` file. Never share that file.

Git ignores the `.env` file.

## Use

1. Double-click `Start DocLens.bat`. The page opens at http://127.0.0.1:8000. The first PDF
   and the first question take longer, because the search models (about 900 MB) and the PDF reader are
   downloaded when they are first needed.
2. Click **Add PDFs**, or drop the files on the page. They are copied to `data/inbox`.
3. Ask a question. Each answer shows the pages it comes from. Check numbers that come from a figure
   against the picture, because small print can be misread. **Open page** shows that page of the PDF
   in a new tab.
   - **Search in** limits the next questions to the PDFs you choose.
   - **Ask a follow-up** lets you write "and the second one?". DocLens first completes the question from
     the ones before it, and shows how it understood it. That uses one more free request.
   - **Past questions** keeps every question and answer on this PC until you delete it.
4. To take a PDF out, click **Remove** in the library. DocLens forgets it, and the file goes to the
   Recycle Bin. Past answers that quote it stay. This has to wait while a folder check is running.

Questions and PDFs can be in different languages. To stop DocLens, close its window.

On the PC where DocLens was built, two questions took 16 and 19 seconds. The first question after a start
took 45 seconds, because the search models load then. The first PDF after a start also takes longer.

## Automatic checks and emails (n8n)

This part is optional. Without it, use **Add PDFs** or **Check folder now**.

n8n is a separate program that does two things while it is open:

- every 5 minutes, it makes DocLens look for new PDFs and describe waiting figures. It sends an email
  when something goes wrong, once per problem;
- every Monday at 08:00, it emails a summary of the week. If the PC is off at that time, that week
  has no summary.

### Set it up once

1. Install n8n. It needs Node.js 24 or later and about 2 GB on the disk:

   ```powershell
   $env:TMP = $env:TEMP = "$PWD\.cache\tmp"; $env:npm_config_cache = "$PWD\.cache\npm"
   npm install --prefix .n8n-app n8n@2.49.9 --save-exact --ignore-scripts
   npm rebuild --prefix .n8n-app sqlite3 isolated-vm msgpackr-extract
   ```

   `--ignore-scripts` skips a Kafka part that DocLens does not use and that needs C++ build tools.
   If C: is nearly full, first run `New-Item -ItemType Directory -Force .n8n-app; attrib +I .n8n-app`,
   so that Windows Search does not index the many files.

2. Double-click `Start n8n.bat`, wait until it is ready, and open http://127.0.0.1:5678.
3. Create the owner account. It exists only on this PC.
4. Create a workflow, open its **...** menu, choose **Import from file** and pick `n8n/scan.json`.
   Do the same in a second workflow with `n8n/weekly-summary.json`.
5. In each workflow, open **Send email**:
   - under the credential, create an **SMTP** account. For Gmail: host `smtp.gmail.com`, port `465`,
     SSL on, your address as the user, and an app password from
     https://myaccount.google.com/apppasswords (your Google account needs 2-step verification);
   - fill in **From Email** and **To Email**. Both can be your own address.
6. In the weekly summary, click **Execute workflow** to try it. DocLens must be open. You should
   receive an email.
7. Click **Publish** in both workflows. They then run by themselves.

Your address and password stay in `data/n8n`, which is not in Git. If you export a workflow again,
remove the addresses before you save it in `n8n/`.

### Every day

Double-click `Start DocLens.bat` and `Start n8n.bat`, and keep both windows open.

DocLens is reported as closed only after two missed checks, so a restart sends no email. The pinned n8n
version runs without Docker. n8n warns that later versions will need it, so do not update without checking.

## Settings

Put these in the `.env` file, one per line, such as `LITE_DAILY=300`. Then start DocLens again. Only a key
is needed. The defaults come from [doclens/config.py](doclens/config.py).

| Setting | Default | What it does |
|---|---|---|
| `GEMINI_API_KEY` | empty | Your Gemini key. Without it, figures wait and are not described |
| `GROQ_API_KEY` | empty | Your Groq key, optional |
| `LITE_MODEL` | `gemini-3.5-flash-lite` | Tried first. Also describes the figures |
| `FLASH_MODEL` | `gemini-3.8-flash` | Tried second |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Tried last. Used for text only |
| `LITE_DAILY` | `500` | The most requests DocLens sends to this model in a day |
| `FLASH_DAILY` | `20` | The same, for Flash |
| `GROQ_DAILY` | `100` | The same, for Groq |
| `DATA_DIR` | `data` | The folder for the PDFs, search data, figures and records |

- The three daily numbers are DocLens's own limits, not confirmed limits of the providers. Google AI
  Studio shows the real limits of your Gemini account. The count starts again at midnight Pacific time.
- `DATA_DIR` does not move the downloaded models or n8n's data. They stay in `data/models` and `data/n8n`.
- The address, `127.0.0.1:8000`, is fixed in the code.

## Project structure

```text
Start DocLens.bat      starts DocLens and opens the page
Start n8n.bat          starts n8n
requirements.txt       the Python libraries
.env.example           the names of the keys, to copy to .env
pyproject.toml         settings for the tests
CLAUDE.md              project notes for the AI coding assistant
doclens/
  api.py               endpoints, web page and start of the program
  config.py            settings
  ingest.py            finds new PDFs, and removes PDFs
  reader.py            reads a PDF with Docling
  chunker.py           cuts text and tables into pieces
  figures.py           describes the figures
  index.py             search and re-ranking
  answer.py            writes the answer and checks its citations
  llm.py               Gemini and Groq, tried in order
  store.py             SQLite records
  models.py            data types shared by the other files
  static/              the page, its font and Three.js, with their licence files
n8n/
  scan.json            workflow: check the folder every 5 minutes
  weekly-summary.json  workflow: email a weekly summary
  start.ps1            starts n8n with its data in the project folder
evals/
  questions.yaml       the 20 test questions
  pdfs/                the four invented PDFs they are about
  run.py               asks them and counts the right answers
tests/                 automatic tests
docs/                  design, build plan, progress and images
```

These folders are made on your PC and are not in Git: `data` (your PDFs, records and models), `.venv`
(Python libraries), `.n8n-app` (n8n) and `.cache` (temporary files).

To know more, read the [design](docs/superpowers/specs/2026-12-20-doclens-design.md), the
[build plan](docs/superpowers/plans/2026-12-20-doclens.md) and the [progress notes](docs/progress.md).

## Endpoints

The page and n8n use these addresses, at `http://127.0.0.1:8000`.

| Endpoint | What it does |
|---|---|
| `GET /` | The web page |
| `POST /ask` | Answers a question. Can take chosen PDFs and the question it follows |
| `GET /questions` | Lists past questions |
| `GET /questions/{id}` | Gives one past question with its answer and sources |
| `DELETE /questions/{id}` | Deletes a past question |
| `PUT /inbox/{filename}` | Adds a PDF, up to 200 MB, and starts reading it |
| `POST /ingest/scan` | Starts a folder check, unless one is running |
| `GET /documents` | Lists the PDFs, waiting figures, today's use and the state of the folder check |
| `GET /documents/{doc_id}/{filename}` | Opens a PDF |
| `DELETE /documents/{doc_id}` | Moves a PDF to the Recycle Bin and forgets it |
| `GET /figures/{id}.png` | Gives the picture of a figure |
| `GET /summary?days=7` | Lists the PDFs added or failed in the last days, and the number of waiting figures |
| `GET /health` | Says that DocLens is running |

## Tests

The quick tests use no AI models and no keys:

```powershell
.venv\Scripts\python -m pytest -m "not live"
```

The live tests use the real search models and the real PDF reader. They download them if needed:

```powershell
.venv\Scripts\python -m pytest -m live
```

The tests of the n8n workflows need Node.js, and are skipped without it.

### Scoring the answers

The scoring asks 20 questions with known answers, once with figures and once without. An answer counts as
right when it contains the expected words. A question without an answer in the PDFs counts as right when
DocLens says so. Only Flash-Lite is used, so that the scores do not depend on which model is free.

The questions are about four PDFs that were invented for this test. They are in [evals/pdfs](evals/pdfs).
Some questions are in another language than their PDF on purpose.

To repeat the test:

1. Add the four PDFs to DocLens, and wait until they are ready and their figures are described.
2. Close DocLens.
3. Run:

```powershell
.venv\Scripts\python -m evals.run
```

It takes about 10 minutes and at least 40 of the day's free Flash-Lite requests.

To score your own PDFs, add them to DocLens and replace the questions in [evals/questions.yaml](evals/questions.yaml), in the same format.

## Test scores

Both tests were run on 2026-12-22 with Gemini Flash-Lite only.

### Invented PDFs, which you can repeat

The 20 questions in [evals/questions.yaml](evals/questions.yaml), about the four PDFs in
[evals/pdfs](evals/pdfs):

| Questions | With figures | Without figures |
|---|---|---|
| text | 6/6 | 6/6 |
| table | 5/5 | 5/5 |
| figure | 6/6 | 1/6 |
| unanswerable | 3/3 | 3/3 |
| **All** | 20/20 | 15/20 |

The one figure question answered without figures is `figure-4`: the PDF reader took the plan of the rooms
for a table, so its text was found anyway.

These PDFs are short and clean, and the questions were written by the same author. So this test is easier
than real documents.

### Private PDFs

20 other questions about two real French reports. They are private, so they are not in this repository.
The demo video quotes these scores:

| Questions | With figures | Without figures |
|---|---|---|
| text | 6/6 | 6/6 |
| table | 4/5 | 4/5 |
| figure | 5/6 | 0/6 |
| unanswerable | 3/3 | 3/3 |
| **All** | 18/20 | 13/20 |

- One figure question was missed because the description of a screenshot left out its names. The instructions
  for describing figures were improved after this run, and the question was then answered correctly
  when asked again. The full test has not been repeated.
- One table question was missed because the right table was ranked 17th and only the best 5 passages are used.

These are small tests. They do not show how DocLens does on other PDFs.

## Known limits

- **Small print in figures can be misread.** In one test, a price in a small picture was described wrongly.
  Check numbers from a figure against the picture.
- **The right passage can be missed.** Only the best 5 pieces reach the model. An answer spread over many
  pages can be incomplete.
- **Free services can be busy.** Gemini Flash often was during the build. DocLens waits up to 25 seconds
  for a model before it tries the next one.
- **Groq cannot see pictures.** It gets only the description of a figure.
- **Figures are not searchable at once.** They wait until they are described. A figure that fails is tried
  again after an hour, at the next folder check.
- **One unreadable page fails the whole PDF.** This way, missing pages are never hidden.
- **Scans in Arabic or Cyrillic were not tried.** Neither was the page with a screen reader.
- **A changed PDF counts as a new one.** The old version stays in the library until you remove it.
- **It suits a personal library.** The built-in search data suits up to about 20,000 pieces, and only one
  program can open it at a time.

## Troubleshooting

### DocLens does not start

These messages are in the window that `Start DocLens.bat` opens.

| Message | What to do |
|---|---|
| "There is no API key yet. Put your Gemini key in the .env file, then start DocLens again." | Follow [Get the free keys](#get-the-free-keys). Check that the file is named `.env` and is in the project folder |
| "DocLens is already running, or another program has its search data open. Close it and try again." | Look for another DocLens window, or a scoring run that is still busy, and close it |
| "Port 8000 is used by another program. Close it and try again." | Close the program that uses port 8000. The port cannot be changed in `.env` |

### A question gets no answer

| Message | What to do |
|---|---|
| "The documents do not contain the answer." | Check that the PDF is "Ready to search" and is chosen in **Search in**. Ask with more exact words. If the answer is in a figure, look under **Used today** to see if figures are waiting |
| "Today's free requests are used up. Try again tomorrow." | Look under **Used today**. If requests are left there, a provider refused for its own limit, which can be per minute. Wait a few minutes and ask again. A Groq key gives you one more model |
| "None of the AI models could answer. Check your internet connection, then ask again. If it keeps happening, check the keys in the .env file." | Do what it says. The DocLens window shows the reason for each model |
| "DocLens could not answer because of an unexpected problem. The window where DocLens runs shows the details." | Read the DocLens window. On the first question, check your internet connection, because the search models are downloaded then |
| "A PDF you chose is not in your library any more. Choose the PDFs again." | Click **Search in** and choose again |
| "The question before this one was deleted. Ask it as a new question." | Write the full question instead of a follow-up |
| "This question was deleted." | Nothing. It was already deleted, perhaps in another tab |
| "DocLens is not running. Start it, then try again." | Double-click `Start DocLens.bat` |

### A PDF is not added, read, opened or removed

| Message | What to do |
|---|---|
| "... is not a PDF." | The name must end in `.pdf` and the file must really be a PDF |
| "... is larger than 200 MB." | Split the PDF, or copy it into `data/inbox` yourself and click **Check folder now** |
| "The file name is too long. Shorten it and add the file again." | Use at most 200 characters |
| "Windows does not allow the file name .... Rename it." | Remove characters such as `:` or `?` from the name |
| "The PDF is protected by a password." | Save a copy without the password, and add the copy |
| "The file is damaged or is not a valid PDF." | Get or save the PDF again |
| "Some pages of the PDF could not be read." | Save the PDF again with another program. DocLens tries a failed PDF 3 times at most. To start over with the same file, remove it and add it again |
| "The folder check stopped: ..." | Read the reason after the colon and the DocLens window. Then click **Check folder now** |
| "This PDF is not in the folder data\\inbox any more. It was moved, changed or removed from DocLens." | Put the same file back in `data/inbox`. Its name does not matter |
| "This PDF is not in your library any more." | Reload the page. It was already removed |
| "DocLens is reading PDFs or charts at the moment. Wait until the folder check is finished, then remove the PDF." | Wait, then remove it again |
| "... is open in another program. Close it there, then remove it again." | Close the PDF in the other program |

### n8n

| Message | What to do |
|---|---|
| "n8n is not installed yet. README.md says how to install it." | Follow [Set it up once](#set-it-up-once) |
| "n8n is already running. Open http://127.0.0.1:5678 in your browser." | Use the window that is already open |

## Licence

DocLens is under the [MIT licence](LICENSE): you can use, change and share it, also commercially, if you
keep the copyright notice. It comes without any warranty.

These parts have their own terms:

- [Three.js](doclens/static/three-LICENSE.txt) (MIT) and the
  [Funnel Display font](doclens/static/fonts/funnel-display-LICENSE.txt) (SIL Open Font License).
- The Python libraries, the search models and n8n, which are downloaded when you install or use DocLens.
- The generated voice and music in the demo video, which the MIT licence does not cover.
