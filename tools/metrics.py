#!/usr/bin/env python3
"""Metrics on how issues move through the factory's labels.

Fetches every issue of fele2000/software-factory from the GitHub API, reads
each issue's label events, and reports timing for issues that entered
"Building" at least once. Standard library only; GITHUB_TOKEN is optional.
"""
import json
import os
import sys
import urllib.request
from datetime import datetime

REPO = "fele2000/software-factory"
API_BASE = "https://api.github.com"

BUILDING = "Building"
STUCK = "Stuck"
WAITING = "Waiting for you"
YOUR_QA = "Your QA"

PER_PAGE = 100


def _request(url, token=None):
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_paginated(url, token=None, per_page=PER_PAGE):
    """Fetch every page of a GitHub list endpoint."""
    results = []
    page = 1
    sep = "&" if "?" in url else "?"
    while True:
        page_url = f"{url}{sep}per_page={per_page}&page={page}"
        data = _request(page_url, token)
        if not data:
            break
        results.extend(data)
        if len(data) < per_page:
            break
        page += 1
    return results


def filter_non_pr_issues(items):
    """The /issues endpoint also returns pull requests; drop those."""
    return [item for item in items if "pull_request" not in item]


def fetch_issues(repo=REPO, token=None):
    url = f"{API_BASE}/repos/{repo}/issues?state=all"
    return filter_non_pr_issues(fetch_paginated(url, token))


def fetch_issue_events(repo, issue_number, token=None):
    url = f"{API_BASE}/repos/{repo}/issues/{issue_number}/events"
    return fetch_paginated(url, token)


def extract_label_events(events):
    """Return [(label_name, created_at)] for "labeled" events, oldest first."""
    labeled = [
        (event["label"]["name"], event["created_at"])
        for event in events
        if event.get("event") == "labeled" and event.get("label")
    ]
    labeled.sort(key=lambda item: item[1])
    return labeled


def _parse_time(timestamp):
    return datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%SZ")


def compute_issue_metrics(labeled_events):
    """Metrics for one issue's chronological (label_name, created_at) pairs.

    Returns None if the issue never entered "Building".
    """
    build_indices = [i for i, (name, _) in enumerate(labeled_events) if name == BUILDING]
    if not build_indices:
        return None

    stuck_count = sum(1 for name, _ in labeled_events if name == STUCK)
    waiting_count = sum(1 for name, _ in labeled_events if name == WAITING)

    durations = []
    for i in build_indices:
        _, start = labeled_events[i]
        if i + 1 < len(labeled_events):
            _, end = labeled_events[i + 1]
            minutes = (_parse_time(end) - _parse_time(start)).total_seconds() / 60
            durations.append(round(minutes))

    first_build_index = build_indices[0]
    first_build_reached_qa = (
        first_build_index + 1 < len(labeled_events)
        and labeled_events[first_build_index + 1][0] == YOUR_QA
    )

    return {
        "build_count": len(build_indices),
        "stuck_count": stuck_count,
        "waiting_count": waiting_count,
        "first_build_reached_qa": first_build_reached_qa,
        "durations": durations,
    }


def format_issue_line(issue_number, metrics):
    qa = "yes" if metrics["first_build_reached_qa"] else "no"
    durations = ",".join(str(d) for d in metrics["durations"])
    return (
        f"#{issue_number}: builds={metrics['build_count']} "
        f"stuck={metrics['stuck_count']} waiting={metrics['waiting_count']} "
        f"first_build_to_qa={qa} durations_min={durations}"
    )


def format_totals_line(all_metrics):
    builds = sum(m["build_count"] for m in all_metrics)
    stuck = sum(m["stuck_count"] for m in all_metrics)
    waiting = sum(m["waiting_count"] for m in all_metrics)
    qa_count = sum(1 for m in all_metrics if m["first_build_reached_qa"])
    return (
        f"TOTAL: builds={builds} stuck={stuck} waiting={waiting} "
        f"first_build_to_qa_count={qa_count}"
    )


def generate_report(issues_with_labeled_events):
    """issues_with_labeled_events: [(issue_number, [(label_name, created_at)])]."""
    lines = []
    all_metrics = []
    for issue_number, labeled_events in issues_with_labeled_events:
        metrics = compute_issue_metrics(labeled_events)
        if metrics is None:
            continue
        all_metrics.append(metrics)
        lines.append(format_issue_line(issue_number, metrics))

    lines.append(format_totals_line(all_metrics))
    return "\n".join(lines)


def main():
    token = os.environ.get("GITHUB_TOKEN")
    issues = fetch_issues(REPO, token)

    issues_with_labeled_events = []
    for issue in issues:
        events = fetch_issue_events(REPO, issue["number"], token)
        issues_with_labeled_events.append((issue["number"], extract_label_events(events)))

    print(generate_report(issues_with_labeled_events))


if __name__ == "__main__":
    sys.exit(main())
