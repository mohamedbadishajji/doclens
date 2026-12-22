# DocLens

Personal tool: ask questions about PDFs, get cited answers using text, tables and figures.

- Design: `docs/superpowers/specs/2026-12-20-doclens-design.md`
- Build plan: `docs/superpowers/plans/2026-12-20-doclens.md`
- Where we are: `docs/progress.md`. Read it first and update it after each task.

## Decided by the user
- Free API keys only (Gemini, optional Groq). n8n for automation. No Docker.
- Everything stays on D:. C: is nearly full.
- `requirements.txt` is the single list of Python libraries.
- Build natively in one session, without a subagent per task.

## Rules
- Use `.venv\Scripts\python` (Python 3.11). For pip, set `TMP`, `TEMP` and `PIP_CACHE_DIR`
  to folders under `D:\doclens\.cache`.
- Work on the `build-doclens` branch. Write a failing test before the code.
- The user puts keys in `.env`. Never ask for them in chat, print them or commit them.
- Explain things in plain language.
- Page style, approved by the user on 2026-12-22 (`doclens/static/`): ink navy, pearl white and coral;
  Funnel Display font; realistic 3D objects; still background; dark (default) and light modes with an
  animated change; animated menu. No moving ink and no wavy section edges.
