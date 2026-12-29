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


class SiteHandler(BaseHTTPRequestHandler):
    """Match the prefix on GitHub Pages. Serve only regular files from the build."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        file = (SITE / (path.removeprefix(PREFIX) or "index.html")).resolve()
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
        server = ThreadingHTTPServer(("127.0.0.1", 0), SiteHandler)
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

    def open_page(self, width, height, *, offline=False):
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
        page.goto(BOARD.as_uri() if offline else self.url)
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
        prompt = page.locator("#prompt").text_content()
        self.assertIn("skills add Veer376/flow-takes", prompt)
        page.locator('.hero [data-copy="prompt"]').click()
        self.assertEqual(page.evaluate("window.copied"), prompt)
        page.evaluate("window.denyCopy = true")
        page.locator('#install [data-copy="prompt"]').click()
        self.assertEqual(page.evaluate("window.getSelection().toString()"), prompt)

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
        page.evaluate("Promise.all([...document.images].map(i => i.decode()))")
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

    def test_offline_board(self):
        self.assertFalse(any(SITE.rglob(".flow-takes")))
        self.assertFalse(any(SITE.rglob("*.sqlite*")))
        self.check_board(self.open_page(1280, 800, offline=True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
