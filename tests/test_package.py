"""Build releases in disposable checkouts and run the extracted skill offline."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


class PackageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.skill = self.root / "skills" / "flow-takes"
        self.dist = self.root / "dist"
        self.script = self.root / "scripts/package.py"
        self.plugin = self.root / ".claude-plugin/plugin.json"
        for name in ("LICENSE", "NOTICE", "scripts/package.py", ".claude-plugin/plugin.json"):
            dest = self.root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, dest)
        shutil.copytree(ROOT / "skills/flow-takes", self.skill,
                        ignore=shutil.ignore_patterns("__pycache__", ".*"))
        version = json.loads(self.plugin.read_text(encoding="utf-8"))["version"]
        self.bundle = self.dist / f"flow-takes-v{version}.zip"

    def python(self, *args, error=False):
        result = subprocess.run([sys.executable, "-B", *map(str, args)], cwd=self.root,
                                env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                                capture_output=True, encoding="utf-8", timeout=30, check=False)
        self.assertEqual(result.returncode, 2 if error else 0, result.stderr)
        return result.stderr if error else result.stdout

    def test_reproducible_skill_only_zip_runs_the_offline_demo(self):
        expected = {p.relative_to(self.skill).as_posix() for p in self.skill.rglob("*") if p.is_file()}
        expected.update({"LICENSE", "NOTICE"})
        for name in ("AGENTS.md", ".env", "scripts/__pycache__/demo.pyc", "scripts/private.py",
                     "references/notes.md", "assets/draft.svg", "tests/test.py"):
            extra = self.skill / name
            extra.parent.mkdir(parents=True, exist_ok=True)
            extra.write_bytes(b"ignore")
        self.python(self.script)
        first = self.bundle.read_bytes()
        skill_md = self.skill / "SKILL.md"
        skill_md.write_bytes(skill_md.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        os.utime(skill_md, (1000000000, 1000000000))
        self.python(self.script)
        self.assertEqual(first, self.bundle.read_bytes())
        with ZipFile(self.bundle) as archive:
            self.assertEqual(archive.namelist(), [f"flow-takes/{name}" for name in sorted(expected)])
            archive.extractall(self.root / "installed")
        cli = self.root / "installed/flow-takes/scripts/takes.py"
        demo = json.loads(self.python(cli, "demo", "--out", "Sample film"))
        self.assertEqual(demo["verified"], 4)
        self.assertTrue(Path(demo["board"]).is_file())

    def test_only_selected_assets_in_manifest_and_unchanged_on_invalid_input(self):
        media = self.root / "media"
        media.mkdir()
        movie, example = media / "film.mp4", media / "island-mail.zip"
        movie.write_bytes(b"\xff\x00\r\n")
        example.write_bytes(b"example")
        self.dist.mkdir()
        (self.dist / "unrelated").write_bytes(b"old")
        self.python(self.script, "--asset", example, "--asset", movie)
        self.assertEqual((self.dist / movie.name).read_bytes(), movie.read_bytes())
        self.assertEqual((self.dist / example.name).read_bytes(), example.read_bytes())
        sums = self.dist / "SHA256SUMS"
        wanted = [self.dist / name for name in sorted([movie.name, self.bundle.name, example.name])]
        manifest = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in wanted)
        self.assertEqual(sums.read_bytes(), manifest.encode())
        for name in ("SHA256SUMS", self.bundle.name, "FILM.mp4", ".env", "nul.zip"):
            extra = self.root / name
            extra.write_bytes(b"unwanted")
            with self.subTest(name=name):
                self.python(self.script, "--asset", movie, "--asset", extra, error=True)
        self.assertEqual(sums.read_bytes(), manifest.encode())
        self.assertEqual((self.dist / "unrelated").read_bytes(), b"old")

    def test_version_mismatch_and_missing_runtime_file(self):
        plugin = self.plugin.read_bytes()
        self.plugin.write_text('{"name":"flow-takes","version":"mismatch"}', encoding="utf-8")
        self.assertIn("version", self.python(self.script, error=True))
        self.plugin.write_bytes(plugin)
        (self.skill / "scripts/project.py").unlink()
        self.assertIn("project.py", self.python(self.script, error=True))
        self.assertFalse(self.bundle.exists())

    def test_refuses_linked_sources_assets_and_output(self):
        outside = self.root / "outside"
        outside.mkdir()
        linked = self.root / "trailer.mp4"
        try:
            linked.symlink_to(self.root / "LICENSE")
        except OSError as exc:
            self.skipTest(f"Cannot make symlinks here: {exc}")
        self.assertIn("linked", self.python(self.script, "--asset", linked, error=True))
        self.dist.symlink_to(outside, target_is_directory=True)
        self.assertIn("linked", self.python(self.script, error=True))
        self.dist.unlink()
        scripts = self.skill / "scripts"
        scripts.rename(outside / "scripts")
        scripts.symlink_to(outside / "scripts", target_is_directory=True)
        self.assertIn("linked", self.python(self.script, error=True))
        self.assertFalse(self.bundle.exists())
