import json
from datetime import datetime, timedelta, timezone

import pytest

from doclens.figures import describe_pending
from doclens.llm import Model, ModelChain, ModelError, RateLimited
from doclens.models import Piece, QueuedFigure
from doclens.store import Store


class Clock:
    def __init__(self):
        self.time = datetime(2026, 12, 22, 20, tzinfo=timezone.utc)

    def __call__(self):
        return self.time


class FakeIndex:
    def __init__(self):
        self.pieces = []
        self.error = None

    def add(self, pieces):
        if self.error:
            raise self.error
        self.pieces.extend(pieces)


class FakeModel:
    """Describes each image as `Bars for <image bytes>`, unless told to fail for it."""

    def __init__(self):
        self.failures = {}
        self.calls = []

    def __call__(self, prompt, images):
        [image] = images
        self.calls.append((prompt, image))
        failure = self.failures.get(image)
        if isinstance(failure, Exception):
            raise failure
        return failure or json.dumps({"description": f"Bars for {image.decode()}."})


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(tmp_path, clock):
    return Store(tmp_path / "doclens.db", now=clock)


@pytest.fixture
def index():
    return FakeIndex()


@pytest.fixture
def model():
    return FakeModel()


@pytest.fixture
def queue(tmp_path, store):
    (tmp_path / "figures").mkdir()

    def queue(*ids):
        for id in ids:
            (tmp_path / "figures" / f"{id}.png").write_bytes(id.encode())
            store.queue_figure(
                QueuedFigure(id, "d", "plants.pdf", 4, "Figure 2. Height.", f"figures/{id}.png")
            )

    return queue


@pytest.fixture
def describe(tmp_path, store, index, model):
    def describe(limit=10, daily=100):
        chain = ModelChain([Model("lite", daily, True, model)], store)
        return describe_pending(store, chain, index, tmp_path, limit)

    return describe


def waiting(store):
    return store.summary(1)["figures_waiting"]


def test_description_is_indexed(describe, queue, index, store, model):
    queue("a")
    assert describe() == 1
    assert index.pieces == [
        Piece(
            "a", "d", "plants.pdf", 4, "figure", "Figure 2. Height.\nBars for a.", "", "figures/a.png"
        )
    ]
    assert "Figure 2. Height." in model.calls[0][0]
    assert waiting(store) == 0


def test_only_the_given_number_at_a_time(describe, queue, store):
    queue("a", "b", "c")
    assert describe(limit=2) == 2
    assert waiting(store) == 1


@pytest.mark.parametrize("daily, failure", [(0, None), (100, RateLimited("slow"))])
def test_limit_reached_keeps_figure_waiting(describe, queue, store, model, daily, failure):
    queue("a", "b")
    model.failures = {b"a": failure}
    assert describe(daily=daily) == 0
    assert len(model.calls) <= 1  # the others would be refused too
    assert len(store.pending_figures(10)) == 2


def test_figure_done_only_after_indexing(describe, queue, index, store):
    queue("a")
    index.error = RuntimeError("disk full")
    with pytest.raises(RuntimeError):
        describe()
    assert len(store.pending_figures(10)) == 1


@pytest.mark.parametrize(
    "failure", [ModelError("blocked"), "not json", "[]", '{"description": " "}', '{"description": 5}']
)
def test_bad_figure_does_not_block_others_and_waits_an_hour(
    describe, queue, store, model, clock, failure
):
    queue("a", "b")
    model.failures = {b"a": failure}
    assert describe() == 1
    assert describe() == 0
    assert len(model.calls) == 2  # the bad one was not sent again
    assert waiting(store) == 1  # but the page still shows it
    clock.time += timedelta(minutes=61)
    model.failures = {}
    assert describe() == 1


def test_stops_early_when_the_model_is_down(describe, queue, model):
    """Each failed request can take as long as the time limit."""
    queue("a", "b", "c", "d")
    model.failures = dict.fromkeys([b"a", b"b", b"c", b"d"], ModelError("no internet"))
    assert describe() == 0
    assert len(model.calls) == 2


def test_figure_without_its_image_is_dropped(describe, queue, store, tmp_path):
    queue("a", "b")
    (tmp_path / "figures" / "a.png").unlink()
    assert describe() == 1
    assert waiting(store) == 0
