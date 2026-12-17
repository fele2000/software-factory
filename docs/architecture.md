# Architecture

```mermaid
flowchart LR
    You([You])
    subgraph GitHub
        Issues[Issues, labels and comments]
        PR[Pull requests]
    end
    subgraph PC[Your computer]
        n8n[n8n<br/>four workflows]
        Runner[Runner<br/>Python, port 8787]
        Haiku[Claude Haiku<br/>AI step]
        subgraph Box[Docker container]
            Agent[Claude Code<br/>coding agent]
            Tests[pytest, run by the runner<br/>no network]
        end
    end
    Claude[(Claude API)]
    You -- write, answer, approve --> Issues
    You -- review and merge --> PR
    n8n -- poll every minute, set labels, comment --> Issues
    n8n -- open and follow --> PR
    n8n -- "HTTP: task, results, refine" --> Runner
    Runner -- specification and working copy --> Agent
    Runner -- working copy --> Tests
    Agent -- model calls --> Claude
    Runner -- prompt from n8n --> Haiku
    Runner -- push branch issue-N --> GitHub
```

n8n asks GitHub for changes, because GitHub cannot call n8n on a laptop. The runner answers at once and
works in the background, because a run takes minutes. n8n collects the result on a schedule.

## States

```mermaid
stateDiagram-v2
    [*] --> Ideas: you
    Ideas --> Refining: n8n
    Refining --> Ready: AI step done
    Ready --> Refining: you comment
    Ready --> Approved: you
    Approved --> Building: n8n, one at a time
    Building --> Waiting: the agent asks
    Waiting --> Approved: you answer
    Building --> Stuck: failed, tests fail or over 30 minutes
    Stuck --> Approved: you retry
    Building --> QA: pull request
    QA --> Approved: you send it back
    QA --> Done: you merge
    state "Ready for approval" as Ready
    state "Waiting for you" as Waiting
    state "Your QA" as QA
```

## n8n workflows

| Workflow | What it does |
|---|---|
| 1 Refine the task | Runs the AI step on new tasks and on your comments. Moves answered questions to `Approved` |
| 2 Start a task | Sends the oldest approved task to the runner when nothing is being built |
| 3 Track pull requests | Sets `Your QA` for pull requests made by hand, and `Done` for closed issues |
| 4 Collect results | Turns a result into a pull request, a question or `Stuck`. Adds `Flagged` |

The factory writes with the owner's token, so its own comments carry a hidden marker, `<!-- factory:... -->`.
That is how the workflows tell your comments from their own.

## Comments

The time of the label `Building` shows which comments the agent has seen. Comments written after the last run
started are sent as new comments, and the prompt makes them the task for the next run. If you comment while the
agent is working, the result says that the agent has not seen it.

## What the runner checks

The runner does not trust the agent when it says it is done:

1. Is there a change compared with `main`?
2. Does the branch merge with the newest `main`?
3. Do all tests pass three times in a row, run by the runner in a container without network?

If not, the task becomes `Stuck`. A task that was sent back with new comments is also `Stuck` if the agent
changed nothing. Set `Approved` without a new comment to check the work as it is. The real test result is written in the pull request. A pull request that
changes existing tests, test settings or `.github/` gets the label `Flagged` and a warning.

## Safety

| Choice | Why |
|---|---|
| Only the owner's issues and comments are used | The repository is public, so strangers can write in it |
| Only the owner sets `Approved` on a new task | The AI advises, it never approves |
| n8n's GitHub token has no access to the code | n8n cannot push or merge |
| The runner commits and pushes, the agent is told not to | One place controls what leaves the computer |
| The agent may edit files and run pytest, other commands are not pre-approved | Fewer ways to do harm |
| The runner listens only on `127.0.0.1` and needs a token | Nobody else on the network can start a task |
| The agent and the test runs are in a Docker container | Code the agent writes cannot reach the owner's files |
| The container sees only the working copy, its `.git` is an empty read-only folder | The agent cannot add git hooks or config that git outside would run |
| No runner token, GitHub token or home folder in the container | The agent cannot push, merge or call the runner |
| A user without root, at most 2 GB memory, 256 processes and 2 CPUs, no capabilities, read-only system files | A runaway or hostile process is contained |
| The test runs have no network and no Claude token | The tests run the agent's code, so they get nothing to leak |
| A timeout removes the container | Stopping the docker client alone leaves the container running |

### The container

The runner stays outside and does all git work. Only two commands run in the container: `claude -p` and the
runner's three test runs. Each gets a new container from the image `software-factory-agent:1`, which is removed
afterwards. The image contains Python, pytest, git and Claude Code, and no secrets.

The agent logs in with a token from `claude setup-token`. It is valid for a year, uses the owner's subscription
and is passed by name (`--env CLAUDE_CODE_OAUTH_TOKEN`), so the value is not on the command line.

`runner/tests/test_container.py` proves the limits with a fake agent in a real container: a file next to the
working copy cannot be found anywhere in the container, the agent runs as uid 1000 with the limits set, the
runner's and GitHub's tokens are not in its environment, the test container has neither the Claude token nor
network, writes to `.git` do not reach the real `.git`, and a timeout leaves no container behind. One more test
lets the real agent build a small task in the container.

### Known limits

- The agent can read its own Claude token: it is in its environment, and pytest runs the agent's code as the
  same user. The token gives only model calls on the owner's subscription. It cannot reach GitHub or files.
- The agent's container has normal internet access, because it must reach Claude. Docker cannot limit it to
  one domain without an extra proxy. The agent could send the working copy or its token out, but nothing else.
- Docker Desktop lets every container reach services on the host's `127.0.0.1`, also the runner. The runner's
  token is what keeps the agent out.
- A change to `runner/container/` by the agent only takes effect when the owner builds the image again.
- `Flagged` is a warning. It does not block a merge.
- Review comments must be written on the issue. Comments on the pull request are not read.
- If n8n or the runner is not running, nothing happens and nobody is told. No work is lost, because the state
  is in GitHub.
- The AI step sees only the issue, not the code, so it can misunderstand what already exists.
