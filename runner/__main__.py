"""Start the runner from the repository root: python -m runner"""
import os
import shutil
import sys
from pathlib import Path

from runner.container import TOKEN, Container
from runner.core import Runner
from runner.http_api import make_server


def load_env(path):
    """Read KEY=value lines. Real environment variables win."""
    if path.exists():
        for line in path.read_text("utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.lstrip().startswith("#"):
                os.environ.setdefault(key.strip(), value.strip())


def main():
    load_env(Path(__file__).resolve().parent.parent / ".env")
    claude = shutil.which("claude") or "claude"
    container = None if os.environ.get("AGENT_CONTAINER", "yes") == "no" else Container()
    if container and not container.image_exists():
        sys.exit("Build the agent image first: docker build -t software-factory-agent:1 runner/container")
    if container and not os.environ.get(TOKEN):
        sys.exit(f"Set {TOKEN} in .env. Make it with: claude setup-token")
    # In the container, claude is the one in the image.
    agent = ["claude" if container else claude, "-p", "--model", os.environ.get("AGENT_MODEL", "sonnet"),
             "--permission-mode", "acceptEdits", "--allowedTools", "Bash(python -m pytest:*)"]
    refine = [claude, "-p", "--model", os.environ.get("REFINE_MODEL", "haiku"), "--tools", "",
              "--strict-mcp-config", "--no-session-persistence"]
    runner = Runner(os.environ["RUNNER_REPO_URL"],
                    os.environ.get("RUNNER_WORKDIR", Path.home() / ".software-factory"),
                    agent, refine_cmd=refine, container=container)
    server = make_server(runner, os.environ["RUNNER_TOKEN"])
    where = "in a Docker container" if container else "directly on this computer"
    print(f"Runner listening on http://127.0.0.1:8787. The agent runs {where}.", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
