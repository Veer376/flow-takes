"""Capture our rendered site and local demo with Chromium, libwebp and ffmpeg.

Run build_site.py first. The page route is served from memory without a network.
These captures are for distribution. The installed skill needs only Python.
"""

import argparse
import json
import mimetypes
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "build/site"
READ_ME = ROOT / ".github/readme"
MEDIA = ROOT / "website/media"
URL = "http://127.0.0.1/"

# Reuse the real demo, type, brand and controls. Condense navigation for small embeds.
BANNER = """
() => {
    const title = document.querySelector('.brand');
    const hero = document.querySelector('.hero');
    document.body.replaceChildren(hero);
    const pitch = hero.querySelector('.pitch');
    pitch.replaceChildren(title, hero.querySelector('h1'), hero.querySelector('.intro'));
    pitch.querySelector('.intro').textContent = 'Use your Google Flow credits from Codex or Claude Code.';
    hero.querySelector('.under').remove();
}
"""
BANNER_CSS = """
* {transition:none!important}
.hero{width:100%;max-width:none;height:100vh;padding:0 5%;grid-template-columns:48% 50%;gap:2%}
.pitch {padding-bottom:12px}
.brand {font-size:3.3vw;gap:1vw;line-height:1}
.brand svg {width:4.5vw;height:auto}
h1{font-size:7.45vw;letter-spacing:-.068em;line-height:.98;margin:3.2vw 0 2.3vw}
.intro{font-size:1.89vw;max-width:none;line-height:1.35;letter-spacing:-.035em;font-weight:540}
.caption{font-size:15px}
@media(max-width:1200px) {
  .brand{font-size:4vw} .brand svg{width:5.2vw}
  .hero{grid-template-columns:46.5% 52%;gap:1.5%}
  h1{font-size:7.65vw;margin:3.8vw 0 2.7vw}
  .intro{font-size:2.45vw;max-width:370px}
}
"""


def route_local(route):
    request = urlsplit(route.request.url)
    file = (SITE / (request.path.lstrip("/") or "index.html")).resolve()
    if request.netloc != "127.0.0.1" or SITE not in file.parents or not file.is_file():
        route.abort()
        return
    mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
    route.fulfill(body=file.read_bytes(), content_type=mime)


def load(page, path=""):
    page.goto(URL + path, wait_until="load")
    page.evaluate("() => document.fonts.ready")
    page.evaluate("() => Promise.all([...document.images].filter(i => !i.closest('[hidden]')).map(i => i.decode()))")


def cover(page, tmp):
    page.set_viewport_size({"width": 1200, "height": 630})
    load(page)
    page.evaluate(BANNER)
    page.add_style_tag(content=BANNER_CSS)
    page.screenshot(path=MEDIA / "share.png")
    page.set_viewport_size({"width": 1440, "height": 588})
    page.screenshot(path=tmp / "day.png")
    subprocess.run(["cwebp", "-quiet", "-q", "94", str(tmp / "day.png"),
                    "-o", str(READ_ME / "poster.webp")], check=True)

    frames = ["img2webp", "-loop", "0", "-min_size"]

    def frame(label, duration):
        path = tmp / f"{label}.png"
        page.screenshot(path=path)
        frames.extend(["-d", str(duration), "-lossy", "-q", "92", str(path)])

    frame("day", 2400)
    for cycle in (1, 0):
        page.locator("#flip").click()
        page.mouse.move(0, 0)
        page.evaluate("() => document.getElementById('thumb').decode()")
        for i in range(1, 19):
            pos = i / 18
            progress = pos * pos * (3 - 2 * pos)
            inset = 100 * (1 - progress if cycle else progress)
            page.locator("#alt").evaluate(
                "(img, x) => img.style.clipPath = 'inset(0 ' + x + '% 0 0)'", inset)
            frame(f"{cycle}-{i:02}", 2400 if cycle and i == 18 else 42)
    subprocess.run([*frames, "-o", str(READ_ME / "takes.webp")], check=True)


def icon(page):
    page.set_viewport_size({"width": 512, "height": 512})
    page.goto(URL + "media/icon.svg")
    page.screenshot(path=ROOT / ".claude-plugin/icon.png", omit_background=True)


def film(page, tmp):
    """A silent 15-second walkthrough with the real site controls and CLI board."""
    width, height, rate = 1440, 810, 24
    page.set_viewport_size({"width": width, "height": height})
    load(page)
    page.evaluate(BANNER)
    page.add_style_tag(content=BANNER_CSS + """
        .intro{max-width:520px;font-size:34px}
        .pitch:after{content:'OFFLINE DEMO    /    ISLAND MAIL';display:block;
        margin-top:46px;font:700 16px var(--mono);letter-spacing:.1em;color:#576666}
    """)
    page.locator(".intro").evaluate(
        "el => el.textContent = '“Make just the flight a night scene.”'")
    x, y, w, h = (page.locator("#flip").bounding_box()[k] for k in ("x", "y", "width", "height"))
    point = (x + w * .71, y + h * .68)
    frames = tmp / "stills"
    frames.mkdir()
    number = 0

    def capture(seconds=1 / rate):
        nonlocal number
        path = frames / f"{number:04}.png"
        page.screenshot(path=path)
        number += 1
        for _ in range(round(seconds * rate) - 1):
            (frames / f"{number:04}.png").hardlink_to(path)
            number += 1

    def pointer():
        page.evaluate("""() => {
            const el = document.createElement('div');
            el.id = 'pointer';
            el.innerHTML = '<svg viewBox="0 0 40 48" width="37" height="44"><path d="M3 4l34 24-17 2-7 14Z" fill="#f3552c" stroke="white" stroke-width="3" stroke-linejoin="round"/></svg>';
            el.style.cssText = 'position:fixed;top:0;left:0;z-index:5;pointer-events:none;filter:drop-shadow(0 4px 6px #102a3050)';
            document.body.append(el);
        }""")

    def ease(t):
        return t * t * (3 - 2 * t)

    def move(start, end, duration):
        for i in range(1, duration + 1):
            t = ease(i / duration)
            px, py = (a + (b - a) * t for a, b in zip(start, end))
            page.evaluate("""([x, y]) => document.querySelector('#pointer').style.transform =
                'translate('+x+'px,'+y+'px)'""", [px, py])
            page.mouse.move(px, py)
            capture()

    capture(1.25)
    pointer()
    move((1450, 814), point, 17)
    page.mouse.click(*point)
    page.evaluate("() => document.getElementById('thumb').decode()")
    assert page.locator("#take").text_content() == "TAKE 02"
    for i in range(1, 25):
        page.locator("#alt").evaluate(
            "(img, x) => img.style.clipPath = 'inset(0 ' + x + '% 0 0)'", 100 * (1 - ease(i / 24)))
        capture()
    page.locator(".intro").evaluate(
        "el => el.textContent = 'Only shot 02 changed. Both versions stay in your project.'")
    move(point, (1450, 824), 12)
    capture(1.75)

    # Fill an information card from a real, fresh invocation without recording an absolute path.
    result = json.loads(subprocess.check_output([
        sys.executable, str(ROOT / "skills/flow-takes/scripts/takes.py"),
        "demo", "--out", str(tmp / "first-take")], text=True))
    assert result["verified"] == 4 and result["unfinished"] == 0
    assert (SITE / "example/takes.html").read_bytes() == Path(result["board"]).read_bytes()
    page.evaluate("""data => {
        const pitch = document.querySelector('.pitch');
        pitch.querySelector('h1').innerHTML = 'See every<br>version<span>.</span>';
        pitch.querySelector('.intro').textContent = 'Run the bundled example without a Google account.';
        const demo = document.querySelector('.demo');
        demo.innerHTML = '<div class="viewer" style="padding:42px 35px;color:white"><p class="label" style="color:#ffcc54;font-size:17px">Offline example</p><pre style="font-size:23px;line-height:1.7;background:none;white-space:pre-wrap;margin:32px 0 0"></pre></div>';
        demo.querySelector('pre').textContent = '$ python3 takes.py demo --out first-take\\n\\n'
            + data.verified + ' files checked\\n' + data.unfinished + ' unfinished takes\\n\\nOpen  →  first-take/takes.html';
    }""", result)
    capture(2.5)
    load(page, "example/takes.html")
    page.evaluate("() => document.body.style.zoom = '0.9'")
    capture(1.25)
    pointer()
    summary = page.locator("summary")
    rect = summary.bounding_box()
    anchor = (rect["x"] + 150, rect["y"] + 22)
    move((1120, 830), anchor, 16)
    page.mouse.click(*anchor)
    assert page.locator("details").get_attribute("open") is not None
    page.locator("#pointer").evaluate("el => el.remove()")
    page.evaluate("() => Promise.all([...document.images].filter(i => !i.closest('[hidden]')).map(i => i.decode()))")
    distance = page.locator("article").first.bounding_box()["y"] - 18
    for i in range(1, 25):
        page.evaluate("y => window.scrollTo(0, y)", distance * ease(i / 24))
        capture()
    assert page.locator("details img").evaluate("el => el.getBoundingClientRect().bottom <= innerHeight")
    capture(2.25)
    load(page)
    page.evaluate(BANNER)
    page.add_style_tag(content=BANNER_CSS + ".intro{font-size:32px}")
    page.locator(".intro").evaluate(
        "el => el.innerHTML = 'Try it offline.<br><b>github.com/Veer376/flow-takes</b>'")
    capture(2.5)
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-framerate", str(rate),
        "-i", str(frames / "%04d.png"), "-c:v", "libx264", "-preset", "slow",
        "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an",
        "-metadata", "title=Flow Takes • Island mail (offline demo)", str(MEDIA / "flow-takes.mp4"),
    ], check=True)
    print(f"Rendered {number} frames at {rate} fps")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=["cover", "film", "icon", "all"], default="all", nargs="?")
    args = parser.parse_args()
    with sync_playwright() as p, tempfile.TemporaryDirectory() as scratch:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(reduced_motion="reduce")
        page.route("**/*", route_local)
        if args.part in ("icon", "all"):
            icon(page)
        if args.part in ("cover", "all"):
            cover(page, Path(scratch))
        if args.part in ("film", "all"):
            film(page, Path(scratch))
        browser.close()


if __name__ == "__main__":
    main()
