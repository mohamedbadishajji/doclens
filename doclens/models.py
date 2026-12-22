"""Data types shared between modules."""

from dataclasses import dataclass
from typing import Literal


@dataclass
class Block:
    """A run of text or one table, as read from a PDF page."""

    kind: Literal["text", "table"]
    text: str
    page: int
    heading: str


@dataclass
class Figure:
    page: int
    png: bytes
    caption: str
    width: int
    height: int


@dataclass
class Extracted:
    blocks: list[Block]
    figures: list[Figure]


@dataclass
class Piece:
    """The unit that is searched and cited."""

    id: str
    doc_id: str
    filename: str
    page: int
    kind: Literal["text", "table", "figure"]
    text: str
    heading: str = ""
    image_path: str | None = None


@dataclass
class Document:
    doc_id: str
    filename: str
    status: Literal["pending", "indexed", "failed"]
    attempts: int
    error: str | None
    added_at: str


@dataclass
class Asked:
    """A question that got a reply, as it was shown."""

    id: int
    asked_at: str
    question: str
    answer: dict  # an `Answer`, as plain data
    documents: list[dict] | None = None  # {"doc_id", "filename"} of the chosen PDFs. None: all
    understood: str | None = None  # a follow-up, completed from the questions before it
    follows: int | None = None  # the id of the question before it


@dataclass
class QueuedFigure:
    id: str
    doc_id: str
    filename: str
    page: int
    caption: str
    image_path: str
