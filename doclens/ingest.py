"""Index the new PDFs in the inbox folder, describe their figures, and remove PDFs."""

import hashlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from time import sleep

from send2trash import send2trash

from doclens.chunker import make_pieces, piece_id
from doclens.index import Index
from doclens.models import Document, Extracted, QueuedFigure
from doclens.reader import ReadError, read_pdf
from doclens.store import Store, utc_now

MIN_FIGURE_PIXELS = 100  # smaller images are logos and icons


class FileInUse(Exception):
    """Another program has the file open. The message is the file's name."""


@dataclass
class ScanResult:
    indexed: list[str]
    failed: list[dict]  # {"filename", "error"}
    finished_at: str
    error: str | None  # a problem with DocLens itself, not with one PDF
    described: int = 0  # figures that became searchable


class Ingestor:
    def __init__(
        self,
        data_dir: Path,
        store: Store,
        index: Index,
        read: Callable[[Path], Extracted] = read_pdf,
        settle_seconds: float = 2,
        describe: Callable[[], int] = lambda: 0,
        recycle: Callable[[Path], None] = send2trash,
    ):
        self.data_dir = data_dir
        self.store = store
        self.index = index
        self.read = read
        self.settle_seconds = settle_seconds
        self.describe = describe  # describes some waiting figures and returns how many
        self.recycle = recycle  # moves a file to the Recycle Bin

    def scan(self) -> ScanResult:
        indexed: list[str] = []
        failed: list[dict] = []
        errors: list[str] = []
        seen: set[str] = set()  # the same file under two names uses one attempt
        for path in self._settled_files():
            doc_id = _hash(path)
            if doc_id is None or doc_id in seen or not self.store.should_ingest(doc_id):
                continue
            seen.add(doc_id)
            self.store.start(doc_id, path.name)
            try:
                self._ingest(doc_id, path)
            except ReadError as e:
                self.store.finish(doc_id, error=str(e))
                failed.append({"filename": path.name, "error": str(e)})
            except Exception as e:
                # Not the PDF's fault, for example no internet for a model download.
                # The file stays pending, so the next scan tries it again.
                errors.append(f"{path.name}: {e}")
            else:
                self.store.finish(doc_id)
                indexed.append(path.name)
        described = 0
        try:
            described = self.describe()
        except Exception as e:
            errors.append(f"Charts: {e}")
        finished_at = utc_now().isoformat(timespec="seconds")
        return ScanResult(indexed, failed, finished_at, "; ".join(errors) or None, described)

    def _settled_files(self) -> list[Path]:
        """PDFs whose size is not changing. The others are still being copied."""
        inbox = self.data_dir / "inbox"
        inbox.mkdir(parents=True, exist_ok=True)
        before = _sizes(inbox)
        if not before:
            return []
        sleep(self.settle_seconds)
        after = _sizes(inbox)
        return [path for path, size in before.items() if after.get(path) == size]

    def _ingest(self, doc_id: str, path: Path) -> None:
        extracted = self.read(path)
        self.index.add(make_pieces(doc_id, path.name, extracted.blocks))
        seen: set[bytes] = set()  # a logo can be on every page, and each figure costs a request
        for n, figure in enumerate(extracted.figures):
            if min(figure.width, figure.height) < MIN_FIGURE_PIXELS or figure.png in seen:
                continue
            seen.add(figure.png)
            id = piece_id(doc_id, "figure", n)
            image_path = f"figures/{id}.png"  # relative to data_dir
            target = self.data_dir / image_path
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(figure.png)
            self.store.queue_figure(
                QueuedFigure(id, doc_id, path.name, figure.page, figure.caption, image_path)
            )


    def remove(self, doc_id: str) -> None:
        """Move the PDF to the Recycle Bin and forget it. Not to be used during a scan.

        The file goes first: if that fails, nothing has changed yet.
        """
        for path in _copies(self.data_dir / "inbox", doc_id):
            try:
                self.recycle(path)
            except OSError as e:
                raise FileInUse(path.name) from e
        self.index.remove(doc_id)
        for image_path in self.store.remove(doc_id):
            (self.data_dir / image_path).unlink(missing_ok=True)


def find_pdf(data_dir: Path, document: Document) -> Path | None:
    """The document's file, even if it was renamed, or None if it is gone."""
    return next(_copies(data_dir / "inbox", document.doc_id, document.filename), None)


def _copies(inbox: Path, doc_id: str, likely: str = "") -> Iterator[Path]:
    """The files with this content. The one named `likely` is checked first."""
    paths = sorted(inbox.glob("*.pdf"), key=lambda path: path.name != likely)
    return (path for path in paths if _hash(path) == doc_id)


def _sizes(inbox: Path) -> dict[Path, int]:
    return {p: p.stat().st_size for p in sorted(inbox.glob("*.pdf")) if p.is_file()}


def _hash(path: Path) -> str | None:
    """The file's SHA-256, or None while Windows is still copying it or it is gone."""
    try:
        with path.open("rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()
    except (PermissionError, FileNotFoundError):
        return None
