"""Stage a static Pages site, including a board built by the installed code path."""

import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "flow-takes"
OUTPUT = ROOT / "build" / "site"


def stage_guides():
    """Render shareable links using the homepage's one canonical film and navigation."""
    from html import escape

    templates = ROOT / "scripts" / "pages"
    layout = (templates / "layout.html").read_text(encoding="utf-8")
    home = (OUTPUT / "index.html").read_text(encoding="utf-8")
    origin = "https://veer376.github.io/flow-takes/"

    def fragment(start, end):
        pos = home.index(start)
        return home[pos:home.index(end, pos) + len(end)]

    brand = fragment('<a class="brand"', '</a>').replace('href="./"', 'href="../"')
    footer = fragment('<footer', '</footer>').replace('href="#main"', 'href="../"').replace(
        'href="media/', 'href="../media/')
    film = fragment('<section id="fox"', '</section>').replace('"media/', '"../media/')
    pages = {
        "start": (
            "Install Flow Takes for Codex or Claude Code",
            "Try an offline film project, then connect the local Flow Agent API to your Google Flow credits.",
            "media/share.png", "Flow Takes and a red mail plane in a sunlit bay.",
            '<a href="../fox/">Fox film</a>'),
        "fox": (
            "The Fox Who Stole the Moon · Flow Takes",
            "Watch a ten-second paper fox film. Explore Nano Banana 3 character art, five forest layers and the Flow Music score.",
            "media/fox/leap.webp", "A paper fox leaps for the crescent moon above a forest at dusk.",
            '<a href="../start/">Install</a>'),
    }
    for slug, (title, desc, image, alt, link) in pages.items():
        content = (templates / f"{slug}.html").read_text(encoding="utf-8")
        content = content.replace("<!-- shared film -->", film)
        page = layout.format(title=escape(title), url=origin + slug + "/", description=escape(desc),
                             image=origin + image, alt=escape(alt), brand=brand, next_link=link,
                             content=content, script=slug, footer=footer)
        folder = OUTPUT / slug
        folder.mkdir()
        (folder / "index.html").write_text(page, encoding="utf-8")
    urls = [origin, *(origin + slug + "/" for slug in pages)]
    xml = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    xml.extend(f"  <url><loc>{url}</loc></url>" for url in urls)
    (OUTPUT / "sitemap.xml").write_text("\n".join([*xml, "</urlset>", ""]), encoding="utf-8")


def main():
    if OUTPUT.is_symlink() or OUTPUT.parent.is_symlink():
        raise ValueError("Use a local build directory")
    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    shutil.copytree(ROOT / "website", OUTPUT)
    stage_guides()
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
