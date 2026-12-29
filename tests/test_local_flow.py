"""Offline HTTP contract tests. The socket factory never touches a network."""

import base64
import json
import os
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "flow-takes" / "scripts"))
from exports import inspect_media
from local_flow import LocalFlow

PNG = b"\x89PNG\r\n\x1a\nfixture"
VIDEO = b"\0\0\0\x18ftypisomfixture"
ITEM = {"url": "http://localhost:8001/download/file.png", "media_id": "abc"}
TOKEN = "fixture-local-token"


class Wire:
    """Let http.client serialize and parse the actual HTTP, in memory."""

    def __init__(self):
        self.requests = []
        self.replies = []

    def reply(self, body, status=200, length=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        length = len(data) if length is None else length
        headers = (f"HTTP/1.1 {status} Response\r\nContent-Length: {length}\r\n"
                   "Location: https://outside.invalid/redirect\r\nConnection: close\r\n\r\n")
        self.replies.append(headers.encode() + data)

    def connect(self, addr, *args, **kwargs):
        self.address = addr
        self.sent = bytearray()
        return self

    def setsockopt(self, *args):
        pass

    def sendall(self, data):
        self.sent.extend(data)

    def makefile(self, mode):
        start, _, body = self.sent.partition(b"\r\n\r\n")
        line, *fields = start.decode().split("\r\n")
        headers = dict(pair.split(": ", 1) for pair in fields)
        self.requests.append((self.address, line, headers, json.loads(body) if body else {}))
        return BytesIO(self.replies.pop(0))

    def close(self):
        pass


class LocalFlowTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"HTTP_PROXY": "http://proxy.invalid"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.wire = Wire()
        sockets = patch("socket.create_connection", side_effect=self.wire.connect)
        sockets.start()
        self.addCleanup(sockets.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        os.environ["FLOW_TAKES_HOME"] = str(Path(tmp.name) / "managed")
        self.image = Path(tmp.name, "reference.png")
        self.image.write_bytes(PNG)
        self.video = Path(tmp.name, "edit.mp4")
        self.video.write_bytes(VIDEO)
        self.dest = Path(tmp.name, "incoming")
        self.client = LocalFlow()

    def send(self, kind, *, inputs=None, options=None):
        prompt = "" if kind in ("layers", "upload") else "Evening sky"
        return self.client.submit({"kind": kind, "prompt": prompt, "inputs": inputs or {},
                                   "options": options or {}}, "take-1")

    def test_status_is_read_only_and_keeps_zero_balance(self):
        self.wire.reply({"extension_connected": True, "has_flow_key": True, "auth_errors": TOKEN})
        self.wire.reply({"total_credits": 0, "clients": [{"client_id": TOKEN}]})
        self.assertEqual(self.client.status(), {
            "extension_connected": True, "has_flow_key": True, "credits": 0, "ready": True, "client_count": 1,
        })
        self.assertEqual([r[1] for r in self.wire.requests],
                         ["GET /health HTTP/1.1", "GET /v1/credits HTTP/1.1"])
        self.assertEqual(self.wire.requests[0][0], ("127.0.0.1", 8001))
        self.assertNotIn("Authorization", self.wire.requests[0][2])

    def test_client_count_and_balance_are_distinct(self):
        for client, total, expected in (
            ({"ok": True, "credits": 30}, 30, 30),
            ({"ok": True, "credits": 0}, 0, 0),
            ({"ok": False, "credits": None, "error": TOKEN}, None, None),
            ({"ok": False, "credits": 30}, 30, None),
            ({"ok": True, "credits": 2}, 30, None),
            ({"ok": True, "credits": False}, 0, None),
        ):
            with self.subTest(client=client):
                self.wire.reply({"status": "healthy", "extension_connected": True, "has_flow_key": True})
                self.wire.reply({"client_count": 1, "clients": [client], "total_credits": total})
                report = self.client.status()
                self.assertTrue(report["ready"])
                self.assertEqual(report["credits"], expected)
                self.assertNotIn(TOKEN, str(report))

    def test_no_ambiguous_destinations(self):
        for counts in ({"client_count": 2}, {"clients": [{}, {}]}, {"clients": [None]}, {},
                       {"client_count": 1, "clients": [{}, {}]}, {"client_count": True}):
            self.wire.reply({"extension_connected": True, "has_flow_key": True})
            self.wire.reply({"total_credits": 250, **counts})
            self.assertFalse(self.client.status()["ready"])

    def test_no_refresh_when_sign_in_missing(self):
        self.wire.reply({"extension_connected": True, "has_flow_key": False})
        self.assertFalse(self.client.status()["ready"])
        self.assertEqual(len(self.wire.requests), 1)

    def test_stale_readiness_flags_cannot_override_unhealthy_server(self):
        self.wire.reply({"status": "unauthorized_or_disconnected",
                         "extension_connected": True, "has_flow_key": True})
        self.assertFalse(self.client.status()["ready"])
        self.assertEqual(len(self.wire.requests), 1)

    def test_unavailable_credits_are_unknown(self):
        self.wire.reply({"extension_connected": True, "has_flow_key": True})
        self.wire.reply({"detail": TOKEN}, 503)
        self.assertIsNone(self.client.status()["credits"])

    def test_unverified_listener_never_receives_managed_key_prompt_or_media(self):
        self.wire.reply({"status": "healthy"})
        with patch("runtime.managed_connection", return_value=("http://127.0.0.1:17982", TOKEN)):
            self.client = LocalFlow()
            with self.assertRaisesRegex(RuntimeError, "Cannot verify"):
                self.send("image", inputs={"refs": [str(self.image)]})
        self.assertEqual(len(self.wire.requests), 1)
        addr, line, headers, body = self.wire.requests[0]
        self.assertEqual(addr, ("127.0.0.1", 17982))
        self.assertEqual(line, "GET /health HTTP/1.1")
        self.assertRegex(headers["X-Flow-Challenge"], r"^[a-f0-9]{64}$")
        self.assertNotIn("Authorization", headers)
        self.assertNotIn(TOKEN, str(headers))
        self.assertEqual(body, {})

    def test_credit_check_binds_all_uploads_and_generation_to_that_profile(self):
        self.wire.reply({"extension_connected": True, "has_flow_key": True})
        self.wire.reply({"clients": [{"client_id": "profile-a", "ok": True, "credits": 40}]})
        self.assertTrue(self.client.status()["ready"])
        self.wire.reply({"media_id": "my-upload"})
        self.wire.reply({"job_id": "job-1", "status": "processing"})
        self.send("video", inputs={"refs": [str(self.image)]})
        self.assertEqual([r[2].get("X-Client-Id") for r in self.wire.requests],
                         [None, None, "profile-a", "profile-a"])

    def test_loopback_origins_only(self):
        for origin in ("https://example.org", "ftp://127.0.0.1", "http://localhost:0",
                       "http://127.0.0.1:65536", "http://localhost.evil.invalid",
                       "http://localhost@evil.invalid", "http://evil.invalid@localhost",
                       "http://127.0.0.1?key=" + TOKEN, "http://localhost/extra",
                       "http://127.0.0.1\n", "http://[::2]", "http://0.0.0.0:8001"):
            with self.subTest(origin=origin), patch.dict(os.environ, FLOW_TAKES_URL=origin):
                with self.assertRaises(ValueError) as caught:
                    LocalFlow()
                self.assertNotIn(TOKEN, str(caught.exception))
        self.assertEqual(self.wire.requests, [])

    def test_configured_host_and_bearer(self):
        os.environ.update(FLOW_TAKES_URL="http://[::1]:1234/", FLOW_TAKES_KEY=TOKEN)
        self.wire.reply(PNG)
        LocalFlow().download({"url": "http://[::1]:1234/download/result.png"}, self.dest)
        self.assertEqual(self.dest.read_bytes(), PNG)
        addr, request, headers, _ = self.wire.requests[0]
        self.assertEqual((addr, request), (("::1", 1234), "GET /download/result.png HTTP/1.1"))
        self.assertEqual(headers["Authorization"], "Bearer " + TOKEN)
        os.environ["FLOW_TAKES_KEY"] = TOKEN + "\r\nHeader: value"
        with self.assertRaises(ValueError) as caught:
            LocalFlow()
        self.assertNotIn(TOKEN, str(caught.exception))

    def test_history_limits_and_redacts(self):
        self.wire.reply({"history": [
            {"media_id": "old", "timestamp": 9},
            {**ITEM, "type": "image", "timestamp": 14, "prompt": TOKEN, "local_path": TOKEN},
            {"media_id": "https://example.invalid/" + TOKEN, "timestamp": 10, "type": "music"},
        ]})
        self.assertEqual(self.client.history(2), [
            {"media_id": "abc", "type": "image", "timestamp": 14},
            {"media_id": None, "type": "music", "timestamp": 10},
        ])

    def test_history_uses_mime_and_filters_before_limiting(self):
        entries = [
            {"media_id": "theme", "timestamp": 8, "type": "image", "mime_type": "audio/mp4", "prompt": TOKEN},
            {"media_id": "title", "timestamp": 9, "type": "image", "mime_type": "image/svg+xml"},
            {"media_id": "cover", "timestamp": 10, "type": "image"},
        ]
        for kind, expected, media_id in (("music", "audio", "theme"), ("svg", "svg", "title"),
                                         ("image", "image", "cover")):
            self.wire.reply({"history": entries})
            [record] = self.client.history(1, kind)
            self.assertEqual((record["type"], record["media_id"]), (expected, media_id))
            self.assertNotIn(TOKEN, str(record))

    def test_history_recovery_only_downloads_exact_managed_match(self):
        self.wire.reply({"history": [
            {"media_id": "abc", "url": "https://cdn.invalid/download/file.png?secret=hidden"},
            {"media_id": "ab", "url": "/download/other.png"}, ITEM,
        ]})
        self.wire.reply(PNG)
        self.client.recover("abc", self.dest)
        self.assertEqual(self.dest.read_bytes(), PNG)
        self.assertEqual([r[1] for r in self.wire.requests],
                         ["GET /v1/history HTTP/1.1", "GET /download/file.png HTTP/1.1"])
        self.wire.reply({"history": [ITEM]})
        with self.assertRaises(RuntimeError):
            self.client.recover("ab", self.dest)

    def test_original_model_defaults_and_aliases(self):
        for kind, options, expected in (
            ("image", {}, {"model": "beluga", "size": "1024x1024"}),
            ("image", {"model": "nb3", "count": 3}, {"model": "beluga", "size": "1024x1024"}),
            ("image", {"model": "lite"}, {"model": "harbor_seal", "size": "1024x1024"}),
            ("video", {}, {"aspect": "landscape", "duration": 10}),
            ("video", {"model": "omni", "count": 2}, {"aspect": "landscape", "duration": 10}),
            ("video", {"model": "veo"}, {"aspect": "landscape", "duration": 10, "video_model": "veo_2"}),
            ("music", {}, {"model": "producer:standard"}),
            ("music", {"model": "standard", "count": 4}, {"model": "producer:standard"}),
            ("music", {"model": "producer:pro"}, {"model": "producer:pro"}),
        ):
            with self.subTest(kind=kind, options=options):
                self.wire.reply({"data": [ITEM]})
                self.send(kind, options=options)
                self.assertEqual(self.wire.requests[-1][3], {
                    "prompt": "Evening sky", "n": options.get("count", 1), **expected,
                })

    def test_bad_counts_never_upload_or_submit(self):
        for kind, options in (
            ("image", {"count": 0}), ("image", {"count": True}), ("video", {"count": 21}),
            ("video", {"count": 2, "edit_id": "clip"}), ("music", {"count": 5}),
            ("layers", {"count": 1, "source_id": "scene"}), ("svg", {"count": 1}),
        ):
            with self.subTest(kind=kind, options=options), self.assertRaises(ValueError):
                self.send(kind, options=options)
        self.assertEqual(self.wire.requests, [])

    def test_omni_frame_pair_and_reference_batch(self):
        self.wire.reply({"job_id": "video_1", "status": "processing"}, 202)
        self.send("video", options={"start_id": "a", "end_id": "b", "model": "omni_flash", "duration": 8})
        self.assertEqual(self.wire.requests[-1][3], {
            "prompt": "Evening sky", "n": 1, "duration": 8, "aspect": "landscape",
            "start_media_id": "a", "end_media_id": "b",
        })
        self.wire.reply({"media_id": "studio"})
        self.wire.reply({"data": [{"media_id": "first"}, {"media_id": "second"}]})
        result = self.send("video", inputs={"refs": [str(self.image)]},
                           options={"ref_ids": ["subject"], "count": 2})
        self.assertEqual(self.wire.requests[-1][3]["ref_media_ids"], ["subject", "studio"])
        self.assertEqual([item["media_id"] for item in result["items"]], ["first", "second"])

    def test_single_local_image_reference_needs_no_staging_upload(self):
        self.wire.reply({"data": [{**ITEM, "revised_prompt": TOKEN}]})
        result = self.send("image", inputs={"refs": [str(self.image)]},
                           options={"model": "beluga", "aspect": "4x3", "seed": 0})
        self.assertEqual(result, {"status": "succeeded", "items": [
            {"url": "/download/file.png", "media_id": "abc"},
        ]})
        [(_, request, headers, body)] = self.wire.requests
        self.assertEqual(request, "POST /v1/images/generations HTTP/1.1")
        self.assertEqual(headers["Idempotency-Key"], "take-1")
        self.assertEqual(body, {"prompt": "Evening sky", "n": 1, "size": "1024x768",
                                "model": "beluga", "seed": 0,
                                "image_base64": "data:image/png;base64," + base64.b64encode(PNG).decode()})

    def test_mixed_references_upload_once_per_path_and_keep_order(self):
        self.wire.reply({"media_id": "uploaded"})
        self.wire.reply({"data": [ITEM]})
        self.send("image", inputs={"refs": [str(self.image), str(self.image)]},
                  options={"ref_ids": ["first"]})
        upload, generate = self.wire.requests
        self.assertEqual(upload[1], "POST /v1/upload HTTP/1.1")
        self.assertNotIn("Idempotency-Key", upload[2])
        self.assertEqual(generate[3]["ref_media_ids"], ["first", "uploaded", "uploaded"])

    def test_video_is_submitted_and_polled_only_when_called(self):
        self.wire.reply({"job_id": "video_7", "status": "processing"}, 202)
        self.wire.reply({"job_id": "video_7", "status": "succeeded",
                         "data": [{"url": "/download/final.mp4", "media_id": "clip"}]})
        result = self.send("video", inputs={"start": str(self.image)},
                           options={"aspect": "portrait", "duration": 6, "end_id": "end",
                                    "seed": 42, "model": "video-custom"})
        self.assertEqual(result, {"status": "processing", "items": [], "job_id": "video_7"})
        [(_, request, headers, body)] = self.wire.requests
        self.assertEqual(request, "POST /v1/videos/generations HTTP/1.1")
        self.assertEqual(headers["Idempotency-Key"], "take-1")
        self.assertEqual((body["end_media_id"], body["duration"], body["aspect"], body["n"],
                          body["seed"], body["video_model"]), ("end", 6, "portrait", 1, 42, "video-custom"))
        self.assertTrue(body["image_base64"].startswith("data:image/png"))
        self.assertEqual(self.client.poll("video_7")["items"][0]["media_id"], "clip")
        self.assertEqual(self.wire.requests[-1][1], "GET /v1/videos/generations/video_7 HTTP/1.1")

    def test_local_end_frame_needs_upload(self):
        self.wire.reply({"media_id": "last"})
        self.wire.reply({"data": [ITEM]})
        self.send("video", inputs={"end": str(self.image)}, options={"start_id": "first"})
        upload, generate = self.wire.requests
        self.assertEqual(upload[1], "POST /v1/upload HTTP/1.1")
        self.assertEqual(generate[3]["start_media_id"], "first")
        self.assertEqual(generate[3]["end_media_id"], "last")

    def test_edit_sources(self):
        for key in ("source_id", "edit_id"):
            self.wire.reply({"data": [ITEM]})
            self.send("video", options={key: "existing", "ref_ids": ["style"]})
            body = self.wire.requests[-1][3]
            self.assertEqual(body["start_media_id"], "existing")
            self.assertTrue(body["is_video"])
            self.assertEqual(body["ref_media_ids"], ["style"])
        self.wire.reply({"data": [ITEM]})
        self.send("video", inputs={"source": str(self.video)})
        self.assertTrue(self.wire.requests[-1][3]["image_base64"].startswith("data:video/mp4"))

    def test_inconsistent_and_invalid_inputs_fail_before_submission(self):
        for kind, inputs, options in (
            ("layers", {}, {}), ("video", {}, {"end_id": "end"}),
            ("video", {"end": str(self.image)}, {"edit_id": "clip"}),
            ("video", {"start": str(self.image)}, {"ref_ids": ["a"]}),
            ("video", {"start": str(self.video)}, {}),
            ("image", {"refs": [str(self.video)]}, {}),
            ("image", {}, {"ref_ids": ["not/an/id"]}),
            ("image", {"refs": ["relative.jpg"]}, {}),
            ("music", {"refs": [str(self.image)]}, {}),
            ("svg", {"source": str(self.image)}, {"source_id": "other"}),
        ):
            with self.subTest(kind=kind, inputs=inputs, options=options), self.assertRaises(ValueError):
                self.send(kind, inputs=inputs, options=options)
        with self.assertRaises(ValueError):
            self.client.submit({"kind": "image", "prompt": "Sky"}, "key\nsecond")
        self.assertEqual(self.wire.requests, [])

    def test_validation_needs_no_service_and_rejects_ignored_options(self):
        os.environ["FLOW_TAKES_URL"] = "https://outside.invalid"
        LocalFlow.validate({"kind": "video", "prompt": "Sunrise", "inputs": {"start": "/missing.png"}})
        for kind, options in (
            ("video", {"edit_id": "clip", "seed": 0}),
            ("video", {"source_id": "clip", "model": "custom"}),
            ("video", {"duration": 11, "start_id": "a", "end_id": "b"}),
            ("video", {"duration": 2}), ("video", {"duration": 16}),
            ("video", {"aspect": "square"}), ("image", {"aspect": "unsupported"}),
            ("image", {"ref_ids": ["id"] * 11}), ("svg", {"ref_ids": ["id"] * 15}),
            ("svg", {"source_id": "original", "ref_ids": ["id"] * 14}),
            ("music", {"duration": 30}), ("music", {"seed": 0}),
            ("layers", {"source_id": "id"}),
        ):
            with self.subTest(kind=kind, options=options), self.assertRaises(ValueError):
                LocalFlow.validate({"kind": kind, "prompt": "Sunrise", "options": options})
        self.assertEqual(self.wire.requests, [])

    def test_invalid_server_key_stops_before_submission(self):
        self.wire.reply({"extension_connected": True, "has_flow_key": True})
        self.wire.reply({"detail": "hidden"}, status=401)
        with self.assertRaisesRegex(RuntimeError, "FLOW_TAKES_KEY"):
            self.client.status()

    def test_failed_reference_upload_prevents_generation(self):
        self.wire.reply({"status": "failed", "error": TOKEN})
        with self.assertRaises(RuntimeError):
            self.send("video", inputs={"refs": [str(self.image)]})
        self.assertEqual([r[1] for r in self.wire.requests], ["POST /v1/upload HTTP/1.1"])

    def test_poll_failures_hide_untrusted_fields(self):
        with self.assertRaises(ValueError):
            self.client.poll("../other")
        self.wire.reply({"job_id": "other", "status": "processing"})
        with self.assertRaises(RuntimeError):
            self.client.poll("job")
        self.wire.reply({"job_id": "job", "status": "failed", "error": {"detail": TOKEN}})
        result = self.client.poll("job")
        self.assertEqual(result["status"], "failed")
        self.assertNotIn(TOKEN, str(result))

    def test_music_one_request(self):
        self.wire.reply({"data": [{"url": "/download/track.m4a", "revised_prompt": TOKEN}]})
        result = self.send("music", options={"duration": 10, "loop": True, "model": "MUSIC_FX"})
        self.assertNotIn(TOKEN, str(result))
        [(_, request, headers, body)] = self.wire.requests
        self.assertEqual(request, "POST /v1/audio/generations HTTP/1.1")
        self.assertEqual(headers["Idempotency-Key"], "take-1")
        self.assertEqual((body["duration"], body["n"], body["loop"]), (10, 1, True))

    def test_upload_returns_only_media_id(self):
        self.wire.reply(ITEM)
        self.assertEqual(self.send("upload", inputs={"source": str(self.video)}),
                         {"status": "succeeded", "items": [{"media_id": "abc"}]})
        self.assertNotIn("Idempotency-Key", self.wire.requests[0][2])

    def test_layers_and_inline_svg(self):
        self.wire.reply({"data": [ITEM, {"url": "/download/top.png", "media_id": "top"}]})
        result = self.send("layers", options={"source_id": "source"})
        self.assertEqual([i["media_id"] for i in result["items"]], ["abc", "top"])
        self.assertEqual(self.wire.requests[0][3], {"media_id": "source"})
        self.wire.reply({"svg": "<svg/>", "media_id": "svg", "preview_url": TOKEN})
        result = self.send("svg", inputs={"source": str(self.image)}, options={"aspect": "portrait"})
        self.assertEqual(result["items"], [{"media_id": "svg", "svg": "<svg/>"}])
        self.client.download(result["items"][0], self.dest)
        self.assertEqual(self.dest.read_bytes(), b"<svg/>")
        self.assertTrue(self.wire.requests[-1][3]["inline"])
        self.assertEqual(self.wire.requests[-1][3]["aspect"], "portrait")
        self.assertTrue(all("Idempotency-Key" not in req[2] for req in self.wire.requests))

    def test_inline_and_recovered_svg_keep_live_text_without_remote_fonts(self):
        css = "@import url('https://fonts.googleapis.com/css2?family=Outfit:wght@700');"
        markup = (f'<svg xmlns="http://www.w3.org/2000/svg"><style>{css}'
                  '.title {font-family: Outfit, sans-serif}</style><text class="title">Fox</text></svg>')
        url = "/download/flowagent_svg_1234_fox.svg"
        self.wire.reply({"media_id": "poster", "url": url, "svg": markup, "preview_url": TOKEN})
        [item] = self.send("svg", options={"source_id": "sketch", "ref_ids": ["paper"]})["items"]
        self.assertEqual(self.wire.requests[-1][3], {
            "prompt": "Evening sky", "aspect": "square", "inline": True,
            "base_media_id": "sketch", "ref_media_ids": ["paper"],
        })
        self.assertNotIn(TOKEN, str(item))
        self.assertEqual(item["url"], url)
        self.client.download(item, self.dest)
        self.assertEqual(self.dest.read_text(), markup.replace(css, ""))
        self.assertEqual(inspect_media(self.dest, "svg")["ext"], ".svg")
        self.wire.reply({"history": [{"media_id": "poster", "url": url}]})
        self.wire.reply(markup.encode())
        recovered = self.dest.with_name("recovered")
        self.client.recover("poster", recovered)
        self.assertEqual(self.dest.read_bytes(), recovered.read_bytes())
        self.assertEqual(len(self.wire.requests), 3)

    def test_unrelated_svg_resources_still_fail_validation(self):
        for n, url in enumerate(("https://fonts.googleapis.com.invalid/css2?family=Example",
                                 "https://outside.invalid/style.css")):
            markup = f'<svg><style>@import url("{url}");</style><text>Fox</text></svg>'
            path = self.dest.with_name(f"external{n}")
            self.client.download({"svg": markup}, path)
            self.assertEqual(path.read_text(), markup)
            with self.assertRaises(ValueError):
                inspect_media(path, "svg")
        self.assertEqual(self.wire.requests, [])

    def test_inline_data_and_exclusive_write(self):
        data = {"b64_json": base64.b64encode(PNG).decode()}
        self.client.download(data, self.dest)
        with self.assertRaises(RuntimeError):
            self.client.download({"svg": "<svg/>"}, self.dest)
        self.assertEqual(self.dest.read_bytes(), PNG)
        with self.assertRaises(RuntimeError):
            self.client.download({"b64_json": "!"}, self.dest.with_name("other"))

    def test_never_download_unmanaged_media(self):
        for url in ("https://cdn.invalid/image.png?secret=hidden", "//localhost:8001/download/x.png",
                    "http://localhost:9999/download/file.png", "/download/../../image.png",
                    "/download/image.png?key=abc", "/download/%2Ffile.png", "/v1/history",
                    "/download/history.json", "/download\\hidden.png", "file:///download/x.png"):
            with self.subTest(url=url), self.assertRaises(RuntimeError):
                self.client.download({"url": url}, self.dest)
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.wire.requests, [])
        self.wire.reply({"data": [{"url": "https://cdn.invalid/?" + TOKEN, "media_id": "kept"}]})
        result = self.send("image")
        self.assertEqual(result["items"], [{"media_id": "kept"}])

    def test_truncated_or_empty_download_is_never_saved(self):
        for partial in (b"", PNG):
            self.wire.reply(partial, length=1024)
            with self.assertRaises(RuntimeError):
                self.client.download(ITEM, self.dest)
            self.assertFalse(self.dest.exists())

    def test_lost_connection_is_not_retried(self):
        with (
            patch("socket.create_connection", side_effect=ConnectionResetError(TOKEN)) as dial,
            self.assertRaisesRegex(RuntimeError, "Check history") as caught,
        ):
            self.send("video")
        self.assertNotIn(TOKEN, str(caught.exception))
        self.assertEqual(dial.call_count, 1)

    def test_bad_responses_never_retry_or_echo_server_data(self):
        os.environ["FLOW_TAKES_KEY"] = TOKEN
        self.client = LocalFlow()
        for count, (code, data) in enumerate((
            (301, {}), (307, {}), (401, {"detail": TOKEN}), (402, {}), (503, {}),
            (200, b"not json"), (200, {"data": []}), (200, {"data": [{"media_id": TOKEN}]}),
        ), 1):
            self.wire.reply(data, code)
            with self.subTest(status=code), self.assertRaises(RuntimeError) as caught:
                self.send("image")
            self.assertNotIn(TOKEN, str(caught.exception))
            self.assertEqual(len(self.wire.requests), count)
