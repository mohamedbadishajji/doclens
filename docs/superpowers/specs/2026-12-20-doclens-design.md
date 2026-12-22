# DocLens: design

Status: proceeding to build plan. Items marked (call) are proposals, not user decisions.

## Intent
A personal tool for asking questions about PDFs and getting cited answers that use
charts and tables as well as text.

Decided by the user: named DocLens; personal project; free API keys; include automation with n8n.

## Goals
- Answers cite file and page, and show the chart or table used.
- New PDFs in a folder are added automatically.
- Runs on one Windows 11 PC at no API cost.
- 20 test questions show whether a change helps or hurts.

## Non-goals (version one)
Audio, video, accounts, agents, cloud hosting, Telegram (needs a public address).

## Anti-goals
- Confident answers the documents do not support.
- Silent failures: a skipped figure or a switched model must be visible.

## Constraints
- Free limits are small and change. Plan for about 20 Gemini Flash, 500 Flash-Lite and
  100 Groq requests a day (third-party figures). Keep limits and model names in config.
- Free-tier content may be used by the provider, so no sensitive documents.
- No Docker (decided by the user). Built-in Qdrant suits up to about 20,000 pieces and lets
  only one program open the data at a time.
- Everything is installed on D:, because C: is nearly full.
- Documents and questions can be in any language (decided by the user on 2026-12-22).

## Approaches
1. All in n8n: quickest, but weak control over charts, tables and testing.
2. All in Python: full control, but every integration is hand-written.
3. Python for RAG, n8n for automation: recommended. Control where quality matters,
   at the cost of running two things.

## Components
| Part | Technology | Job |
|---|---|---|
| API | Python 3.11, FastAPI | Endpoints; serves the web page |
| Page | HTML and JavaScript | Ask, read answer, see sources and status |
| PDF reader | Docling | Text, tables, figures, page numbers; OCR for scans |
| Embeddings | FastEmbed: EmbeddingGemma 300M (q8) and BM25 without word endings | Meaning and keyword vectors, local |
| Search | Qdrant, built into the app, saved on disk | Hybrid search with rank fusion |
| Re-ranker | FastEmbed: bge-reranker-v2-m3 (int8), multilingual | Best 5 of 30, local |
| Figure descriptions | Gemini Flash-Lite | Makes figures searchable |
| Answers | Gemini Flash-Lite, then Flash, then Groq gpt-oss (text only) | Cited answers |
| Records | SQLite | Files, hashes, figure queue, daily usage |
| Automation | n8n (Node.js) | Schedules and alerts |

## Adding a PDF
1. n8n calls `POST /ingest/scan` every 5 minutes. Python reads `data/inbox`, so n8n
   needs no file access. Overlapping scans are refused.
2. Hash each file; skip known ones. Wait until a file's size is stable.
3. Docling extracts content. Text becomes passages of about 400 tokens that keep their
   heading and page. Tables stay whole as Markdown. Figures are saved as PNG.
4. Text and tables are indexed immediately. Figures join a queue, are described once,
   then indexed. If the daily limit is reached, the queue resumes on a later scan.
5. A failed file is recorded with its error, shown on the page, and tried 3 times at most;
   others continue. Scans run in the background because reading a PDF can take minutes.

## Asking a question
1. `POST /ask`: hybrid search returns 30 pieces; the re-ranker keeps 5.
2. Send those pieces with numbered sources, plus original images for figures.
3. The model must cite source numbers, or say the documents do not contain the answer.
   Invalid citations are rejected. Document text is treated as data, not instructions.
4. On a rate limit, move to the next model. The page names the model used and warns
   when a text-only model could not see a retrieved figure.

## Endpoints
`POST /ingest/scan`, `POST /ask`, `GET /documents`, `GET /summary?days=7`, `GET /health`

## n8n workflows
1. Every 5 minutes: scan the folder; alert on failure.
2. Weekly: fetch the summary and email it. Email login is set up by the user in n8n.

n8n reaches Python at `http://127.0.0.1:8000`. All services are for local use only.

## Secrets
Keys live in `.env`, excluded from Git. `.env.example` lists the names only.

## Testing
- Unit tests for chunking, duplicates, the figure queue, fallback and citations,
  with model calls faked.
- 20 questions with known answers and pages: some text, table, figure and unanswerable.
  Report whether the right page was found and whether the answer was right, with and
  without figures. Run on Flash-Lite to save the Flash allowance.

## Build order
1. Text questions with citations and the page
2. Tables and figures
3. The 20 test questions
4. n8n workflows

## Left to the builder
Page styling, exact prompts, module layout, passage-size tuning.
