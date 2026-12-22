"""Index the new PDFs in the inbox folder."""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from time import sleep

from doclens.chunker import make_pieces, piece_id
from doclens.index import Index
from doclens.models import Extracted, QueuedFigure
from doclens.reader import ReadError, read_pdf
from doclens.store import Store, utc_now


@dataclass
class ScanResult:
    indexed: list[str]
    failed: list[dict]  # {"filename", "error"}
    finished_at: str
    error: str | None  # a problem with DocLens itself, not with one PDF


class Ingestor:
    def __init__(
        self,
        data_dir: Path,
        store: Store,
        index: Index,
        read: Callable[[Path], Extracted] = read_pdf,
        settle_seconds: float = 2,
    ):
        self.data_dir = data_dir
        self.store = store
        self.index = index
        self.read = read
        self.settle_seconds = settle_seconds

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
        return ScanResult(
            indexed, failed, utc_now().isoformat(timespec="seconds"), "; ".join(errors) or None
        )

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
        for n, figure in enumerate(extracted.figures):
            id = piece_id(doc_id, "figure", n)
            image_path = f"figures/{id}.png"  # relative to data_dir
            target = self.data_dir / image_path
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(figure.png)
            self.store.queue_figure(
                QueuedFigure(id, doc_id, path.name, figure.page, figure.caption, image_path)
            )


def _sizes(inbox: Path) -> dict[Path, int]:
    return {p: p.stat().st_size for p in sorted(inbox.glob("*.pdf")) if p.is_file()}


def _hash(path: Path) -> str | None:
    """The file's SHA-256, or None while Windows is still copying it or it is gone."""
    try:
        with path.open("rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()
    except (PermissionError, FileNotFoundError):
        return None
