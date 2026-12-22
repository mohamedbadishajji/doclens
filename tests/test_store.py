import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from doclens.models import QueuedFigure
from doclens.store import Store


class Clock:
    def __init__(self):
        self.time = datetime(2026, 12, 20, 7, 59, tzinfo=timezone.utc)

    def __call__(self):
        return self.time


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(tmp_path, clock):
    return Store(tmp_path / "doclens.db", now=clock)


def test_indexed_file_not_ingested_again(store):
    assert store.should_ingest("a") is True
    store.start("a", "a.pdf")
    store.finish("a")
    assert store.should_ingest("a") is False


def test_failed_file_stops_after_three_attempts(store):
    for expected in (True, True, False):
        store.start("a", "a.pdf")
        store.finish("a", error="unreadable")
        assert store.should_ingest("a") is expected
    [document] = store.documents()
    assert (document.status, document.attempts, document.error) == ("failed", 3, "unreadable")


def test_interrupted_file_is_retried(store):
    store.start("a", "a.pdf")
    assert store.should_ingest("a") is True


def test_spend_stops_at_limit(store):
    assert [store.try_spend("flash", 2) for _ in range(3)] == [True, True, False]
    assert store.usage_today() == {"flash": 2}


def test_spend_resets_at_midnight_pacific(store, clock):
    assert store.try_spend("flash", 1) is True
    assert store.try_spend("flash", 1) is False
    clock.time = datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc)
    assert store.usage_today() == {}
    assert store.try_spend("flash", 1) is True


def test_figure_queued_once(store):
    figure = QueuedFigure("f1", "a", "a.pdf", 2, "Figure 1", "figures/f1.png")
    store.queue_figure(figure)
    assert store.pending_figures(10) == [figure]
    store.figure_done("f1")
    store.queue_figure(figure)
    assert store.pending_figures(10) == []


def test_summary_covers_only_recent_days(store, clock):
    store.start("old", "old.pdf")
    store.finish("old")
    clock.time = datetime(2026, 12, 30, tzinfo=timezone.utc)
    store.start("new", "new.pdf")
    store.finish("new")
    store.start("bad", "bad.pdf")
    store.finish("bad", error="unreadable")
    store.queue_figure(QueuedFigure("f1", "new", "new.pdf", 1, "", "f1.png"))
    assert store.summary(7) == {
        "added": ["new.pdf"],
        "failed": [{"filename": "bad.pdf", "error": "unreadable"}],
        "figures_waiting": 1,
    }


def test_older_database_still_works(tmp_path):
    """Databases made before a failed figure's time was recorded."""
    path = tmp_path / "old.db"
    db = sqlite3.connect(path)
    db.execute(
        """CREATE TABLE figures (id TEXT PRIMARY KEY, doc_id TEXT NOT NULL, filename TEXT NOT NULL,
           page INTEGER NOT NULL, caption TEXT NOT NULL, image_path TEXT NOT NULL,
           done INTEGER NOT NULL DEFAULT 0)"""
    )
    db.execute("INSERT INTO figures VALUES ('f', 'd', 'a.pdf', 1, '', 'figures/f.png', 0)")
    db.commit()
    db.close()
    store = Store(path)
    assert [f.id for f in store.pending_figures(10)] == ["f"]
    store.figure_failed("f")
    assert Store(path).pending_figures(10) == []


def test_removed_document_can_be_added_again(store):
    figure = QueuedFigure("f", "a", "a.pdf", 1, "", "figures/f.png")
    for doc_id in ("a", "b"):
        store.start(doc_id, f"{doc_id}.pdf")
        store.finish(doc_id)
    store.queue_figure(figure)
    store.queue_figure(QueuedFigure("g", "b", "b.pdf", 1, "", "figures/g.png"))
    store.figure_done("f")

    assert store.remove("a") == ["figures/f.png"]
    assert [d.doc_id for d in store.documents()] == ["b"]
    assert [f.id for f in store.pending_figures(10)] == ["g"]
    assert store.should_ingest("a")
    store.queue_figure(figure)
    assert len(store.pending_figures(10)) == 2


def test_questions_are_kept_newest_first(store, clock):
    first = store.save_question("How?", {"text": "It grows [1].", "found": True})
    clock.time += timedelta(days=30)
    second = store.save_question("Où ?", {"text": "", "found": False})

    assert store.question(first.id) == first
    assert (first.question, first.answer["text"]) == ("How?", "It grows [1].")
    assert store.questions() == [
        {"id": second.id, "asked_at": second.asked_at, "question": "Où ?", "understood": None, "found": False},
        {"id": first.id, "asked_at": first.asked_at, "question": "How?", "understood": None, "found": True},
    ]


def test_deleted_question_is_gone_and_its_number_is_not_used_again(store):
    first = store.save_question("How?", {"found": True})
    assert store.delete_question(first.id) is True
    assert store.delete_question(first.id) is False
    assert store.question(first.id) is None
    assert store.save_question("Where?", {"found": True}).id != first.id


def test_conversation_holds_the_last_questions_in_order(store):
    ids = [None]
    for n in range(5):
        saved = store.save_question(f"q{n}", {"found": True}, understood=f"full q{n}", follows=ids[-1])
        ids.append(saved.id)
    assert store.question(ids[2]).follows == ids[1]
    assert [q.question for q in store.conversation(ids[-1])] == ["q2", "q3", "q4"]
    assert [q.question for q in store.conversation(ids[2])] == ["q0", "q1"]
    assert store.questions()[0]["understood"] == "full q4"
    store.delete_question(ids[4])
    assert [q.question for q in store.conversation(ids[-1])] == ["q4"]
    assert store.conversation(ids[4]) == []
