"""Tests with a real local git remote and a fake agent."""
import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

from runner import Runner, make_server, parse_status

TASK = {"issue": 7, "title": "Add a file", "spec": "Do it"}
DONE = "print('Built it'); print('FACTORY_STATUS: DONE')"
WRITE = "open('new.txt', 'a').write('x');"


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def remote(tmp_path, monkeypatch):
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.com")
    bare, seed = tmp_path / "remote.git", tmp_path / "seed"
    git(tmp_path, "init", "--bare", "-b", "main", str(bare))
    git(tmp_path, "init", "-b", "main", str(seed))
    (seed / "README.md").write_text("hi")
    git(seed, "add", "-A")
    git(seed, "commit", "-m", "init")
    git(seed, "push", str(bare), "main")
    return bare


def make(remote, tmp_path, script, timeout=30):
    return Runner(str(remote), tmp_path / "work", [sys.executable, "-c", script], timeout)


def finish(runner, task=TASK):
    assert runner.start(task)
    for _ in range(300):
        if runner.running is None:
            return runner.results[str(task["issue"])]
        time.sleep(0.1)
    raise AssertionError("run did not finish")


def test_parse_status():
    assert parse_status("Which deck?\nFACTORY_STATUS: QUESTION") == ("question", "Which deck?")
    assert parse_status("no status")[0] == "stuck"


def test_done_pushes_branch(remote, tmp_path):
    result = finish(make(remote, tmp_path, WRITE + DONE))
    assert (result["status"], result["message"]) == ("done", "Built it")
    assert git(remote, "show", "issue-7:new.txt") == "x"


def test_second_run_continues_on_branch(remote, tmp_path):
    runner = make(remote, tmp_path, WRITE + DONE)
    finish(runner)
    finish(runner)
    assert git(remote, "show", "issue-7:new.txt") == "xx"


def test_done_without_change_is_stuck(remote, tmp_path):
    assert finish(make(remote, tmp_path, DONE))["status"] == "stuck"


def test_failing_agent_is_stuck(remote, tmp_path):
    assert finish(make(remote, tmp_path, "raise SystemExit(3)"))["status"] == "stuck"


def test_timeout_is_stuck(remote, tmp_path):
    result = finish(make(remote, tmp_path, "import time; time.sleep(60)", timeout=1))
    assert result["status"] == "stuck" and "Stopped" in result["message"]


def test_restart_reports_interrupted_task(remote, tmp_path):
    runner = make(remote, tmp_path, DONE)
    runner.running = 7
    runner._save()
    assert make(remote, tmp_path, DONE).results["7"]["status"] == "stuck"


def test_http(remote, tmp_path):
    runner = make(remote, tmp_path, "import time; time.sleep(2);" + WRITE + DONE)
    runner.refine_cmd = [sys.executable, "-c", "import sys; print(sys.argv[-1], sys.stdin.read())"]
    server = make_server(runner, "secret", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def call(path, body=None, token="secret"):
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}{path}",
            data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, None

    assert call("/results", token="wrong")[0] == 401
    assert call("/tasks", {"issue": "../x"})[0] == 400
    assert call("/refine", {"system": "S"})[0] == 400
    assert call("/refine", {"system": "S", "prompt": "P"}) == (200, {"text": "S P"})
    assert call("/tasks", TASK)[0] == 202
    assert call("/tasks", {**TASK, "issue": 8})[0] == 409
    while runner.running is not None:
        time.sleep(0.1)
    assert call("/results")[1]["results"][0]["status"] == "done"
    call("/results/ack", {"issue": 7})
    assert call("/results")[1]["results"] == []
    server.shutdown()
