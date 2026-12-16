"""The HTTP interface that n8n uses.

POST /tasks        {"issue": 12, "title": "...", "spec": "...", "comments": ["..."],
                    "new_comments": ["..."]}, the last two are optional
                   202 started, 409 busy
GET  /results      finished runs that n8n has not acknowledged yet
POST /results/ack  {"issue": 12}
POST /refine       {"system": "...", "prompt": "..."}
                   200 {"text": "..."}, the AI step: n8n owns the prompt
GET  /health       {"busy": false}

All calls except /health need the header "Authorization: Bearer <RUNNER_TOKEN>".
"""
import json
import os
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Server(ThreadingHTTPServer):
    # On Windows, address reuse lets two runners share the port, and an old one can keep answering.
    allow_reuse_address = os.name != "nt"


def valid_task(task):
    return (isinstance(task, dict) and type(task.get("issue")) is int and task["issue"] > 0
            and isinstance(task.get("title"), str) and isinstance(task.get("spec"), str)
            and all(isinstance(task.get(name, []), list) and all(isinstance(c, str) for c in task.get(name, []))
                    for name in ("comments", "new_comments")))


def make_server(runner, token, port=8787):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def authorized(self):
            if self.headers.get("Authorization") == f"Bearer {token}":
                return True
            self.reply(401, {"error": "unauthorized"})
            return False

        def do_GET(self):
            if self.path == "/health":
                self.reply(200, {"busy": runner.running is not None})
            elif self.authorized():
                if self.path == "/results":
                    with runner.lock:
                        results = list(runner.results.values())
                    self.reply(200, {"results": results})
                else:
                    self.reply(404, {"error": "not found"})

        def do_POST(self):
            if not self.authorized():
                return
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            except ValueError:
                return self.reply(400, {"error": "invalid JSON"})
            if self.path == "/tasks":
                if not valid_task(body):
                    return self.reply(400, {"error": "need issue (int), title and spec"})
                started = runner.start(body)
                self.reply(202 if started else 409, {"started": started})
            elif self.path == "/refine":
                if not (isinstance(body, dict) and isinstance(body.get("system"), str)
                        and isinstance(body.get("prompt"), str)):
                    return self.reply(400, {"error": "need system and prompt"})
                try:
                    self.reply(200, {"text": runner.refine(body["system"], body["prompt"])})
                except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
                    self.reply(502, {"error": str(error)[-1000:]})
            elif self.path == "/results/ack" and isinstance(body, dict) and "issue" in body:
                runner.ack(body["issue"])
                self.reply(200, {"ok": True})
            else:
                self.reply(404, {"error": "not found"})

    return Server(("127.0.0.1", port), Handler)
