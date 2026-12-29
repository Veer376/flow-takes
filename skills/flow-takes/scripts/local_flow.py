"""Send programmatic generation requests to the local Flow Agent API.

No provider login, service startup, redirects, proxy, or automatic retries.
The caller controls approval, polling, media inspection and publication.
"""

from __future__ import annotations

import base64
import hmac
import http.client
import json
import os
import re
import secrets
from pathlib import Path

_DEFAULT = "http://127.0.0.1:8001"
_ORIGIN = re.compile(r"(https?)://(localhost|127\.0\.0\.1|\[::1\])(?::([1-9]\d{0,4}))?/?", re.IGNORECASE | re.ASCII)
_ASSET = re.compile(
    r"/download/[a-z0-9][a-z0-9_.-]{0,239}\."
    r"(?:png|jpe?g|webp|gif|svg|mp4|mov|webm|m4a|mp3|wav|flac|aac|ogg)",
    re.IGNORECASE | re.ASCII,
)
_ID = re.compile(r"[a-zA-Z0-9_-][a-zA-Z0-9._:-]{0,254}")
_ROUTES = {
    "image": "/v1/images/generations",
    "video": "/v1/videos/generations",
    "music": "/v1/audio/generations",
    "upload": "/v1/upload",
    "layers": "/v1/images/layers",
    "svg": "/v1/images/svg",
}
_SIZES = {
    "square": "1024x1024", "landscape": "1792x1024", "portrait": "1024x1792",
    "4x3": "1024x768", "3x4": "768x1024",
}
# Match the Flow skill's shortcuts before constructing the API body. Omitting
# video_model lets Flow Agent pick the Omni key for this duration/input mode.
_IMAGE_MODELS = {
    "nb3": "beluga", "pro": "beluga", "nano_banana_3": "beluga",
    "standard": "narwhal", "nano_banana_2": "narwhal", "lite": "harbor_seal",
    "nano_banana_pro": "gem_pix_2",
}
_OMNI = {"omni_flash", "omni", "flash", "default", "abra"}
_MUSIC_MODELS = {"standard": "producer:standard", "pro": "producer:pro"}
_MAX_COUNT = {"image": 20, "video": 20, "music": 4}
# Flow can inline raster plates but still prepend a Google Fonts import.
# Keep the family names and text. Strict SVG validation still runs on save.
_FONT_IMPORT = re.compile(
    rb"""(<style(?:\s[^<>]*)?>\s*)(?:@import\s+url\(\s*['"]?https://fonts\.googleapis\.com/"""
    rb"""css2?\?[^'")<>\s]+['"]?\s*\)\s*;\s*)+""", re.IGNORECASE,
)
_MAX_MEDIA = 256 * 1024 * 1024
_MAX_JSON = 64 * 1024 * 1024
_ERRORS = {
    400: "Check the inputs and model.",
    401: "Check FLOW_TAKES_KEY for this server.",
    402: "Check the available credits.",
    403: "Check the account and server permissions.",
    404: "Check the server version, job or media ID.",
    409: "Check existing jobs and history before requesting another take.",
    422: "Check the request options.",
    429: "Rate limited. Check history before retrying.",
    503: "Check the local server and its signed-in connection.",
}


class _AuthorizationError(RuntimeError):
    """A protected operation, such as checking the balance, was refused."""


def _origin(value: str) -> tuple[str, str, int]:
    match = _ORIGIN.fullmatch(value)
    if match:
        scheme, host, port = match.groups()
        scheme = scheme.lower()
        # Never resolve a hostname, including 'localhost', through DNS.
        ip = "::1" if host == "[::1]" else "127.0.0.1"
        number = int(port or (443 if scheme == "https" else 80))
        if number <= 65535:
            return scheme, ip, number
    raise ValueError("FLOW_TAKES_URL must be a loopback HTTP(S) origin, e.g. " + _DEFAULT)


def _source(path: str, kind: str) -> str:
    """Only explicit local media, never a URI or a device."""
    file = Path(path)
    try:
        if not file.is_absolute() or str(file).startswith(("//", "\\\\")) or not file.is_file():
            raise ValueError("Expected an absolute path to a local media file.")
        size = file.stat().st_size
        if size > _MAX_MEDIA:
            raise ValueError("Local media exceeds 256 MiB.")
        with file.open("rb") as stream:
            data = stream.read(size + 1)
    except OSError:
        raise ValueError("Could not read the requested local media file.") from None
    if len(data) != size:
        raise ValueError("Local file changed while reading. Check the media and plan again.")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif data.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        mime = "image/webp"
    elif data[4:8] == b"ftyp":
        mime = "video/quicktime" if data[8:12] == b"qt  " else "video/mp4"
    elif data.startswith(b"\x1aE\xdf\xa3"):
        mime = "video/webm"
    else:
        raise ValueError("Expected PNG, JPEG, WebP, MP4, MOV or WebM media.")
    if kind != "upload" and not mime.startswith(kind + "/"):
        raise ValueError(f"Expected {kind} input.")
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def _credit_report(report: dict) -> tuple[int | None, int | None]:
    """Distinguish a connected session from a successful balance lookup."""
    clients = report.get("clients")
    if "clients" in report and (not isinstance(clients, list) or not all(isinstance(c, dict) for c in clients)):
        return None, None
    count = report.get("client_count", len(clients) if clients is not None else None)
    if type(count) is not int or count < 0 or (clients is not None and count != len(clients)):
        return None, None
    balance = report.get("total_credits")
    if count == 1 and clients:
        client = clients[0]
        if client.get("ok", True) is not True:
            return count, None
        if "credits" in client:
            if "total_credits" in report and (type(balance) is not int or balance != client["credits"]):
                return count, None
            balance = client["credits"]
    return count, balance if type(balance) is int and balance >= 0 else None


class LocalFlow:
    def __init__(self) -> None:
        from runtime import managed_connection
        configured = os.environ.get("FLOW_TAKES_URL")
        managed = managed_connection() if configured is None else None
        self._managed = managed is not None
        origin, key = managed or (configured if configured is not None else _DEFAULT, "")
        self._origin = _origin(origin)
        self._key = os.environ.get("FLOW_TAKES_KEY") or key
        self._profile = None
        if self._managed and not self._key:
            raise RuntimeError("Start the managed Flow Agent with serve before checking its status.")
        if self._key and not re.fullmatch(r"[\x21-\x7e]{1,4096}", self._key):
            raise ValueError("FLOW_TAKES_KEY must be a single visible ASCII token.")

    def _valid_id(self, value: object) -> bool:
        return (isinstance(value, str) and bool(_ID.fullmatch(value))
                and value != self._key and not (len(self._key) >= 8 and self._key in value))

    def _asset(self, value: object) -> str | None:
        # Never use a server-supplied URL to choose the request host or port.
        if not isinstance(value, str) or (len(self._key) >= 8 and self._key in value):
            return None
        prefix, sep, name = value.partition("/download/")
        if not sep or prefix.endswith("/"):
            return None
        if prefix:
            try:
                if _origin(prefix) != self._origin:
                    return None
            except ValueError:
                return None
        path = sep + name
        return path if _ASSET.fullmatch(path) else None

    def _verify_server(self, connection):
        # Never send a managed credential or user input to an unknown listener.
        challenge = secrets.token_hex(32)
        message = f"flow-takes/api/{challenge}".encode("ascii")
        expected = hmac.digest(self._key.encode("ascii"), message, "sha256").hex()
        connection.request("GET", "/health", headers={"X-Flow-Challenge": challenge})
        with connection.getresponse() as response:
            proof = response.getheader("X-Flow-Proof", "")
            if (response.status != 200 or response.will_close or len(response.read(4097)) > 4096
                    or not proof.isascii() or not hmac.compare_digest(proof, expected)):
                raise _AuthorizationError("Cannot verify the managed Flow Agent. Check setup and the local port.")
        # Keep this exact connection for the request. A disconnect must end the attempt.
        connection.auto_open = False

    def _read(self, path: str, body: dict | None = None, key: str | None = None,
              *, timeout: int = 30, media: bool = False) -> bytes:
        scheme, host, port = self._origin
        cls = http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
        connection = cls(host, port, timeout=timeout)
        headers = {"Accept": "*/*" if media else "application/json"}
        if self._key and path != "/health":
            headers["Authorization"] = "Bearer " + self._key
        if key:
            headers["Idempotency-Key"] = key
        payload = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            payload = json.dumps(body, allow_nan=False).encode()
        try:
            if self._managed:
                self._verify_server(connection)
            if body is not None and self._profile:
                headers["X-Client-Id"] = self._profile
            connection.request("POST" if body is not None else "GET", path, payload, headers)
            with connection.getresponse() as response:
                if response.status not in (200, 201, 202):
                    detail = _ERRORS.get(response.status, "Check the local server.")
                    error = _AuthorizationError if response.status in (401, 403) else RuntimeError
                    raise error(f"Local Flow returned HTTP {response.status}. {detail}")
                limit = _MAX_MEDIA if media else _MAX_JSON
                size = response.length
                if size is not None and size > limit:
                    raise RuntimeError("Local Flow response exceeds the size limit.")
                data = response.read(limit + 1)
                if not data or len(data) > limit or (size is not None and len(data) != size):
                    raise RuntimeError("Local Flow returned an empty, incomplete or oversized response.")
                return data
        except (OSError, http.client.HTTPException, ValueError):
            message = "Cannot reach Flow Agent. Check that the runtime is running. See references/setup.md."
            if body is not None:
                message += " The request may have reached Flow. Check history before retrying."
            raise RuntimeError(message) from None
        finally:
            connection.close()

    def _json(self, path: str, body: dict | None = None, key: str | None = None,
              *, timeout: int = 30) -> dict:
        raw = self._read(path, body, key, timeout=timeout)
        try:
            result = json.loads(raw)
        except (ValueError, RecursionError):
            result = None
        if isinstance(result, dict):
            return result
        raise RuntimeError("Expected a JSON object from the local Flow server.")

    def status(self) -> dict:
        self._profile = None
        health = self._json("/health", timeout=5)
        connected = health.get("extension_connected") is True
        signed_in = health.get("has_flow_key") is True
        ready = connected and signed_in and health.get("status", "healthy") == "healthy"
        credits = count = None
        if ready:
            try:
                report = self._json("/v1/credits")
                count, credits = _credit_report(report)
                if count == 1 and report.get("clients"):
                    profile = report["clients"][0].get("client_id")
                    if self._valid_id(profile):
                        self._profile = profile
            except _AuthorizationError:
                raise
            except RuntimeError:
                pass  # An unavailable balance is distinct from zero.
        return {"extension_connected": connected, "has_flow_key": signed_in,
                "ready": ready and count == 1, "credits": credits, "client_count": count}

    def _history(self) -> list[dict]:
        records = self._json("/v1/history").get("history")
        if isinstance(records, list):
            return [entry for entry in records if isinstance(entry, dict)]
        raise RuntimeError("Unexpected history response from the local Flow server.")

    def history(self, limit: int = 10, kind: str | None = None) -> list[dict]:
        if type(limit) is not int or limit < 1:
            raise ValueError("History limit must be a positive integer.")
        types = ("image", "video", "audio", "music", "svg")
        if kind not in (None, "all", *types):
            raise ValueError("Unknown media type.")
        selected = {"audio", "music"} if kind in ("audio", "music") else {kind}
        rows = []
        for entry in self._history():
            media, stamp, mid = (entry.get(k) for k in ("type", "timestamp", "media_id"))
            # Older Flow Agent versions labelled some M4A files as images.
            mime = entry.get("mime_type")
            if isinstance(mime, str) and mime.startswith(("image/", "audio/", "video/")):
                media = "svg" if mime == "image/svg+xml" else mime.split("/", 1)[0]
            if media not in types:
                media = "media"
            if kind not in (None, "all") and media not in selected:
                continue
            rows.append({
                "type": media,
                "timestamp": stamp if type(stamp) is int else None,
                "media_id": mid if self._valid_id(mid) else None,
            })
        return sorted(rows, key=lambda row: row["timestamp"] or 0, reverse=True)[:limit]

    def recover(self, media_id: str, target: Path) -> None:
        """Fetch only a previously saved local file, never generate again."""
        if not self._valid_id(media_id):
            raise ValueError("Invalid media ID.")
        for entry in self._history():
            if entry.get("media_id") == media_id and (url := self._asset(entry.get("url"))):
                self.download({"url": url}, target)
                return
        raise RuntimeError("No managed download for this media ID in local history.")

    def _result(self, doc: dict, kind: str, job: str | None = None) -> dict:
        status = doc.get("status", "succeeded")
        if status not in ("succeeded", "processing", "failed"):
            raise RuntimeError("Unexpected local Flow job status.")
        result = {"status": status, "items": []}
        job_id = doc.get("job_id", job)
        if job_id is not None:
            if not self._valid_id(job_id) or (job and job_id != job):
                raise RuntimeError("Invalid or mismatched job ID.")
            result["job_id"] = job_id
        if status == "failed":
            result["error"] = "Local Flow reported a failed job. Check the local server."
            return result
        if status == "processing":
            if not job_id or kind != "video":
                raise RuntimeError("Local Flow returned an untrackable job.")
            return result
        entries = [doc] if kind in ("upload", "svg") else doc.get("data")
        if not isinstance(entries, list) or not entries:
            raise RuntimeError("Local Flow did not return any media.")
        if not all(isinstance(entry, dict) for entry in entries):
            raise RuntimeError("Unexpected local Flow media response.")
        for entry in entries:
            item = {}
            if self._valid_id(entry.get("media_id")):
                item["media_id"] = entry["media_id"]
            if kind == "upload":
                if not item:
                    raise RuntimeError("Local Flow did not provide an upload ID.")
            elif kind == "svg" and isinstance(entry.get("svg"), str) and entry["svg"]:
                item["svg"] = entry["svg"]
                if url := self._asset(entry.get("url")):
                    item["url"] = url
            elif url := self._asset(entry.get("url")):
                item["url"] = url
            elif isinstance(entry.get("b64_json"), str):
                item["b64_json"] = entry["b64_json"]
            elif not item:
                raise RuntimeError("Local Flow did not return a managed download or media ID.")
            # An ID alone is recoverable. Never pass through an external signed URL.
            result["items"].append(item)
        return result

    def poll(self, job_id: str) -> dict:
        if not self._valid_id(job_id):
            raise ValueError("Invalid job ID.")
        return self._result(self._json(f"{_ROUTES['video']}/{job_id}"), "video", job_id)

    @staticmethod
    def validate(spec: dict) -> None:
        """Check the request before reserving a take. Never read a file or call a server."""
        if not isinstance(spec, dict) or spec.get("kind") not in tuple(_ROUTES):
            raise ValueError("Unknown Flow operation.")
        kind = spec["kind"]
        options, inputs = spec.get("options", {}), spec.get("inputs", {})
        prompt = spec.get("prompt", "")
        if not all(isinstance(x, dict) for x in (options, inputs)) or not isinstance(prompt, str):
            raise ValueError("Invalid local request.")
        if kind not in ("layers", "upload") and not prompt.strip():
            raise ValueError("A prompt is required.")
        if kind in ("layers", "upload") and prompt:
            raise ValueError("Uploading and splitting layers do not take a prompt.")
        refs = inputs.get("refs", [])
        ids = options.get("ref_ids", [])
        if not all(isinstance(values, list) for values in (refs, ids)):
            raise ValueError("References must be lists.")
        source, start, end = (inputs.get(k) for k in ("source", "start", "end"))
        source_id, edit_id, start_id, end_id = (
            options.get(k) for k in ("source_id", "edit_id", "start_id", "end_id")
        )
        media_ids = ids + [x for x in (source_id, edit_id, start_id, end_id) if x is not None]
        if any(not isinstance(x, str) or not _ID.fullmatch(x) for x in media_ids):
            raise ValueError("Invalid media ID.")
        if ((start and start_id) or (end and end_id) or (source_id and edit_id)
                or (source and (source_id or edit_id))):
            raise ValueError("Give each input once, as a local path or a media ID.")
        if kind != "video" and any((start, end, start_id, end_id, edit_id)):
            raise ValueError("Only video accepts frames and video edits.")
        if kind not in ("video", "svg", "layers", "upload") and (source or source_id):
            raise ValueError("Unexpected source for this operation.")
        if kind == "upload" and (not source or source_id):
            raise ValueError("Upload requires a local file.")
        if kind == "layers" and not (source or source_id):
            raise ValueError("Specify an image to split.")
        if (refs or ids) and kind not in ("image", "video", "svg"):
            raise ValueError("This operation does not accept references.")
        max_refs = 14 - int(bool(source or source_id)) if kind == "svg" else 10
        if len(refs) + len(ids) > max_refs:
            raise ValueError(f"This operation supports up to {max_refs} references.")
        aspect, model = options.get("aspect"), options.get("model")
        if model is not None and (not isinstance(model, str) or not _ID.fullmatch(model)):
            raise ValueError("Specify a model ID.")
        if aspect is not None:
            choices = {
                "image": tuple(_SIZES),
                "video": ("landscape", "portrait"),
                "svg": (*_SIZES, "2x3", "3x2", "4x5", "5x4", "ultrawide"),
            }.get(kind, ())
            if aspect not in choices:
                raise ValueError(f"Unsupported {kind} aspect. Choose from {', '.join(choices)}.")
        if "count" in options:
            maximum = _MAX_COUNT.get(kind)
            if not maximum:
                raise ValueError("Only image, video and music requests take a count.")
            if type(options["count"]) is not int or not 1 <= options["count"] <= maximum:
                raise ValueError(f"Choose a {kind} count from 1 to {maximum}.")
        if kind == "video":
            editing = source or source_id or edit_id
            if editing and options.get("count", 1) != 1:
                raise ValueError("Video edits produce one result per request.")
            if editing and any((start, end, start_id, end_id)):
                raise ValueError("A video edit cannot also specify frames.")
            if editing and (model or options.get("seed") is not None):
                raise ValueError("Local video edits cannot set a model or seed.")
            if (start or start_id) and (refs or ids):
                raise ValueError("Video accepts either a start frame or references.")
            if (end or end_id) and not (start or start_id):
                raise ValueError("An end frame requires a start frame.")
            maximum = 10 if end or end_id else 15
            duration = options.get("duration", 10)
            if type(duration) is not int or not 3 <= duration <= maximum:
                raise ValueError(f"Choose a video duration from 3 to {maximum} seconds.")
        if (kind == "music" and model not in ("MUSIC_FX", "MUSICLM_V2", "DEFAULT")
                and ("duration" in options or "seed" in options or options.get("loop"))):
            raise ValueError("Flow Music cannot set duration, seed or loop on the producer model.")

    def submit(self, spec: dict, key: str) -> dict:
        """Send one generation. Stage only references that require media IDs."""
        self.validate(spec)
        kind = spec["kind"]
        options, inputs = spec.get("options", {}), spec.get("inputs", {})
        body = {}
        keyed = kind in ("image", "video", "music")
        if keyed:
            if not self._valid_id(key):
                raise ValueError("A valid idempotency key is required.")
            body["n"] = options.get("count", 1)
            if options.get("seed") is not None:
                body["seed"] = options["seed"]
        if kind not in ("layers", "upload"):
            body["prompt"] = spec["prompt"]
        uploaded = {}

        def upload(path: str) -> str:
            if path not in uploaded:
                data = {"image_base64": _source(path, "image")}
                doc = self._json(_ROUTES["upload"], data, timeout=180)
                outcome = self._result(doc, "upload")
                if outcome["status"] != "succeeded":
                    raise RuntimeError("Could not upload a required reference.")
                uploaded[path] = outcome["items"][0]["media_id"]
            return uploaded[path]

        refs, ids = inputs.get("refs", []), options.get("ref_ids", [])
        source, source_id = inputs.get("source"), options.get("source_id")
        aspect, model = options.get("aspect"), options.get("model")
        if kind == "upload":
            body["image_base64"] = _source(source, "upload")
        elif kind in ("layers", "svg"):
            if kind == "svg":
                body.update(inline=True, aspect=aspect or "square")
            if source:
                body["image_base64"] = _source(source, "image")
            elif source_id:
                body["media_id" if kind == "layers" else "base_media_id"] = source_id
        elif kind == "image":
            model = model or "nb3"
            body.update(size=_SIZES[aspect or "square"], model=_IMAGE_MODELS.get(model.lower(), model))
            if len(refs) == 1 and not ids:
                body["image_base64"] = _source(refs[0], "image")
                refs = []
        elif kind == "video":
            start, end = inputs.get("start"), inputs.get("end")
            start_id, end_id = options.get("start_id"), options.get("end_id")
            edit_id = source_id or options.get("edit_id")
            body.update(aspect=aspect or "landscape", duration=options.get("duration", 10))
            if model and model.lower() not in _OMNI:
                body["video_model"] = "veo_2" if model.lower() == "veo" else model
            if source or edit_id:
                body["is_video"] = True
            if source or start:
                body["image_base64"] = _source(source or start, "video" if source else "image")
            elif edit_id or start_id:
                body["start_media_id"] = edit_id or start_id
            if end or end_id:
                body["end_media_id"] = end_id or upload(end)
        elif kind == "music":
            model = model or "producer:standard"
            body["model"] = _MUSIC_MODELS.get(model.lower(), model)
            for setting in ("duration", "loop"):
                if setting in options:
                    body[setting] = options[setting]

        if ids or refs:
            body["ref_media_ids"] = ids + [upload(path) for path in refs]
        reply = self._json(_ROUTES[kind], body, key if keyed else None, timeout=900)
        return self._result(reply, kind)

    def download(self, item: dict, target: Path) -> None:
        """Save exactly one item to a new file for the caller to inspect."""
        if isinstance(item.get("svg"), str):
            data = item["svg"].encode("utf-8")
        elif isinstance(item.get("b64_json"), str):
            try:
                data = base64.b64decode(item["b64_json"], validate=True)
            except ValueError:
                raise RuntimeError("Local Flow returned invalid inline media.") from None
        elif url := self._asset(item.get("url")):
            data = self._read(url, timeout=120, media=True)
        else:
            raise RuntimeError("No managed local download. Check Flow history for this media ID.")
        if not data or len(data) > _MAX_MEDIA:
            raise RuntimeError("Local Flow returned empty or oversized media.")
        if "svg" in item or str(item.get("url", "")).lower().endswith(".svg"):
            data = _FONT_IMPORT.sub(rb"\1", data)
        try:
            stream = target.open("xb")
        except OSError:
            raise RuntimeError("Could not create a new file at the requested destination.") from None
        try:
            with stream:
                if stream.write(data) != len(data):
                    raise OSError
        except OSError:
            target.unlink(missing_ok=True)
            raise RuntimeError("Failed to save the complete download.") from None
