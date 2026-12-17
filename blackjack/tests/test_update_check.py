"""Calls the real GitHub API: see issue #28 (newer-version banner)."""
import json
import re
import urllib.request

GITHUB_LATEST_COMMIT_URL = "https://api.github.com/repos/fele2000/software-factory/commits/main"


def test_github_api_returns_the_newest_commit_sha_on_main():
    with urllib.request.urlopen(GITHUB_LATEST_COMMIT_URL, timeout=10) as r:
        data = json.loads(r.read().decode())
    assert re.fullmatch(r"[0-9a-f]{40}", data["sha"])
    assert data["commit"]["message"] is not None
