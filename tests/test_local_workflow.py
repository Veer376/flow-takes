"""Run the real CLI in fresh processes against an isolated, ephemeral loopback API."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

if __package__:
    from .test_exports import SAMPLES
else:
    from test_exports import SAMPLES

CLI = Path(__file__).resolve().parents[1] / "skills" / "flow-takes" / "scripts" / "takes.py"


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def serve(self):
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        request = f"{self.command} {self.path}"
        self.server.requests.append(request)
        if request == "GET /health":
            status, data = 200, {"extension_connected": True, "has_flow_key": True}
        elif request == "GET /v1/credits":
            status, data = 200, {"total_credits": 100, "client_count": self.server.client_count}
        else:
            replies = self.server.replies[request]
            status, data = replies.popleft() if replies else (404, {"error": "unexpected request"})
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Type", "application/octet-stream" if isinstance(data, bytes) else "application/json")
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = serve


class LocalWorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "Sample film"
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.server.client_count = 1
        self.server.requests = []
        self.server.replies = defaultdict(deque)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.shutdown)
        self.marker = uuid.uuid4().hex
        self.env = dict(os.environ, FLOW_TAKES_URL=f"http://127.0.0.1:{self.server.server_port}",
                        FLOW_TAKES_KEY=self.marker, PYTHONIOENCODING="utf-8")

    def reply(self, request, data, status=200):
        self.server.replies[request].append((status, data))

    def cli(self, *args, error=False):
        result = subprocess.run([sys.executable, "-B", str(CLI), *map(str, args)],
                                cwd=self.root, env=self.env, capture_output=True,
                                encoding="utf-8", timeout=30, check=False)
        self.assertNotIn(self.marker, result.stdout + result.stderr)
        self.assertEqual(result.returncode, int(error), result.stderr)
        return json.loads(result.stderr if error else result.stdout)

    def plan(self, kind, name, *args):
        row = self.cli("plan", kind, "--name", name, "--via", "local", "--out", self.project, *args)
        self.assertFalse(row["submitted"])

    def submit(self, name, *, error=False):
        return self.cli("run", self.project, name, "--credits", 1, "--max-credits", 1, error=error)

    def posts(self):
        return [r for r in self.server.requests if r.startswith("POST ")]

    def test_multiple_clients_prevent_both_paid_and_free_submissions(self):
        self.server.client_count = 2
        source = self.root / "private.png"
        source.write_bytes(SAMPLES[".png"])
        self.plan("upload", "ref", "--source", source)
        self.plan("image", "still", "--prompt", "Night scene")
        self.cli("run", self.project, "ref", "--credits", 0, "--max-credits", 0, error=True)
        self.submit("still", error=True)
        self.assertEqual(self.posts(), [])
        takes = self.cli("status", self.project)["takes"]
        self.assertEqual([r["state"] for r in takes], ["planned", "planned"])

    def test_six_operations_and_download_recovery(self):
        self.plan("image", "still", "--prompt", "Sky")
        self.reply("POST /v1/images/generations", {"data": [{"url": "/download/sky.png"}]})
        self.reply("GET /download/sky.png", SAMPLES[".png"])
        original = self.submit("still")["files"][0]
        self.plan("upload", "ref", "--source", original)
        self.reply("POST /v1/upload", {"media_id": "uploaded"})
        ref = self.submit("ref")["media_ids"][0]

        self.plan("video", "flight", "--prompt", "Slow pan", "--start-id", ref)
        self.reply("POST /v1/videos/generations", {"job_id": "job", "status": "processing"}, 202)
        self.assertEqual(self.submit("flight")["state"], "started")
        self.submit("flight", error=True)
        clip = {"media_id": "clip", "url": "/download/flight.mp4"}
        self.reply("GET /v1/videos/generations/job", {"status": "succeeded", "data": [clip]})
        self.reply("GET /download/flight.mp4", {"detail": self.marker}, 503)
        self.cli("resume", self.project, "flight", error=True)
        row = self.cli("show", self.project, "flight")
        self.assertEqual((row["state"], row["files"]), ("ready", []))
        self.submit("flight", error=True)
        self.reply("GET /v1/history", {"history": [{**clip, "prompt": self.marker}]})
        self.reply("GET /download/flight.mp4", SAMPLES[".mp4"])
        recovered = self.cli("resume", self.project, "flight")
        self.assertEqual(Path(recovered["files"][0]).read_bytes(), SAMPLES[".mp4"])

        self.plan("music", "cue", "--prompt", "Dawn")
        self.reply("POST /v1/audio/generations", {"data": [
            {"url": "/download/a.m4a"}, {"url": "/download/b.wav"}]})
        self.reply("GET /download/a.m4a", SAMPLES[".m4a"])
        self.reply("GET /download/b.wav", SAMPLES[".wav"])
        self.assertEqual([Path(p).suffix for p in self.submit("cue")["files"]], [".m4a", ".wav"])

        self.plan("layers", "plates", "--source-id", ref)
        self.reply("POST /v1/images/layers", {"data": [{"url": "/download/layer.png"}]})
        self.reply("GET /download/layer.png", SAMPLES[".png"])
        self.submit("plates")
        self.plan("svg", "title", "--prompt", "A title", "--source-id", ref)
        self.reply("POST /v1/images/svg", {"svg": SAMPLES[".svg"].decode()})
        self.submit("title")
        self.assertEqual(self.posts(), [
            "POST /v1/images/generations", "POST /v1/upload", "POST /v1/videos/generations",
            "POST /v1/audio/generations", "POST /v1/images/layers", "POST /v1/images/svg",
        ])
        self.assertEqual(self.cli("verify", self.project), {"verified": 6, "total_takes": 6, "unfinished": 0})
        self.cli("board", self.project)
        for file in self.project.rglob("*"):
            if file.is_file():
                self.assertNotIn(self.marker.encode(), file.read_bytes())

    def test_ambiguous_retake_preserves_original_and_cannot_resubmit(self):
        source = self.root / "prior.png"
        source.write_bytes(SAMPLES[".png"])
        first = self.cli("import", "image", "--name", "cover", "--out", self.project, source)
        self.plan("image", "cover", "--prompt", "Night", "--retake")
        self.reply("POST /v1/images/generations", {"detail": self.marker}, 500)
        self.submit("cover", error=True)
        self.submit("cover", error=True)
        self.cli("resume", self.project, "cover", error=True)
        one, two = self.cli("status", self.project)["takes"]
        self.assertEqual(one, first)
        self.assertEqual(two["state"], "started")
        self.assertEqual(Path(one["files"][0]).read_bytes(), SAMPLES[".png"])
        self.assertEqual(self.cli("verify", self.project)["verified"], 1)
        self.assertEqual(self.posts(), ["POST /v1/images/generations"])
