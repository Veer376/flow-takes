"""Stage a static Pages site, including a board built by the installed code path."""

import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "flow-takes"
OUTPUT = ROOT / "build" / "site"


def main():
    if OUTPUT.is_symlink() or OUTPUT.parent.is_symlink():
        raise ValueError("Use a local build directory")
    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    shutil.copytree(ROOT / "website", OUTPUT)
    media = OUTPUT / "media"
    for svg in (SKILL / "assets").glob("*.svg"):
        shutil.copyfile(svg, media / svg.name)
    example = OUTPUT / "example"
    subprocess.run([sys.executable, str(SKILL / "scripts" / "takes.py"), "demo",
                    "--out", str(example)], check=True)
    shutil.rmtree(example / ".flow-takes")
    with ZipFile(media / "island-mail.zip", "w") as archive:
        for f in sorted(example.rglob("*")) + [ROOT / "LICENSE", ROOT / "NOTICE"]:
            if f.is_file():
                name = f.relative_to(example).as_posix() if f.is_relative_to(example) else f.name
                info = ZipInfo(name)
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, f.read_bytes())
    print(f"Preview {OUTPUT / 'index.html'}")


if __name__ == "__main__":
    main()
