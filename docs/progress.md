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

## Task 3: next

## Tasks 4 to 10: not started
