from doclens.chunker import make_pieces
from doclens.models import Block


def words(count):
    return " ".join(f"w{i}" for i in range(count))


def test_passage_never_crosses_pages():
    blocks = [Block("text", "first page", 1, "Intro"), Block("text", "second page", 2, "Intro")]
    assert [p.page for p in make_pieces("d", "d.pdf", blocks)] == [1, 2]


def test_long_text_is_split():
    pieces = make_pieces("d", "d.pdf", [Block("text", words(700), 1, "")])
    assert len(pieces) == 3
    assert all(len(p.text.split()) <= 300 for p in pieces)
    assert " ".join(p.text for p in pieces).split() == words(700).split()


def test_table_stays_whole():
    [piece] = make_pieces("d", "d.pdf", [Block("table", words(500), 1, "")])
    assert piece.kind == "table"
    assert piece.text == words(500)


def test_heading_is_kept():
    [piece] = make_pieces("d", "d.pdf", [Block("text", "some text", 1, "Methods")])
    assert piece.heading == "Methods"


def test_ids_are_stable():
    blocks = [Block("text", words(700), 1, ""), Block("table", "| a |", 1, "")]
    first = [p.id for p in make_pieces("d", "d.pdf", blocks)]
    assert first == [p.id for p in make_pieces("d", "d.pdf", blocks)]
    assert len(set(first)) == 4


def test_short_paragraphs_are_joined_under_one_heading():
    blocks = [
        Block("text", "One.", 1, "A"),
        Block("text", "Two.", 1, "A"),
        Block("text", "Three.", 1, "B"),
    ]
    pieces = make_pieces("d", "d.pdf", blocks)
    assert [(p.heading, p.text) for p in pieces] == [("A", "One.\n\nTwo."), ("B", "Three.")]
