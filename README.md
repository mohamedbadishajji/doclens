# DocLens

Ask questions about your PDFs and get answers that cite the page, using text, tables and figures.

It runs on your PC. The PDFs, the search and the records stay there. Free AI services write the
answers and describe the figures.

> **Do not add sensitive documents.** The question, the passages that match it and the figures are
> sent to Gemini or Groq. Providers may use what is sent to their free services.

## Install

You need Windows and Python 3.11. Run this in PowerShell, in the project folder:

```powershell
$env:TMP = $env:TEMP = "$PWD\.cache\tmp"; $env:PIP_CACHE_DIR = "$PWD\.cache\pip"
New-Item -ItemType Directory -Force $env:TMP | Out-Null
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

## Get the free keys

1. Gemini (needed): create a key at https://aistudio.google.com/apikey
2. Groq (optional, used when Gemini is busy): create a key at https://console.groq.com/keys
3. Paste them in the `.env` file. Never share that file.

## Use

1. Double-click `Start DocLens.bat`. The page opens at http://127.0.0.1:8000. The first start
   downloads about 900 MB of search models. The first PDF downloads the PDF reader too.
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

## Automatic checks and emails (n8n)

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

## Tests

`.venv\Scripts\python -m pytest -m "not live"` runs the quick tests, and `-m live` those with the real
search models.

## Test scores

20 questions about two French PDFs, asked on 2026-12-22 with Gemini Flash-Lite only:

| Questions | With figures | Without figures |
|---|---|---|
| text | 6/6 | 6/6 |
| table | 4/5 | 4/5 |
| figure | 5/6 | 0/6 |
| unanswerable | 3/3 | 3/3 |
| **All** | 18/20 | 13/20 |

- `figure-6` was missed because the description of a screenshot left out its names. The instructions
  for describing figures were improved after this run, and the question was then answered correctly
  when asked again. The full test has not been repeated.
- `table-4` was missed because the right table was ranked 17th and only the best 5 passages are used.

To repeat the test, close DocLens, then run `.venv\Scripts\python -m evals.run`. It takes about
10 minutes and at least 40 of the day's free Flash-Lite requests.
