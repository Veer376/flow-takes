"""Exercise the real Flow Takes client and Flow Agent server without Google.

Use the Python environment containing the runtime's dependencies. The only
stand-ins are the extension and an HTTP origin serving tiny media fixtures.
The backend and each CLI process are confined to the test's loopback ports.
"""

from __future__ import annotations

import argparse
import base64
import collections
import http.client
import json
import logging
import os
import runpy
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve()
ROOT = SCRIPT.parents[1]
PROJECT = "00000000-0000-4000-8000-000000000001"
HOST = "127.0.0.1"


def restrict_network(*ports):
    """Restrict Python socket calls, including connections made by the backend."""

    def check(event, args):
        if event == "socket.getaddrinfo":
            host, port = args[:2]
        elif event in ("socket.connect", "socket.sendto", "socket.bind"):
            host, port = args[1][:2]
        else:
            return
        if host != HOST or port not in ports:
            raise AssertionError("Blocked a network request outside the test")

    sys.addaudithook(check)


def environment(home):
    """Keep OS essentials and isolate the backend and CLI from real settings."""
    env = {
        k: os.environ[k]
        for k in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PATHEXT")
        if k in os.environ
    }
    return dict(
        env,
        HOME=str(home),
        USERPROFILE=str(home),
        TMPDIR=str(home),
        TEMP=str(home),
        TMP=str(home),
        NO_PROXY="*",
        PATH=os.defpath,
        FLOW_TAKES_HOME=str(home / "flow-takes"),
    )


def run_client():
    # Each invocation gets the real CLI entry point in a new interpreter.
    # Install the network guard before importing any of the client's modules.
    restrict_network(int(sys.argv[2]))
    del sys.argv[:3]
    sys.path.insert(0, str(Path(sys.argv[0]).parent))
    runpy.run_path(sys.argv[0], run_name="__main__")


def png(shade):
    def chunk(key, data):
        return (
            struct.pack(">I", len(data))
            + key
            + data
            + struct.pack(">I", zlib.crc32(key + data))
        )

    header = struct.pack(">IIBBBBB", 16, 16, 8, 6, 0, 0, 0)
    stripe = b"\0" + bytes([shade, 100, 80, 170]) * 16
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(stripe * 16))
        + chunk(b"IEND", b"")
    )


class Media(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        assert not self.headers.get("Authorization"), (
            "The local API key must stay with Flow Agent."
        )
        mime, data = self.server.samples[self.path]
        self.server.downloads.append(self.path)
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class SyntheticExtension:
    """The browser/Google boundary. Reject any unanticipated operation."""

    def __init__(self, media):
        self.media = media
        self.base = f"http://{HOST}:{media.server_port}"
        self.clients = ["qa"]
        self.calls = collections.Counter()
        self.balance = 1000
        self.images = []
        self.links = {}
        self.upload_id = str(uuid.uuid4())
        self.movie_id = str(uuid.uuid4())
        self.song_ids = [str(uuid.uuid4()), str(uuid.uuid4())]
        self.music_denied = False
        self.invalid_layer = False

    def set_orphan_handler(self, callback):
        self.orphan = callback

    async def start(self):
        pass

    async def close(self):
        pass

    async def wait_for_extension(self, **kwargs):
        return True

    async def health_check(self):
        return True

    def is_extension_connected(self):
        return True

    def has_flow_key(self):
        return True

    def active_transport(self):
        return "fixture"

    def connected_client_ids(self):
        return self.clients

    def _select_client_for_cost(self, cost):
        return "qa"

    async def request_media_url(self, mid, **kwargs):
        return self.base + self.links[mid]

    async def api_request(self, path, body, **kwargs):
        from flow_engine.config import ENDPOINTS as ep

        if path == ep["get_credits"]:
            self.calls["balance"] += 1
            return {"status": 200, "data": {"credits": self.balance}}
        if path == f"/v1/projects/{PROJECT}/flowMedia:batchGenerateImages":
            self.calls["image"] += 1
            assert body["clientContext"]["projectId"] == PROJECT
            result = []
            for req in body["requests"]:
                assert req["imageModelName"] == "BELUGA"
                assert req["imageAspectRatio"] == "IMAGE_ASPECT_RATIO_SQUARE"
                if self.calls["image"] == 1:
                    assert req["imageInputs"][0]["name"] == self.upload_id
                mid = str(uuid.uuid4())
                self.images.append(mid)
                src = f"/still{len(self.images)}"
                self.media.samples[src] = ("image/png", png(len(self.images)))
                result.append(
                    {
                        "name": mid,
                        "image": {"generatedImage": {"fifeUrl": self.base + src}},
                    }
                )
            return {"status": 200, "data": {"media": result}}
        if path in (ep["generate_fl"], ep["generate_t2v"]):
            self.calls["video"] += 1
            assert body["clientContext"]["projectId"] == PROJECT
            [req] = body["requests"]
            assert req["aspectRatio"] == "VIDEO_ASPECT_RATIO_LANDSCAPE"
            if path == ep["generate_fl"]:
                assert req["startImage"]["mediaId"] == self.images[0]
                assert req["endImage"]["mediaId"] == self.images[1]
                assert req["videoModelKey"].endswith("_i2v_fl_10s")
            else:
                assert req["videoModelKey"].endswith("_t2v_10s")
            self.movie_id = str(uuid.uuid4())
            self.links[self.movie_id] = "/clip"
            return {"status": 200, "data": {"media": [{"name": self.movie_id}]}}
        if path == ep["poll_status"]:
            self.calls["video_poll"] += 1
            assert body["media"] == [{"name": self.movie_id, "projectId": PROJECT}]
            status = {"mediaGenerationStatus": "MEDIA_GENERATION_STATUS_SUCCESSFUL"}
            return {
                "status": 200,
                "data": {"media": [{"mediaMetadata": {"mediaStatus": status}}]},
            }
        if path == ep["flowmusic_conversation"]:
            self.calls["music"] += 1
            assert body["model_name"] == "producer:standard"
            if self.music_denied:
                return {"status": 403, "data": {"error": "denied"}}
            return {"status": 201, "data": {"job_id": "dummy-job"}}
        if path == ep["flowmusic_stream"].format(job_id="dummy-job"):
            self.calls["music_stream"] += 1
            return {"status": 200, "data": {"clip_ids": self.song_ids}}
        if path == ep["flowmusic_clips"]:
            self.calls["music_clips"] += 1
            assert body["clip_ids"] == self.song_ids
            return {
                "status": 200,
                "data": {
                    "clips": {
                        mid: {"audio_url": self.base + "/song" + str(i)}
                        for i, mid in enumerate(self.song_ids)
                    }
                },
            }
        self.calls["unexpected"] += 1
        raise AssertionError("Unexpected synthetic API request")

    async def flow_rpc(self, rpc, args, **kwargs):
        from flow_engine.generators.i2v import UPLOAD_IMAGE_RPC
        from flow_engine.generators.layers import DECOMPOSE_RPC
        from flow_engine.generators.svg import GENERATE_SVG_RPC, LIST_APPLETS_RPC
        from flow_server.media_history import MEDIA_LOOKUP_RPC

        if rpc == UPLOAD_IMAGE_RPC:
            self.calls["upload"] += 1
            assert args[0][5] == PROJECT and args[2] == "image/png"
            assert base64.b64decode(args[1]) == png(245)
            return {"data": [[self.upload_id]]}
        if rpc == MEDIA_LOOKUP_RPC:
            assert args[0] in self.images + [self.upload_id]
            return {"data": [args[0]]}
        if rpc == DECOMPOSE_RPC:
            self.calls["layers"] += 1
            assert args[0] in self.images and args[2][5] == PROJECT
            result = []
            for i in range(3):
                mid = str(uuid.uuid4())
                src = f"/layer{i}"
                self.links[mid] = src
                self.media.samples[src] = (
                    "image/png",
                    png(71 if self.invalid_layer else 71 + i),
                )
                result.append(
                    [mid, None, None, None, None, None, [None, None, [16, 16]]]
                )
            return {"data": [result]}
        if rpc == LIST_APPLETS_RPC:
            return {"data": [[["test-tool", None, "fixture", None, None, "1"]]]}
        if rpc == GENERATE_SVG_RPC:
            self.calls["svg"] += 1
            assert args[5][5] == PROJECT and args[-1][0][0] == self.images[0]
            svg = (
                '<svg width="16" height="16"><style>'
                "@import url('https://fonts.googleapis.com/css2?family=Outfit:wght@700');"
                '.title{font-weight:700}</style><image href="Backdrop" width="16" height="16"/>'
                '<text class="title">Moon</text></svg>'
            )
            plates = [["Backdrop", "image/png", self.base + "/still1", self.images[0]]]
            return {
                "data": [svg, plates, None, None, None, None, None, str(uuid.uuid4())]
            }
        self.calls["unexpected"] += 1
        raise AssertionError("Unexpected synthetic RPC")


def exercise(cli_path, home, port, secret, ext):
    origin = f"http://{HOST}:{port}"
    project = home / "QA Studio"
    original = home / "reference.png"
    original.write_bytes(png(245))
    proc_env = dict(environment(home), FLOW_TAKES_KEY=secret, FLOW_TAKES_URL=origin)
    count = 0

    def cli(*words, fail=False, wrong_key=False):
        nonlocal count
        count += 1
        command = [
            sys.executable,
            "-I",
            "-B",
            str(SCRIPT),
            "_client",
            str(port),
            str(cli_path),
            *map(str, words),
        ]
        env = (
            {**proc_env, "FLOW_TAKES_KEY": "synthetic-wrong"} if wrong_key else proc_env
        )
        response = subprocess.run(
            command, cwd=home, env=env, text=True, capture_output=True, timeout=25
        )
        assert secret not in response.stdout + response.stderr, (
            "The API key reached CLI output"
        )
        assert response.returncode == int(fail), (
            words[0:2],
            response.returncode,
            response.stdout,
            response.stderr,
        )
        return json.loads(response.stderr if fail else response.stdout)

    def create(kind, name, *extra, out=project, fail=False, credits=1):
        result = cli(
            "create",
            kind,
            "--out",
            out,
            "--name",
            name,
            "--credits",
            credits,
            "--max-credits",
            credits,
            *extra,
            fail=fail,
        )
        if not fail:
            assert result["state"] == "saved" and result["via"] == "local", result
            assert result["kind"] == kind and all(
                Path(p).is_file() for p in result["files"]
            ), result
            print(
                f"  {kind:8} {name:10} #{result['rev']}  {len(result['files'])} file(s)",
                flush=True,
            )
        return result

    status = cli("status")
    assert status["ready"] and status["client_count"] == 1 and status["credits"] == 1000
    assert "401" in cli("status", wrong_key=True, fail=True)["error"]
    assert "401" in cli("history", wrong_key=True, fail=True)["error"]
    print("PASS authenticated status and denied synthetic bad keys", flush=True)
    denied = home / "denied"
    ext.balance = 0
    assert (
        "credit"
        in create("image", "low", "--prompt", "ignored", out=denied, fail=True)[
            "error"
        ].lower()
    )
    ext.balance = 1000
    ext.clients = ["qa", "other"]
    assert (
        "one"
        in create("image", "multiple", "--prompt", "ignored", out=denied, fail=True)[
            "error"
        ].lower()
    )
    ext.clients = ["qa"]
    cli(
        "create",
        "image",
        "--out",
        denied,
        "--name",
        "cap",
        "--prompt",
        "ignored",
        "--credits",
        "2",
        "--max-credits",
        "1",
        fail=True,
    )
    assert ext.calls["image"] == 0, "Unapproved submission reached provider"
    print(
        "PASS quote cap, insufficient credits and multiple clients blocked before generation",
        flush=True,
    )

    upload = create("upload", "reference", "--source", original, credits=0)
    assert upload["media_ids"] == [ext.upload_id]
    still = create(
        "image",
        "art",
        "--prompt",
        "a painting",
        "--count",
        "2",
        "--seed",
        "42",
        "--ref-id",
        ext.upload_id,
        credits=2,
    )
    assert still["media_ids"] == ext.images and len(still["files"]) == 2
    assert [Path(f).read_bytes() for f in still["files"]] == [png(1), png(2)]
    clip = create(
        "video",
        "flight",
        "--prompt",
        "glide",
        "--start-id",
        ext.images[0],
        "--end-id",
        ext.images[1],
        "--model",
        "omni_flash",
        credits=30,
    )
    assert Path(clip["files"][0]).read_bytes() == ext.media.samples["/clip"][1]
    # Read back the durable video job on the real server.
    client = http.client.HTTPConnection(HOST, port, timeout=5)
    try:
        client.request(
            "GET",
            "/v1/videos/generations/" + clip["job_id"],
            headers={"Authorization": "Bearer " + secret},
        )
        job = json.load(client.getresponse())
    finally:
        client.close()
    assert job["status"] == "succeeded" and job["data"][0]["media_id"] == ext.movie_id
    next_clip = create(
        "video", "flight", "--prompt", "glide again", "--retake", credits=30
    )
    assert next_clip["rev"] == 2 and Path(clip["files"][0]).is_file()
    score = create("music", "score", "--prompt", "test fixture")
    assert score["media_ids"] == ext.song_ids and len(score["files"]) == 2
    assert [Path(p).read_bytes() for p in score["files"]] == [
        ext.media.samples[f"/song{i}"][1] for i in range(2)
    ]
    layers = create("layers", "planes", "--source-id", ext.images[0])
    assert [Path(p).read_bytes() for p in layers["files"]] == [
        png(71 + i) for i in range(3)
    ]
    poster = create(
        "svg", "poster", "--prompt", "an editable title", "--source-id", ext.images[0]
    )
    svg = Path(poster["files"][0]).read_text()
    assert (
        poster.get("hybrid")
        and ">Moon</text>" in svg
        and "data:image/png;base64," in svg
        and "@import" not in svg
    )
    music_history = cli("history", "--type", "music")["items"]
    assert {entry["media_id"] for entry in music_history} == set(ext.song_ids), (
        "Music history omitted an audio file"
    )
    assert len(cli("history", "--type", "svg")["items"]) == 1
    board = Path(cli("board", project)["board"]).read_text()
    assert all(
        tag in board for tag in ("<video", "<img", "<audio", "Compare with take 01")
    )
    assert origin not in board and "localhost" not in board and secret not in board
    report = cli("verify", project)
    assert report == {"verified": 10, "total_takes": 7, "unfinished": 0}, report
    print(
        "PASS six operations, batch, retake, video status, music and SVG history, board and verified receipts",
        flush=True,
    )

    # Make the synthetic provider return duplicated planes. Repair only its
    # temporary export files. Resume must retrieve them, never re-submit.
    ext.invalid_layer = True
    bad = create(
        "layers", "repair", "--source-id", ext.images[1], out=denied, fail=True
    )
    assert "Duplicate layers" in bad["error"], bad
    assert cli("show", denied, "repair")["state"] == "ready"
    copies = sorted(
        (home / "output").glob(f"flowagent_layer_*_{ext.images[1][:8]}_*.png")
    )
    assert len(copies) == 3
    for i, path in enumerate(copies):
        path.write_bytes(png(91 + i))
    repaired = cli("resume", denied, "repair")
    assert [Path(p).read_bytes() for p in repaired["files"]] == [
        png(91 + i) for i in range(3)
    ]
    assert ext.calls["layers"] == 2
    ext.music_denied = True
    create("music", "refused", "--prompt", "refused fixture", out=denied, fail=True)
    cli("run", denied, "refused", "--credits", "1", "--max-credits", "1", fail=True)
    assert ext.calls["music"] == 2 and ext.calls["music_stream"] == 1
    assert not ext.calls["unexpected"], ext.calls
    print(
        "PASS layer recovery without regeneration and rejected music request without fallback",
        flush=True,
    )
    assert all(
        secret.encode() not in p.read_bytes() for p in project.rglob("*") if p.is_file()
    )
    print(
        f"PASS {count} CLI commands, {report['verified']} files, {report['total_takes']} takes, {len(ext.media.downloads)} downloads"
    )


def run(args, home):
    samples = runpy.run_path(str(args.repo / "tests" / "test_exports.py"))["SAMPLES"]
    secret = uuid.uuid4().hex
    clean = environment(home)
    os.environ.clear()
    os.environ.update(
        clean,
        DEFAULT_PROJECT=PROJECT,
        SERVER_API_KEY=secret,
        FLOW_OUTPUT_DIR=str(home / "output"),
        FLOW_HISTORY_FILE=str(home / "output/history.json"),
        POLL_TIMEOUT="5",
        POLL_INTERVAL="1",
    )

    # Reserve the actual sockets for the entire test. Both ports are selected
    # by the OS, including when two independent checks run simultaneously.
    with socket.socket() as sock, ThreadingHTTPServer((HOST, 0), Media) as media:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
        restrict_network(port, media.server_port)
        origin = f"http://{HOST}:{port}"
        os.environ["PUBLIC_BASE_URL"] = origin
        logging.disable(
            logging.ERROR
        )  # The refusal test deliberately produces an HTTP 403.
        sys.path.insert(0, str(args.backend))

        import uvicorn
        from flow_server import state
        from flow_server.app import app
        from flow_server.config import OUTPUT_DIR, PUBLIC_BASE_URL

        assert Path(state.__file__).resolve().is_relative_to(args.backend)
        assert (
            Path(OUTPUT_DIR).resolve() == home / "output" and PUBLIC_BASE_URL == origin
        )
        media.samples = {
            "/clip": ("video/mp4", samples[".mp4"]),
            "/song0": ("audio/mp4", samples[".m4a"]),
            "/song1": ("audio/wav", samples[".wav"]),
        }
        media.downloads = []
        ext = SyntheticExtension(media)
        state.ExtensionBridge = lambda: ext
        config = uvicorn.Config(
            app,
            host=HOST,
            port=port,
            access_log=False,
            log_level="warning",
            lifespan="on",
            proxy_headers=False,
            loop="asyncio",
            ws="none",
        )
        server = uvicorn.Server(config)
        worker = threading.Thread(target=media.serve_forever, args=(0.04,), daemon=True)
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        worker.start()
        thread.start()
        try:
            start = time.monotonic()
            while (
                thread.is_alive()
                and not server.started
                and time.monotonic() - start < 10
            ):
                time.sleep(0.01)
            assert server.started, "Flow Agent did not start"
            exercise(args.cli, home, port, secret, ext)
        finally:
            server.should_exit = True
            thread.join(timeout=6)
            media.shutdown()
            worker.join(timeout=6)
            assert not thread.is_alive() and not worker.is_alive()


def main():
    if not __debug__:
        raise SystemExit("Run without -O to keep assertions enabled.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--backend",
        type=Path,
        required=True,
        help="Runtime folder containing flow_server and flow_engine",
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=ROOT,
        help="Flow Takes checkout with test fixtures (auto-detected)",
    )
    parser.add_argument(
        "--cli",
        type=Path,
        help="Path to an extracted or installed takes.py (defaults to this checkout)",
    )
    args = parser.parse_args()
    args.backend = args.backend.resolve()
    args.repo = args.repo.resolve()
    args.cli = (args.cli or args.repo / "skills/flow-takes/scripts/takes.py").resolve()
    if not (args.repo / "tests/test_exports.py").is_file():
        parser.error(
            "--repo must name the Flow Takes checkout containing tests/test_exports.py"
        )
    if not (args.backend / "flow_server/app.py").is_file():
        parser.error(
            "--backend must name the Flow Agent package root containing flow_server/app.py"
        )
    if not args.cli.is_file():
        parser.error("--cli must point to a takes.py script")
    if any(
        (args.backend / name).exists() for name in (".env", "config.env", "media-id.js")
    ):
        parser.error(
            "Use a clean runtime without local configuration or legacy media history."
        )

    sys.dont_write_bytecode = True
    previous = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="flow-contract-") as folder:
        home = Path(folder).resolve()
        try:
            os.chdir(home)
            run(args, home)
        finally:
            os.chdir(previous)


if __name__ == "__main__":
    if sys.argv[1:2] == ["_client"]:
        run_client()
    else:
        main()
