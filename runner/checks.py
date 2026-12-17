"""The runner's own checks. The agent's word is not enough."""
import re
import subprocess
import sys

from runner.process import run_process

PYTEST = ("-B", "-m", "pytest", "-q", "-p", "no:cacheprovider")
TEST_CMD = (sys.executable, *PYTEST)
CONTAINER_TEST_CMD = ("python", *PYTEST)
TEST_RUNS = 3
TEST_TIMEOUT = 5 * 60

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


def run_tests(folder, wrap=None):
    """Run all tests several times, so a test that depends on luck is found too.

    wrap turns the test command into one that runs in a container.
    """
    cmd = wrap(CONTAINER_TEST_CMD) if wrap else TEST_CMD
    for number in range(1, TEST_RUNS + 1):
        try:
            code, out, err = run_process(cmd, folder, "", TEST_TIMEOUT)
        except subprocess.TimeoutExpired:
            return False, f"Run {number} of {TEST_RUNS}: stopped after {TEST_TIMEOUT // 60} minutes."
        if code:
            return False, f"Run {number} of {TEST_RUNS} failed:\n{(out + err).strip()[-3000:]}"
    return True, f"{TEST_RUNS} of {TEST_RUNS} runs passed: {out.strip().splitlines()[-1]}"
