"""Runs one task at a time in the background and keeps the results until n8n has them."""
import json
import subprocess
import threading
import time
from pathlib import Path

from runner import agent
from runner.checks import find_flags, run_tests
from runner.repository import Repository


class Runner:
    def __init__(self, repo_url, workdir, agent_cmd, timeout=30 * 60, refine_cmd=None):
        self.workdir = Path(workdir)
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.repo = Repository(repo_url, self.workdir / "repo")
        self.state_file = self.workdir / "state.json"
        self.agent_cmd = agent_cmd
        self.refine_cmd = refine_cmd
        self.timeout = timeout
        self.lock = threading.Lock()
        self.running, self.results = None, {}
        self._load()

    # State on disk, so a restart does not lose a result

    def _load(self):
        if self.state_file.exists():
            state = json.loads(self.state_file.read_text("utf-8"))
            self.results = state["results"]
            if state["running"] is not None:
                self._finish(state["running"], 0, "stuck", "The runner was restarted during the run.")

    def _save(self):
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"running": self.running, "results": self.results}), "utf-8")
        tmp.replace(self.state_file)

    def _finish(self, issue, seconds, status, message, tests=None, flags=()):
        with self.lock:
            self.results[str(issue)] = {
                "issue": issue, "branch": f"issue-{issue}", "status": status, "message": message,
                "seconds": round(seconds), "tests": tests, "flags": list(flags)}
            self.running = None
            self._save()

    # Called by the HTTP interface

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
        return agent.refine(self.refine_cmd, self.workdir / "refine", system, prompt)

    # One run

    def _run(self, task):
        began = time.monotonic()
        try:
            result = self._build(task)
        except subprocess.TimeoutExpired:
            result = "stuck", f"Stopped after {self.timeout / 60:g} minutes."
        except Exception as error:
            result = "stuck", f"Runner error: {error}"
        self._finish(task["issue"], time.monotonic() - began, *result)

    def _build(self, task):
        """Return (status, message) or (status, message, tests, flags)."""
        branch = f"issue-{task['issue']}"
        self.repo.prepare_branch(branch)
        before = self.repo.head()
        status, message = agent.run_agent(self.agent_cmd, self.repo.folder, task, self.timeout)
        self.repo.commit_all(f"{task['title']} (#{task['issue']})")
        changed_now = self.repo.head() != before

        # Unfinished work is pushed too, so the next run can continue from it.
        merged = self.repo.merge_main() if status == "done" else True
        changes = self.repo.changes()
        if changes:
            self.repo.push(branch)
        if status != "done":
            return status, message

        # Do not trust "done". Check it here, together with the newest main.
        if not changes:
            return "stuck", "The agent said done, but changed nothing.\n\n" + message
        # Without new comments this is a plain retry, and then the earlier work may be fine as it is.
        if task.get("new_comments") and not changed_now:
            return "stuck", ("You wrote new comments, but the agent changed nothing. Write what is missing, "
                             "or set Approved without a comment to check the work as it is.\n\n"
                             f"The agent wrote:\n\n{message}")
        if not merged:
            return "stuck", f"{branch} conflicts with main. Merge main into it by hand, then retry.\n\n{message}"
        passed, output = run_tests(self.repo.folder)
        tests, flags = {"passed": passed, "output": output}, find_flags(changes)
        if not passed:
            return "stuck", ("The agent said done, but the tests fail when the runner runs them together "
                             f"with main.\n\n```\n{output}\n```\n\nThe agent wrote:\n\n{message}"), tests, flags
        return "done", message, tests, flags
