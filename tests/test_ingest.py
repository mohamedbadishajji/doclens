import pytest

from doclens import ingest
from doclens.ingest import Ingestor
from doclens.models import Block, Extracted, Figure
from doclens.reader import ReadError
from doclens.store import Store


class FakeIndex:
    def __init__(self):
        self.pieces = []

    def add(self, pieces):
        self.pieces.extend(pieces)


class FakeReader:
    """Reads a file's own bytes as its text. Contents that start with `bad` or `crash` fail."""

    def __init__(self):
        self.read = []

    def __call__(self, path):
        content = path.read_bytes().decode()
        self.read.append(path.name)
        if content.startswith("bad"):
            raise ReadError("The file is damaged.")
        if content.startswith("crash"):
            raise RuntimeError("no internet")
        figures = [Figure(2, b"png bytes", "Figure 1", 400, 300)] if "figure" in content else []
        if "logo" in content:
            figures = [
                Figure(1, b"icon", "", 99, 300),
                Figure(1, b"line", "", 400, 99),
                Figure(1, b"chart", "", 100, 100),
            ]
        return Extracted([Block("text", content, 1, "Intro")], figures)


@pytest.fixture
def inbox(tmp_path):
    path = tmp_path / "inbox"
    path.mkdir()
    return path


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "doclens.db")


@pytest.fixture
def ingestor(tmp_path, store):
    return Ingestor(tmp_path, store, FakeIndex(), read=FakeReader(), settle_seconds=0)


def statuses(store):
    return {d.filename: (d.status, d.attempts) for d in store.documents()}


def test_new_pdf_is_indexed(ingestor, inbox, store):
    (inbox / "a.pdf").write_text("hello")
    result = ingestor.scan()
    assert (result.indexed, result.failed, result.error) == (["a.pdf"], [], None)
    assert [(p.filename, p.page, p.text) for p in ingestor.index.pieces] == [("a.pdf", 1, "hello")]
    assert statuses(store) == {"a.pdf": ("indexed", 1)}


def test_second_scan_does_nothing(ingestor, inbox):
    (inbox / "a.pdf").write_text("hello")
    ingestor.scan()
    assert ingestor.scan().indexed == []
    assert ingestor.read.read == ["a.pdf"]


def test_same_file_two_names_indexed_once(ingestor, inbox):
    (inbox / "a.pdf").write_text("hello")
    (inbox / "b.pdf").write_text("hello")
    assert ingestor.scan().indexed == ["a.pdf"]
    assert len(ingestor.index.pieces) == 1


def test_same_bad_file_two_names_uses_one_attempt(ingestor, inbox, store):
    (inbox / "a.pdf").write_text("bad")
    (inbox / "b.pdf").write_text("bad")
    assert len(ingestor.scan().failed) == 1
    assert statuses(store) == {"a.pdf": ("failed", 1)}


def test_bad_pdf_does_not_stop_others(ingestor, inbox, store):
    (inbox / "a.pdf").write_text("bad")
    (inbox / "b.pdf").write_text("good")
    result = ingestor.scan()
    assert result.failed == [{"filename": "a.pdf", "error": "The file is damaged."}]
    assert result.indexed == ["b.pdf"]
    assert result.error is None


def test_unexpected_error_is_reported_and_file_is_kept_for_later(ingestor, inbox, store):
    """A missing model or connection is not the PDF's fault."""
    (inbox / "a.pdf").write_text("crash")
    (inbox / "b.pdf").write_text("good")
    result = ingestor.scan()
    assert result.error == "a.pdf: no internet"
    assert (result.indexed, result.failed) == (["b.pdf"], [])
    assert statuses(store)["a.pdf"][0] == "pending"


def test_growing_file_is_left_for_next_scan(ingestor, inbox, store, monkeypatch):
    path = inbox / "a.pdf"
    path.write_text("half")

    def grow(seconds):
        path.write_text("half and more")

    monkeypatch.setattr(ingest, "sleep", grow)
    assert ingestor.scan().indexed == []
    assert store.documents() == []

    monkeypatch.setattr(ingest, "sleep", lambda seconds: None)
    assert ingestor.scan().indexed == ["a.pdf"]


def test_figures_are_saved_and_queued(ingestor, inbox, store, tmp_path):
    (inbox / "a.pdf").write_text("with a figure")
    ingestor.scan()
    [figure] = store.pending_figures(10)
    assert (figure.filename, figure.page, figure.caption) == ("a.pdf", 2, "Figure 1")
    assert figure.image_path == f"figures/{figure.id}.png"
    assert (tmp_path / figure.image_path).read_bytes() == b"png bytes"


def test_small_images_are_skipped(ingestor, inbox, store, tmp_path):
    """Logos and icons would use up the daily limit."""
    (inbox / "a.pdf").write_text("logo")
    ingestor.scan()
    [figure] = store.pending_figures(10)
    assert (tmp_path / figure.image_path).read_bytes() == b"chart"


def test_figures_are_described_after_reading(ingestor, inbox, store):
    (inbox / "a.pdf").write_text("with a figure")
    ingestor.describe = lambda: len(store.pending_figures(10))
    result = ingestor.scan()
    assert (result.indexed, result.described, result.error) == (["a.pdf"], 1, None)


def test_figure_problem_does_not_undo_the_scan(ingestor, inbox):
    def fail():
        raise RuntimeError("disk full")

    (inbox / "a.pdf").write_text("hello")
    ingestor.describe = fail
    result = ingestor.scan()
    assert result.indexed == ["a.pdf"]
    assert result.error == "Charts: disk full"


def test_missing_inbox_is_created(tmp_path, store):
    ingestor = Ingestor(tmp_path, store, FakeIndex(), read=FakeReader(), settle_seconds=0)
    assert ingestor.scan().indexed == []
    assert (tmp_path / "inbox").is_dir()
