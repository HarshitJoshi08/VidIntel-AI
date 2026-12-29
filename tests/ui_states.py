"""Opt-in Playwright smoke test of the built bundle with intercepted API responses."""

import json
import os
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


class BrowserTests(unittest.TestCase):
    def test_search_states(self):
        dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
        self.assertTrue((dist / "index.html").exists(), "Build the frontend first")
        server = self.enterContext(
            ThreadingHTTPServer(
                ("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(dist))
            )
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        pw = self.enterContext(sync_playwright())
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        self.addCleanup(browser.close)
        page = browser.new_page(viewport={"width": 320, "height": 720})
        page.set_default_timeout(5000)
        video = {
            "original_filename": "sample.mp4",
            "duration_ms": 12000,
            "id": "abc",
            "status": "completed",
            "processed_frame_count": 6,
            "uploaded_at": "2026-01-01T00:00:00Z",
        }
        failed = dict(
            video,
            id="limit",
            original_filename="limited.mp4",
            status="failed",
            error_code="processing_timeout",
            processed_frame_count=0,
        )
        calls = []
        pending = []

        def intercept(route):
            request = route.request
            if request.method == "OPTIONS":
                route.fulfill(
                    status=204,
                    headers={
                        "Access-Control-Allow-Origin": "*",
                        "Access-Control-Allow-Methods": "POST",
                        "Access-Control-Allow-Headers": "content-type",
                    },
                )
            elif "/videos?" in request.url:
                route.fulfill(json=[video, failed], headers={"Access-Control-Allow-Origin": "*"})
            elif request.url.endswith("/search"):
                calls.append(request.post_data_json)
                pending.append(route)
            else:
                route.fulfill(status=404)

        page.route("**/api/**", intercept)
        page.goto(f"http://127.0.0.1:{server.server_port}")
        expect(page.get_by_text("Processing timed out.", exact=False)).to_be_visible()
        page.get_by_role("button", name="Search in sample.mp4").click()
        field = page.get_by_role("searchbox")
        expect(field).to_be_focused()
        submit = page.locator("search button")
        field.fill("   ")
        expect(submit).to_be_disabled()
        field.fill("cat")
        field.press("Enter")
        field.press("Enter")
        expect(submit).to_be_disabled()
        expect(page.get_by_text("Searching completed videos…")).to_be_visible()

        def reply(data, status=200):
            for _ in range(100):
                if pending:
                    break
                page.wait_for_timeout(20)
            pending.pop(0).fulfill(
                body=json.dumps(data),
                content_type="application/json",
                status=status,
                headers={"Access-Control-Allow-Origin": "*"},
            )

        reply([])
        expect(page.get_by_text("No relevant moments found")).to_be_visible()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["video_id"], "abc")
        field.fill("tripod")
        submit.click()
        reply({"detail": "Frame index unavailable."}, 503)
        expect(page.get_by_role("alert")).to_have_text("Frame index unavailable.")
        submit.click()
        hit = {
            **video,
            "point_id": "p1",
            "timestamp_seconds": 6.03,
            "score": 0.2786,
            "playback_url": "/api/videos/abc/stream#t=6.03",
            "thumbnail_url": "/api/videos/abc/thumbnails/3",
        }
        reply([hit])
        card = page.locator("a.card")
        expect(card).to_contain_text("Rank 1 · Similarity score 0.279")
        expect(card.locator("time")).to_have_text("00:00:06")
        expect(card.locator("img")).to_have_count(0)
        self.assertTrue(card.get_attribute("href").endswith(hit["playback_url"]))
        card.focus()
        expect(card).to_be_focused()
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 320)
        page.get_by_role("button", name="Strict").click()
        reply([hit])
        expect(card).to_be_visible()
        self.assertEqual(calls[-1]["sensitivity"], "strict")
        page.get_by_role("button", name="Clear video filter", exact=False).click()
        expect(field).to_have_value("tripod")
        expect(card).to_have_count(0)
        field.press("Enter")
        reply([])
        expect(page.get_by_text("No relevant moments found")).to_be_visible()
        self.assertNotIn("video_id", calls[-1])


if __name__ == "__main__":
    unittest.main()
