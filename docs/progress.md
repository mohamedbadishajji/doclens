# Progress

## Task 1: done
- `requirements.txt` holds the direct libraries, pinned to the installed versions.
- Change from the plan: the two keys in `Settings` are `SecretStr`, so they cannot be shown by
  accident. Read them with `.get_secret_value()`.

## Task 2: done
- The full suite has 20 passing tests. `pytest -m "not live"` skips the one that loads Docling.
- `doclens/__init__.py` sets `HF_HOME` and `DOCLING_CACHE_DIR` to `data/models`, because both
  default to C:. Task 3 must also pass FastEmbed a `cache_dir` in `doclens.MODELS_DIR`.
- Additions to the plan:
  - Password-protected and damaged PDFs get a plain message before Docling loads.
  - A PDF with any unreadable page raises `ReadError`, so missing pages are never silent. The cost
    is that one bad page fails the whole file.
  - Failing to load Docling itself (no internet on first use) is not a `ReadError`. Task 4 should
    report it as a scan error, not as a failed PDF.
- Figures are rendered at twice the PDF's size, so Task 8's 100-pixel limit is 50 points on the page.
- Speed on this PC: about 25 seconds for the first PDF after starting, then about 5 seconds for
  the two-page test PDF.

## Task 3: done
- 10 tests pass, including the live one with the real models.
- Model downloads use the plain method (`HF_HUB_DISABLE_XET=1` in `doclens/__init__.py`), which
  resumes after a dropped connection.
- Addition to the plan: a test checks that the on-disk search data can be written from the
  background scan thread.
- Speed on this PC: about 8.5 seconds per question with 30 full-length passages, nearly all of it
  re-ranking. Lowering `retrieve` would make it faster but could miss passages; decide with the
  Task 9 test questions.

## Task 4: done
- `doclens/ingest.py` and `tests/test_ingest.py`. The full suite is 41 tests, 2 of them `live`.
- Additions to the plan:
  - A problem that is not the PDF's fault, such as no internet for a model download, goes in
    `ScanResult.error`. The file stays pending and is tried again on the next scan.
  - The same bad file under two names uses one attempt per scan, not two.
  - A file that Windows is still copying is locked, so it is left for the next scan.
  - `read_pdf` raises `ReadError` when Docling succeeds but its result cannot be used.
- `QueuedFigure.image_path` is relative to `data_dir`, for example `figures/{id}.png`.

## Task 5: done
- The two Gemini names in the plan no longer exist. The defaults are now `gemini-3.8-flash` and
  `gemini-3.5-flash-lite`, which Google's pricing page lists as free. Groq's name was right.
- Google does not publish the free daily limits for these models; the account's own limits are
  shown in Google AI Studio. The 20 and 500 in `config.py` are still unconfirmed.
- On 2026-12-22 `gemini-3.8-flash` answered 503 (high demand) or timed out, so it has not yet been
  seen to answer. Flash-Lite and Groq did.
- Additions to the plan:
  - The libraries' own retries are off, so every request sent is counted.
  - `NoModelAvailable.limits_only` is False when something other than a limit failed. Task 7 must
    show "Today's free requests are used up" only when it is True.
- Groq's JSON mode needs the word JSON in the prompt (Task 6).

## Task 6: done
- `doclens/answer.py`. The full suite is 70 tests. Tried with real models on the sample PDF.
- Change from the plan: `Answerer` also takes `data_dir`, because `image_path` is relative to it.
- Additions to the plan: grouped citations such as `[1, 3]` become `[1][3]`, and document text
  cannot close or open a `<source>` tag.

## Task 7: done
- `doclens/api.py`, the page in `doclens/static/` and `tests/test_api.py`. Start it by
  double-clicking `Start DocLens.bat`, which opens http://127.0.0.1:8000. The full suite is
  104 tests, 2 of them `live`.
- Tried in a browser with the real models and a separate library (`DATA_DIR` set to a test folder):
  adding, a locked PDF, a file that is not a PDF, a cited answer from a table, starting twice.
- Not tried: a screen reader, or the page with the keyboard only.
- Additions to the plan:
  - `PUT /inbox/{filename}` (the user asked for an Add PDFs button and drag and drop). The file is
    the plain request body, up to 200 MB. It starts a folder check, or queues one if one is running.
  - `GET /documents` also returns `scan: {running, last_scan}`, which the page reads every 2 seconds
    during a check.
  - 503 with its own message when a model failed for a reason other than a limit.
  - `main()` stops with a plain message when there is no API key or port 8000 is taken.
- The page is several files, not one. `three.min.js` is Three.js 0.159, the last version that works
  as a plain script; it prints a harmless warning in the browser console.
- Page figures are shown from `/figures/{id}.png`. The page says how many are still waiting to be
  described.
- `docs/mockup/` holds the old mockups and is not in Git.

## Task 8: done
- `doclens/figures.py` and `tests/test_figures.py`. The full suite is 124 tests, 2 of them `live`.
- Tried with the real models and a separate library: "How tall were the seedlings under blue light?"
  was answered "24 cm", a value found only in the chart, with the chart as the source.
- Changes from the plan:
  - `describe_pending` also takes `data_dir`, because `image_path` is relative to it.
  - Flash-Lite may use 80 % of its daily requests for charts. The rest is kept for questions.
  - A chart that fails is tried again after an hour, so it does not block the others. This adds a
    `failed_at` column, also to existing databases.
  - Describing stops after two failures in a row, because the model is then probably down.
  - Charts are described 10 at a time. After a full batch, another folder check follows by itself.
  - Without a Gemini key the charts wait, because Groq's model cannot see images.
- The wait for one model is now 25 seconds instead of 60 (the user's choice). In the test,
  `gemini-3.8-flash` failed on both questions and Flash-Lite answered, after 29 and 3 seconds.

## Task 9: done
- `evals/questions.yaml` (answers confirmed by the user), `evals/run.py`, `tests/test_evals.py`.
  Scores are in `README.md`: 18/20 with figures, 13/20 without.
- The user asked for search in any language. The new models are EmbeddingGemma 300M (q8) and
  bge-reranker-v2-m3 (int8), about 900 MB together. Live tests cover questions in English, French,
  Spanish and Arabic on texts in English, French and Arabic.
  - Search data made with the old model is rebuilt from the saved text at the next start (50 seconds
    for 142 pieces). PDFs are not read again.
  - Keywords are matched without word endings and without accents.
  - A search takes 8 to 11 seconds, about as long as before.
- Changes from the plan: a question is asked up to 4 times when the model is busy, and counts as "no
  answer" if it still fails. The run stops when the free limit is used up.
- Figure descriptions now include the text of screenshots and diagrams.
- Known limits:
  - Small print in figures can be misread. In one test report, a price in a small copy of a
    larger figure was described wrongly.
  - Scanned PDFs use Docling's default text recognition, not tried with Arabic or Cyrillic.
  - After describing stops early because the model is busy, it goes on only at the next folder check.
    Task 10 makes that automatic.

## Task 10: done
- `n8n/scan.json`, `n8n/weekly-summary.json`, `n8n/start.ps1`, `Start n8n.bat`, `README.md` and
  `tests/test_n8n.py` (runs the workflows' code in Node.js).
- n8n 2.49.9 is in `.n8n-app`. Its data is in `data/n8n`, where the user set up the emails and
  published both workflows on 2026-12-22. Gmail accepted the test summary, and the first automatic
  check reached DocLens and described 9 waiting charts.
- Tried in n8n with a test library, a local mail server and a check every minute: a damaged PDF sent
  one email over several checks, a closed DocLens sent one, and the weekly summary was right.
- Additions to the plan: DocLens is reported as closed only after two missed checks, so a restart
  sends nothing. An alert counts as sent only after the email went out.
- Installing: `--ignore-scripts`, because a Kafka part needs C++ build tools. C: lost about 1 GB in ten
  minutes during the install, probably to the Windows Search index, so `.n8n-app` and `.cache` are
  marked "not indexed".
- n8n warns that later versions will need Docker. The pinned version does not; do not update it blindly.

## After Task 10: improvements

Approved by the user and done on 2026-12-22:
- **Open the PDF at the cited page.** Each source has an "Open page" button. The file is found by its
  content, so it may have been renamed in the inbox.
- **Flash-Lite is tried first**, then Flash, then Groq. With the search included, two questions took 16
  and 19 seconds. The first question after a start took 45 seconds, because the models load then.
- **Remove a PDF**, in the list and in the 3D view, after a confirmation. The file goes to the Recycle
  Bin (`send2trash`); the search data, records and figures are deleted. DocLens refuses while a folder
  check is running, or when another program has the file open, and then changes nothing.
- **Identical images in one PDF are queued once.** Only exact copies count: the same logo cut out one
  pixel differently is queued again.
  - The repeated logos seen in one test PDF are nearly all under 100 pixels, which Task 8 already
    skips. The user's copy was read without that limit, probably by a DocLens that was started before
    it was added. Read again with today's code, that PDF has 2 charts to describe instead of 39.

Approved and done later on 2026-12-22:
- **Past questions** are kept with their answers and sources in SQLite, until the user deletes them.
  Removing a PDF does not delete the answers that quote it; their pictures and page links go.
- **Choosing PDFs**: "Search in" next to the question box, shown when two or more PDFs can be searched.
  The choice lasts until the page is reloaded.
- **Follow-up questions**: a model rewrites the question from the last 3 questions and answers, and the
  search and the answer then use only the rewritten question. So an answer still comes only from the
  documents. It costs one more request, and the page shows "Understood as".
- Tried in a browser with real questions: a short follow-up in French, "And the other one?",
  was completed correctly from the question before it. The two questions took 35 seconds (the first
  one after a start) and 32 seconds (both Gemini models failed for the answer, so Groq gave it).

All suggested improvements are done.

## After the improvements: book, README, video, GitHub

Asked for by the user and done on 2026-12-22:
- **Specification book**: brought up to version 2.0, with the new features, scores and known limits.
- **README.md**: rewritten to explain everything: features, how it works, installation, n8n, settings,
  endpoints, tests, limits and error messages. Its four pictures are in `docs/images/`.
- **Demo video**: `docs/demo/doclens-demo.mp4` (2 min 43 s) with subtitles in `doclens-demo.srt`.
  - It shows the real page. The three PDFs that are asked about were invented for it, so nothing private
    is shown. The other PDF names on the shelf and the dates of the past questions are made up too.
  - The answers are real answers from Gemini Flash-Lite. The waiting time was cut, and the video says so.
  - Voice (ElevenLabs, "Hope") and music (Lyria) were made through the user's Creative Claw account:
    61 of its 100 credits.
  - The recorder, drawings and edit are in `.cache/video`, which is not in Git.
- The page printed on the 3D paper showed the old model order. It now says Flash-Lite first.
- **GitHub**: repository `doclens`, made public on 2026-12-22 after a cleaning that the user approved.
  - The test questions are now about four invented PDFs in `evals/pdfs`. Score: 20/20 with figures, 15/20
    without. The older 18/20 and 13/20 come from the user's private PDFs and stay in the README.
  - The whole Git history was rewritten: no private questions or examples, and GitHub's no-reply address
    instead of a personal email. Never commit text from the user's own PDFs.
  - MIT licence added on 2026-12-22, as the user asked. The README lists the parts with other terms.
