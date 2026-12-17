"""Tests with a real local git remote and a fake agent."""
import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

from runner.agent import build_prompt, parse_status
from runner.checks import find_flags
from runner.core import Runner
from runner.http_api import make_server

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
    (seed / "test_seed.py").write_text("def test_ok():\n    assert True\n")
    git(seed, "add", "-A")
    git(seed, "commit", "-m", "init")
    git(seed, "push", str(bare), "main")
    return bare


def make(remote, tmp_path, script, timeout=30):
    return Runner(str(remote), tmp_path / "work", [sys.executable, "-c", script], timeout)


def finish(runner, task=TASK, wait=30):
    assert runner.start(task)
    for _ in range(wait * 10):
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


def test_new_comments_without_a_change_is_stuck(remote, tmp_path):
    work = "import os; os.path.exists('new.txt') or open('new.txt', 'w').write('x');"
    runner = make(remote, tmp_path, work + DONE)
    assert finish(runner)["status"] == "done"
    result = finish(runner, {**TASK, "new_comments": ["Owner: Fix it"]})
    assert result["status"] == "stuck" and "changed nothing" in result["message"]
    assert finish(runner)["status"] == "done"  # a plain retry checks the work as it is


def test_new_comments_have_their_own_place_in_the_prompt():
    prompt = build_prompt({**TASK, "comments": ["old"], "new_comments": ["fix"]})
    assert prompt.index("# Earlier comments") < prompt.index("old") < prompt.index("do this now") < prompt.index("fix")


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


def test_tests_are_run_by_the_runner(remote, tmp_path):
    result = finish(make(remote, tmp_path, WRITE + DONE))
    assert result["tests"]["passed"] and result["tests"]["output"].startswith("3 of 3")
    assert result["flags"] == []


def test_failing_tests_are_stuck_but_pushed(remote, tmp_path):
    bad = "open('test_new.py', 'w').write('def test_x():\\n    assert False');"
    result = finish(make(remote, tmp_path, bad + DONE))
    assert result["status"] == "stuck" and not result["tests"]["passed"]
    assert "assert False" in git(remote, "show", "issue-7:test_new.py")


def test_test_that_fails_sometimes_is_stuck(remote, tmp_path):
    counter = (tmp_path / "count").as_posix()
    flaky = (f"def test_x():\n    f = open('{counter}', 'a+'); f.write('x'); f.seek(0)\n"
             "    assert len(f.read()) < 3\n")
    result = finish(make(remote, tmp_path, f"open('test_new.py', 'w').write({flaky!r});" + DONE))
    assert result["status"] == "stuck" and "Run 3 of 3" in result["tests"]["output"]


def test_main_is_merged_before_testing(remote, tmp_path):
    """Two branches that pass alone but fail together, as with issue 5 and 6."""
    seed = tmp_path / "seed"
    other = f"""
import subprocess, pathlib
pathlib.Path(r'{seed}', 'test_rule.py').write_text(
    "import os\\ndef test_rule():\\n    assert not os.path.exists('new.txt')\\n")
for a in (['add', '-A'], ['commit', '-m', 'rule'], ['push', r'{remote}', 'main']):
    subprocess.run(['git', *a], cwd=r'{seed}', check=True, capture_output=True)
"""
    result = finish(make(remote, tmp_path, other + WRITE + "\n" + DONE))
    assert result["status"] == "stuck" and "test_rule" in result["tests"]["output"]


def test_changed_existing_test_is_flagged(remote, tmp_path):
    result = finish(make(remote, tmp_path, "open('test_seed.py', 'a').write('# x');" + DONE))
    assert (result["status"], result["flags"]) == ("done", ["test_seed.py"])


def test_find_flags():
    diff = "A\ta/test_new.py\nM\ta/test_old.py\nD\tb_test.py\nA\t.github/x.yml\nA\tconftest.py\nM\ta/cards.py"
    assert find_flags(diff) == ["a/test_old.py", "b_test.py", ".github/x.yml", "conftest.py"]


def test_agent_does_not_get_the_runner_token(remote, tmp_path, monkeypatch):
    monkeypatch.setenv("RUNNER_TOKEN", "secret")
    show = "import os; open('env.txt', 'w').write(str('RUNNER_TOKEN' in os.environ));"
    finish(make(remote, tmp_path, show + DONE))
    assert git(remote, "show", "issue-7:env.txt") == "False"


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
    assert call("/tasks", {**TASK, "new_comments": "text"})[0] == 400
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


def test_a_second_runner_cannot_use_the_same_port(remote, tmp_path):
    runner = make(remote, tmp_path, DONE)
    first = make_server(runner, "secret", port=0)
    with pytest.raises(OSError):
        make_server(runner, "secret", port=first.server_port)
    first.server_close()
