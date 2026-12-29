"""Network-free checks of export receipts and download selection."""

import base64
import hashlib
import importlib
import io
import math
import struct
import sys
import tempfile
import unittest
import wave
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "flow-takes" / "scripts"))
exports = importlib.import_module("exports")

# Tiny, real samples encoded once with ffmpeg (16x16 solid red or 0.12s silence).
# Only these fixed test bytes are inflated. The CLI needs no codecs or network.
SAMPLES = {ext: zlib.decompress(base64.b64decode(body)) for ext, body in {
    ".mp4": (
        "eJyVU0Fr1EAUfpPY1oNC1Bx66CHiHoSui1trwdtCLwuK2IOCINh0J3FDM5sw8zaoCK5QQQ/+EG+i6C/oSfCu"
        "N4968x/U9yYbdjZgwUlevvcmb9773psZAIhSfFZmplAAHjCS7JBsqXK7D+BvqqKoACBX1VjC0vB/WRD2XQyx"
        "7NW2B3Dq8OjtoY4PSX+Ehzanf0r0/8sbzAXEVyWzmJRIyXZdW/Z7/9jCtbHMdfOnymTiej4guxjGE5kn7COm"
        "KpukpISVskFdCh1Z/9uQOkkdiuemOo9qXdw0eJCT/tugkY7PD9qM6p8NCOgZEg4bj4t34mq0c6PX7/Wv9yNV"
        "Jk+2l1esn5zQ93FipGHTn81mdynwGcJBdMFOnR+wrNBMjyJ+YHaf316q04sIjt+9gW9w5IUjMj+6+VZpifCY"
        "Vhmbck6YJTxAjeAEZx+DaNxSqPCRY4dkP2+Xa3BUOPZVVSVPCSPUFpsmtRsVTyXyjj9UiUUel93dpROh47LM"
        "3UXdLDdMuvMeC066IWO72AanstOmbDJf0FXhnQ1UOnZ3T9Jx5vkO1vO3FuT82/bEU6Gingkxldhi3kE9nZDf"
        "CtRX4cibN4fk7Fy6iohR2E8QrBF8Cfb3Xq9+7776yca9P1deMu7tM8KuSjXXsImEYsHTRWj4CUuMStJNz3f/"
        "Alz+i6E="
    ),
    ".webm": (
        "eJyTcr2/eL5TWyOj03cg/tTI4vS5kcOpqaU8NSnXqb2Ryam1kUkiuCGd8T8ECPrOLlntu7s7eHWLqOfKtOA1"
        "jQshPLGQddlA3mnf3T1AnlDI4fTgNU2MEm8YGcAgg4FOAOSqpVrXNzbzOzn4NvT4JJalmRnrGeoZGhiGO6Jw"
        "QS4+sQ7qPvvrjYzFRzuSPk7xM9534uGcRgalrXOaS/NSOhoZ2lrD4sMCLJobGZUfN7cwJUUxPJiwoVFgV6PA"
        "rEam0A0toTsbGUEevlZcPD/5QEP6iZmui9td/Zz9XVyDXNpR7Cwu3ph8oDsZYVH6iQXIiicDFSfDFCvkZCaV"
        "FVTIO28r/fC8kWHx3kYGhoYPTAxzGbUEGAQYGNw5Wls7Wls6mJiYSlcx/2D+xcTrK8Hw72/e5/+PZ5obHPnf"
        "l/v/Y6INn8aJ/x8DGRZPbWTQYNjIyMAqsIZBgkEiQv8LAwcDWDgAUxgA7aqoEQ=="
    ),
    ".m4a": (
        "eJyVU7FKA0EQnb0kaqESNKKFxQkRBDUYIwG7gBYW6URBtDmzdyTkNhd2J4daSEoLP8NG8BMEGyu/wdb/cHaT"
        "M3sxRFxueDOzM7tvZvYAwA3wtttSkQBwQCNJlWRfdA/K5HsVURQDQCjiJofUejk2wMw3WiwdNW7XYOpyKOEN"
        "pdcm/Qrb5s7MlNONj/37XnYpeMsjxRV8cl1n78bYbfJQJjsq6nXsyFOy+YnX4aGvY9iMaHUCUvJKpA4t8oF/"
        "nUs/sOjN92ToDvUPhdch4b1Cxa2YDg3C+1USg/yIKlR9xZVWMv1+f5M2s4SrtRUTufCgJUee3NLc+RfMkMao"
        "zVC4RolgxRjmiMpiTrZqWHaB7Lt0u3RMI7LsLRH7N4QuSoMJ8/EBeT2OurIL4WNS4YbdbhqR9Lrd0E7aaYVK"
        "ky4+YxSZlnom2Rxe9+KgWimVS+U9ervwRG/XjEMETbulj/S+tL+IA//hiJzzCZDVyrIzLBgDjmPM6yj1O8ho"
        "9yzJS5IzxOzfqHMMVgQV8KmZN36YO3u1Rbbmzk4SSjkSgdQlbyMhG5VlIyTlMPNzUAdkMqKjb+M6erg="
    ),
    ".ogg": (
        "eJzzT08PZmBigIIMgzmmIFon/PYbRmH/gtJij9TEFEZGC8aG3WAF/iDlDMjKGYH0g6SSl4w2IOUhienFPEAR"
        "n8SyNDNjPUM9QwNDkAoZIE7NS85PSS2yBcolw+QUcjKT8oH6wOay7BBHmAtyE7tFSDw7MwT8+P8PEwEABhE4"
        "pw=="
    ),
    ".mp3": (
        "eJzzdDFmYQABpZDgYFcgzcfAwOyTWJZmZqxnqGdoYMiAAP9/BxxhYD7AwLgEyFFgYDBpYGBg8XH0dTXRMwgl"
        "BZCjhwbg/++gI7HNaP4hy6RB5KGFox7CBoadhwYJGHYeAgAk7J2f"
    ),
    ".png": (
        "eJzrDPBz5+WS4mJgYOD19HAJAtICIMzBBCQnTMwwA1KcBR6RxUCaEYz9VY9cAzLEPV0cQyrmJP857iCVoBj4"
        "d0VbIK+zBzNDNj+jzaQnLqJAJQyern4u65wSmgC0cxaS"
    ),
    ".jpg": (
        "eJz7f+P/AwYBLzdPNwZGJgYGRiBk+P+Pgd8nsSzZzFjPUM/QwJDh/20GZwYOFhBgBQM2ZMDOzs7BwQEkQUwg"
        "i4OTkxNCcXFx8fBwc/Px8QkKivw/wuDDwAg0HgWwMaILsbELoCtiEMQQ+X+AQZCDQYBBgJlRiYFJkIFZkOH/"
        "LQYeZkYgB8i2Z+hm8K2v/38TAGuJGKs="
    ),
}.items()}
SAMPLES[".webp"] = base64.b64decode("UklGRhwAAABXRUJQVlA4TA8AAAAvD8ADAAcQ0f/+ByKi/wEA")
silence = io.BytesIO()
with wave.open(silence, "wb") as audio:
    audio.setparams((1, 2, 8000, 0, "NONE", ""))
    audio.writeframes(b"\0" * 640)
SAMPLES[".wav"] = silence.getvalue()
SAMPLES[".svg"] = b'<svg xmlns="http://www.w3.org/2000/svg"><text x="1" y="2">Day</text></svg>'


class ExportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def make(self, content, name="download.bin"):
        path = self.root / name
        path.write_bytes(content)
        return path

    def test_type_is_determined_from_bytes_and_hash_is_exact(self):
        for ext, data in SAMPLES.items():
            with self.subTest(ext=ext):
                kind = next(k for k in ("image", "video", "music", "svg") if ext in exports._FORMATS[k])
                path = self.make(data, "download.unknown")
                info = exports.inspect_media(path, kind)
                self.assertEqual(info["ext"], ext)
                self.assertEqual(info["size"], len(data))
                self.assertEqual(info["sha256"], hashlib.sha256(data).hexdigest())
                if kind == "image":
                    self.assertEqual((info["width"], info["height"]), (16, 16))
                if kind == "svg":
                    self.assertFalse(info["hybrid"])
                if kind in ("image", "video"):
                    self.assertEqual(info, exports.inspect_media(path, "upload"))
                with self.assertRaises(ValueError):
                    exports.inspect_media(path, "video" if kind != "video" else "music")

    def test_truncated_and_empty_files_never_pass(self):
        for ext, data in SAMPLES.items():
            kind = next(k for k in ("image", "video", "music", "svg") if ext in exports._FORMATS[k])
            for size in {0, 5, 12, len(data) // 2, len(data) - 1}:
                with self.subTest(ext=ext, size=size), self.assertRaises(ValueError):
                    exports.inspect_media(self.make(data[:size]), kind)

    def test_errors_archives_and_fake_container_headers(self):
        for data in [
            b"<html><title>Sign in</title></html>", b'{"error":"unauthorized"}',
            b"PK\x03\x04" + b"a" * 200, b"\0\0\0\x10ftypisom\0\0\0\0",
            b"\x89PNG\r\n\x1a\n" + b"A" * 30, b"\xff\xd8\xff\xe0" + b"A" * 100 + b"\xff\xd9",
            b"ID3" + bytes(24), b"OggS" + bytes(50), b"RIFF\x04\0\0\0WAVE",
        ]:
            for kind in ("upload", "music", "svg"):
                with self.subTest(signature=data[:8], kind=kind), self.assertRaises(ValueError):
                    exports.inspect_media(self.make(data, "movie.mp4"), kind)

    def test_valid_riff_webp_and_alpha_webp(self):
        for encoded in (
            "UklGRjwAAABXRUJQVlA4IDAAAADQAQCdASoQABAAAUAmJaACdLoB+AADsAD+8ut//NgVzXPv9//S4P0uD9Lg/9KQAAA=",
            ("UklGRlQAAABXRUJQVlA4WAoAAAAQAAAADwAADwAAQUxQSAoAAAABB1CGiAhERP8DVlA4ICQAAABwAQCdASoQABAA"
             "AUAmJYwCdAFAAAD++TbOrLUQ5HEx6JgAAAA="),
        ):
            image = exports.inspect_media(self.make(base64.b64decode(encoded)), "image")
            self.assertEqual((image["ext"], image["width"], image["height"]), (".webp", 16, 16))

    def test_layer_must_be_png_and_checksums_are_verified(self):
        path = self.make(SAMPLES[".png"], "layer.jpeg")
        self.assertEqual(exports.inspect_media(path, "layers")["ext"], ".png")
        for bad in (SAMPLES[".jpg"], SAMPLES[".png"] + b"junk",
                    SAMPLES[".png"][:17] + b"\xff" + SAMPLES[".png"][18:]):
            with self.assertRaises(ValueError):
                exports.inspect_media(self.make(bad, "layer.png"), "layers")

    def test_png_rejects_invalid_scanlines_with_valid_zlib_stream_and_crc(self):
        def chunk(name, data):
            return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

        header = chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        for bad in (b"\5abc", b"\0ab", b"\0abcd", b"\0" * 1_000_000):
            data = b"\x89PNG\r\n\x1a\n" + header + chunk(b"IDAT", zlib.compress(bad)) + chunk(b"IEND", b"")
            with self.assertRaises(ValueError):
                exports.inspect_media(self.make(data), "image")

    def test_audio_rejects_a_bad_ogg_checksum(self):
        data = bytearray(SAMPLES[".ogg"])
        data[-1] ^= 1
        with self.assertRaisesRegex(ValueError, "checksum"):
            exports.inspect_media(self.make(data), "music")

    def test_refuse_excessive_png_dimensions_even_with_correct_crc(self):
        data = bytearray(SAMPLES[".png"])
        struct.pack_into(">II", data, 16, 100000, 100000)
        struct.pack_into(">I", data, 29, zlib.crc32(data[12:29]))
        with self.assertRaisesRegex(ValueError, "dimensions"):
            exports.inspect_media(self.make(data), "image")

    def test_svg_can_have_live_text_local_gradients_and_embedded_plates(self):
        plate = base64.b64encode(SAMPLES[".png"]).decode()
        data = f"""<?xml version="1.0" encoding="UTF-8"?>
        <svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">
          <defs><linearGradient id="light"><stop offset="0" stop-color="red"/></linearGradient></defs>
          <style>.title {{fill: url(#light)}}</style>
          <g><image xlink:href="data:image/png;base64,{plate}"/>
          <text class="title">Good morning &amp; hello</text></g>
        </svg>""".encode()
        self.assertTrue(exports.inspect_media(self.make(data), "svg")["hybrid"])

    def test_svg_rejects_active_content_and_external_references(self):
        for inner in (
            '<script>alert("no")</script>', '<g ONLOAD="run()"/>', '<foreignObject/>',
            '<image href="https://example.invalid/picture.png"/>', '<use href="../a.svg#b"/>',
            '<image href="data:image/svg+xml;base64,PHN2Zy8+"/>', '<image href="data:image/png;base64,AAAA"/>',
            '<g style="fill:url(//example.invalid/a)"/>', '<style>@import "font.css"</style>',
            '<style>.a { fill: u&#x72;l(external.svg) }</style>', '<rect style="fill:u\\72l(a)"/>',
            '<g xml:base="https://example.invalid"><use href="#a"/></g>', '<animate/>',
            '<?xml-stylesheet href="local.css"?>', '<use href="javascript:alert(1)"/>',
        ):
            with self.subTest(content=inner), self.assertRaises(ValueError):
                exports.inspect_media(self.make(f"<svg>{inner}</svg>".encode()), "svg")
        with self.assertRaises(ValueError):
            exports.inspect_media(self.make(b'<!DOCTYPE svg [<!ENTITY a "hello">]><svg>&a;</svg>'), "svg")

        with self.assertRaises(ValueError):
            exports.inspect_media(self.make(b'<?xml encoding="utf-7"?><svg><text>Hello</text></svg>'), "svg")

    def test_symlinks_and_directories_are_rejected(self):
        with self.assertRaises(ValueError):
            exports.inspect_media(self.root, "image")
        link = self.root / "pointer.png"
        original = self.make(SAMPLES[".png"])
        try:
            link.symlink_to(original)
        except OSError:
            self.skipTest("This system requires privileges to create test symlinks.")
        with self.assertRaises(ValueError):
            exports.inspect_media(link, "image")
        self.assertNotIn(link.name, exports.baseline(self.root))

    def test_independent_ctimes_must_each_be_stable(self):
        path = self.make(SAMPLES[".png"])
        info = path.lstat()

        def stat_at(offset):
            return SimpleNamespace(st_dev=info.st_dev, st_ino=info.st_ino, st_size=info.st_size,
                                   st_mtime_ns=info.st_mtime_ns, st_ctime_ns=info.st_ctime_ns + offset)

        with patch.object(exports.os, "fstat", side_effect=[stat_at(1), stat_at(1)]):
            self.assertEqual(exports.inspect_media(path, "image")["ext"], ".png")
        with patch.object(exports.os, "fstat", side_effect=[stat_at(1), stat_at(2)]):
            with self.assertRaisesRegex(ValueError, "changed during"):
                exports.inspect_media(path, "image")
        changed = stat_at(0)
        changed.st_ino += 1
        with patch.object(exports.os, "fstat", return_value=changed):
            with self.assertRaisesRegex(ValueError, "changed before"):
                exports.inspect_media(path, "image")

    def test_changing_export_does_not_produce_receipt(self):
        path = self.make(SAMPLES[".png"])
        detect = exports._detect

        def mutate(*args):
            info = detect(*args)
            with path.open("ab") as out:
                out.write(b"extra")
            return info

        with patch.object(exports, "_detect", side_effect=mutate), self.assertRaises(ValueError):
            exports.inspect_media(path, "image")

    def watch(self, before, change=lambda elapsed: None):
        # Simulate a slow browser without timing-dependent threads or sleeps.
        class Clock:
            elapsed = 0.0

            def monotonic(self):
                return self.elapsed

            def sleep(self, delay):
                self.elapsed += delay
                change(self.elapsed)

        with patch.object(exports, "time", Clock()):
            return exports.wait_for_download(self.root, before, "image", 2.0)

    def test_download_ignores_existing_hidden_partial_and_wrong_kind(self):
        self.make(SAMPLES[".png"], "previous.png")
        before = exports.baseline(self.root)
        for name in ("previous.png", "t.png.crdownload", "t.png.part", ".hidden.png", "t.tmp"):
            self.make(SAMPLES[".jpg"], name)
        self.make(SAMPLES[".mp4"], "other.mp4")
        self.make(b"broken", "broken.png")
        expected = self.make(SAMPLES[".webp"], "new.jpg")
        self.assertEqual(self.watch(before), expected)

    def test_download_ignores_preexisting_partial_after_rename(self):
        path = self.make(SAMPLES[".png"], "already-started.png.crdownload")
        before = exports.baseline(self.root)
        if not path.stat().st_ino:
            self.skipTest("File identity is unavailable on this filesystem.")
        path.rename(self.root / "already-started.png")
        with self.assertRaises(TimeoutError):
            self.watch(before)

    def test_download_retries_a_locked_file_without_a_second_click(self):
        path = self.make(SAMPLES[".png"])
        with patch.object(exports, "inspect_media", side_effect=[PermissionError("locked"), {}]):
            self.assertEqual(self.watch({}), path)

    def test_download_waits_for_complete_and_stable_data(self):
        path = self.make(SAMPLES[".png"][:32])

        def finish(elapsed):
            if elapsed >= 0.8 and path.stat().st_size == 32:
                path.write_bytes(SAMPLES[".png"])

        self.assertEqual(self.watch({}, finish), path)
        self.assertEqual(path.read_bytes(), SAMPLES[".png"])

    def test_download_refuses_ambiguous_results(self):
        self.make(SAMPLES[".png"], "a.png")

        def second(elapsed):
            if elapsed >= 0.3 and not (self.root / "b.jpg").exists():
                self.make(SAMPLES[".jpg"], "b.jpg")

        with self.assertRaisesRegex(ValueError, "Multiple"):
            self.watch({}, second)

    def test_download_timeout_and_bad_parameters(self):
        self.make(SAMPLES[".png"][:-1])
        with self.assertRaises(TimeoutError):
            self.watch({})
        for timeout in (0, -1, math.inf, math.nan):
            with self.assertRaises(ValueError):
                exports.wait_for_download(self.root, {}, "video", timeout)
        with self.assertRaises(ValueError):
            exports.wait_for_download(self.root, {}, "unknown", 1.0)


if __name__ == "__main__":
    unittest.main()
