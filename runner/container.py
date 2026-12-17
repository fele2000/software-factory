"""The closed room: the agent and the test runs run in a Docker container.

The container sees only the working copy. Its .git is covered by an empty, read-only folder, so the code
inside cannot change hooks or config that git outside would run. It runs as a user without root, with
limits on memory and processes. Only the agent gets the network and the Claude token, the tests get neither.
"""
import subprocess

IMAGE = "software-factory-agent:1"
TOKEN = "CLAUDE_CODE_OAUTH_TOKEN"
LIMITS = ("--user", "1000:1000", "--memory", "2g", "--memory-swap", "2g", "--pids-limit", "256",
          "--cpus", "2", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only",
          "--tmpfs", "/tmp:rw,nosuid,size=256m",
          "--tmpfs", "/home/agent:rw,nosuid,size=256m,uid=1000,gid=1000")


class Container:
    def __init__(self, image=IMAGE, docker="docker"):
        self.image = image
        self.docker = docker

    def wrap(self, cmd, folder, name, network):
        """The docker command that runs cmd in /work, a copy of folder without .git."""
        options = ["--network", "bridge", "--env", TOKEN] if network else ["--network", "none"]
        return [self.docker, "run", "--rm", "-i", "--init", "--name", name, *LIMITS, *options,
                "--mount", f"type=bind,source={folder},target=/work",
                "--tmpfs", "/work/.git:ro,size=4k", "--workdir", "/work",
                self.image, *cmd]

    def remove(self, name):
        """Stop and remove the container. A timeout only stops the docker client, not the container."""
        subprocess.run([self.docker, "rm", "-f", name], capture_output=True)

    def image_exists(self):
        try:
            return subprocess.run([self.docker, "image", "inspect", self.image],
                                  capture_output=True).returncode == 0
        except OSError:
            return False
