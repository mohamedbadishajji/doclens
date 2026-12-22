import base64
import json
import socket
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest

from doclens import llm
from doclens.llm import (
    Model,
    ModelChain,
    ModelError,
    NoModelAvailable,
    RateLimited,
    gemini_model,
    groq_model,
)
from doclens.store import Store

KEY = "secret-key-value"


class FakeCall:
    """Returns the reply, or raises it if it is an error. Remembers what it was sent."""

    def __init__(self, reply):
        self.reply = reply
        self.sent = []

    def __call__(self, prompt, images):
        self.sent.append((prompt, images))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "doclens.db")


def model(name, reply, limit=10, sees_images=True):
    return Model(name, limit, sees_images, FakeCall(reply))


def test_first_model_answers(store):
    first, second = model("first", "yes"), model("second", "no")
    reply = ModelChain([first, second], store).ask("question", [b"png"])
    assert (reply.text, reply.model, reply.saw_images) == ("yes", "first", True)
    assert first.call.sent == [("question", [b"png"])]
    assert second.call.sent == []
    assert store.usage_today() == {"first": 1}


def test_moves_on_when_daily_limit_spent(store):
    first, second = model("first", "yes", limit=0), model("second", "backup")
    assert ModelChain([first, second], store).ask("q", []).model == "second"
    assert first.call.sent == []


def test_moves_on_when_rate_limited(store):
    chain = ModelChain([model("first", RateLimited("slow")), model("second", "backup")], store)
    assert chain.ask("q", []).model == "second"


def test_moves_on_when_model_fails(store):
    chain = ModelChain([model("first", ModelError("down")), model("second", "backup")], store)
    assert chain.ask("q", []).model == "second"


def test_moves_on_when_reply_not_accepted(store):
    chain = ModelChain([model("first", "bad"), model("second", "good")], store)
    assert chain.ask("q", [], accept=lambda text: text == "good").text == "good"


def test_text_only_model_gets_no_images(store):
    text_only = model("text", "yes", sees_images=False)
    reply = ModelChain([text_only], store).ask("q", [b"png"])
    assert text_only.call.sent == [("q", [])]
    assert reply.saw_images is False


def test_all_exhausted_raises(store):
    chain = ModelChain([model("a", "x", limit=0), model("b", RateLimited("slow"))], store)
    with pytest.raises(NoModelAvailable) as e:
        chain.ask("q", [])
    assert e.value.limits_only is True


def test_other_failures_are_not_called_a_limit(store):
    """No internet must not be explained as used-up requests."""
    chain = ModelChain([model("a", "x", limit=0), model("b", ModelError("no internet"))], store)
    with pytest.raises(NoModelAvailable, match="b: no internet") as e:
        chain.ask("q", [])
    assert e.value.limits_only is False


# The real clients, talking to a stand-in server on this PC


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        status, reply, requests = 200, {}, []

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            Handler.requests.append(json.loads(body))
            payload = json.dumps(Handler.reply).encode()
            self.send_response(Handler.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    http = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=http.serve_forever, daemon=True).start()
    Handler.url = f"http://127.0.0.1:{http.server_port}"
    yield Handler
    http.shutdown()
    http.server_close()


GEMINI_REPLY = {"candidates": [{"content": {"role": "model", "parts": [{"text": '{"a": 1}'}]}}]}
GROQ_REPLY = {
    "id": "1",
    "object": "chat.completion",
    "created": 1,
    "model": "m",
    "choices": [
        {
            "index": 0,
            "finish_reason": "stop",
            "message": {"role": "assistant", "content": '{"a": 1}'},
        }
    ],
}


def test_gemini_sends_images_and_asks_for_json(server):
    server.reply = GEMINI_REPLY
    gemini = gemini_model("flash", 20, KEY, base_url=server.url)
    assert gemini.sees_images is True
    assert gemini.call("question", [b"png"]) == '{"a": 1}'
    [sent] = server.requests
    parts = sent["contents"][0]["parts"]
    assert any(p.get("text") == "question" for p in parts)
    [image] = [p["inlineData"] for p in parts if "inlineData" in p]
    assert base64.b64decode(image["data"]) == b"png"
    assert sent["generationConfig"]["responseMimeType"] == "application/json"


def test_groq_asks_for_json(server):
    server.reply = GROQ_REPLY
    groq = groq_model("gpt", 100, KEY, base_url=server.url)
    assert groq.sees_images is False
    assert groq.call("question", []) == '{"a": 1}'
    [sent] = server.requests
    assert sent["messages"] == [{"role": "user", "content": "question"}]
    assert sent["response_format"] == {"type": "json_object"}


@pytest.mark.parametrize("make", [gemini_model, groq_model])
@pytest.mark.parametrize("status, error", [(429, RateLimited), (500, ModelError)])
def test_api_errors_are_translated_without_retry_or_key(server, make, status, error):
    """A hidden retry would spend free requests that DocLens does not count."""
    server.status = status
    server.reply = {"error": {"code": status, "message": f"problem with {KEY}", "status": "X"}}
    with pytest.raises(error) as e:
        make("m", 1, KEY, base_url=server.url).call("question", [])
    assert KEY not in str(e.value)
    assert e.value.__cause__ is None and e.value.__suppress_context__
    assert len(server.requests) == 1


@pytest.mark.parametrize("make", [gemini_model, groq_model])
def test_slow_model_is_given_up(monkeypatch, make):
    """So the next model gets its turn soon."""
    assert llm.TIMEOUT_SECONDS == 25
    monkeypatch.setattr(llm, "TIMEOUT_SECONDS", 0.3)
    with socket.create_server(("127.0.0.1", 0)) as silent:
        url = f"http://127.0.0.1:{silent.getsockname()[1]}"
        started = time.monotonic()
        with pytest.raises(ModelError):
            make("m", 1, KEY, base_url=url).call("question", [])
    assert time.monotonic() - started < 5


def test_blocked_gemini_reply_is_an_error(server):
    server.reply = {"candidates": [{"finishReason": "SAFETY"}]}
    with pytest.raises(ModelError, match="empty"):
        gemini_model("flash", 20, KEY, base_url=server.url).call("question", [])
