"""Runner: n8n hands it a task over HTTP, it runs the coding agent on branch issue-N.

POST /tasks        {"issue": 12, "title": "...", "spec": "...", "comments": ["..."]}
                   202 started, 409 busy
GET  /results      finished runs that n8n has not acknowledged yet
POST /results/ack  {"issue": 12}
POST /refine       {"system": "...", "prompt": "..."}
                   200 {"text": "..."}, the AI step: n8n owns the prompt
GET  /health       {"busy": false}

All calls except /health need the header "Authorization: Bearer <RUNNER_TOKEN>".
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

STATUS_LINE = re.compile(r"^FACTORY_STATUS:\s*(DONE|QUESTION|STUCK)\s*$", re.M)

PROMPT = """You are the coding agent in a software factory. Build the task below in this repository.

Rules:
- Build only what the task asks for. Keep the solution simple.
- Write tests for the acceptance criteria and run them.
- Do not run git commit or git push. The runner does that.
- If something important is unclear, ask instead of guessing.

End your final message with a summary of what you did and how you tested it
(or your question, or why you are stuck). Its very last line must be exactly one of:
FACTORY_STATUS: DONE
FACTORY_STATUS: QUESTION
FACTORY_STATUS: STUCK

# Task: issue #{issue}: {title}

{spec}

# Comments from the owner, oldest first

{comments}
"""


TEST_FILE = re.compile(r"(^|/)(test_[^/]*\.py|[^/]*_test\.py)$")
# Files that decide which tests run. Any change to them is flagged, also new files.
TEST_SETUP = re.compile(r"^\.github/|(^|/)(conftest\.py|pytest\.ini|\.pytest\.ini|tox\.ini|setup\.cfg|pyproject\.toml)$")


def find_flags(name_status):
    """Files that could make the tests pass for the wrong reason.

    Input is the output of "git diff --name-status --no-renames". New test files are fine.
    """
    flags = []
    for line in name_status.splitlines():
        change, path = line.split("\t", 1)
        if TEST_SETUP.search(path) or (TEST_FILE.search(path) and change != "A"):
            flags.append(path)
    return flags


def parse_status(text):
    """Return (status, message). A missing status line counts as stuck."""
    found = STATUS_LINE.findall(text)
    message = STATUS_LINE.sub("", text).strip()
    if not found:
        return "stuck", "The agent ended without a status line.\n\n" + message
    return found[-1].lower(), message


def run_process(cmd, cwd, stdin, timeout):
    """Run cmd without the runner's token and kill its whole process tree on timeout."""
    env = {k: v for k, v in os.environ.items() if k != "RUNNER_TOKEN"}
    options = {} if os.name == "nt" else {"start_new_session": True}
    proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8",
                            errors="replace", env=env, **options)
    try:
        out, err = proc.communicate(stdin, timeout=timeout)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
        else:
            os.killpg(proc.pid, 9)
        proc.communicate()
        raise
    return proc.returncode, out, err


class Runner:
    def __init__(self, repo_url, workdir, agent_cmd, timeout=30 * 60, refine_cmd=None,
                 test_cmd=(sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"),
                 test_runs=3):
        self.repo_url = repo_url
        self.workdir = Path(workdir)
        self.repo = self.workdir / "repo"
        self.state_file = self.workdir / "state.json"
        self.agent_cmd = agent_cmd
        self.timeout = timeout
        self.refine_cmd = refine_cmd
        self.test_cmd = list(test_cmd)
        self.test_runs = test_runs
        self.lock = threading.Lock()
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.running, self.results = None, {}
        if self.state_file.exists():
            state = json.loads(self.state_file.read_text("utf-8"))
            self.results = state["results"]
            if state["running"] is not None:
                self._finish(state["running"], "stuck", "The runner was restarted during the run.", 0)

    def _save(self):
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"running": self.running, "results": self.results}), "utf-8")
        tmp.replace(self.state_file)

    def _finish(self, issue, status, message, seconds, tests=None, flags=()):
        with self.lock:
            self.results[str(issue)] = {"issue": issue, "branch": f"issue-{issue}", "status": status,
                                        "message": message, "seconds": round(seconds), "tests": tests, "flags": list(flags)}
            self.running = None
            self._save()

    def start(self, task):
        """Start a task in the background. False if a task is already running."""
        with self.lock:
            if self.running is not None:
                return False
            self.running = task["issue"]
            self.results.pop(str(task["issue"]), None)
            self._save()
        threading.Thread(target=self._run, args=(task,), daemon=True).start()
        return True

    def ack(self, issue):
        with self.lock:
            self.results.pop(str(issue), None)
            self._save()

    def refine(self, system, prompt):
        """One model call without tools, in an empty folder."""
        folder = self.workdir / "refine"
        folder.mkdir(exist_ok=True)
        code, out, err = run_process([*self.refine_cmd, "--system-prompt", system], folder, prompt, 180)
        if code or not out.strip():
            raise RuntimeError((err or out or "empty answer")[-1000:])
        return out.strip()

    def git(self, *args, check=True):
        result = subprocess.run(["git", *args], cwd=self.repo, capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
        if check and result.returncode:
            raise RuntimeError(f"git {args[0]} failed: {result.stderr.strip()}")
        return result

    def prepare_branch(self, branch):
        """Continue on the branch if it was pushed before, otherwise start from main."""
        if not self.repo.exists():
            subprocess.run(["git", "clone", self.repo_url, str(self.repo)], check=True, capture_output=True)
        self.git("fetch", "--prune", "origin")
        self.git("reset", "--hard")
        self.git("clean", "-fd")
        exists = self.git("rev-parse", "--verify", f"origin/{branch}", check=False).returncode == 0
        self.git("checkout", "-B", branch, f"origin/{branch}" if exists else "origin/main")
        if exists:
            self.merge_main()

    def merge_main(self):
        """Bring the newest main into the branch. False if there is a conflict."""
        self.git("fetch", "origin")
        if self.git("merge", "--no-edit", "origin/main", check=False).returncode == 0:
            return True
        self.git("merge", "--abort", check=False)
        return False

    def run_tests(self):
        """Run all tests several times, so a test that depends on luck is found too."""
        for number in range(1, self.test_runs + 1):
            try:
                code, out, err = run_process(self.test_cmd, self.repo, "", 5 * 60)
            except subprocess.TimeoutExpired:
                return False, f"Run {number} of {self.test_runs}: stopped after 5 minutes."
            if code:
                return False, f"Run {number} of {self.test_runs} failed:\n{(out + err).strip()[-3000:]}"
        return True, f"{self.test_runs} of {self.test_runs} runs passed: {out.strip().splitlines()[-1]}"

    def _run(self, task):
        issue, began = task["issue"], time.monotonic()
        branch, tests, flags = f"issue-{issue}", None, []
        try:
            self.prepare_branch(branch)
            prompt = PROMPT.format(issue=issue, title=task["title"], spec=task["spec"],
                                   comments="\n\n".join(task.get("comments", [])) or "(none)")
            code, out, err = run_process(self.agent_cmd, self.repo, prompt, self.timeout)
            if code:
                status, message = "stuck", f"The agent exited with code {code}.\n\n{(err or out)[-2000:]}"
            else:
                status, message = parse_status(out)
            # Unfinished work is pushed too, so the next run can continue from it.
            self.git("add", "-A")
            if self.git("diff", "--cached", "--quiet", check=False).returncode:
                self.git("commit", "-m", f"{task['title']} (#{issue})")
            # Do not trust "done". Check it here, together with the newest main.
            merged = self.merge_main() if status == "done" else True
            changes = self.git("diff", "--name-status", "--no-renames", "origin/main...HEAD").stdout
            if changes:
                self.git("push", "origin", branch)
            if status == "done":
                if not changes:
                    status, message = "stuck", "The agent said done, but changed nothing.\n\n" + message
                elif not merged:
                    status, message = "stuck", (f"{branch} conflicts with main. Merge main into it by hand, "
                                                "then retry.\n\n" + message)
                else:
                    flags = find_flags(changes)
                    passed, output = self.run_tests()
                    tests = {"passed": passed, "output": output}
                    if not passed:
                        status = "stuck"
                        message = ("The agent said done, but the tests fail when the runner runs them "
                                   f"together with main.\n\n```\n{output}\n```\n\nThe agent wrote:\n\n{message}")
        except subprocess.TimeoutExpired:
            status, message = "stuck", f"Stopped after {self.timeout / 60:g} minutes."
        except Exception as error:
            status, message = "stuck", f"Runner error: {error}"
        self._finish(issue, status, message, time.monotonic() - began, tests, flags)


def valid_task(task):
    return (isinstance(task, dict) and type(task.get("issue")) is int and task["issue"] > 0
            and isinstance(task.get("title"), str) and isinstance(task.get("spec"), str)
            and isinstance(task.get("comments", []), list)
            and all(isinstance(c, str) for c in task.get("comments", [])))


def make_server(runner, token, port=8787):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def authorized(self):
            if self.headers.get("Authorization") == f"Bearer {token}":
                return True
            self.reply(401, {"error": "unauthorized"})
            return False

        def do_GET(self):
            if self.path == "/health":
                self.reply(200, {"busy": runner.running is not None})
            elif self.authorized():
                if self.path == "/results":
                    with runner.lock:
                        results = list(runner.results.values())
                    self.reply(200, {"results": results})
                else:
                    self.reply(404, {"error": "not found"})

        def do_POST(self):
            if not self.authorized():
                return
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            except ValueError:
                return self.reply(400, {"error": "invalid JSON"})
            if self.path == "/tasks":
                if not valid_task(body):
                    return self.reply(400, {"error": "need issue (int), title and spec"})
                started = runner.start(body)
                self.reply(202 if started else 409, {"started": started})
            elif self.path == "/refine":
                if not (isinstance(body, dict) and isinstance(body.get("system"), str)
                        and isinstance(body.get("prompt"), str)):
                    return self.reply(400, {"error": "need system and prompt"})
                try:
                    self.reply(200, {"text": runner.refine(body["system"], body["prompt"])})
                except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
                    self.reply(502, {"error": str(error)[-1000:]})
            elif self.path == "/results/ack" and isinstance(body, dict) and "issue" in body:
                runner.ack(body["issue"])
                self.reply(200, {"ok": True})
            else:
                self.reply(404, {"error": "not found"})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def load_env(path):
    """Read KEY=value lines. Real environment variables win."""
    if path.exists():
        for line in path.read_text("utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.lstrip().startswith("#"):
                os.environ.setdefault(key.strip(), value.strip())


if __name__ == "__main__":
    load_env(Path(__file__).resolve().parent.parent / ".env")
    claude = shutil.which("claude") or "claude"
    agent = [claude, "-p", "--model", os.environ.get("AGENT_MODEL", "sonnet"),
             "--permission-mode", "acceptEdits", "--allowedTools", "Bash(python -m pytest:*)"]
    refine = [claude, "-p", "--model", os.environ.get("REFINE_MODEL", "haiku"), "--tools", "",
              "--strict-mcp-config", "--no-session-persistence"]
    runner = Runner(os.environ["RUNNER_REPO_URL"],
                    os.environ.get("RUNNER_WORKDIR", Path.home() / ".software-factory"),
                    agent, refine_cmd=refine)
    server = make_server(runner, os.environ["RUNNER_TOKEN"])
    print("Runner listening on http://127.0.0.1:8787", flush=True)
    server.serve_forever()
