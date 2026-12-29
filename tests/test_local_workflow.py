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
        payload = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        request = f"{self.command} {self.path}"
        self.server.requests.append(request)
        if self.command == "POST":
            self.server.submissions.append((self.headers.get("Idempotency-Key"), json.loads(payload)))
        if self.server.replies[request]:
            status, data = self.server.replies[request].popleft()
        elif request == "GET /health":
            status, data = 200, {"extension_connected": True, "has_flow_key": True}
        elif request == "GET /v1/credits":
            status, data = 200, {"total_credits": 100, "client_count": self.server.client_count}
        else:
            status, data = 404, {"error": "unexpected request"}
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
        self.server.submissions = []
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

    def invoke(self, *args):
        result = subprocess.run([sys.executable, "-B", str(CLI), *map(str, args)],
                                cwd=self.root, env=self.env, capture_output=True,
                                encoding="utf-8", timeout=30, check=False)
        self.assertNotIn(self.marker, result.stdout + result.stderr)
        return result

    def cli(self, *args, error=False):
        result = self.invoke(*args)
        self.assertEqual(result.returncode, int(error), result.stderr)
        return json.loads(result.stderr if error else result.stdout)

    def plan(self, kind, name, *args):
        row = self.cli("plan", kind, "--name", name, "--out", self.project, *args)
        self.assertEqual(row["via"], "local")
        self.assertFalse(row["submitted"])

    def submit(self, name, *, error=False):
        return self.cli("run", self.project, name, "--credits", 1, "--max-credits", 1, error=error)

    def posts(self):
        return [r for r in self.server.requests if r.startswith("POST ")]

    def create(self, kind, name, *args, error=False):
        return self.cli("create", kind, "--name", name, "--out", self.project, *args, error=error)

    def test_create_quotes_the_whole_batch_and_preserves_every_returned_file(self):
        route = "POST /v1/images/generations"
        self.reply(route, {"data": [{"media_id": "fox", "url": "/download/fox.png"},
                                    {"media_id": "moon", "url": "/download/moon.jpg"}]})
        self.reply("GET /download/fox.png", SAMPLES[".png"])
        self.reply("GET /download/moon.jpg", SAMPLES[".jpg"])
        # The estimate is for both images. Multiplying it by two would exceed the balance.
        take = self.create("image", "scene", "--prompt", "Fox & moon", "--count", 2,
                           "--credits", 60, "--max-credits", 65)
        self.assertEqual(self.posts(), [route])
        [(key, body)] = self.server.submissions
        self.assertTrue(key)
        self.assertEqual(body, {"prompt": "Fox & moon", "n": 2, "model": "beluga", "size": "1024x1024"})
        self.assertEqual((take["via"], take["state"], take["outputs"]), ("local", "saved", 2))
        self.assertEqual((take["credits"], take["max_credits"]), (60, 65))
        self.assertEqual(take["media_ids"], ["fox", "moon"])
        self.assertEqual([Path(p).read_bytes() for p in take["files"]], [SAMPLES[".png"], SAMPLES[".jpg"]])

        # A short response is a completed take, never an instruction to buy the missing output.
        self.reply(route, {"data": [{"url": "/download/night.webp"}]})
        self.reply("GET /download/night.webp", SAMPLES[".webp"])
        next_take = self.create("image", "scene", "--prompt", "Midnight", "-n", 2, "--retake",
                                "--credits", 60, "--max-credits", 65)
        self.assertEqual((next_take["rev"], next_take["outputs"], len(next_take["files"])), (2, 1, 1))
        self.assertEqual(self.posts(), [route, route])
        new_key, body = self.server.submissions[-1]
        self.assertTrue(new_key)
        self.assertNotEqual(new_key, key)
        self.assertEqual(body["n"], 2)
        self.assertEqual(self.cli("verify", self.project), {"verified": 3, "total_takes": 2, "unfinished": 0})

    def test_create_rejects_incomplete_or_conflicting_approval_before_planning(self):
        for flags in ((), ("--credits", 0), ("--max-credits", 10),
                      ("--credits", -1, "--max-credits", 1), ("--credits", 8, "--max-credits", 7),
                      ("--allow-unquoted", "--credits", 0), ("--allow-unquoted", "--max-credits", 0)):
            with self.subTest(flags=flags):
                self.create("image", "sky", "--prompt", "Sky", "--count", 2, *flags, error=True)
                self.assertFalse(self.project.exists())
                self.assertEqual(self.server.requests, [])

    def test_unquoted_approval_requires_the_full_flag_on_create_and_run(self):
        self.plan("image", "sky", "--prompt", "Sky")
        for args in (("create", "image", "--out", self.project, "--name", "moon", "--prompt", "Moon"),
                     ("run", self.project, "sky")):
            with self.subTest(command=args[0]):
                result = self.invoke(*args, "--allow")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("--allow", result.stderr)
        self.assertEqual(self.server.requests, [])
        [take] = self.cli("status", self.project)["takes"]
        self.assertEqual((take["name"], take["state"]), ("sky", "planned"))

    def test_zero_estimate_cannot_authorize_video(self):
        self.create("video", "leap", "--prompt", "Jump", "--credits", 0, "--max-credits", 0, error=True)
        self.assertEqual(self.cli("show", self.project, "leap")["state"], "planned")
        self.assertEqual(self.posts(), [])

    def test_create_rejects_invalid_counts_before_upload_or_reserving_a_take(self):
        source = self.root / "start.png"
        source.write_bytes(SAMPLES[".png"])
        for kind, count in (("image", 0), ("image", 21), ("video", 21), ("music", 5)):
            with self.subTest(kind=kind, count=count):
                refs = ("--ref", source, "--ref-id", "sky") if kind != "music" else ()
                result = self.create(kind, "test", "--prompt", "Dawn", "--count", count,
                                     "--credits", 1, "--max-credits", 1, *refs, error=True)
                self.assertIn("count", result["error"])
        self.assertEqual(self.cli("status", self.project)["takes"], [])
        self.assertEqual(self.server.requests, [])

    def test_create_checks_balance_before_staging_any_reference(self):
        source = self.root / "private.png"
        source.write_bytes(SAMPLES[".png"])
        for name, balance in (("short", 59), ("unknown", None)):
            with self.subTest(name=name):
                self.reply("GET /v1/credits", {"total_credits": balance, "client_count": 1})
                result = self.create("video", name, "--prompt", "Dawn", "--ref", source,
                                     "--credits", 60, "--max-credits", 70, error=True)
                self.assertIn("credits", result["error"])
                self.assertEqual(self.cli("show", self.project, name)["state"], "planned")
        self.assertEqual(self.server.requests, ["GET /health", "GET /v1/credits"] * 2)

    def test_unquoted_approval_is_for_one_request_and_resume_only_polls(self):
        route = "POST /v1/videos/generations"
        self.reply(route, {"job_id": "leap", "status": "processing"}, 202)
        args = ("--prompt", "Leap", "--start-id", "fox", "--wait", 0)
        take = self.create("video", "leap", *args, "--allow-unquoted")
        self.assertEqual((take["state"], take["job_id"]), ("started", "leap"))
        self.assertTrue(take["unquoted"])
        self.assertIsNone(take["credits"])
        self.assertIsNone(take["max_credits"])
        self.create("video", "leap", *args, "--allow-unquoted", "--retake", error=True)
        self.cli("run", self.project, "leap", "--allow-unquoted", error=True)
        self.reply("GET /v1/videos/generations/leap", {"status": "succeeded", "data": [
            {"url": "/download/leap.mp4"}]})
        self.reply("GET /download/leap.mp4", SAMPLES[".mp4"])
        saved = self.cli("resume", self.project, "leap")
        self.assertTrue(saved["unquoted"])
        self.assertEqual(Path(saved["files"][0]).read_bytes(), SAMPLES[".mp4"])
        self.create("video", "leap", *args, "--retake", error=True)
        self.assertEqual(self.cli("status", self.project)["takes"], [saved])
        self.assertEqual(self.server.requests, ["GET /health", "GET /v1/credits", route,
                                               "GET /v1/videos/generations/leap", "GET /download/leap.mp4"])

    def test_recover_every_returned_output_even_when_more_than_requested(self):
        route = "POST /v1/images/generations"
        self.reply(route, {"data": [{"url": "/download/a.png"}, {"media_id": "second"}]})
        self.reply("GET /download/a.png", SAMPLES[".png"])
        self.reply("GET /v1/history", {"history": []})
        # The service returned two results for a single request. Only the first file is available.
        self.create("image", "sky", "--prompt", "Sky", "--count", 1,
                    "--credits", 2, "--max-credits", 2, error=True)
        self.assertEqual(self.server.submissions[0][1]["n"], 1)
        ready = self.cli("show", self.project, "sky")
        self.assertEqual((ready["state"], ready["outputs"], ready["files"]), ("ready", 2, []))
        single = self.root / "single.png"
        single.write_bytes(SAMPLES[".png"])
        self.cli("save", self.project, "sky", single, error=True)
        self.submit("sky", error=True)
        self.assertFalse((self.project / "sky" / "take-01").exists())
        self.reply("GET /download/a.png", SAMPLES[".png"])
        self.reply("GET /v1/history", {"history": [
            {"media_id": "unrelated", "url": "/download/other.png"},
            {"media_id": "second", "url": "/download/b.jpg", "prompt": self.marker}]})
        self.reply("GET /download/b.jpg", SAMPLES[".jpg"])
        saved = self.cli("resume", self.project, "sky")
        self.assertEqual([Path(p).read_bytes() for p in saved["files"]], [SAMPLES[".png"], SAMPLES[".jpg"]])
        self.assertEqual(self.posts(), [route])
        self.assertEqual(self.server.requests[-3:], ["GET /download/a.png", "GET /v1/history", "GET /download/b.jpg"])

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
        # No server receipt confirms a higher count, so manual recovery keeps the original limit.
        other = self.root / "extra.jpg"
        other.write_bytes(SAMPLES[".jpg"])
        self.cli("save", self.project, "cover", source, other, error=True)
        one, two = self.cli("status", self.project)["takes"]
        self.assertEqual(one, first)
        self.assertEqual(two["state"], "started")
        self.assertEqual(Path(one["files"][0]).read_bytes(), SAMPLES[".png"])
        self.assertEqual(self.cli("verify", self.project)["verified"], 1)
        self.assertEqual(self.posts(), ["POST /v1/images/generations"])
