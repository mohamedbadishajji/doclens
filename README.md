# DocLens

Ask questions about your PDFs and get answers that cite the page, using text, tables and figures.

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
