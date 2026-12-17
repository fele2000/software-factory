"""The runner's own clone of the repository. Only the runner commits and pushes."""
import subprocess


class Repository:
    def __init__(self, url, folder):
        self.url = url
        self.folder = folder

    def git(self, *args, check=True):
        result = subprocess.run(["git", *args], cwd=self.folder, capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
        if check and result.returncode:
            raise RuntimeError(f"git {args[0]} failed: {result.stderr.strip()}")
        return result

    def prepare_branch(self, branch):
        """Continue on the branch if it was pushed before, otherwise start from main."""
        if not self.folder.exists():
            # Keep LF line endings, so the files are the same on Windows and in a Linux container.
            subprocess.run(["git", "clone", "-c", "core.autocrlf=false", self.url, str(self.folder)],
                           check=True, capture_output=True)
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

    def commit_all(self, message):
        self.git("add", "-A")
        if self.git("diff", "--cached", "--quiet", check=False).returncode:
            self.git("commit", "-m", message)

    def head(self):
        return self.git("rev-parse", "HEAD").stdout.strip()

    def changes(self):
        """Changed files compared with main, one "status<TAB>path" per line."""
        return self.git("diff", "--name-status", "--no-renames", "origin/main...HEAD").stdout

    def push(self, branch):
        self.git("push", "origin", branch)
