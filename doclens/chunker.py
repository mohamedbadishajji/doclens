"""Split the blocks of a PDF into the pieces that are searched and cited."""

import uuid

from doclens.models import Block, Piece

NAMESPACE = uuid.UUID("6f0f3c52-5f0e-4c39-9d53-3f1f6f6b7c11")


def piece_id(doc_id: str, kind: str, n: int) -> str:
    """The same input always gives the same id, so re-indexing overwrites."""
    return str(uuid.uuid5(NAMESPACE, f"{doc_id}/{kind}/{n}"))


def make_pieces(
    doc_id: str, filename: str, blocks: list[Block], max_words: int = 300
) -> list[Piece]:
    """Join short paragraphs and split long ones. Tables stay whole.

    A piece never crosses a page or a heading, so its citation is exact.
    """
    pieces: list[Piece] = []
    counts = {"text": 0, "table": 0}
    waiting: list[str] = []  # paragraphs for the next text piece
    place: tuple[int, str] | None = None  # their page and heading

    def add(kind: str, text: str, page: int, heading: str) -> None:
        id = piece_id(doc_id, kind, counts[kind])
        counts[kind] += 1
        pieces.append(Piece(id, doc_id, filename, page, kind, text, heading))

    def flush() -> None:
        if waiting:
            add("text", "\n\n".join(waiting), *place)
            waiting.clear()

    for block in blocks:
        if block.kind == "table":
            flush()
            add("table", block.text, block.page, block.heading)
            continue

        words = block.text.split()
        waiting_words = sum(len(text.split()) for text in waiting)
        if (block.page, block.heading) != place or waiting_words + len(words) > max_words:
            flush()
        place = (block.page, block.heading)

        if len(words) <= max_words:
            if words:
                waiting.append(block.text)
        else:
            for start in range(0, len(words), max_words):
                add("text", " ".join(words[start : start + max_words]), *place)
    flush()
    return pieces
