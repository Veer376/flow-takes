"""Check the staged Pages site in a fresh Chrome profile after build_site.py."""

import mimetypes
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

SITE = Path(__file__).resolve().parents[1] / "build/site"
PREFIX = "/flow-takes/"
BOARD = SITE / "example/takes.html"


class PreviewServer(ThreadingHTTPServer):
    # The browser opens several connections concurrently for fonts, scripts,
    # illustrations and film assets. Avoid dropping them on small backlogs.
    request_queue_size = 64


class SiteHandler(BaseHTTPRequestHandler):
    """Match the prefix on GitHub Pages. Serve only regular files from the build."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        file = (SITE / (path.removeprefix(PREFIX) or "index.html")).resolve()
        if file.is_dir():
            file = file / "index.html"
        if not path.startswith(PREFIX) or SITE not in file.parents or not file.is_file():
            self.send_error(404)
            return
        data = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(file.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class WebsiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not BOARD.is_file():
            raise RuntimeError("Run python3 scripts/build_site.py first")
        server = PreviewServer(("127.0.0.1", 0), SiteHandler)
        cls.addClassCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}{PREFIX}"
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch(channel="chrome", headless=True)
        cls.addClassCleanup(cls.browser.close)

    def open_page(self, width, height, *, offline=False, fragment=""):
        errors = []
        context = self.browser.new_context(viewport={"width": width, "height": height},
                                           offline=offline, reduced_motion="reduce", service_workers="block")
        self.addCleanup(self.assertEqual, errors, [])
        self.addCleanup(context.close)
        prefix = BOARD.parent.as_uri() + "/" if offline else self.url

        def restrict(route):
            if route.request.url.startswith(prefix):
                route.continue_()
            else:
                errors.append(f"Unexpected URL {route.request.url}")
                route.abort()

        context.route("**/*", restrict)
        context.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)
        context.on("requestfailed", lambda r: errors.append(f"{r.failure} {r.url}"))
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        # Exercise both outcomes without reading or changing the user's system clipboard.
        page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {value: {
            writeText: async text => {
                if (window.denyCopy) throw new DOMException('Denied', 'NotAllowedError');
                window.copied = text;
            }
        }})""")
        page.goto(BOARD.as_uri() if offline else self.url + fragment)
        return page

    def check_width(self, page):
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"),
                        f"Horizontal overflow at {page.viewport_size} on {page.url}")

    def check_viewer(self, page):
        shots = page.locator("[data-shot]")
        expect(shots).to_have_count(3)

        def scene(index, take):
            expect(page.locator('[data-shot][aria-pressed="true"]')).to_have_attribute("data-shot", str(index))
            expect(page.locator("#take")).to_contain_text(f"{take:02d}")
            page.locator("#scene").scroll_into_view_if_needed()
            # Check which artwork actually occupies the center after the CSS reveal.
            visible = page.locator("#scene").evaluate("""el => {
                const {x, y, width, height} = el.getBoundingClientRect();
                return document.elementFromPoint(x + width / 2, y + height / 2).getAttribute('src');
            }""")
            self.assertEqual(visible, shots.nth(index).locator("img").get_attribute("src"))

        initial = shots.locator("img").evaluate_all("imgs => imgs.map(i => i.src)")
        scene(1, 1)
        page.locator("#flip").click()
        scene(1, 2)
        updated = shots.locator("img").evaluate_all("imgs => imgs.map(i => i.src)")
        self.assertEqual([a != b for a, b in zip(initial, updated, strict=True)], [False, True, False])
        for index in (0, 2, 1):
            shots.nth(index).click()
            scene(index, 2 if index == 1 else 1)
        page.locator("#flip").click()
        scene(1, 1)
        self.assertEqual(shots.locator("img").evaluate_all("imgs => imgs.map(i => i.src)"), initial)

    def check_copy(self, page):
        text = page.locator("#ex0").text_content()
        page.locator('[data-copy="ex0"]').click()
        self.assertEqual(page.evaluate("window.copied"), text)
        page.evaluate("window.denyCopy = true")
        page.locator('[data-copy="ex1"]').click()
        self.assertEqual(page.evaluate("window.getSelection().toString()"), page.locator("#ex1").text_content())
        expect(page.locator('.hero .button')).to_have_attribute('href', 'start/')
        for slug in ('codex', 'claude-code', 'terminal'):
            expect(page.locator(f'#install a[href="start/#{slug}"]')).to_be_visible()

    def test_install_routes(self):
        doc = (SITE.parents[1] / "README.md").read_text(encoding="utf-8")
        for width, first in [(1440, "codex"), (320, "claude-code"), (600, "terminal")]:
            with self.subTest(width=width, first=first):
                page = self.open_page(width, 860, fragment="start/#" + first)
                expect(page.locator(f"#{first}")).to_have_attribute("aria-current", "location")
                for slug in ("codex", "claude-code", "terminal"):
                    page.locator(f"#{slug}").click()
                    pane = page.locator(f'[data-agent="{slug}"]')
                    expect(pane).to_be_visible()
                    expect(page.locator("[data-agent]:visible")).to_have_count(1)
                    pane.locator(".copy").click()
                    command = pane.locator("pre").text_content()
                    self.assertEqual(command, page.evaluate("window.copied"))
                    if slug == "terminal":
                        self.assertEqual(command, "npx skills add Veer376/flow-takes -g --skill flow-takes")
                    else:
                        self.assertIn(command, doc)
                    self.check_width(page)
                page.go_back()
                expect(page.locator('[data-agent="claude-code"]')).to_be_visible()
                page.locator('[data-copy="try-example"]').click()
                example = page.evaluate('window.copied')
                self.assertIn(example, doc)
                self.assertIn("offline", example)
                page.evaluate('window.denyCopy = true')
                page.locator('[data-copy="connect"]').click()
                self.assertIn("Stop before uploading", page.evaluate("window.getSelection().toString()"))
                page.locator(".postcards").click()
                self.check_board(page)

    def test_film_share_and_install(self):
        for width in (360, 1340):
            page = self.open_page(width, 800, fragment="fox/")
            expect(page.locator('meta[property="og:image"]')).to_have_attribute(
                "content", "https://veer376.github.io/flow-takes/media/fox/leap.webp")
            expect(page.locator("#film-start")).to_be_visible()
            page.locator("#fox-layers").click()
            expect(page.locator(".layers img")).to_have_count(5)
            page.locator("#depth").press("ArrowLeft")
            expect(page.locator("#depth-value")).to_contain_text("4 / 5")
            self.check_width(page)
            page.locator('[data-copy="scene-brief"]').click()
            self.assertIn("without generating", page.evaluate("window.copied"))
            page.locator(".case-study .button").click()
            expect(page).to_have_url(self.url + "start/")
            expect(page.locator("#cmd-codex")).to_be_visible()

    def check_board(self, page):
        expect(page.locator("article")).to_have_count(3)
        expect(page.locator("img:visible")).to_have_count(3)
        page.locator("summary").click()
        expect(page.locator("img:visible")).to_have_count(4)
        paths = page.locator("img").evaluate_all("imgs => imgs.map(i => i.getAttribute('src'))")
        self.assertEqual(len(set(paths)), 4)
        for path in paths:
            self.assertRegex(path, r"^[a-z0-9-]+/take-[0-9]+/[a-z0-9-]+\.svg$")
        links = page.locator("article a[download]").evaluate_all("links => links.map(a => a.getAttribute('href'))")
        self.assertEqual(links, paths)
        self.assertTrue(page.evaluate("Array.from(document.images).every(i => i.complete && i.naturalWidth > 0)"))
        self.check_width(page)
        page.locator("summary").click()
        expect(page.locator("img:visible")).to_have_count(3)
        return paths

    def check_home(self, width, height, *, stacked):
        page = self.open_page(width, height)
        page.evaluate("document.fonts.ready")
        self.assertTrue(page.evaluate("[...document.fonts].some(f => f.family === 'DM' && f.status === 'loaded')"))
        self.check_width(page)
        expect(page.locator(".intro")).to_contain_text("Google Flow credits")
        expect(page.locator(".intro")).to_contain_text("local Flow Agent API")
        expect(page.locator("h1")).to_contain_text("Run Flow")
        pitch = page.locator(".pitch").bounding_box()
        demo = page.locator(".demo").bounding_box()
        axis, dimension = ("y", "height") if stacked else ("x", "width")
        self.assertLessEqual(pitch[axis] + pitch[dimension], demo[axis])
        self.check_viewer(page)
        self.check_copy(page)
        faq = page.locator("#faq details")
        self.assertGreater(faq.count(), 0)
        for item in faq.all():
            item.locator("summary").click()
            expect(item.locator("p")).to_be_visible()
            self.check_width(page)
            item.locator("summary").click()
        # The guide illustrations load lazily outside the initial phone viewport.
        page.locator(".papers").scroll_into_view_if_needed()
        page.wait_for_function("""[...document.images].filter(i => !i.closest('[hidden]'))
            .every(i => i.complete && i.naturalWidth > 0)""")
        page.evaluate("Promise.all([...document.images].filter(i => !i.closest('[hidden]')).map(i => i.decode()))")
        sample = page.locator('a[download][href$="island-mail.zip"]').evaluate("a => a.href")
        self.assertTrue(sample.startswith(self.url))
        reply = page.request.get(sample, max_redirects=0)
        self.assertEqual(reply.status, 200)
        page.locator('a[href="example/takes.html"]').click()
        page.wait_for_url(self.url + "example/takes.html")
        paths = self.check_board(page)
        with ZipFile(BytesIO(reply.body())) as archive:
            self.assertCountEqual(archive.namelist(), [*paths, "takes.html", "LICENSE", "NOTICE"])
            for name in [*paths, "takes.html"]:
                self.assertEqual(archive.read(name), (BOARD.parent / name).read_bytes())

    def test_desktop(self):
        self.check_home(1440, 900, stacked=False)

    def test_phone(self):
        self.check_home(360, 800, stacked=True)

    def test_fox_playback(self):
        page = self.open_page(1440, 900)
        page.locator("#film-start").scroll_into_view_if_needed()
        media = [r.url for r in page.requests() if urlsplit(r.url).path.endswith((".mp4", ".m4a"))]
        self.assertEqual(media, [], "The homepage should only load a poster before playback")

        page.locator("#film-start").click()
        film = page.locator("#film")
        film.evaluate("v => v.textTracks[0].mode = 'showing'")
        page.wait_for_function("""() => {
            const v = document.querySelector('#film');
            return v.currentTime > 0 && v.textTracks[0].cues?.length > 0;
        }""")
        self.assertEqual(film.evaluate("v => [v.videoWidth, v.videoHeight]"), [1920, 1080])
        self.assertAlmostEqual(film.evaluate("v => v.duration"), 10, delta=0.1)
        self.assertEqual(film.evaluate("v => v.textTracks[0].kind"), "captions")

        page.locator("#fox-music").click()
        expect(film).to_have_js_property("paused", True)
        score = page.locator("#score")
        page.wait_for_function("Number.isFinite(document.querySelector('#score').duration)")
        self.assertAlmostEqual(score.evaluate("a => a.duration"), 10, delta=0.1)
        expect(score).to_have_js_property("paused", True)
        score.evaluate("a => { a.play(); }")
        page.wait_for_function("document.querySelector('#score').currentTime > 0")
        page.locator("#score-panel [data-next]").click()
        expect(score).to_have_js_property("paused", True)
        expect(film).to_be_visible()
        expect(film).to_have_js_property("paused", True)

    def test_fox_tabs_on_phone(self):
        page = self.open_page(320, 720, fragment="#fox-layers")
        page.evaluate("document.fonts.ready")
        expect(page.locator("#fox-layers")).to_be_in_viewport()
        expect(page.locator("#fox-layers")).to_have_attribute("aria-selected", "true")

        def check_images(selector, count):
            expect(page.locator(selector)).to_have_count(count)
            page.wait_for_function("""selector => [...document.querySelectorAll(selector)]
                .every(img => img.complete && img.naturalWidth > 0)""", arg=selector)

        check_images(".layers img", 5)
        layers = page.locator(".layers img")
        self.check_width(page)
        for key, count in (("Home", 1), ("ArrowRight", 2), ("End", 5)):
            page.locator("#depth").press(key)
            expect(page.locator("#depth-value")).to_contain_text(f"{count} / 5")
            visible = layers.evaluate_all("imgs => imgs.map(img => getComputedStyle(img).opacity === '1')")
            self.assertEqual(visible, [i < count for i in range(5)])

        page.locator("#fox-layers").press("ArrowRight")
        expect(page.locator("#fox-svg")).to_be_focused()
        expect(page).to_have_url(self.url + "#fox-svg")
        text = page.locator("#fox-lettering")
        page.locator("#poster-title").fill("<g>Fox</g>")
        expect(text).to_have_text("<g>Fox</g>")
        expect(text.locator("*")).to_have_count(0)
        page.locator("#poster-title").fill("W" * 18)
        expect(text).to_have_text("W" * 18)
        self.assertTrue(text.evaluate("""t => {
            const box = t.getBBox();
            return box.x >= 0 && box.x + box.width <= t.ownerSVGElement.viewBox.baseVal.width;
        }"""))
        self.check_width(page)

        for tab in ("music", "film", "images"):
            page.locator(f"#fox-{tab}").click()
            expect(page.locator("#fox").get_by_role("tabpanel")).to_have_attribute("aria-labelledby", f"fox-{tab}")
            self.check_width(page)
            if tab == "music":
                check_images("#score-panel img", 1)
        check_images("#art-panel img", 2)

    def test_offline_board(self):
        self.assertFalse(any(SITE.rglob(".flow-takes")))
        self.assertFalse(any(SITE.rglob("*.sqlite*")))
        self.check_board(self.open_page(1280, 800, offline=True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
