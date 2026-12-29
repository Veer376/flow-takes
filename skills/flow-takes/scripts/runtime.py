"""Explicit, pinned Flow Agent install and foreground launcher. No sign-in or generation."""

import json
import os
import re
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

SOURCE = "https://github.com/Veer376/flow-agent.git"
REVISION = "e01c8b56e73fd45e64a8616088e44c56ed2084bf"  # Reviewed commit on flow-takes.


def _real_directory(path):
    if not os.path.lexists(path):
        return False
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Expected an ordinary directory in the Flow Takes installation.")
    return True


def _home():
    configured = os.environ.get("FLOW_TAKES_HOME")
    home = Path(configured).expanduser() if configured is not None else Path.home() / ".local/share/flow-takes"
    if not home.is_absolute() or str(home).startswith(("//", "\\\\")):
        raise ValueError("FLOW_TAKES_HOME must be an absolute local path.")
    if _real_directory(home) and os.name != "nt":
        info = home.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise ValueError("Use a Flow Takes directory owned and writable only by this user.")
    return home


def _python(home):
    # Give each lockfile its own environment so a failed update cannot break the active server.
    venv = home / "envs" / REVISION
    _real_directory(venv.parent)
    _real_directory(venv)
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _environment():
    env = os.environ.copy()
    for name in ("FLOW_TAKES_KEY", "FLOW_PAIRING_KEY", "SERVER_API_KEY", "API_KEY", "OPENAI_API_KEY",
                 "VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME", "GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE",
                 "UV_PROJECT", "UV_PROJECT_ENVIRONMENT", "UV_ACTIVE", "UV_WORKING_DIRECTORY"):
        env.pop(name, None)
    return env


def _run(cwd, *args, **settings):
    env = _environment()
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", **settings)
    try:
        result = subprocess.run(args, cwd=cwd, env=env, check=True, timeout=300,
                                stdin=subprocess.DEVNULL, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError(f"Flow Agent failed at {args[0]} {args[1]}. Check the install and connection.") from None
    return result.stdout.decode("utf-8", errors="replace").strip()


def _revision(repo):
    if not _real_directory(repo):
        return None
    if not _real_directory(repo / ".git") or _run(repo, "git", "remote", "get-url", "origin") != SOURCE:
        raise ValueError("The existing runtime folder is not a managed Flow Agent checkout.")
    if _run(repo, "git", "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("The runtime checkout has local changes. Preserve them before running setup or serve.")
    return _run(repo, "git", "rev-parse", "HEAD")


def _pairing(home, *, create=False):
    """Provision once in the private unpacked folder, outside Git and the public package."""
    repo = home / "runtime"
    extension = repo / "flow-extension"
    if not _real_directory(repo) or not _real_directory(extension):
        return None
    path = extension / "pairing.json"
    if not os.path.lexists(path):
        if not create:
            return None
        raw = os.environ.get("FLOW_TAKES_PORT", "8001")
        if not re.fullmatch("[1-9][0-9]{3,4}", raw) or not 1024 <= int(raw) <= 65535:
            raise ValueError("FLOW_TAKES_PORT must be a loopback port from 1024 to 65535.")
        _run(repo, "git", "check-ignore", "--quiet", "flow-extension/pairing.json")
        data = {"key": secrets.token_hex(32), "port": int(raw)}
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            json.dump(data, stream)
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 200
            or (os.name != "nt" and (info.st_uid != os.getuid() or info.st_mode & 0o077))):
        raise ValueError("Expected a private Flow Agent pairing file.")
    try:
        config = json.loads(path.read_text(encoding="ascii"))
    except ValueError:
        config = None
    if (not isinstance(config, dict) or not isinstance(config.get("key"), str)
            or not re.fullmatch("[0-9a-f]{64}", config["key"])
            or type(config.get("port")) is not int or not 1024 <= config["port"] <= 65535):
        raise ValueError("Invalid Flow Agent pairing file. Check your installation.")
    return config


def managed_connection():
    """Keep the managed server key bound to the port chosen during setup."""
    config = _pairing(_home())
    if config is None:
        return None
    return f"http://127.0.0.1:{config['port']}", managed_key()


def installation():
    """Offline report for doctor, including the Chrome folder even before setup."""
    home = _home()
    repo = home / "runtime"
    git = bool(shutil.which("git"))
    revision = _revision(repo) if git else None
    extension = repo / "flow-extension"
    pairing = _pairing(home) if revision == REVISION else None
    installed = (pairing is not None and revision == REVISION and _python(home).is_file() and (repo / "flow-agent/main.py").is_file()
                 and (extension / "manifest.json").is_file())
    return {"home": str(home), "extension": str(extension), "installed": installed,
            "port": pairing["port"] if pairing else None,
            "revision": revision, "pin": REVISION, "git": git, "uv": bool(shutil.which("uv"))}


def setup():
    """Stage and verify the pin before changing Chrome's stable unpacked-extension path."""
    report = installation()
    if not report["installed"]:
        if not (report["git"] and report["uv"]):
            raise RuntimeError("Install Git and uv, then run setup again.")
        home = _home()
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        repo = home / "runtime"
        with tempfile.TemporaryDirectory(dir=home) as staging:
            source = Path(staging) / "source"
            _run(home, "git", "clone", "--single-branch", "--branch", "flow-takes", "--no-tags",
                 "--no-checkout", SOURCE, str(source))
            _run(source, "git", "merge-base", "--is-ancestor", REVISION, "origin/flow-takes")
            _run(source, "git", "checkout", "--detach", REVISION)
            if (_revision(source) != REVISION or not (source / "flow-extension/manifest.json").is_file()
                    or not (source / "flow-agent/main.py").is_file() or not (source / "flow-agent/uv.lock").is_file()):
                raise RuntimeError("Incomplete or unexpected Flow Agent checkout.")
            venv = _python(home).parent.parent
            _run(source / "flow-agent", "uv", "sync", "--locked", "--no-install-project",
                 UV_PROJECT_ENVIRONMENT=str(venv), UV_PYTHON=sys.executable, UV_PYTHON_DOWNLOADS="never")
            if not _python(home).is_file():
                raise RuntimeError("uv did not install the Flow Agent environment.")
            if _revision(repo) != report["revision"]:
                raise RuntimeError("The runtime changed during setup. Check it before continuing.")
            if report["revision"] is None:
                source.rename(repo)
            else:
                # Keep existing ignored configuration in place. Never force a checkout.
                _run(repo, "git", "fetch", "--no-tags", str(source), "HEAD")
                _run(repo, "git", "checkout", "--no-overwrite-ignore", "--detach", REVISION)
        _pairing(home, create=True)
        report = installation()
        if not report["installed"]:
            raise RuntimeError("Flow Agent setup could not verify the installed revision.")
    report["instructions"] = [
        "In chrome://extensions enable Developer mode and Load unpacked from the extension directory. Reload after updates.",
        "Sign in to Google Flow, open your project and run serve --project-id with its UUID.",
    ]
    return report


def managed_key():
    """Read only a locally generated key. An ordinary offline invocation never creates it."""
    key = _home() / "server.key"
    try:
        info = key.lstat()
    except FileNotFoundError:
        return ""
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != 64
            or (os.name != "nt" and (info.st_uid != os.getuid() or info.st_mode & 0o077))):
        raise ValueError("Expected a private Flow Takes server.key file owned by this user.")
    data = key.read_bytes()
    if not re.fullmatch(b"[0-9a-f]{64}", data):
        raise ValueError("Invalid managed Flow Takes key.")
    return data.decode("ascii")


def _server_key(home):
    if "FLOW_TAKES_KEY" in os.environ:
        key = os.environ["FLOW_TAKES_KEY"]
        if not re.fullmatch(r"[!-~]{1,4096}", key):
            raise ValueError("FLOW_TAKES_KEY must be a single visible ASCII token.")
        return key
    key = managed_key()
    if key:
        return key
    fd = os.open(home / "server.key", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(secrets.token_hex(32).encode("ascii"))
    return managed_key()


def serve(project_id):
    uuid = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
    if not isinstance(project_id, str) or not re.fullmatch(uuid, project_id):
        raise ValueError("Use the UUID of your Google Flow project for --project-id.")
    if not installation()["installed"]:
        raise RuntimeError("Run setup to install the pinned Flow Agent runtime first.")
    home = _home()
    pairing = _pairing(home)
    port = pairing["port"]
    # Never attach a new project to an existing server.
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            raise RuntimeError(f"Port {port} is unavailable. Check for an existing Flow Agent server.") from None
    output = home / "output"
    if not _real_directory(output):
        output.mkdir(mode=0o700)
    if os.name != "nt" and output.stat().st_mode & 0o077:
        raise ValueError("Flow Agent needs an output directory private to this user.")
    env = _environment()
    env.update(DEFAULT_PROJECT=project_id, FLOW_UPLOAD_PROJECT=project_id, SERVER_API_KEY=_server_key(home),
               FLOW_PAIRING_KEY=pairing["key"],
               FLOW_OUTPUT_DIR=str(output), FLOW_HISTORY_FILE=str(output / "history.json"),
               PUBLIC_BASE_URL=f"http://127.0.0.1:{port}",
               OPENAI_API_HOST="127.0.0.1", OPENAI_API_PORT=str(port), NO_PROXY="127.0.0.1,localhost,::1",
               no_proxy="127.0.0.1,localhost,::1", PYTHONDONTWRITEBYTECODE="1")
    command = [_python(home), "main.py", "--host", "127.0.0.1", "--port", str(port)]
    try:
        result = subprocess.run(command, cwd=home / "runtime/flow-agent", env=env)
    except OSError:
        raise RuntimeError("Could not launch the managed Flow Agent interpreter. Check setup.") from None
    except KeyboardInterrupt:
        return {"stopped": True}
    if result.returncode:
        raise RuntimeError(f"Flow Agent stopped with exit code {result.returncode}.")
    return {"stopped": True}
