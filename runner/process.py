"""Start other programs safely."""
import os
import subprocess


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
