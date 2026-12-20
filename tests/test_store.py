from datetime import datetime, timezone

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
