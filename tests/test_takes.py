"""Offline CLI and browser receipts. No account, browser, server or network needed."""

import hashlib
import importlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import zlib
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import patch

if __package__:
    from .test_exports import SAMPLES
else:
    from test_exports import SAMPLES

SKILL = Path(__file__).resolve().parents[1] / "skills" / "flow-takes"
CLI = SKILL / "scripts" / "takes.py"
sys.path.insert(0, str(CLI.parent))
takes = importlib.import_module("takes")


def png(shade, width=1):
    """One grayscale row. Use stored blocks so different colors have equal file sizes."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, 1, 8, 0, 0, 0, 0)
    pixels = zlib.compress(b"\0" + bytes([shade]) * width, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


class TakesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / "Private shoot"
        self.parser = takes.parser()
        self.frame = self.write("client original.png", png(1))
        network = patch("urllib.request.urlopen", side_effect=AssertionError("Unexpected network call"))
        network.start()
        self.addCleanup(network.stop)

    def write(self, filename, data):
        path = self.root / filename
        path.write_bytes(data)
        return path

    def command(self, *args):
        return takes.main(self.parser.parse_args(list(map(str, args))))

    def cli(self, *args, code=0):
        """Exercise the entry point for streams, JSON, exit codes and process restarts."""
        result = subprocess.run([sys.executable, "-B", str(CLI), *map(str, args)],
                                cwd=self.root, env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                                capture_output=True, encoding="utf-8", timeout=30, check=False)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if code:
            self.assertEqual(result.stdout, "")
            if code == 2:  # argparse usage errors precede the JSON command handler.
                return result.stderr
            error = json.loads(result.stderr)
            self.assertTrue(error["error"])
            return error
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def plan(self, kind, *args, name="shot"):
        return self.command("plan", kind, "--via", "browser", "--out", self.project, "--name", name, *args)

    def start(self, cost, cap, name="shot"):
        return self.command("start", self.project, name, "--credits", cost, "--max-credits", cap)

    def test_explicit_update_check_uses_verified_tls_and_fixed_release_origin(self):
        with patch("urllib.request.urlopen") as get:
            stream = get.return_value.__enter__.return_value
            stream.read.return_value = b'{"tag_name":"v9.10.11","html_url":"https://wrong.invalid/"}'
            latest = self.command("check-update")
            self.assertTrue(latest["update_available"])
            self.assertEqual(latest["release"], "https://github.com/Veer376/flow-takes/releases/tag/v9.10.11")
            self.assertEqual(get.call_args.args[0].full_url,
                             "https://api.github.com/repos/Veer376/flow-takes/releases/latest")
            self.assertTrue(get.call_args.kwargs["context"].check_hostname)
            stream.read.return_value = b'{"tag_name":"v1.0.0/../../other"}'
            with self.assertRaises(ValueError):
                self.command("check-update")

    def test_git_ignores_new_journals_and_preserves_custom_rules(self):
        self.plan("image", "--prompt", "Mountain")
        ignore = self.project / ".flow-takes" / ".gitignore"
        self.assertEqual(ignore.read_text().strip(), "*")
        ignore.write_text("# keep these rules\n*\n")
        self.plan("image", "--prompt", "Lake", name="shore")
        self.assertEqual(ignore.read_text(), "# keep these rules\n*\n")

    def test_offline_demo_preserves_both_middle_shots(self):
        self.assertTrue(self.command("doctor")["offline_ready"])
        result = self.cli("demo", "--out", self.project)
        board = Path(result["board"])
        original = board.read_bytes()
        self.cli("demo", "--out", self.project, code=1)
        self.assertEqual(board.read_bytes(), original)
        rows = self.cli("status", self.project)["takes"]
        self.assertEqual([(r["name"], r["rev"]) for r in rows],
                         [("01-harbor", 1), ("02-flight", 1), ("02-flight", 2), ("03-island", 1)])
        for row, asset in zip(rows, ["harbor", "flight", "night", "island"], strict=True):
            self.assertEqual((row["state"], row["credits"], row["via"]), ("saved", 0, "demo"))
            path = Path(row["files"][0])
            self.assertEqual(path.read_bytes(), (SKILL / "assets" / (asset + ".svg")).read_bytes())
            self.assertIn(path.relative_to(self.project).as_posix().encode(), original)
        self.assertEqual(self.cli("verify", self.project), {"verified": 4, "total_takes": 4, "unfinished": 0})
        self.assertIn(b"<summary>", original)
        self.assertLess(original.index(b"02-flight/take-02/"), original.index(b"02-flight/take-01/"))

    def test_cli_errors_leave_no_active_take(self):
        self.cli("status", self.project, code=1)
        self.assertFalse(self.project.exists())
        error = self.cli("plan", "video", "--out", self.project, "--name", "shot", "--prompt", "Pour",
                         "--duration", 6, "--start", "missing.png", code=1)
        self.assertFalse(error["submitted"])
        self.assertIn("draft", error["next"].lower())
        plan = self.cli("plan", "video", "--out", self.project, "--name", "shot", "--prompt", "Pour",
                        "--duration", 6, "--start", self.frame.name)
        self.assertFalse(plan["submitted"])
        self.assertEqual(plan["rev"], 1)
        self.assertEqual(plan["request"]["inputs"], {"start": str(self.frame)})
        self.assertEqual(plan["request"]["options"], {"duration": 6})
        for flag, missing in [("--credits", "--max-credits"), ("--max-credits", "--credits")]:
            self.assertIn(missing, self.cli("start", self.project, "shot", flag, 1, code=2))
        self.cli("start", self.project, "shot", "--credits", 6, "--max-credits", 5, code=1)
        self.assertEqual(self.cli("show", self.project, "shot")["state"], "planned")

    def test_incompatible_inputs_are_rejected_before_planning(self):
        video = self.write("cut.mp4", SAMPLES[".mp4"])
        for kind, args in [
            ("video", ["--prompt", "  "]),
            ("video", ["--prompt", "Pan", "--duration", 0]),
            ("video", ["--prompt", "Pan", "--end", self.frame]),
            ("video", ["--prompt", "Pan", "--start", self.frame, "--ref", self.frame]),
            ("video", ["--prompt", "Pan", "--start", self.frame, "--source", video]),
            ("video", ["--prompt", "Pan", "--start-id", "other-service"]),
            ("video", ["--prompt", "Pan", "--source", self.frame]),
            ("image", ["--prompt", "Sky", "--ref", video]),
            ("image", ["--prompt", "Sky", "--seed", 2**32]),
            ("image", ["--prompt", "Sky", "--loop"]),
            ("layers", []), ("upload", []),
        ]:
            with self.subTest(kind=kind, args=args), self.assertRaises(ValueError):
                self.plan(kind, *args)
        self.assertEqual(self.command("status", self.project)["takes"], [])

    def test_quote_guards_and_changed_reference_with_same_size_and_mtime(self):
        other = self.write("second.png", png(2))
        plan = self.plan("image", "--prompt", "Sky", "--ref", other, "--ref", self.frame, "--seed", 0)
        self.assertEqual(plan["request"]["inputs"]["refs"], [str(other), str(self.frame)])
        for cost, cap in [(-1, 3), (0, -1), (4, 3)]:
            with self.subTest(cost=cost, cap=cap), self.assertRaises(ValueError):
                self.start(cost, cap)
        before = self.frame.stat()
        self.frame.write_bytes(png(3))
        os.utime(self.frame, ns=(before.st_atime_ns, before.st_mtime_ns))
        with self.assertRaisesRegex(ValueError, "changed"):
            self.start(3, 3)
        self.assertEqual(self.command("show", self.project, "shot")["state"], "planned")
        self.frame.write_bytes(png(1))
        started = self.start(3, 3)
        self.assertEqual((started["credits"], started["max_credits"], started["state"]), (3, 3, "started"))

    def test_failed_download_recovers_once_after_restart(self):
        self.plan("video", "--prompt", "Rising steam", "--start", self.frame, "--duration", 6)
        args = ("start", self.project, "shot", "--credits", 7, "--max-credits", 9)
        download = self.write("browser download.bin", SAMPLES[".mp4"][:-1])
        self.cli("save", self.project, "shot", download, code=1)
        started = self.cli(*args)
        error = self.cli("save", self.project, "shot", download, code=1)
        self.assertIn("recover", error["next"].lower())
        self.cli(*args, code=1)
        with self.assertRaises(ValueError):
            self.plan("video", "--prompt", "Again", "--retake")
        with self.assertRaises(ValueError):
            self.command("resume", self.project, "shot")
        self.assertEqual(self.cli("status", self.project)["takes"], [started])
        self.assertEqual(list((self.project / "shot").glob("*")), [])

        download.write_bytes(SAMPLES[".mp4"])
        saved = self.cli("save", self.project, "shot", download)
        self.assertEqual((saved["credits"], saved["max_credits"], saved["rev"]), (7, 9, 1))
        path = self.project / "shot" / "take-01" / "shot.mp4"
        self.assertEqual(saved["files"], [str(path)])
        download.write_bytes(SAMPLES[".webm"])
        self.cli("save", self.project, "shot", download, code=1)
        self.assertEqual(path.read_bytes(), SAMPLES[".mp4"])
        self.assertEqual(self.cli("verify", self.project), {"verified": 1, "total_takes": 1, "unfinished": 0})

    def test_failed_final_rename_rolls_back_the_receipt_and_removes_staging(self):
        self.plan("image", "--prompt", "Dawn")
        started = self.start(2, 2)
        destination = self.project / "shot" / "take-01"
        rename = Path.rename

        def fail_final_rename(source, target):
            if target == destination:
                raise OSError("Disk full")
            return rename(source, target)

        args = ("save", self.project, "shot", self.frame)
        with patch.object(Path, "rename", fail_final_rename), self.assertRaisesRegex(OSError, "Disk full"):
            self.command(*args)
        self.assertEqual(self.command("status", self.project)["takes"], [started])
        self.assertEqual(list(destination.parent.iterdir()), [])
        saved = self.command(*args)
        self.assertEqual(Path(saved["files"][0]).read_bytes(), self.frame.read_bytes())

    def test_watch_only_reports_a_candidate(self):
        self.plan("image", "--prompt", "Dawn")
        args = ("watch", self.project, "shot", "--dir", self.root, "--timeout", 3)
        with self.assertRaises(ValueError):
            self.command(*args)
        started = self.start(1, 1)
        candidate = self.root / "completed.png"

        def download(directory, before, kind, timeout):
            self.assertEqual((directory, kind, timeout), (self.root, "image", 3))
            self.assertIn(self.frame.name, before)
            self.assertNotIn(candidate.name, before)
            candidate.write_bytes(png(5))
            return candidate

        progress = StringIO()
        with patch.object(takes, "wait_for_download", side_effect=download), redirect_stderr(progress):
            result = self.command(*args)
        self.assertIn("Watching now", progress.getvalue())
        self.assertEqual(result["candidate"], str(candidate))
        self.assertFalse(result["saved"])
        self.assertEqual(self.command("status", self.project)["takes"], [started])

    def test_retake_starts_fresh_and_board_keeps_private_fields_out(self):
        prompt = 'Say “Été” exactly <script>private-prompt</script>'
        self.plan("video", "--prompt", prompt, "--model", "private-model", "--start", self.frame,
                  "--duration", 6, "--aspect", "16:9")
        self.assertEqual(self.command("show", self.project, "shot")["request"]["prompt"], prompt)
        args = ("start", self.project, "shot", "--credits", 98765, "--max-credits", 98765)
        for flag, text in [("--destination", "user@example.invalid"), ("--settings", "https://example.invalid")]:
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                self.command(*args, flag, text)
        self.command(*args, "--destination", "private-project", "--settings", "private-settings")
        receipt = self.command("show", self.project, "shot")
        self.assertEqual((receipt["destination"], receipt["settings"]), ("private-project", "private-settings"))
        brief = self.command("status", self.project)["takes"][0]
        for key in ("request", "destination", "settings"):
            self.assertNotIn(key, brief)
        video = self.write("private-download.mp4", SAMPLES[".mp4"])
        first = self.command("save", self.project, "shot", video)
        with self.assertRaises(ValueError):
            self.plan("video", "--prompt", "New")
        second = self.plan("video", "--retake", "--prompt", "private-revision")
        self.assertEqual((second["rev"], second["request"]["inputs"], second["request"]["options"]), (2, {}, {}))
        board = Path(self.command("board", self.project)["board"]).read_text(encoding="utf-8")
        self.assertIn('<video ', board)
        self.assertIn('src="shot/take-01/shot.mp4"', board)
        self.assertIn("PLANNED", board)
        for private in ("private-prompt", "private-revision", "private-model", "private-project", "private-settings",
                        "98765", self.frame.name, video.name, str(self.root), ".flow-takes",
                        hashlib.sha256(video.read_bytes()).hexdigest()):
            self.assertNotIn(private, board)
        self.assertEqual(self.command("status", self.project)["takes"][0], first)
        self.assertEqual(self.command("verify", self.project), {"verified": 1, "total_takes": 2, "unfinished": 1})

    def test_import_and_verify_detect_earlier_take_replaced_by_valid_media(self):
        args = ("import", "image", "--out", self.project, "--name", "Cover")
        with self.assertRaises(ValueError):
            self.command(*args, "--retake", self.frame)
        first = Path(self.command(*args, self.frame)["files"][0])
        other = self.write("day.bin", png(8))
        with self.assertRaises(ValueError):
            self.command(*args, other)
        second = Path(self.command(*args, "--retake", other)["files"][0])
        self.assertEqual(first, self.project / "cover" / "take-01" / "cover.png")
        self.assertEqual(second, self.project / "cover" / "take-02" / "cover.png")
        self.assertEqual((first.read_bytes(), second.read_bytes()), (png(1), png(8)))
        board = Path(self.command("board", self.project)["board"])
        original = board.read_bytes()
        first.write_bytes(png(9))
        for command in ("verify", "board"):
            with self.assertRaisesRegex(ValueError, "changed"):
                self.command(command, self.project)
        self.assertEqual(board.read_bytes(), original)
        first.unlink()
        with self.assertRaises(OSError):
            self.command("verify", self.project)
        self.assertEqual(second.read_bytes(), png(8))
        self.assertEqual(self.frame.read_bytes(), png(1))

    def test_existing_take_directory_and_unrelated_board_are_preserved(self):
        self.project.mkdir()
        board = self.project / "takes.html"
        board.write_bytes(b"My notes")
        self.plan("image", "--prompt", "Glass")
        self.start(0, 0)
        conflict = self.project / "shot" / "take-01" / "shot.png"
        conflict.parent.mkdir(parents=True)
        conflict.write_bytes(b"Existing export")
        with self.assertRaises(ValueError):
            self.command("save", self.project, "shot", self.frame)
        with self.assertRaises(ValueError):
            self.command("board", self.project)
        self.assertEqual(board.read_bytes(), b"My notes")
        self.assertEqual(conflict.read_bytes(), b"Existing export")
        self.assertEqual(self.command("show", self.project, "shot")["state"], "started")

    def test_layer_export_is_all_or_nothing_and_preserves_order(self):
        self.plan("layers", "--source", self.frame)
        started = self.start(0, 0)
        args = ("save", self.project, "shot", self.frame)
        for bad in [png(1), png(2, width=2), SAMPLES[".jpg"], png(4)[:-1]]:
            with self.subTest(data=bad[:20]):
                with self.assertRaises(ValueError):
                    self.command(*args, self.write("second.png", bad))
                self.assertEqual(self.command("status", self.project)["takes"], [started])
                self.assertEqual(list((self.project / "shot").glob("*")), [])
        saved = self.command(*args, self.write("second.png", png(2)))
        paths = list(map(Path, saved["files"]))
        self.assertEqual([p.name for p in paths], ["layer-01.png", "layer-02.png"])
        self.assertEqual([p.read_bytes() for p in paths], [png(1), png(2)])
        self.assertEqual(self.command("verify", self.project)["verified"], 2)

    def test_music_variations_share_one_receipt_and_remain_in_order(self):
        plan = self.plan("music", "--prompt", "Quiet loop", "--loop")
        self.assertTrue(plan["request"]["options"]["loop"])
        self.start(1, 1)
        first = self.write("second by name.bin", SAMPLES[".wav"])
        second = self.write("first by name.bin", SAMPLES[".m4a"])
        saved = self.command("save", self.project, "shot", first, second)
        self.assertEqual([Path(p).name for p in saved["files"]], ["shot-01.wav", "shot-02.m4a"])
        self.assertEqual(self.command("verify", self.project), {"verified": 2, "total_takes": 1, "unfinished": 0})
        board = Path(self.command("board", self.project)["board"]).read_text(encoding="utf-8")
        self.assertEqual(board.count("<audio "), 2)
        self.assertLess(board.index("shot-01.wav"), board.index("shot-02.m4a"))

    def test_confirmed_upload_uses_a_label_and_no_file(self):
        self.plan("upload", "--source", self.frame)
        finish = ("finish-upload", self.project, "shot", "--label")
        with self.assertRaises(ValueError):
            self.command(*finish, "premature")
        self.start(0, 0)
        with self.assertRaises(ValueError):
            self.command("save", self.project, "shot", self.frame)
        with self.assertRaises(ValueError):
            self.command(*finish, "   ")
        label = "Kettle & <script>test</script>"
        row = self.command(*finish, label)
        self.assertEqual((row["label"], row["state"], row["files"]), (label, "saved", []))
        with self.assertRaises(ValueError):
            self.command(*finish, "replacement")
        board = Path(self.command("board", self.project)["board"]).read_text(encoding="utf-8")
        self.assertNotIn("<script>", board)
        self.assertNotIn(self.frame.name, board)
        self.assertEqual(self.command("verify", self.project), {"verified": 0, "total_takes": 1, "unfinished": 0})

    def test_shot_names_stay_in_the_project(self):
        for name in ("", ".", "..", "../escape", "nested/shot", r"nested\shot", str(self.root / "escape"),
                     "NUL", "CoM1", "lpt9", "a" * 65):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.plan("image", "--prompt", "Sky", name=name)
        self.assertFalse((self.root / "escape").exists())
        self.assertEqual(self.command("status", self.project)["takes"], [])

    def test_symlinks_cannot_redirect_exports_or_the_board(self):
        outside = self.root / "outside"
        outside.mkdir()
        self.plan("image", "--prompt", "Sky")
        self.start(0, 0)
        shot = self.project / "shot"
        try:
            shot.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("This system requires privileges to create test symlinks.")
        with self.assertRaises(ValueError):
            self.command("save", self.project, "shot", self.frame)
        shot.unlink()
        shot.mkdir()
        (shot / "take-01").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.command("save", self.project, "shot", self.frame)
        (shot / "take-01").unlink()
        (self.project / "takes.html").symlink_to(outside / "page")
        with self.assertRaises(ValueError):
            self.command("board", self.project)
        self.assertEqual(list(outside.iterdir()), [])

    def test_concurrent_starts_and_saves_have_exactly_one_winner(self):
        self.plan("image", "--prompt", "Morning")
        project = takes.Project(self.project)

        def race(operation):
            ready = threading.Barrier(2, timeout=10)

            def contender(index):
                client = takes.Project(self.project)
                row = client.get("shot")
                ready.wait()  # Both clients have read the same pre-transition state.
                try:
                    return operation(client, row, index)
                except ValueError:
                    return None

            with ThreadPoolExecutor(max_workers=2) as pool:
                winners = [row for row in pool.map(contender, [0, 1]) if row is not None]
            self.assertEqual(winners, [project.get("shot")])
            return winners[0]

        started = race(lambda client, row, i: client.start(row, "browser", i + 1, 2))
        self.assertEqual(started["state"], "started")
        sources = [self.frame, self.write("other.jpg", SAMPLES[".jpg"])]
        saved = race(lambda client, row, i: client.save(row, [sources[i]]))
        self.assertEqual((saved["state"], saved["credits"]), ("saved", started["credits"]))
        self.assertEqual(project.verify(), {"verified": 1, "total_takes": 1, "unfinished": 0})
        self.assertEqual(list((self.project / "shot").iterdir()), [self.project / "shot" / "take-01"])
        exported = list((self.project / "shot" / "take-01").iterdir())
        self.assertEqual(len(exported), 1)
        self.assertIn(exported[0].read_bytes(), [s.read_bytes() for s in sources])

    def test_stale_row_cannot_start_a_new_revision(self):
        self.plan("image", "--prompt", "Morning")
        project = takes.Project(self.project)
        old = project.get("shot")
        self.command("abandon", self.project, "shot")
        self.plan("image", "--prompt", "Night", "--retake")
        with self.assertRaises(ValueError):
            project.start(old, "browser", 1, 1)
        rows = self.command("status", self.project)["takes"]
        self.assertEqual([(r["rev"], r["state"]) for r in rows], [(1, "abandoned"), (2, "planned")])


if __name__ == "__main__":
    unittest.main()
