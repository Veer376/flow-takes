"""Build the portable skill ZIP and hash each explicitly selected release asset."""

import argparse
import ast
import hashlib
import json
import re
import shutil
import stat
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
NAME = "flow-takes"
RUNTIME = (
    "SKILL.md",
    "agents/openai.yaml",
    "assets/flight.svg", "assets/harbor.svg", "assets/icon.svg", "assets/island.svg", "assets/night.svg",
    "references/browser.md", "references/local.md", "references/project.md", "references/setup.md",
    "scripts/board.py", "scripts/exports.py", "scripts/local_flow.py", "scripts/project.py", "scripts/takes.py",
)


def _check_path(path, *, directory=False):
    # Check parents too. Windows junctions are reparse points on Python 3.10.
    path = path.absolute()
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Refusing linked path {part}")
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError(f"Expected a directory at {path}")
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink > 1 or info.st_size == 0:
        raise ValueError(f"Expected an unlinked, nonempty regular file at {path}")


def _text(path):
    _check_path(path)
    # A Windows checkout may use CRLF. Ship identical UTF-8 text everywhere.
    return path.read_text(encoding="utf-8")


def _version(source):
    versions = [node.value for node in ast.parse(source).body if isinstance(node, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in node.targets)]
    if len(versions) != 1 or not isinstance(versions[0], ast.Constant):
        raise ValueError("Expected a single literal VERSION in takes.py")
    version = versions[0].value
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Expected a numeric major.minor.patch version in takes.py")
    plugin = json.loads(_text(ROOT / ".claude-plugin" / "plugin.json"))
    if not isinstance(plugin, dict) or plugin.get("name") != NAME or plugin.get("version") != version:
        raise ValueError("Plugin name or version does not match the skill")
    return version


def _write_zip(path, files):
    # Store without compression so zlib versions cannot affect release hashes.
    with ZipFile(path, "x") as archive:
        for name, source in sorted(files.items()):
            entry = ZipInfo(f"{NAME}/{name}", date_time=(2000, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (0o100755 if name == "scripts/takes.py" else 0o100644) << 16
            archive.writestr(entry, source.encode("utf-8"))
    with ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise ValueError("Release ZIP failed its integrity check")


def _sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build(assets):
    skill = ROOT / "skills" / NAME
    files = {name: _text(skill / name) for name in RUNTIME}
    files.update({name: _text(ROOT / name) for name in ("LICENSE", "NOTICE")})
    version = _version(files["scripts/takes.py"])
    bundle = f"{NAME}-v{version}.zip"
    names = [bundle]
    for asset in assets:
        name = asset.name
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) or name.endswith(".")
                or re.fullmatch(r"(?i)con|prn|aux|nul|com[0-9]|lpt[0-9]", name.split(".")[0])):
            raise ValueError(f"Use a portable release filename for {name!r}")
        if name.lower() in {n.lower() for n in (*names, "SHA256SUMS")}:
            raise ValueError(f"Duplicate release filename {name}")
        _check_path(asset)
        names.append(name)

    output = ROOT / "dist"
    output.mkdir(exist_ok=True)
    _check_path(output, directory=True)
    names.sort()
    outputs = [*names, "SHA256SUMS"]
    for name in outputs:
        path = output / name
        if path.exists() or path.is_symlink():
            _check_path(path)
    # Complete the build before replacing previous files. Publish the manifest last.
    with tempfile.TemporaryDirectory(dir=output) as temp:
        stage = Path(temp)
        _write_zip(stage / bundle, files)
        for asset in assets:
            shutil.copyfile(asset, stage / asset.name)
        sums = "".join(f"{_sha256(stage / name)}  {name}\n" for name in names)
        (stage / "SHA256SUMS").write_bytes(sums.encode("ascii"))
        for name in outputs:
            (stage / name).replace(output / name)
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset", action="append", type=Path, default=[], metavar="PATH",
                        help="Copy a built release asset into dist/ and include its SHA-256. Repeat as needed.")
    args = parser.parse_args()
    try:
        for name in build(args.asset):
            print(f"dist/{name}")
    except (OSError, SyntaxError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
