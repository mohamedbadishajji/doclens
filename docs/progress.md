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

## Task 5: waiting for the user's keys
- `doclens/llm.py` is written and tested against a stand-in server. The full suite is 56 tests.
- Left to do: with the keys in `.env`, list the models each key can use, confirm the three default
  names in `config.py` exist, and correct them if not.
- Additions to the plan:
  - The libraries' own retries are off, so every request sent is counted.
  - `NoModelAvailable.limits_only` is False when something other than a limit failed. Task 7 must
    show "Today's free requests are used up" only when it is True.
- Groq's JSON mode needs the word JSON in the prompt (Task 6).

## Task 6: done
- `doclens/answer.py`. The full suite is 70 tests. Not yet tried with a real model: that needs keys.
- Change from the plan: `Answerer` also takes `data_dir`, because `image_path` is relative to it.
- Additions to the plan: grouped citations such as `[1, 3]` become `[1][3]`, and document text
  cannot close or open a `<source>` tag.

## Task 7: next. Show the user the page mockup with sample data first.

## Tasks 8 to 10: not started
