"""The coding agent: its prompt, its command line and how its answer is read."""
import re
from pathlib import Path

from runner.process import run_process

PROMPT = Path(__file__).with_name("prompt.md").read_text("utf-8")
STATUS_LINE = re.compile(r"^FACTORY_STATUS:\s*(DONE|QUESTION|STUCK)\s*$", re.M)


def build_prompt(task):
    def join(name):
        return "\n\n".join(task.get(name, [])) or "(none)"

    return PROMPT.format(issue=task["issue"], title=task["title"], spec=task["spec"],
                         comments=join("comments"), new_comments=join("new_comments"))


def parse_status(text):
    """Return (status, message). A missing status line counts as stuck."""
    found = STATUS_LINE.findall(text)
    message = STATUS_LINE.sub("", text).strip()
    if not found:
        return "stuck", "The agent ended without a status line.\n\n" + message
    return found[-1].lower(), message


def run_agent(cmd, folder, task, timeout):
    """Return (status, message): done, question or stuck."""
    code, out, err = run_process(cmd, folder, build_prompt(task), timeout)
    if code:
        return "stuck", f"The agent exited with code {code}.\n\n{(err or out)[-2000:]}"
    return parse_status(out)


def refine(cmd, folder, system, prompt):
    """The AI step: one model call without tools, in an empty folder."""
    folder.mkdir(exist_ok=True)
    code, out, err = run_process([*cmd, "--system-prompt", system], folder, prompt, 180)
    if code or not out.strip():
        raise RuntimeError((err or out or "empty answer")[-1000:])
    return out.strip()
