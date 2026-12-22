"""The n8n workflow files. Their code runs in Node.js here, without n8n."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

FOLDER = Path("n8n")
FILES = ["scan.json", "weekly-summary.json"]

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")

CLEAN = {"indexed": [], "failed": [], "finished_at": "2026-12-22T08:00:00+00:00", "error": None}
BAD_PDF = CLEAN | {"failed": [{"filename": "a.pdf", "error": "The PDF is damaged."}]}


def load(name):
    return json.loads((FOLDER / name).read_text(encoding="utf-8"))


def node(workflow, name):
    [found] = [n for n in workflow["nodes"] if n["name"] == name]
    return found


def run_code(file, name, replies, memory=None):
    """Run a Code node once per reply, with n8n's memory kept between the runs."""
    code = node(load(file), name)["parameters"]["jsCode"]
    script = """
    const [code, replies, memory] = JSON.parse(require("fs").readFileSync(0, "utf8"));
    const run = new Function("$input", "$getWorkflowStaticData", code);
    const results = replies.map((json) =>
      run({ first: () => ({ json }) }, () => memory).map((item) => item.json));
    console.log(JSON.stringify([results, memory]));
    """
    done = subprocess.run(
        ["node", "-e", script],
        input=json.dumps([code, replies, memory if memory is not None else {}]),
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(done.stdout)


def scan(last_scan, started=True):
    return {"started": started, "last_scan": last_scan}


UNREACHABLE = {"error": {"message": "connect ECONNREFUSED 127.0.0.1:8000"}}


def alerts(replies, memory=None):
    """Emails for these replies, when every email is sent."""
    memory = memory if memory is not None else {}
    sent = []
    for reply in replies:
        [items], memory = run_code("scan.json", "Find new problems", [reply], memory)
        sent += items
        if items:
            _, memory = run_code("scan.json", "Remember the alert", items, memory)
    return sent


@pytest.mark.parametrize("file", FILES)
def test_no_personal_data_in_the_files(file):
    text = (FOLDER / file).read_text(encoding="utf-8")
    assert "@" not in text.replace("@n8n/", "")
    assert "credentials" not in text
    assert not re.search(r"password|instanceId", text, re.I)


@pytest.mark.parametrize("file", FILES)
def test_only_doclens_is_called(file):
    urls = re.findall(r"https?://[^\"\s?]+", (FOLDER / file).read_text(encoding="utf-8"))
    assert urls and all(url.startswith("http://127.0.0.1:8000/") for url in urls)


def test_nothing_wrong_sends_nothing():
    assert alerts([scan(None), scan(CLEAN), scan(BAD_PDF, started=False)]) == []


def test_one_problem_sends_one_email():
    """DocLens tries a bad PDF three times, so the same failure comes back."""
    [email] = alerts([scan(BAD_PDF)] * 3 + [scan(CLEAN)] * 3)
    assert "a.pdf" in email["text"] and "The PDF is damaged." in email["text"]


def test_a_new_or_returning_problem_sends_another_email():
    other = CLEAN | {"error": "Charts: disk full"}
    emails = alerts([scan(BAD_PDF), scan(other), scan(CLEAN), scan(other)])
    assert len(emails) == 3
    assert "Charts: disk full" in emails[1]["text"]


def test_closed_doclens_is_reported_once_and_not_during_a_restart():
    assert alerts([UNREACHABLE, scan(CLEAN), UNREACHABLE, scan(CLEAN)]) == []
    [email] = alerts([UNREACHABLE] * 5)
    assert "Start DocLens.bat" in email["text"]


def test_unexpected_reply_is_a_problem():
    assert len(alerts([{"detail": "Internal Server Error"}] * 3)) == 1


def test_email_that_was_not_sent_is_tried_again():
    [[first], [second]], _ = run_code("scan.json", "Find new problems", [scan(BAD_PDF)] * 2)
    assert first == second


def test_weekly_summary_lists_everything():
    reply = {"added": ["a.pdf", "b.pdf"], "failed": [{"filename": "c.pdf", "error": "Locked."}],
             "figures_waiting": 4}
    [[[email]], _] = run_code("weekly-summary.json", "Write the summary", [reply])
    assert all(word in email["text"] for word in ("a.pdf", "b.pdf", "c.pdf", "Locked.", "4"))


def test_weekly_summary_says_when_nothing_happened_or_doclens_is_closed():
    empty = {"added": [], "failed": [], "figures_waiting": 0}
    [[[quiet], [closed]], _] = run_code("weekly-summary.json", "Write the summary", [empty, UNREACHABLE])
    assert "No new PDFs" in quiet["text"]
    assert "not running" in closed["text"]


def test_schedules():
    rules = [load(f)["nodes"][0]["parameters"]["rule"]["interval"][0] for f in FILES]
    assert rules[0] == {"field": "minutes", "minutesInterval": 5}
    assert rules[1]["expression"] == "0 8 * * 1"
