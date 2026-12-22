from pathlib import Path

import pytest

from doclens.answer import NOT_FOUND, Answer, Source
from doclens.llm import NoModelAvailable
from doclens.models import Piece
from evals.run import Question, grade, load_questions, run, table


def question(kind="text", must_contain=("31 cm",), id="q"):
    if kind == "unanswerable":
        return Question(id, kind, "How?", None, None, [])
    return Question(id, kind, "How?", "a.pdf", 2, list(must_contain))


def answer(text="They reached 31 CM [1].", sources=(("a.pdf", 2),), found=True):
    pieces = [Piece(str(n), "d", name, page, "text", "") for n, (name, page) in enumerate(sources)]
    return Answer(text, found, [Source(n, p) for n, p in enumerate(pieces, 1)], "lite", None)


NOTHING = Answer(NOT_FOUND, False, [], "lite", None)


@pytest.mark.parametrize(
    "text, correct",
    [
        ("Red reached 31 CM, blue 24 cm [1].", True),
        ("Red reached 31 cm [1].", False),
        ("Red reached 131 cm, blue 24 cm [1].", False),  # another number
        ("Red reached 31\u00a0cm,\nblue 24 cm [1].", True),  # French spacing
    ],
)
def test_correct_needs_every_phrase(text, correct):
    q = question(must_contain=("31 cm", "24 cm"))
    assert grade(q, answer(text))["correct"] is correct


def test_citation_number_is_not_an_answer():
    assert not grade(question(must_contain=("5",)), answer("It is unclear [5]."))["correct"]


def test_not_found_is_never_correct_for_an_answerable_question():
    assert grade(question(must_contain=("documents",)), NOTHING)["correct"] is False


def test_unanswerable_is_correct_only_when_not_found():
    q = question("unanswerable")
    assert grade(q, NOTHING) == {"page_found": None, "correct": True}
    assert grade(q, answer()) == {"page_found": None, "correct": False}


@pytest.mark.parametrize(
    "sources, found",
    [((("a.pdf", 2),), True), ((("b.pdf", 2), ("a.pdf", 3)), False), ((), False)],
)
def test_page_found_needs_file_and_page(sources, found):
    assert grade(question(), answer(sources=sources))["page_found"] is found


class FakeAnswerer:
    def __init__(self, error=None):
        self.error = error
        self.calls = []

    def answer(self, text, include_figures=True):
        self.calls.append(include_figures)
        if self.error:
            raise self.error
        return answer() if include_figures else NOTHING


def test_each_question_runs_with_and_without_figures():
    answerer = FakeAnswerer()
    results = run([question()], answerer, pause=0)
    assert answerer.calls == [True, False]
    assert [(r.figures, r.correct) for r in results] == [(True, True), (False, False)]


def test_failed_request_is_not_counted_as_a_wrong_answer():
    """A busy model says nothing about how good DocLens is."""
    results = run([question()], FakeAnswerer(NoModelAvailable(["503"], False)), pause=0)
    assert [r.correct for r in results] == [None, None]
    assert "| text | no answer | no answer |" in table(results)


def test_busy_model_is_asked_again():
    class BusyTwice(FakeAnswerer):
        def answer(self, text, include_figures=True):
            self.calls.append(include_figures)
            if len(self.calls) <= 2:
                raise NoModelAvailable(["503"], False)
            return answer()

    answerer = BusyTwice()
    results = run([question()], answerer, pause=0)
    assert answerer.calls == [True, True, True, False]
    assert [r.correct for r in results] == [True, True]


def test_used_up_limit_stops_the_run():
    answerer = FakeAnswerer(NoModelAvailable(["daily limit"], True))
    results = run([question(id="a"), question(id="b")], answerer, pause=0)
    assert len(answerer.calls) == 1
    assert len(results) == 4  # all are reported, none is silently missing
    assert all(r.correct is None for r in results)


def test_scores_are_shown_by_kind():
    results = run([question(id="a"), question("unanswerable", id="b")], FakeAnswerer(), pause=0)
    text = table(results)
    assert "| text | 1/1 | 0/1 |" in text
    assert "| unanswerable | 0/1 | 1/1 |" in text
    assert "| **All** | 1/2 | 1/2 |" in text


def test_question_file_is_complete():
    questions = load_questions(Path("evals/questions.yaml"))
    kinds = [q.kind for q in questions]
    assert {k: kinds.count(k) for k in kinds} == {
        "text": 6, "table": 5, "figure": 6, "unanswerable": 3
    }
    assert len({q.id for q in questions}) == 20
    assert all(q.filename and q.page and q.must_contain for q in questions if q.kind != "unanswerable")
