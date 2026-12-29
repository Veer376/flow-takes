"""Local, structural checks for browser exports. Never execute content or unpack archives."""

from __future__ import annotations

import base64
import hashlib
import io
import math
import os
import re
import stat
import struct
import time
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

_FORMATS = {
    "image": {".png", ".jpg", ".webp"},
    "video": {".mp4", ".webm"},
    "music": {".mp3", ".m4a", ".wav", ".ogg"},
    "layers": {".png"},
    "svg": {".svg"},
}
_FORMATS["upload"] = _FORMATS["image"] | _FORMATS["video"]
_MIME = {
    ".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp",
    ".mp4": "video/mp4", ".webm": "video/webm", ".m4a": "audio/mp4",
    ".wav": "audio/wav", ".mp3": "audio/mpeg", ".ogg": "audio/ogg",
    ".svg": "image/svg+xml",
}
_PNG = b"\x89PNG\r\n\x1a\n"
_TEMP = (".crdownload", ".tmp", ".part", ".partial", ".download", ".filepart")


def _check(ok, message="Incomplete or corrupt media file."):
    if not ok:
        raise ValueError(message)


def _read(file, start, size):
    file.seek(start)
    data = file.read(size)
    _check(len(data) == size)
    return data


def _dimensions(width, height):
    _check(0 < width <= 32768 and 0 < height <= 32768 and width * height <= 100_000_000,
           "Invalid or excessive image dimensions.")
    return {"width": width, "height": height}


def _png(data):
    # Validate every chunk CRC and bound the inflated scanlines, including Adam7.
    pos, total, next_row = 8, 0, 0
    palette = False
    decoder = zlib.decompressobj()
    dimensions = None
    while pos + 12 <= len(data):
        length, name = struct.unpack_from(">I4s", data, pos)
        end = pos + 8 + length
        _check(end + 4 <= len(data))
        _check(zlib.crc32(data[pos + 4:end]) == struct.unpack_from(">I", data, end)[0])
        body = data[pos + 8:end]
        if name == b"IHDR":
            _check(pos == 8 and length == 13)
            w, h, depth, color, method, filt, interlace = struct.unpack(">IIBBBBB", body)
            dimensions = _dimensions(w, h)
            channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color)
            _check(channels and depth in (1, 2, 4, 8, 16) and not method and not filt)
            _check((color in (0, 3) or depth >= 8) and (color != 3 or depth <= 8))
            _check(interlace in (0, 1))
            passes = [(0, 0, 1, 1)] if not interlace else [
                (0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
                (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2),
            ]
            rows = iter(
                1 + (len(range(x, w, dx)) * channels * depth + 7) // 8
                for x, y, dx, dy in passes if x < w for _ in range(y, h, dy)
            )
        elif dimensions is None:
            raise ValueError("Missing PNG header.")
        elif name == b"PLTE":
            _check(0 < length <= 768 and length % 3 == 0 and not total)
            palette = True
        elif name == b"IDAT":
            _check(color != 3 or palette)
            for offset in range(0, length, 65536):
                pending = body[offset:offset + 65536]
                while pending:
                    block = decoder.decompress(pending, 65536)
                    while next_row < total + len(block):
                        stride = next(rows, None)
                        _check(stride and block[next_row - total] <= 4, "Invalid PNG scanline.")
                        next_row += stride
                    total += len(block)
                    _check(not decoder.unused_data)
                    pending = decoder.unconsumed_tail
        elif name == b"IEND":
            _check(not length and end + 4 == len(data) and decoder.eof)
            _check(total == next_row and next(rows, None) is None)
            return dimensions
        else:
            _check(name[:1].islower(), "Unknown required PNG chunk.")
        pos = end + 4
    raise ValueError("Incomplete PNG export.")


def _jpeg(data):
    pos, dimensions, scans = 2, None, 0
    _check(data.endswith(b"\xff\xd9"))
    while pos < len(data) - 2:
        _check(data[pos] == 255)
        while data[pos] == 255:
            pos += 1
        marker = data[pos]
        length = struct.unpack_from(">H", data, pos + 1)[0]
        end = pos + 1 + length
        _check(length >= 2 and end <= len(data) - 2)
        if marker in (0xC0, 0xC1, 0xC2):
            _check(length >= 11 and length == 8 + 3 * data[pos + 8])
            h, w = struct.unpack_from(">HH", data, pos + 4)
            dimensions = _dimensions(w, h)
        if marker == 0xDA:
            _check(dimensions and length >= 8 and length == 6 + 2 * data[pos + 3])
            # Skip entropy-coded bytes up to the next non-stuffed marker.
            match = re.compile(b"\xff[^\x00\xd0-\xd7\xff]").search(data, end)
            _check(match and match.start() > end)
            end = match.start()
            scans += 1
        pos = end
    _check(scans and dimensions)
    return dimensions


def _riff(file, size, kind):
    _check(int.from_bytes(_read(file, 4, 4), "little") + 8 == size)
    pos, align, dimensions, audio = 12, 0, None, False
    while pos < size:
        name, length = struct.unpack("<4sI", _read(file, pos, 8))
        pos += 8
        _check(pos + length + length % 2 <= size)
        if kind == b"WAVE":
            if name == b"fmt ":
                _check(length >= 16)
                fmt, channels, rate, byte_rate, align, bits = struct.unpack("<HHIIHH", _read(file, pos, 16))
                _check(fmt in (1, 3, 65534) and channels and rate and bits and align)
                _check(align == channels * ((bits + 7) // 8) and byte_rate == rate * align)
            if name == b"data":
                _check(align and length and not length % align)
                audio = True
        elif name == b"VP8L":
            _check(length > 5 and _read(file, pos, 1) == b"/")
            value = int.from_bytes(_read(file, pos + 1, 4), "little")
            _check(value >> 29 == 0)
            dimensions = _dimensions((value & 16383) + 1, ((value >> 14) & 16383) + 1)
        elif name == b"VP8 ":
            _check(length > 10 and _read(file, pos + 3, 3) == b"\x9d\x01\x2a")
            w, h = struct.unpack("<HH", _read(file, pos + 6, 4))
            dimensions = _dimensions(w & 16383, h & 16383)
        pos += length + length % 2
    if kind == b"WAVE":
        _check(audio)
        return ".wav", {}
    _check(dimensions)
    return ".webp", dimensions


def _boxes(file, start, end):
    """Walk ISO base media boxes without buffering track data."""
    while start < end:
        length, tag = struct.unpack(">I4s", _read(file, start, 8))
        header = 8
        if length == 1:
            length = int.from_bytes(_read(file, start + 8, 8), "big")
            header = 16
        elif length == 0:
            length = end - start
        _check(header <= length <= end - start)
        yield tag, start + header, start + length
        start += length


def _mp4(file, size):
    handlers, media = set(), False
    for tag, start, end in _boxes(file, 0, size):
        if tag == b"ftyp":
            _check(end - start >= 8)
        elif tag == b"mdat":
            media |= end > start
        elif tag == b"moov":
            for track, a, b in _boxes(file, start, end):
                if track != b"trak":
                    continue
                for field, c, d in _boxes(file, a, b):
                    if field == b"mdia":
                        parts = {k: (p, q) for k, p, q in _boxes(file, c, d)}
                        if b"hdlr" in parts and b"minf" in parts and b"mdhd" in parts:
                            pos, stop = parts[b"hdlr"]
                            _check(stop - pos >= 12)
                            handlers.add(_read(file, pos + 8, 4))
    _check(media and handlers.intersection({b"vide", b"soun"}), "Missing MP4 media or track.")
    return ".mp4" if b"vide" in handlers else ".m4a"


def _elements(file, start, end):
    """Read EBML tags and variable-width sizes from a WebM file."""
    while start < end:
        width = 9 - _read(file, start, 1)[0].bit_length()
        _check(width <= 4)
        tag = int.from_bytes(_read(file, start, width), "big")
        start += width
        width = 9 - _read(file, start, 1)[0].bit_length()
        _check(width <= 8)
        mask = (1 << (7 * width)) - 1
        length = int.from_bytes(_read(file, start, width), "big") & mask
        start += width
        if length == mask:
            _check(tag == 0x18538067)  # only a streaming Segment may be open-ended
            length = end - start
        _check(start + length <= end)
        yield tag, start, start + length
        start += length


def _webm(file, size):
    webm = video = frames = False
    for tag, start, end in _elements(file, 0, size):
        if tag == 0x1A45DFA3:
            for key, a, b in _elements(file, start, end):
                if key == 0x4282:
                    webm = b - a == 4 and _read(file, a, 4) == b"webm"
        elif tag == 0x18538067:
            for section, a, b in _elements(file, start, end):
                if section == 0x1654AE6B:  # Tracks
                    for entry, c, d in _elements(file, a, b):
                        if entry == 0xAE:
                            for key, p, q in _elements(file, c, d):
                                if key == 0x83 and q - p <= 8:
                                    video |= int.from_bytes(_read(file, p, q - p), "big") == 1
                elif section == 0x1F43B675:  # Cluster
                    for entry, c, d in _elements(file, a, b):
                        if entry == 0xA3:
                            frames |= d - c > 4
                        elif entry == 0xA0:
                            frames |= any(k == 0xA1 and q - p > 4 for k, p, q in _elements(file, c, d))
    _check(webm and video and frames, "Missing WebM video track or frames.")


def _mp3(file, size):
    pos = frames = 0
    header = _read(file, 0, 10)
    if header.startswith(b"ID3"):
        _check(max(header[6:]) < 128)
        pos = 10 + sum(byte << shift for byte, shift in zip(header[6:], (21, 14, 7, 0)))
        if header[3] == 4 and header[5] & 16:
            pos += 10
    while pos < size:
        if size - pos == 128 and _read(file, pos, 3) == b"TAG":
            pos = size
            break
        a, b, c, _ = _read(file, pos, 4)
        version, index = b >> 3 & 3, c >> 2 & 3
        _check(a == 255 and b & 0xE6 == 0xE2 and version != 1 and index < 3)
        rates = ((0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
                 if version == 3 else (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160))
        _check(0 < c >> 4 < 15)
        freq = (44100, 48000, 32000)[index] // {3: 1, 2: 2, 0: 4}[version]
        pos += (144000 if version == 3 else 72000) * rates[c >> 4] // freq + (c >> 1 & 1)
        frames += 1
    _check(pos == size and frames >= 2, "Incomplete MP3 audio frames.")


# Ogg CRC uses the opposite bit order and seed from zlib's CRC-32.
_REVERSE = bytes(int(f"{i:08b}"[::-1], 2) for i in range(256))


def _ogg(file, size):
    pos = pages = 0
    last = False
    serial = None
    while pos < size:
        header = _read(file, pos, 27)
        _check(not last and header.startswith(b"OggS\0"))
        _check(int.from_bytes(header[18:22], "little") == pages)
        n = header[26]
        body = sum(_read(file, pos + 27, n))
        payload = _read(file, pos + 27, n + body)
        page = header[:22] + bytes(4) + header[26:] + payload
        crc = zlib.crc32(page.translate(_REVERSE), 0xFFFFFFFF) ^ 0xFFFFFFFF
        _check(int(f"{crc:032b}"[::-1], 2) == int.from_bytes(header[22:26], "little"),
               "Invalid Ogg page checksum.")
        if not pages:
            serial = header[14:18]
            _check(header[5] & 2 and body >= 19)
            _check(_read(file, pos + 27 + n, 8).startswith((b"OpusHead", b"\x01vorbis")))
        _check(header[14:18] == serial)
        last = bool(header[5] & 4)
        pos += 27 + n + body
        pages += 1
    _check(pos == size and last and pages >= 2, "Incomplete Ogg audio.")


_SVG_ELEMENTS = {
    "svg", "g", "title", "desc", "defs", "symbol", "use", "image", "text", "tspan",
    "textPath", "path", "rect", "polygon", "polyline", "line", "circle", "ellipse",
    "mask", "clipPath", "pattern", "marker", "filter", "linearGradient", "radialGradient",
    "stop", "feBlend", "feColorMatrix", "feComponentTransfer", "feComposite", "feDropShadow",
    "feFlood", "feGaussianBlur", "feMerge", "feMergeNode", "feOffset", "feFuncR", "feFuncG",
    "feFuncB", "feFuncA", "style",
}
_LOCAL_URL = re.compile(r"""url\(\s*['"]?#[\w.:-]+['"]?\s*\)""", re.IGNORECASE)
_UNSAFE_STYLE = re.compile(
    r"@|\\|/\*|//|(?:url|image(?:-set)?|expression|element|src)\s*\(|(?:https?|file|data|javascript):",
    re.IGNORECASE,
)


def _svg(data):
    text = data.decode("utf-8-sig").lstrip()
    declaration = re.match(r"^<\?xml\s+[^?]*\?>", text)
    if declaration:
        encoding = re.search(r"""encoding\s*=\s*["']([^'"]+)""", declaration[0])
        _check(not encoding or encoding[1].lower() in {"utf-8", "us-ascii"}, "Use a UTF-8 SVG.")
        text = text[declaration.end():]
    # Exclude document types, entities and processing instructions before parsing.
    _check(text.count("<") <= 100_000, "SVG contains too many elements.")
    _check("\x00" not in text and "<?" not in text and "<!DOCTYPE" not in text and "<!ENTITY" not in text,
           "SVG declarations or external resources are unsafe.")
    root = ET.fromstring(text)
    namespace = "{http://www.w3.org/2000/svg}"
    _check(root.tag.removeprefix(namespace) == "svg", "Expected an SVG root element.")
    hybrid = False
    for node in root.iter():
        tag = node.tag.removeprefix(namespace)
        _check(tag in _SVG_ELEMENTS, "Unsupported or active SVG element.")
        if tag == "style":
            _check(not list(node), "Invalid SVG style element.")
            _check(not _UNSAFE_STYLE.search(_LOCAL_URL.sub("", node.text or "")),
                   "External or active SVG style.")
        for key, value in node.attrib.items():
            name = key.rsplit("}", 1)[-1].lower()
            _check(not name.startswith("on") and name not in {"base", "src"},
                   "Unsafe SVG attribute.")
            if name == "href":
                if re.fullmatch(r"#[\w.:-]+", value):
                    continue
                plate = re.fullmatch(r"data:(image/(?:png|jpeg|webp));base64,([a-zA-Z0-9+/=\s]+)", value)
                _check(tag == "image" and plate, "SVG must use local references or embedded images.")
                raster = base64.b64decode("".join(plate[2].split()), validate=True)
                ext, _ = _detect(io.BytesIO(raster), len(raster), raster_only=True)
                _check(_MIME[ext] == plate[1], "The embedded SVG image type does not match its bytes.")
                hybrid = True
            else:
                _check(not _UNSAFE_STYLE.search(_LOCAL_URL.sub("", value)),
                       "Unsafe or external SVG resource.")
    return {"hybrid": hybrid}


def _detect(file, size, raster_only=False):
    header = _read(file, 0, min(size, 24))
    _check(size >= 12, "Export is empty or incomplete.")
    if header.startswith(b"RIFF") and header[8:12] in (b"WEBP", b"WAVE"):
        return _riff(file, size, header[8:12])
    if header.startswith((_PNG, b"\xff\xd8")):
        _check(size <= 96 * 1024 * 1024, "Image exceeds the 96 MiB inspection limit.")
        data = _read(file, 0, size)
        return (".png", _png(data)) if header.startswith(_PNG) else (".jpg", _jpeg(data))
    if not raster_only:
        if header[4:8] == b"ftyp":
            return _mp4(file, size), {}
        if header.startswith(b"\x1aE\xdf\xa3"):
            _webm(file, size)
            return ".webm", {}
        if header.startswith((b"ID3", b"\xff")):
            _mp3(file, size)
            return ".mp3", {}
        if header.startswith(b"OggS"):
            _ogg(file, size)
            return ".ogg", {}
        if header.lstrip(b"\xef\xbb\xbf \n\r\t").startswith(b"<"):
            _check(size <= 64 * 1024 * 1024, "SVG exceeds the 64 MiB inspection limit.")
            return ".svg", _svg(_read(file, 0, size))
    raise ValueError("Unrecognized export. Download an individual media file, without a ZIP.")


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def inspect_media(path: Path, kind: str) -> dict:
    """Identify an export by its bytes and hash the same unchanged regular file.

    Checks file structure and completeness, without claiming to decode every frame.
    """
    _check(kind in _FORMATS, "Unknown media kind.")
    path = Path(path)
    info = path.lstat()
    _check(stat.S_ISREG(info.st_mode), "Use a regular media file without symlinks.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as file:
        path_stamp = _stamp(info)
        handle_stamp = _stamp(os.fstat(file.fileno()))
        # Windows can report birth time for lstat and change time for fstat
        # (CPython issue 157671). Compare identity, size and mtime across both.
        # Compare each ctime with its own original value after reading.
        _check(handle_stamp[:-1] == path_stamp[:-1], "The export changed before inspection.")
        try:
            ext, details = _detect(file, info.st_size)
        except (ET.ParseError, zlib.error, struct.error, IndexError) as exc:
            raise ValueError("Incomplete or corrupt media file.") from exc
        _check(ext in _FORMATS[kind], f"Expected {kind} media, received {_MIME[ext]}.")
        file.seek(0)
        digest = hashlib.sha256()
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
        _check(file.tell() == info.st_size and handle_stamp == _stamp(os.fstat(file.fileno()))
               and path_stamp == _stamp(path.lstat()), "The export changed during inspection.")
    return {"ext": ext, "mime": _MIME[ext], "size": info.st_size, "sha256": digest.hexdigest(), **details}


def baseline(directory: Path) -> dict:
    """Remember existing top-level names and metadata in memory. Never read their contents."""
    directory = Path(directory)
    _check(stat.S_ISDIR(directory.lstat().st_mode), "Choose a real directory, without symlinks.")
    seen = {}
    for path in directory.iterdir():
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISREG(info.st_mode):
            seen[path.name] = _stamp(info)
    return seen


def wait_for_download(directory: Path, before: dict, kind: str, timeout: float) -> Path:
    """Watch for one *new* completed file. Never choose between matching downloads."""
    _check(kind in _FORMATS, "Unknown media kind.")
    _check(timeout > 0 and math.isfinite(timeout), "Timeout must be positive and finite.")
    directory = Path(directory)
    # A download that was already in progress can be renamed once it completes.
    existing = {stamp[:2] for stamp in before.values() if stamp[1]}

    def candidates():
        return {
            name: stamp for name, stamp in baseline(directory).items()
            if name not in before and stamp[:2] not in existing
            and not name.startswith((".", "~")) and not name.lower().endswith(_TEMP)
        }

    deadline = time.monotonic() + timeout
    settle = min(0.6, timeout / 2)
    pending, quiet_since, checked = {}, 0.0, False
    while True:
        now = time.monotonic()
        current = candidates()
        if current != pending:
            pending, quiet_since, checked = current, now, False
        if current and not checked and now - quiet_since >= settle:
            matches, locked = [], False
            for name in current:
                try:
                    inspect_media(directory / name, kind)
                except OSError:
                    # A writer can keep the completed file locked briefly on Windows.
                    locked = True
                    continue
                except ValueError:
                    continue
                matches.append(directory / name)
            if len(matches) > 1:
                raise ValueError("Multiple matching downloads. Choose the exact file to save.")
            if matches and not locked and current == candidates():
                return matches[0]
            checked = not locked
            quiet_since = time.monotonic()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("No complete matching download. Check the file and save it by path.")
        time.sleep(min(0.1, settle / 2, remaining))
