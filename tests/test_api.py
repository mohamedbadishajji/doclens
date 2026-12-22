import hashlib
import threading
import time
from urllib.parse import quote
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from doclens import api
from doclens.answer import Answer, Source
from doclens.api import Services, create_app
from doclens.figures import BATCH
from doclens.index import open_client
from doclens.ingest import FileInUse, ScanResult
from doclens.llm import NoModelAvailable
from doclens.models import Piece, QueuedFigure
from doclens.store import Store

PDF = b"%PDF-1.7 hello"
PIECE = Piece("p1", "d1", "plants.pdf", 4, "text", "It grows.", "Results")


class FakeIngestor:
    """Each scan waits for `gate`, so a test can look while it runs."""

    def __init__(self):
        self.gate = threading.Event()
        self.gate.set()
        self.scans = 0
        self.described = []
        self.error = None
        self.removed = []

    def scan(self):
        self.scans += 1
        number = self.scans
        self.gate.wait(5)
        if self.error:
            raise self.error
        described = self.described.pop(0) if self.described else 0
        return ScanResult(
            [f"{number}.pdf"], [], "2026-12-22T08:00:00+00:00", None, described
        )


    def remove(self, doc_id):
        if self.error:
            raise self.error
        self.removed.append(doc_id)


class FakeAnswerer:
    def complete(self, question, earlier):
        return "/".join([q.question for q in earlier] + [question])

    def __init__(self):
        self.questions = []
        self.doc_ids = None
        self.error = None

    def answer(self, question, doc_ids=None):
        self.questions.append(question)
        self.doc_ids = doc_ids
        if self.error:
            raise self.error
        return Answer("It grows [1].", True, [Source(1, PIECE)], "flash", None)


@pytest.fixture
def services(tmp_path):
    return Services(
        store=Store(tmp_path / "doclens.db"),
        ingestor=FakeIngestor(),
        answerer=FakeAnswerer(),
        data_dir=tmp_path,
        limits={"flash": 20, "lite": 500},
    )


@pytest.fixture
def client(services):
    with TestClient(create_app(services), base_url="http://127.0.0.1:8000") as client:
        yield client
    services.ingestor.gate.set()


def wait_for_scan(client):
    for _ in range(200):
        scan = client.get("/documents").json()["scan"]
        if not scan["running"]:
            return scan["last_scan"]
        time.sleep(0.02)
    raise AssertionError("the scan did not finish")


def inbox(services):
    return {p.name: p.read_bytes() for p in (services.data_dir / "inbox").iterdir()}


# Folder check


def test_scan_returns_at_once(client, services):
    services.ingestor.gate.clear()
    response = client.post("/ingest/scan")
    assert response.status_code == 202
    assert response.json() == {"started": True, "last_scan": None}
    assert client.get("/documents").json()["scan"]["running"] is True
    services.ingestor.gate.set()
    assert wait_for_scan(client)["indexed"] == ["1.pdf"]


def test_second_scan_refused_while_running(client, services):
    services.ingestor.gate.clear()
    client.post("/ingest/scan")
    assert client.post("/ingest/scan").json()["started"] is False
    services.ingestor.gate.set()
    wait_for_scan(client)
    assert services.ingestor.scans == 1


def test_scan_crash_is_reported(client, services):
    services.ingestor.error = RuntimeError("disk full")
    client.post("/ingest/scan")
    wait_for_scan(client)
    services.ingestor.error = None
    response = client.post("/ingest/scan").json()
    assert response["started"] is True
    assert "disk full" in response["last_scan"]["error"]


def test_many_figures_are_described_in_several_rounds(client, services):
    services.ingestor.described = [BATCH, BATCH, 3]
    client.post("/ingest/scan")
    assert wait_for_scan(client)["described"] == 2 * BATCH + 3
    assert services.ingestor.scans == 3


# Questions


def test_answer_is_returned_with_its_sources(client, services):
    body = client.post("/ask", json={"question": "  How?  "}).json()
    assert services.answerer.questions == ["How?"]
    assert body["question"] == "How?"
    answer = body["answer"]
    assert (answer["text"], answer["found"], answer["model"]) == ("It grows [1].", True, "flash")
    assert answer["sources"][0]["number"] == 1
    assert answer["sources"][0]["piece"]["page"] == 4


def test_past_question_can_be_opened_and_deleted(client):
    asked = client.post("/ask", json={"question": "How?"}).json()
    [past] = client.get("/questions").json()["questions"]
    assert (past["id"], past["question"], past["found"]) == (asked["id"], "How?", True)
    assert client.get(f"/questions/{asked['id']}").json() == asked

    assert client.delete(f"/questions/{asked['id']}").status_code == 200
    assert client.get("/questions").json() == {"questions": []}
    assert client.get(f"/questions/{asked['id']}").status_code == 404
    assert client.delete(f"/questions/{asked['id']}").status_code == 404


def test_follow_up_uses_the_questions_before_it(client, services):
    first = client.post("/ask", json={"question": "a"}).json()
    assert (first["understood"], first["follows"]) == (None, None)
    second = client.post("/ask", json={"question": "b", "follows": first["id"]}).json()
    client.post("/ask", json={"question": "c", "follows": second["id"]})
    assert services.answerer.questions == ["a", "a/b", "a/b/c"]
    assert (second["question"], second["understood"]) == ("b", "a/b")
    assert second["follows"] == first["id"]


def test_follow_up_that_stands_alone_is_not_shown_twice(client, services):
    first = client.post("/ask", json={"question": "a"}).json()
    services.answerer.complete = lambda question, earlier: question
    second = client.post("/ask", json={"question": "b", "follows": first["id"]}).json()
    assert second["understood"] is None


def test_follow_up_to_a_deleted_question_is_explained(client, services):
    response = client.post("/ask", json={"question": "b", "follows": 7})
    assert (response.status_code, response.json()["detail"]) == (404, api.EARLIER_GONE)
    assert services.answerer.questions == []


def test_question_without_a_reply_is_not_kept(client, services):
    services.answerer.error = NoModelAvailable(["busy"], limits_only=False)
    client.post("/ask", json={"question": "How?"})
    assert client.get("/questions").json() == {"questions": []}


def test_blank_and_long_questions_rejected(client, services):
    for question in ["  ", "x" * 2001]:
        assert client.post("/ask", json={"question": question}).status_code == 422
    assert services.answerer.questions == []


def test_no_model_left_is_explained(client, services):
    services.answerer.error = NoModelAvailable(["flash: daily limit reached"], limits_only=True)
    response = client.post("/ask", json={"question": "How?"})
    assert response.status_code == 429
    assert response.json()["detail"] == "Today's free requests are used up. Try again tomorrow."


def test_unreachable_models_are_not_called_used_up(client, services):
    services.answerer.error = NoModelAvailable(["flash: timed out"], limits_only=False)
    response = client.post("/ask", json={"question": "How?"})
    assert response.status_code == 503
    assert response.json()["detail"] == api.NO_MODEL


def test_unexpected_problem_is_explained(client, services):
    services.answerer.error = RuntimeError("secret path")
    response = client.post("/ask", json={"question": "How?"})
    assert response.status_code == 500
    assert response.json()["detail"] == api.ASK_FAILED


# Library


def test_documents_figures_and_usage(client, services):
    services.store.start("d1", "a.pdf")
    services.store.finish("d1")
    services.store.queue_figure(QueuedFigure("f1", "d1", "a.pdf", 1, "", "figures/f1.png"))
    services.store.try_spend("lite", 500)
    body = client.get("/documents").json()
    assert [(d["filename"], d["status"]) for d in body["documents"]] == [("a.pdf", "indexed")]
    assert body["figures_waiting"] == 1
    assert body["usage"] == [
        {"model": "flash", "used": 0, "limit": 20},
        {"model": "lite", "used": 1, "limit": 500},
    ]
    assert body["scan"] == {"running": False, "last_scan": None}


def test_summary_and_health(client):
    assert client.get("/summary?days=7").json() == {"added": [], "failed": [], "figures_waiting": 0}
    assert client.get("/summary?days=0").status_code == 422
    assert client.get("/health").json() == {"ok": True}


# Adding PDFs


def test_added_pdf_is_saved_and_read(client, services):
    response = client.put("/inbox/my%20notes.pdf", content=PDF)
    assert response.status_code == 201
    assert response.json() == {"filename": "my notes.pdf", "added": True}
    assert inbox(services) == {"my notes.pdf": PDF}
    assert wait_for_scan(client)["indexed"] == ["1.pdf"]


def test_pdf_added_during_a_scan_is_read_after_it(client, services):
    services.ingestor.gate.clear()
    client.post("/ingest/scan")
    client.put("/inbox/a.pdf", content=PDF)
    services.ingestor.gate.set()
    assert wait_for_scan(client)["indexed"] == ["1.pdf", "2.pdf"]


def test_same_pdf_is_not_saved_twice(client, services):
    client.put("/inbox/a.pdf", content=PDF)
    assert client.put("/inbox/b.pdf", content=PDF).json() == {"filename": "a.pdf", "added": False}
    assert list(inbox(services)) == ["a.pdf"]


def test_different_pdf_with_the_same_name_keeps_both(client, services):
    client.put("/inbox/a.pdf", content=PDF)
    assert client.put("/inbox/a.pdf", content=PDF + b"2").json()["filename"] == "a (2).pdf"
    assert inbox(services) == {"a.pdf": PDF, "a (2).pdf": PDF + b"2"}


@pytest.mark.parametrize(
    "name", ["notes.txt", "..%5Cevil.pdf", "a%3Ab.pdf", "CON.pdf", "x" * 300 + ".pdf", ".pdf"]
)
def test_bad_file_names_rejected(client, services, name):
    assert client.put(f"/inbox/{name}", content=PDF).status_code == 422
    assert not (services.data_dir / "evil.pdf").exists()
    assert services.ingestor.scans == 0


def test_added_file_cannot_escape_the_folder(client, services):
    assert client.put("/inbox/..%2Fevil.pdf", content=PDF).status_code in (404, 405, 422)
    assert not (services.data_dir / "evil.pdf").exists()


@pytest.mark.parametrize("content", [b"", b"just text"])
def test_file_that_is_not_a_pdf_rejected(client, services, content):
    response = client.put("/inbox/a.pdf", content=content)
    assert response.status_code == 422
    assert response.json()["detail"] == "a.pdf is not a PDF."
    assert inbox(services) == {}


def test_very_large_file_rejected(client, services, monkeypatch):
    monkeypatch.setattr(api, "MAX_PDF_BYTES", 10)
    assert client.put("/inbox/a.pdf", content=PDF).status_code == 413
    assert inbox(services) == {}


# Safety


def test_figure_is_served(client, services):
    id = uuid4()
    (services.data_dir / "figures").mkdir()
    (services.data_dir / "figures" / f"{id}.png").write_bytes(b"png")
    response = client.get(f"/figures/{id}.png")
    assert (response.content, response.headers["content-type"]) == (b"png", "image/png")
    assert client.get(f"/figures/{uuid4()}.png").status_code == 404


def test_figure_path_cannot_escape(client):
    assert client.get("/figures/..%2F..%2F.env.png").status_code in (404, 422)


def test_unknown_host_rejected(client):
    assert client.get("/health", headers={"Host": "evil.example"}).status_code == 400


def test_other_websites_cannot_ask_or_add(client, services):
    """Without these, any web page the user visits could spend requests or add files."""
    sent_as_text = client.post(
        "/ask", content='{"question": "How?"}', headers={"Content-Type": "text/plain"}
    )
    assert sent_as_text.status_code == 422
    headers = {"Origin": "https://evil.example", "Access-Control-Request-Method": "PUT"}
    preflight = client.options("/inbox/a.pdf", headers=headers)
    assert "access-control-allow-origin" not in preflight.headers
    assert services.answerer.questions == []
    headers["Access-Control-Request-Method"] = "DELETE"
    preflight = client.options("/documents/a", headers=headers)
    assert "access-control-allow-origin" not in preflight.headers


def test_page_and_its_files_are_served(client):
    page = client.get("/")
    assert "DocLens" in page.text
    assert "default-src 'self'" in page.headers["content-security-policy"]
    # Windows can report the wrong type for scripts, and browsers then refuse to run them.
    assert client.get("/page.js").headers["content-type"].startswith("text/javascript")


# Opening and removing a PDF


@pytest.fixture
def document(services):
    """A PDF with a difficult name, in the inbox folder and in the records."""
    name = "été #1 100%.pdf"
    (services.data_dir / "inbox").mkdir()
    (services.data_dir / "inbox" / name).write_bytes(PDF)
    doc_id = hashlib.sha256(PDF).hexdigest()
    services.store.start(doc_id, name)
    services.store.finish(doc_id)
    return services.store.documents()[0]


def test_pdf_opens_in_the_browser(client, document):
    response = client.get(f"/documents/{document.doc_id}/{quote(document.filename)}")
    assert (response.status_code, response.content) == (200, PDF)
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline")


def test_question_about_chosen_pdfs(client, services, document):
    chosen = {"doc_id": document.doc_id, "filename": document.filename}
    body = {"question": "How?", "doc_ids": [document.doc_id]}
    asked = client.post("/ask", json=body).json()
    assert services.answerer.doc_ids == [document.doc_id]
    assert asked["documents"] == [chosen]
    assert client.get(f"/questions/{asked['id']}").json()["documents"] == [chosen]
    # Without a choice, all PDFs are searched, also those added later.
    assert client.post("/ask", json={"question": "How?"}).json()["documents"] is None
    assert services.answerer.doc_ids is None


def test_question_about_a_removed_or_no_pdf_is_refused(client, services, document):
    for doc_ids in ([document.doc_id, "removed"], []):
        response = client.post("/ask", json={"question": "How?", "doc_ids": doc_ids})
        assert response.status_code == 422
    assert services.answerer.questions == []
    removed = client.post("/ask", json={"question": "How?", "doc_ids": ["removed"]})
    assert removed.json()["detail"] == api.CHOICE_GONE


def test_missing_pdf_is_explained_in_words(client, services, document):
    """The answer fills a browser tab, so it is not JSON."""
    (services.data_dir / "inbox" / document.filename).unlink()
    for doc_id in (document.doc_id, "unknown"):
        response = client.get(f"/documents/{doc_id}/a.pdf")
        assert (response.status_code, response.text) == (404, api.PDF_GONE)


def test_pdf_can_be_removed(client, services, document):
    response = client.delete(f"/documents/{document.doc_id}")
    assert (response.status_code, response.json()) == (200, {"filename": document.filename})
    assert services.ingestor.removed == [document.doc_id]


def test_unknown_pdf_cannot_be_removed(client, services):
    assert client.delete("/documents/unknown").status_code == 404
    assert services.ingestor.removed == []


def test_pdf_is_not_removed_during_a_folder_check(client, services, document):
    services.ingestor.gate.clear()
    client.post("/ingest/scan")
    response = client.delete(f"/documents/{document.doc_id}")
    assert (response.status_code, response.json()["detail"]) == (409, api.CHECK_RUNNING)
    assert services.ingestor.removed == []
    services.ingestor.gate.set()
    wait_for_scan(client)
    assert client.delete(f"/documents/{document.doc_id}").status_code == 200


def test_file_in_use_is_explained(client, services, document):
    services.ingestor.error = FileInUse(document.filename)
    response = client.delete(f"/documents/{document.doc_id}")
    assert response.status_code == 409
    assert document.filename in response.json()["detail"]


# Starting


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # so the real .env and data are not used
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setattr(api.uvicorn, "run", lambda *a, **k: pytest.fail("the server started"))
    return tmp_path


def test_busy_index_is_explained(folder, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    other = open_client(folder / "data")
    try:
        with pytest.raises(SystemExit) as stopped:
            api.main()
    finally:
        other.close()
    assert stopped.value.code == (
        "DocLens is already running, or another program has its search data open. "
        "Close it and try again."
    )


def test_charts_leave_requests_for_answers(folder, monkeypatch):
    """Both use the same model. Charts can wait, a question cannot."""
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setenv("LITE_DAILY", "10")
    made = []
    monkeypatch.setattr(api, "describe_pending", lambda store, chain, *a: made.append(chain) or 0)
    services = api.build_services(api.Settings())
    services.ingestor.describe()
    services.answerer.index._client.close()
    [chain] = made
    assert [(m.name, m.daily_limit) for m in chain._models] == [("gemini-3.5-flash-lite", 8)]
    assert services.limits["gemini-3.5-flash-lite"] == 10


def test_flash_lite_is_tried_first(folder, monkeypatch):
    """Flash was too busy to answer, and waiting for it took up to 25 seconds a question."""
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setenv("GROQ_API_KEY", "test")
    services = api.build_services(api.Settings())
    services.answerer.index._client.close()
    order = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "openai/gpt-oss-120b"]
    assert [model.name for model in services.answerer.chain._models] == order
    assert list(services.limits) == order


def test_missing_keys_are_explained(folder, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "")
    with pytest.raises(SystemExit) as stopped:
        api.main()
    assert stopped.value.code == api.NO_KEYS


@pytest.mark.parametrize("arguments, opened", [([], []), (["--open"], ["http://127.0.0.1:8000"])])
def test_page_opens_by_itself_when_asked(folder, monkeypatch, services, arguments, opened):
    pages = []
    monkeypatch.setattr(api, "PORT", 0)  # so a running DocLens does not get in the way
    monkeypatch.setattr(api, "build_services", lambda settings: services)
    monkeypatch.setattr(api.webbrowser, "open", pages.append)
    monkeypatch.setattr(api, "URL", "http://127.0.0.1:8000")
    monkeypatch.setattr(api.uvicorn, "run", lambda *a, **k: time.sleep(0.2))
    monkeypatch.setattr(api, "OPEN_AFTER_SECONDS", 0)
    monkeypatch.setattr("sys.argv", ["doclens", *arguments])
    api.main()
    assert pages == opened
