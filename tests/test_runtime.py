"""Exercise real Git checkouts with a local fixture, a fake uv and a recording launcher."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "flow-takes" / "scripts"))
import runtime

PROJECT = "22222222-3333-4444-5555-666666666666"
RUN = subprocess.run


class RuntimeTests(unittest.TestCase):
    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "Flow Takes"
        self.source = Path(tmp.name) / "origin"
        self.source.mkdir()
        self.start(patch.dict(os.environ, FLOW_TAKES_HOME=str(self.home), GIT_TERMINAL_PROMPT="0"))
        os.environ.pop("FLOW_TAKES_KEY", None)
        os.environ.pop("FLOW_TAKES_PORT", None)
        self.start(patch.object(runtime, "SOURCE", self.source.as_posix()))
        self.git("init", "--initial-branch=flow-takes")
        for relative in ("flow-agent/main.py", "flow-agent/uv.lock", "flow-extension/manifest.json", ".gitignore"):
            path = self.source / relative
            path.parent.mkdir(exist_ok=True)
            path.write_text("config.env\n/flow-extension/pairing.json\n" if relative == ".gitignore" else "fixture\n")
        self.first = self.commit("initial")
        self.start(patch.object(runtime, "REVISION", self.first))
        self.start(patch.object(shutil, "which", return_value="installed"))
        self.start(patch.object(subprocess, "run", side_effect=self.record))
        self.socket = self.start(patch.object(runtime.socket, "socket"))
        self.fail_sync = False
        self.syncs = []
        self.launches = []

    def git(self, *args):
        return RUN(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "-c", "commit.gpgsign=false", *args], cwd=self.source, capture_output=True,
                   text=True, check=True).stdout.strip()

    def commit(self, label):
        (self.source / "flow-agent/main.py").write_text(label + "\n")
        self.git("add", ".")
        self.git("commit", "-m", label)
        return self.git("rev-parse", "HEAD")

    def record(self, args, *, cwd, env, **kwargs):
        if args[0] == "git":
            if args[1] == "clone":
                self.assertEqual(args[-2], self.source.as_posix())
            self.assertNotIn("FLOW_TAKES_KEY", env)
            return RUN(args, cwd=cwd, env=env, **kwargs)
        if args[0] == "uv":
            self.assertEqual(tuple(args), ("uv", "sync", "--locked", "--no-install-project"))
            self.assertEqual(Path(env["UV_PROJECT_ENVIRONMENT"]), self.home / "envs" / runtime.REVISION)
            self.assertTrue((cwd / "uv.lock").is_file())
            self.assertNotIn("FLOW_TAKES_KEY", env)
            self.assertNotIn("SERVER_API_KEY", env)
            self.syncs.append((cwd / "main.py").read_text().strip())
            if self.fail_sync:
                raise subprocess.CalledProcessError(1, args, stderr=b"private diagnostic")
            python = Path(env["UV_PROJECT_ENVIRONMENT"]) / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            python.parent.mkdir(parents=True, exist_ok=True)
            python.touch()
        else:
            self.assertEqual(Path(args[0]), runtime._python(self.home))
            self.assertEqual(list(args[1:]), ["main.py", "--host", "127.0.0.1", "--port", env["OPENAI_API_PORT"]])
            self.assertEqual(cwd, self.home / "runtime/flow-agent")
            self.launches.append(env)
        return subprocess.CompletedProcess(args, 0, stdout=b"")

    def test_explicit_home_works_without_a_user_profile(self):
        with patch.object(Path, "home", side_effect=RuntimeError("No profile")):
            self.assertEqual(runtime.installation()["home"], str(self.home))
            self.assertIsNone(runtime.managed_connection())
            self.assertEqual(runtime.managed_key(), "")

    def test_pin_upgrade_and_failed_sync(self):
        self.assertFalse(runtime.installation()["installed"])
        self.assertFalse(self.home.exists())
        latest = self.commit("latest")
        with patch.dict(os.environ, UV_PROJECT_ENVIRONMENT=str(self.source), FLOW_TAKES_KEY="fixture-token"):
            first = runtime.setup()
        self.assertEqual(first["revision"], self.first)
        self.assertEqual(runtime.setup(), first)
        self.assertEqual(self.syncs, ["initial"])  # The pin, even with a newer branch tip.
        self.assertEqual(self.launches, [])
        self.assertEqual(runtime.managed_key(), "")
        config = self.home / "runtime/flow-agent/config.env"
        config.write_text("personal\n")
        runtime.REVISION = latest
        self.fail_sync = True
        with self.assertRaisesRegex(RuntimeError, "uv sync") as error:
            runtime.setup()
        self.assertNotIn("private diagnostic", str(error.exception))
        self.assertEqual(runtime.installation()["revision"], self.first)
        self.assertEqual((config.parent / "main.py").read_text(), "initial\n")
        self.fail_sync = False
        updated = runtime.setup()
        self.assertEqual(updated["revision"], latest)
        self.assertEqual(updated["extension"], first["extension"])
        self.assertEqual(config.read_text(), "personal\n")
        self.assertTrue((Path(updated["extension"]) / "manifest.json").is_file())

    def test_refuse_unknown_install_and_wrong_pin(self):
        runtime.REVISION = "a" * 40
        with self.assertRaisesRegex(RuntimeError, "git merge-base"):
            runtime.setup()
        self.assertFalse((self.home / "runtime").exists())
        self.assertFalse(self.syncs)
        (self.home / "runtime").mkdir()
        with self.assertRaisesRegex(ValueError, "managed Flow Agent checkout"):
            runtime.setup()

    def test_refuse_local_changes(self):
        runtime.setup()
        entry = self.home / "runtime/flow-agent/main.py"
        entry.write_text("edited\n")
        with self.assertRaisesRegex(ValueError, "local changes"):
            runtime.setup()
        with self.assertRaisesRegex(ValueError, "local changes"):
            runtime.serve(PROJECT)
        self.assertEqual(entry.read_text(), "edited\n")
        self.assertFalse(self.launches)

    def test_foreground_and_private_key(self):
        runtime.setup()
        for invalid in (None, "", "../foo", "https://flow.google.com/" + PROJECT):
            with self.assertRaises(ValueError):
                runtime.serve(invalid)
        self.assertFalse(self.launches)
        self.assertEqual(runtime.managed_key(), "")
        result = runtime.serve(PROJECT)
        key = runtime.managed_key()
        self.assertEqual(len(key), 64)
        self.assertNotIn(key, json.dumps([result, runtime.installation()]))
        if os.name != "nt":
            self.assertEqual((self.home / "server.key").stat().st_mode & 0o777, 0o600)
        runtime.serve(PROJECT)
        for env in self.launches:
            self.assertEqual(env["SERVER_API_KEY"], key)
            self.assertEqual(env["DEFAULT_PROJECT"], PROJECT)
            self.assertEqual(env["FLOW_UPLOAD_PROJECT"], PROJECT)
            self.assertEqual(env["PUBLIC_BASE_URL"], "http://127.0.0.1:8001")
            self.assertEqual(env["FLOW_OUTPUT_DIR"], str(self.home / "output"))
            self.assertEqual(env["FLOW_HISTORY_FILE"], str(self.home / "output/history.json"))
        with patch.dict(os.environ, FLOW_TAKES_KEY="fixture-token"):
            runtime.serve(PROJECT)
            self.assertEqual(self.launches[-1]["SERVER_API_KEY"], "fixture-token")
            self.assertEqual(runtime.managed_key(), key)

    def test_private_connector_pairing_is_stable_across_setup_and_upgrades(self):
        with patch.dict(os.environ, FLOW_TAKES_PORT="17429"):
            report = runtime.setup()
        path = Path(report["extension"]) / "pairing.json"
        pairing = json.loads(path.read_bytes())
        self.assertEqual(pairing["port"], 17429)
        self.assertEqual(report["port"], 17429)
        self.assertRegex(pairing["key"], r"^[0-9a-f]{64}$")
        self.assertNotIn(pairing["key"], json.dumps(report))
        if os.name != "nt":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(report, runtime.setup())
        runtime.REVISION = self.commit("second")
        runtime.setup()
        self.assertEqual(json.loads(path.read_bytes()), pairing)
        runtime.serve(PROJECT)
        env = self.launches[-1]
        self.assertNotEqual(env["SERVER_API_KEY"], pairing["key"])
        self.assertEqual(env["FLOW_PAIRING_KEY"], pairing["key"])
        self.assertEqual(env["PUBLIC_BASE_URL"], "http://127.0.0.1:17429")
        self.assertEqual(runtime.managed_connection(), (env["PUBLIC_BASE_URL"], env["SERVER_API_KEY"]))

    def test_invalid_pairing_blocks_launch_without_logging_its_contents(self):
        path = Path(runtime.setup()["extension"]) / "pairing.json"
        for invalid in ("unrelated", '{"key":"unrelated","port":8001}',
                        json.dumps({"key": "a" * 64, "port": 80})):
            path.write_text(invalid)
            with self.assertRaisesRegex(ValueError, "pairing") as error:
                runtime.serve(PROJECT)
            self.assertNotIn("unrelated", str(error.exception))
        self.assertFalse(self.launches)

    def test_no_takeover_or_key_replacement(self):
        runtime.setup()
        key = self.home / "server.key"
        self.socket.return_value.__enter__.return_value.bind.side_effect = OSError()
        with self.assertRaisesRegex(RuntimeError, "Port 8001"):
            runtime.serve(PROJECT)
        self.assertFalse(key.exists())
        self.socket.return_value.__enter__.return_value.bind.side_effect = None
        key.write_text("unrelated")
        with self.assertRaises(ValueError):
            runtime.serve(PROJECT)
        self.assertEqual(key.read_text(), "unrelated")
        self.assertFalse(self.launches)
