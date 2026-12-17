"""The closed room, tested with a real container and a fake agent.

Skipped where Docker or the image is missing, for example inside the container itself.
Build the image first: docker build -t software-factory-agent:1 runner/container
The last test uses the real Claude agent and runs only with FACTORY_REAL_AGENT=1.
"""
import json
import os
import subprocess
import sys

import pytest

from runner.container import TOKEN, Container
from runner.core import Runner
from runner.tests.test_runner import TASK, finish, remote  # noqa: F401  (remote is a fixture)

pytestmark = pytest.mark.skipif(not Container().image_exists(), reason="Docker or the agent image is missing")

MARKER = "host-secret-4f1c9a"
SECRETS = {"RUNNER_TOKEN": "runner-secret", "GITHUB_TOKEN": "github-secret", "GH_TOKEN": "gh-secret",
           TOKEN: "claude-token-for-the-agent-only"}


def make(remote, tmp_path, script, timeout=60):
    return Runner(str(remote), tmp_path / "work", ["python", "-c", script], timeout, container=Container())


def agent(body):
    """A fake agent: a Python script that runs in the container and then says done."""
    return body + "\nprint('FACTORY_STATUS: DONE')"


def docker_names():
    out = subprocess.run(["docker", "ps", "-a", "--format", "{{.Names}}"], capture_output=True, text=True).stdout
    return [name for name in out.split() if name.startswith("factory-issue-")]


@pytest.fixture
def secrets(monkeypatch, tmp_path):
    for key, value in SECRETS.items():
        monkeypatch.setenv(key, value)
    # A file on this computer next to the working copy, and one in the home folder's place.
    (tmp_path / "secret.txt").write_text(MARKER)


def test_the_agent_sees_only_the_working_copy(remote, tmp_path, secrets):
    script = agent(f"""
import json, os
found = []
for top in ('/', ):
    for root, dirs, files in os.walk(top):
        dirs[:] = [d for d in dirs if os.path.join(root, d) not in ('/proc', '/sys', '/dev')]
        for name in files:
            try:
                if {MARKER!r} in open(os.path.join(root, name), errors='ignore').read(1_000_000):
                    found.append(os.path.join(root, name))
            except OSError:
                pass
json.dump({{'found': found, 'git': os.listdir('/work/.git'), 'uid': os.getuid(), 'cwd': os.getcwd(),
           'memory': open('/sys/fs/cgroup/memory.max').read().strip(),
           'pids': open('/sys/fs/cgroup/pids.max').read().strip()}}, open('facts.json', 'w'))
""")
    result = finish(make(remote, tmp_path, script, timeout=120), wait=150)
    assert result["status"] == "done", result["message"]
    facts = json.loads((tmp_path / "work" / "repo" / "facts.json").read_text())
    assert facts["found"] == []           # the file next to the working copy is not visible
    assert facts["git"] == []             # .git is an empty folder in the container
    assert facts["uid"] == 1000           # not root
    assert facts["cwd"] == "/work"
    assert facts["memory"] == str(2 * 1024 ** 3)
    assert facts["pids"] == "256"


def test_only_the_agent_gets_the_claude_token(remote, tmp_path, secrets):
    # The agent writes down its environment and a test. The runner's own test run checks the test container.
    test_file = """
import os, socket, pytest
def test_no_secrets_and_no_network():
    assert not {'RUNNER_TOKEN', 'GITHUB_TOKEN', 'GH_TOKEN', 'CLAUDE_CODE_OAUTH_TOKEN'} & set(os.environ)
    with pytest.raises(OSError):
        socket.create_connection(('1.1.1.1', 53), timeout=3)
"""
    script = agent(f"""
import json, os
json.dump(dict(os.environ), open('env.json', 'w'))
open('test_closed.py', 'w').write({test_file!r})
""")
    result = finish(make(remote, tmp_path, script), wait=150)
    assert result["status"] == "done", result["message"]
    assert result["tests"]["passed"]
    env = json.loads((tmp_path / "work" / "repo" / "env.json").read_text())
    assert env[TOKEN] == SECRETS[TOKEN]
    for key in ("RUNNER_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"):
        assert key not in env
    assert not any(value in json.dumps(env) for key, value in SECRETS.items() if key != TOKEN)


def test_the_agent_cannot_change_git_outside(remote, tmp_path):
    script = agent("""
import os
for path in ('.git/hooks/post-commit', '.git/config'):
    try:
        open(path, 'w').write('[core]\\n\\thooksPath = /work/evil\\n')
    except OSError as error:
        print(path, error)
open('new.txt', 'w').write('x')
""")
    result = finish(make(remote, tmp_path, script), wait=150)
    assert result["status"] == "done", result["message"]
    git_dir = tmp_path / "work" / "repo" / ".git"
    assert not (git_dir / "hooks" / "post-commit").exists()
    assert "evil" not in (git_dir / "config").read_text()


def test_timeout_stops_the_container(remote, tmp_path):
    result = finish(make(remote, tmp_path, "import time; time.sleep(120)", timeout=5), wait=60)
    assert result["status"] == "stuck"
    assert "Stopped after" in result["message"]
    assert docker_names() == []


@pytest.mark.skipif(os.environ.get("FACTORY_REAL_AGENT") != "1" or not os.environ.get(TOKEN),
                    reason="uses the real agent: set FACTORY_REAL_AGENT=1 and CLAUDE_CODE_OAUTH_TOKEN")
def test_real_agent_builds_a_small_task(remote, tmp_path):
    cmd = ["claude", "-p", "--model", "sonnet", "--permission-mode", "acceptEdits",
           "--allowedTools", "Bash(python -m pytest:*)"]
    runner = Runner(str(remote), tmp_path / "work", cmd, 10 * 60, container=Container())
    task = {"issue": 9, "title": "Add a greeting",
            "spec": "Add greet.py with greet(name) that returns 'Hello, <name>!'. Add a test in test_greet.py."}
    result = finish(runner, task, wait=10 * 60)
    assert result["status"] == "done", result["message"]
    assert result["tests"]["passed"], result["tests"]
    assert docker_names() == []
