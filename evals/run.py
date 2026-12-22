"""Score DocLens on the test questions. Close DocLens first, then run `python -m evals.run`."""

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from time import sleep
from typing import Literal

import yaml

from doclens.answer import MARKER, Answer, Answerer
from doclens.api import BUSY, build_services
from doclens.config import Settings
from doclens.index import IndexBusy
from doclens.llm import ModelChain, NoModelAvailable, gemini_model

QUESTIONS = Path(__file__).parent / "questions.yaml"
PAUSE_SECONDS = 5  # the free models also limit the requests per minute
TRIES = 4  # a busy free model often answers a little later


@dataclass
class Question:
    id: str
    kind: Literal["text", "table", "figure", "unanswerable"]
    question: str
    filename: str | None
    page: int | None
    must_contain: list[str]


@dataclass
class Result:
    question: Question
    figures: bool  # whether the search included figures
    correct: bool | None  # None when no model answered
    page_found: bool | None
    text: str


def load_questions(path: Path) -> list[Question]:
    return [Question(**item) for item in yaml.safe_load(path.read_text(encoding="utf-8"))]


def grade(q: Question, a: Answer) -> dict:
    """`page_found` says whether the answer cites the expected page."""
    if q.kind == "unanswerable":
        return {"page_found": None, "correct": not a.found}
    text = _plain(MARKER.sub(" ", a.text))
    return {
        "page_found": any((s.piece.filename, s.piece.page) == (q.filename, q.page) for s in a.sources),
        "correct": a.found and all(_contains(text, phrase) for phrase in q.must_contain),
    }


def _plain(text: str) -> str:
    return " ".join(text.lower().split())  # also turns special spaces into plain ones


def _contains(text: str, phrase: str) -> bool:
    """A number must match as a whole: 31 is not in 131."""
    return re.search(rf"(?<!\d){re.escape(_plain(phrase))}(?!\d)", text) is not None


def run(questions: list[Question], answerer: Answerer, pause: float = PAUSE_SECONDS) -> list[Result]:
    """Ask each question with and without figures."""
    results: list[Result] = []
    stopped = None  # the reason, once the free limit is used up
    for q in questions:
        for figures in (True, False):
            if stopped:
                results.append(Result(q, figures, None, None, stopped))
                continue
            try:
                answer = _ask(answerer, q.question, figures, pause)
                result = Result(q, figures, **grade(q, answer), text=answer.text)
            except NoModelAvailable as e:
                result = Result(q, figures, None, None, f"No answer: {e}")
                stopped = result.text if e.limits_only else None
            results.append(result)
            print(f"{q.id}, {'with' if figures else 'without'} figures: {_word(result)}", flush=True)
            sleep(pause)
    return results


def _ask(answerer: Answerer, question: str, figures: bool, pause: float) -> Answer:
    """Ask again only when no model answered, never because the answer is wrong."""
    for tries_left in reversed(range(TRIES)):
        try:
            return answerer.answer(question, include_figures=figures)
        except NoModelAvailable as e:
            if e.limits_only or not tries_left:
                raise
            sleep(pause * 2)


def _word(result: Result) -> str:
    return {True: "correct", False: "wrong", None: "no answer"}[result.correct]


def table(results: list[Result]) -> str:
    """The scores by kind of question, as a Markdown table."""
    lines = ["| Questions | With figures | Without figures |", "|---|---|---|"]
    kinds = list(dict.fromkeys(r.question.kind for r in results))
    for name, group in [(k, [k]) for k in kinds] + [("**All**", kinds)]:
        cells = [
            _score([r for r in results if r.question.kind in group and r.figures is figures])
            for figures in (True, False)
        ]
        lines.append(f"| {name} | {cells[0]} | {cells[1]} |")
    return "\n".join(lines)


def _score(results: list[Result]) -> str:
    answered = [r for r in results if r.correct is not None]
    missing = len(results) - len(answered)
    if not answered:
        return "no answer"
    score = f"{sum(r.correct for r in answered)}/{len(answered)}"
    return f"{score} ({missing} without an answer)" if missing else score


def main() -> None:
    settings = Settings()
    try:
        services = build_services(settings)
    except IndexBusy:
        sys.exit(BUSY)
    key = settings.gemini_api_key.get_secret_value().strip()
    if not key:
        sys.exit("The test needs a Gemini key in the .env file.")
    questions = load_questions(QUESTIONS)
    ready = {d.filename for d in services.store.documents() if d.status == "indexed"}
    if missing := {q.filename for q in questions if q.filename} - ready:
        sys.exit(f"Add these PDFs to DocLens first: {', '.join(sorted(missing))}")
    if waiting := services.store.summary(1)["figures_waiting"]:
        print(f"Warning: {waiting} figures are not described yet, so they cannot be found.")

    # One model only, so the scores do not depend on which model happens to be free.
    chain = ModelChain([gemini_model(settings.lite_model, settings.lite_daily, key)], services.store)
    results = run(questions, Answerer(services.answerer.index, chain, services.data_dir))
    for r in results:
        if r.correct is not True or r.page_found is False:
            figures = "with" if r.figures else "without"
            note = "" if r.page_found is not False else ", expected page not cited"
            print(f"\n{r.question.id} {figures} figures: {_word(r)}{note}\n  {r.text}")
    print(f"\n{table(results)}")


if __name__ == "__main__":
    main()
