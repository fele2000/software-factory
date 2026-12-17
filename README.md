# Software factory

A small software factory. You write a rough task as a GitHub issue, an AI step turns it into a clear
specification, a coding agent builds it, and you decide what is merged.

The factory has built a [blackjack game](blackjack/), one issue and one pull request at a time.

| Part | Role |
|---|---|
| GitHub Issues | The task board. The label is the state of the task |
| n8n | The orchestrator. It polls GitHub, runs the AI step, sets labels and opens pull requests |
| Runner | A small Python program. It runs the agent, checks the work and pushes the branch |
| Docker | A closed container for the agent and the test runs. It sees only the working copy |
| Claude Code | The coding agent (Sonnet) and the model behind the AI step (Haiku) |

See [docs/architecture.md](docs/architecture.md) for the diagrams and the safety choices.

## Folders

```
blackjack/   the game that the factory builds
  rules/         cards, round and game rules
  web/           the server
    static/      index.html, style.css and app.js
  tests/         the game's tests and their shared helpers
docs/        architecture, specification template and the prompt for the AI step
n8n/         the four workflows as JSON
runner/      the runner
  __main__.py    reads the settings and starts the runner
  http_api.py    the HTTP interface for n8n
  core.py        one task at a time, and the results
  agent.py       the prompt for the agent and how its answer is read
  checks.py      the runner's own tests and flags
  container.py   the Docker container for the agent and the tests
  container/     the Dockerfile for the container's image
  repository.py  git: branch, merge main, commit and push
  process.py     starts programs and stops them on timeout
  tests/
tools/       metrics.py counts builds, questions, stuck tasks and times from GitHub (built by the factory, #26)
```

## How a task moves

1. You create an issue with the label `Ideas`.
2. The AI step rewrites it and asks questions: `Refining`, then `Ready for approval`.
3. You answer in a comment, or set `Approved`. Only you approve.
4. The agent builds on the branch `issue-N`: `Building`.
5. The result is a pull request (`Your QA`), a question (`Waiting for you`) or `Stuck`.
6. You merge it, or comment on the issue and set `Approved` again.
7. The issue is closed: `Done`.

## Set up

You need Python 3.12, pytest, Git, Docker, Claude Code (logged in) and n8n.

1. Copy `.env.example` to `.env` and choose a long random `RUNNER_TOKEN`.
2. Run `claude setup-token` and put the token in `.env` as `CLAUDE_CODE_OAUTH_TOKEN`.
   It uses your Claude subscription. Only the agent's container gets it.
3. Build the agent's image: `docker build -t software-factory-agent:1 runner/container`
4. Start the runner from this folder: `python -m runner`
5. In n8n, create two *Header Auth* credentials with the header name `Authorization`:
   - `GitHub token`: `Bearer <fine-grained token>` with read and write access to Issues and Pull requests
   - `Runner token`: `Bearer <RUNNER_TOKEN>`
6. Import the four files in `n8n/`, check the owner and repository in the **Config** node, and publish them.

If n8n runs in Docker, change the runner address in **Config** to `http://host.docker.internal:8787`.
On Docker Desktop this reaches the runner although it listens only on `127.0.0.1`.
Publish n8n's port as `127.0.0.1:5678:5678`, so it is not open to the network either.

`AGENT_CONTAINER=no` in `.env` runs the agent directly on the computer, as before Docker.
The runner's clone uses LF line endings (`core.autocrlf=false`). An older clone made on Windows should be
deleted (`~/.software-factory/repo`), so the runner clones it again.
`start-factory.ps1` starts n8n and the runner together on the author's Windows machine.

## Run the tests and the game

```
python -m pytest
python -m blackjack
python tools/metrics.py
```

The tests in `runner/tests/test_container.py` need Docker and the image, and are skipped without them.
One of them uses the real agent and runs only with `FACTORY_REAL_AGENT=1` and the token in the environment.
