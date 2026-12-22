"""The endpoints and the web page. Run with `python -m doclens.api`."""

import hashlib
import logging
import mimetypes
import re
import socket
import sys
import webbrowser
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from threading import Lock, Thread, Timer
from typing import Annotated
from uuid import UUID, uuid4

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from doclens import MODELS_DIR
from doclens.answer import Answerer
from doclens.config import Settings
from doclens.figures import BATCH, describe_pending
from doclens.index import FastEmbedder, FastReranker, Index, IndexBusy, open_client
from doclens.ingest import FileInUse, Ingestor, ScanResult, find_pdf
from doclens.llm import ModelChain, NoModelAvailable, gemini_model, groq_model
from doclens.models import Asked, Document
from doclens.store import Store, utc_now

log = logging.getLogger("uvicorn.error")  # shown in the window where DocLens runs

HOST, PORT = "127.0.0.1", 8000
URL = f"http://{HOST}:{PORT}"
OPEN_AFTER_SECONDS = 1.5  # the server needs a moment before the page can load
STATIC = Path(__file__).parent / "static"
MAX_PDF_BYTES = 200 * 1024 * 1024
MAX_NAME = 200
CHART_SHARE = 0.8  # of Flash-Lite's daily requests. The rest is kept for questions.

BUSY = (
    "DocLens is already running, or another program has its search data open. "
    "Close it and try again."
)
PORT_TAKEN = f"Port {PORT} is used by another program. Close it and try again."
NO_KEYS = "There is no API key yet. Put your Gemini key in the .env file, then start DocLens again."
LIMITS_USED = "Today's free requests are used up. Try again tomorrow."
NO_MODEL = (
    "None of the AI models could answer. Check your internet connection, then ask again. "
    "If it keeps happening, check the keys in the .env file."
)
ASK_FAILED = (
    "DocLens could not answer because of an unexpected problem. "
    "The window where DocLens runs shows the details."
)
PDF_GONE = (
    "This PDF is not in the folder data\\inbox any more. It was moved, changed or removed from DocLens."
)
CHOICE_GONE = "A PDF you chose is not in your library any more. Choose the PDFs again."
EARLIER_GONE = "The question before this one was deleted. Ask it as a new question."
QUESTION_GONE = "This question was deleted."
CHECK_RUNNING = (
    "DocLens is reading PDFs or charts at the moment. Wait until the folder check is finished, "
    "then remove the PDF."
)

# Windows can have these file types registered wrongly, and browsers then refuse the files.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("font/woff2", ".woff2")


@dataclass
class Services:
    store: Store
    ingestor: Ingestor
    answerer: Answerer
    data_dir: Path
    limits: dict[str, int]  # model name to daily limit, in the order they are tried


class Question(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    doc_ids: Annotated[list[str], Field(min_length=1)] | None = None  # None: all PDFs
    follows: int | None = None  # the id of the question before a follow-up


class ScanRunner:
    """Runs one folder check at a time in the background."""

    def __init__(self, scan: Callable[[], ScanResult]):
        self._scan = scan
        self._lock = Lock()
        self._again = False
        self.running = False
        self.last: ScanResult | None = None

    def start(self, again: bool = False) -> bool:
        """False if a check is already running. With `again`, another one then follows it."""
        with self._lock:
            if self.running:
                self._again = self._again or again
                return False
            self.running = True
        Thread(target=self._run, daemon=True).start()
        return True

    def when_idle(self, action: Callable[[], None]) -> bool:
        """Do `action` and keep checks from starting meanwhile. False if one is running."""
        with self._lock:
            if self.running:
                return False
            action()
            return True

    def _run(self) -> None:
        results = []
        while True:
            try:
                results.append(self._scan())
            except Exception as e:
                log.exception("The folder check stopped")
                finished_at = utc_now().isoformat(timespec="seconds")
                results.append(ScanResult([], [], finished_at, f"The folder check stopped: {e}"))
            with self._lock:
                # A full batch of figures means that more are probably waiting.
                if self._again or results[-1].described >= BATCH:
                    self._again = False
                    continue
                self.last = _joined(results)
                self.running = False
                return


def _joined(results: list[ScanResult]) -> ScanResult:
    """Several checks in a row, reported as one."""
    failed = {f["filename"]: f for r in results for f in r.failed}  # the latest error counts
    return ScanResult(
        [name for r in results for name in r.indexed],
        list(failed.values()),
        results[-1].finished_at,
        results[-1].error,
        sum(r.described for r in results),
    )


def create_app(services: Services) -> FastAPI:
    app = FastAPI(title="DocLens", docs_url=None, redoc_url=None, openapi_url=None)
    # A web page elsewhere cannot reach DocLens by pointing its own address at this PC.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    scans = ScanRunner(services.ingestor.scan)
    saving = Lock()

    @app.middleware("http")
    async def protect(request: Request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def last_scan() -> dict | None:
        return asdict(scans.last) if scans.last else None

    @app.post("/ingest/scan", status_code=202)
    def scan() -> dict:
        last = last_scan()  # read first: a quick new check could already replace it
        return {"started": scans.start(), "last_scan": last}

    @app.put("/inbox/{filename}", status_code=201)
    async def add_pdf(filename: str, request: Request) -> dict:
        """Save a PDF in the inbox folder and start reading it.

        The file is the plain request body. A browser lets another website send a form here,
        but not a PUT.
        """
        _check_name(filename)
        inbox = services.data_dir / "inbox"
        inbox.mkdir(parents=True, exist_ok=True)
        part = inbox / f"{uuid4()}.part"  # not a .pdf, so a folder check ignores it
        try:
            digest = await _receive(request, part, filename)
            saved = await run_in_threadpool(_keep, services.store, part, filename, digest, saving)
        finally:
            part.unlink(missing_ok=True)
        if saved.added:
            scans.start(again=True)
        return asdict(saved)

    @app.post("/ask")
    def ask(body: Question) -> Asked:
        chosen = None
        if body.doc_ids is not None:
            names = {d.doc_id: d.filename for d in services.store.documents()}
            if not names.keys() >= set(body.doc_ids):
                raise HTTPException(422, CHOICE_GONE)
            chosen = [{"doc_id": id, "filename": names[id]} for id in body.doc_ids]
        earlier = [] if body.follows is None else services.store.conversation(body.follows)
        if body.follows is not None and not earlier:
            raise HTTPException(404, EARLIER_GONE)
        try:
            full = body.question
            if earlier:
                full = services.answerer.complete(body.question, earlier)
            answer = services.answerer.answer(full, doc_ids=body.doc_ids)
            understood = full if full != body.question else None
            return services.store.save_question(
                body.question, asdict(answer), chosen, understood, body.follows
            )
        except NoModelAvailable as e:
            log.warning("No model answered: %s", e)
            if e.limits_only:
                raise HTTPException(429, LIMITS_USED) from None
            raise HTTPException(503, NO_MODEL) from None
        except Exception:
            log.exception("A question failed")
            raise HTTPException(500, ASK_FAILED) from None

    @app.get("/questions")
    def questions() -> dict:
        return {"questions": services.store.questions()}

    @app.get("/questions/{id}")
    def question(id: int) -> Asked:
        asked = services.store.question(id)
        if asked is None:
            raise HTTPException(404, QUESTION_GONE)
        return asked

    @app.delete("/questions/{id}")
    def delete_question(id: int) -> dict:
        if not services.store.delete_question(id):
            raise HTTPException(404, QUESTION_GONE)
        return {"deleted": id}

    @app.get("/documents")
    def documents() -> dict:
        used = services.store.usage_today()
        running, last = scans.running, last_scan()  # before the list, so it is never older
        return {
            "documents": [asdict(d) for d in services.store.documents()],
            "figures_waiting": services.store.summary(1)["figures_waiting"],
            "usage": [
                {"model": model, "used": used.get(model, 0), "limit": limit}
                for model, limit in services.limits.items()
            ],
            "scan": {"running": running, "last_scan": last},
        }

    def find_document(doc_id: str) -> Document | None:
        return next((d for d in services.store.documents() if d.doc_id == doc_id), None)

    # The name is only there for the browser, which can show it as the tab's title.
    @app.get("/documents/{doc_id}/{filename}")
    def pdf(doc_id: str, filename: str) -> Response:
        document = find_document(doc_id)
        path = find_pdf(services.data_dir, document) if document else None
        if path is None:
            return PlainTextResponse(PDF_GONE, 404)
        return FileResponse(
            path,
            media_type="application/pdf",
            filename=path.name,
            content_disposition_type="inline",
        )

    @app.delete("/documents/{doc_id}")
    def remove_pdf(doc_id: str) -> dict:
        """Move the PDF to the Recycle Bin and forget it. Another website cannot send a DELETE."""
        document = find_document(doc_id)
        if document is None:
            raise HTTPException(404, "This PDF is not in your library any more.")
        try:
            with saving:  # the same PDF may be on its way in
                removed = scans.when_idle(lambda: services.ingestor.remove(doc_id))
        except FileInUse as e:
            raise HTTPException(
                409, f"{e} is open in another program. Close it there, then remove it again."
            ) from None
        if not removed:
            raise HTTPException(409, CHECK_RUNNING)
        return {"filename": document.filename}

    @app.get("/figures/{id}.png")
    def figure(id: UUID) -> FileResponse:
        path = services.data_dir / "figures" / f"{id}.png"
        if not path.is_file():
            raise HTTPException(404, "This figure does not exist.")
        return FileResponse(path, media_type="image/png")

    @app.get("/summary")
    def summary(days: Annotated[int, Query(ge=1, le=365)] = 7) -> dict:
        return services.store.summary(days)

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    app.mount("/", StaticFiles(directory=STATIC, html=True))
    return app


# Adding a PDF


@dataclass
class Saved:
    filename: str
    added: bool  # False when the same PDF is already there


def _check_name(filename: str) -> None:
    """Refuse names that Windows cannot store or that point outside the folder."""
    stem = filename[:-4]
    if not filename.lower().endswith(".pdf") or not stem.strip(" ."):
        raise HTTPException(422, f"{filename} is not a PDF.")
    if len(filename) > MAX_NAME:
        raise HTTPException(422, "The file name is too long. Shorten it and add the file again.")
    reserved = re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", stem, flags=re.I)
    if reserved or re.search(r'[<>:"/\\|?*\x00-\x1f]', filename):
        raise HTTPException(422, f"Windows does not allow the file name {filename}. Rename it.")


async def _receive(request: Request, part: Path, filename: str) -> str:
    """Write the request body to `part` and return its SHA-256."""
    digest, size, start = hashlib.sha256(), 0, b""
    with part.open("wb") as file:
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_PDF_BYTES:
                limit = MAX_PDF_BYTES // 1024 // 1024
                raise HTTPException(413, f"{filename} is larger than {limit} MB.")
            if len(start) < 1024:
                start += chunk[:1024]
            digest.update(chunk)
            file.write(chunk)
    if b"%PDF-" not in start[:1024]:
        raise HTTPException(422, f"{filename} is not a PDF.")
    return digest.hexdigest()


def _keep(store: Store, part: Path, filename: str, digest: str, saving: Lock) -> Saved:
    """Give the received file its name, unless the same PDF is already there."""
    with saving:
        for document in store.documents():
            if document.doc_id == digest and document.status == "indexed":
                return Saved(document.filename, False)
        size = part.stat().st_size
        for other in part.parent.glob("*.pdf"):
            if other.stat().st_size == size and _sha256(other) == digest:
                return Saved(other.name, False)
        target, number = part.with_name(filename), 2
        while target.exists():
            target = part.with_name(f"{filename[:-4]} ({number}).pdf")
            number += 1
        part.rename(target)
        return Saved(target.name, True)


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


# Starting


def build_services(settings: Settings) -> Services:
    """Connect the real parts. Raises IndexBusy if the search data is already open."""
    data_dir = settings.data_dir
    store = Store(data_dir / "doclens.db")
    cache_dir = MODELS_DIR / "fastembed"
    index = Index(open_client(data_dir), FastEmbedder(cache_dir), FastReranker(cache_dir))
    gemini, groq = (
        key.get_secret_value().strip() for key in (settings.gemini_api_key, settings.groq_api_key)
    )
    models = []
    if gemini:
        # Flash-Lite first: Flash is often too busy, and waiting for it can take 25 seconds.
        models.append(gemini_model(settings.lite_model, settings.lite_daily, gemini))
        models.append(gemini_model(settings.flash_model, settings.flash_daily, gemini))
    if groq:
        models.append(groq_model(settings.groq_model, settings.groq_daily, groq))
    ingestor = Ingestor(data_dir, store, index)
    if gemini:  # Groq's model cannot see images, so without Gemini the figures wait
        share = int(settings.lite_daily * CHART_SHARE)
        chart_chain = ModelChain([gemini_model(settings.lite_model, share, gemini)], store)
        ingestor.describe = lambda: describe_pending(store, chart_chain, index, data_dir)
    return Services(
        store=store,
        ingestor=ingestor,
        answerer=Answerer(index, ModelChain(models, store), data_dir),
        data_dir=data_dir,
        limits={model.name: model.daily_limit for model in models},
    )


def main() -> None:
    settings = Settings()
    try:
        services = build_services(settings)
    except IndexBusy:
        sys.exit(BUSY)
    if not services.limits:
        sys.exit(NO_KEYS)
    with socket.socket() as probe:
        if probe.connect_ex((HOST, PORT)) == 0:
            sys.exit(PORT_TAKEN)
    print(f"DocLens is ready. Open {URL} in your browser. Press Ctrl+C to stop.", flush=True)
    if "--open" in sys.argv:
        Timer(OPEN_AFTER_SECONDS, webbrowser.open, [URL]).start()
    uvicorn.run(create_app(services), host=HOST, port=PORT, access_log=False)


if __name__ == "__main__":
    main()
