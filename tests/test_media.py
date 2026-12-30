"""Media routing, byte ranges and storage boundaries without a database."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from backend.app.config import Settings
from backend.app.database import get_session
from backend.app.main import app
from backend.app.media import playback_url
from backend.app.models import Video


class MediaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        settings = Settings(
            _env_file=None, postgres_password="unused", storage_dir=self.root / "media"
        )
        self.enterContext(patch("backend.app.main.load_settings", return_value=settings))
        self.enterContext(patch("backend.app.main.build_engine"))
        self.enterContext(patch("backend.app.main.build_qdrant_client"))
        self.db = Mock()
        self.enterContext(patch.dict(app.dependency_overrides, {get_session: lambda: self.db}))
        self.api = self.enterContext(TestClient(app, base_url="http://127.0.0.1:8000"))
        self.content = bytes(range(256)) * 600
        self.row = Video.for_upload(
            "mp4",
            original_filename="résumé #1 %.mp4",
            mime_type="video/mp4",
            file_size_bytes=len(self.content),
            status="queued",
        )
        self.row.storage_path = self.row.relative_path
        self.db.get.return_value = self.row
        self.path = settings.storage_dir / self.row.storage_path
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(self.content)
        self.url = f"/api/videos/{self.row.id}/stream"

    def test_get_and_head(self):
        result = self.api.get(self.url)
        self.assertEqual(result.content, self.content)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["content-type"], "video/mp4")
        self.assertEqual(result.headers["content-disposition"], "inline")
        self.assertEqual(result.headers["x-content-type-options"], "nosniff")
        self.assertEqual(result.headers["accept-ranges"], "bytes")
        head = self.api.head(self.url)
        self.assertEqual(head.status_code, 200)
        self.assertEqual(head.content, b"")
        self.assertEqual(int(head.headers["content-length"]), len(self.content))
        self.assertEqual(playback_url(self.row.id, 0.000001), self.url + "#t=0.000001")

    def test_wrong_record_never_serves_partial_bytes(self):
        self.row.id = uuid4()
        for method in ("GET", "HEAD"):
            res = self.api.request(method, self.url, headers={"Range": "bytes=0-10"})
            self.assertEqual(res.status_code, 404)
            self.assertNotIn("content-range", res.headers)
            self.assertNotIn(self.content[:11], res.content)

    def test_webm(self):
        self.row.stored_filename = "original.webm"
        self.row.mime_type = "video/webm"
        self.row.storage_path = self.row.relative_path
        self.path.rename(self.path.with_suffix(".webm"))
        result = self.api.get(self.url)
        self.assertEqual(result.headers["content-type"], "video/webm")
        self.assertEqual(result.content, self.content)

    def test_byte_ranges(self):
        size = len(self.content)
        for value, start, end in [
            ("0-0", 0, 0),
            ("65000-66000", 65000, 66000),
            ("146000-", 146000, size - 1),
            ("-16", size - 16, size - 1),
            ("153599-999999", size - 1, size - 1),
        ]:
            r = self.api.get(self.url, headers={"Range": "bytes=" + value})
            self.assertEqual(r.status_code, 206, value)
            self.assertEqual(r.headers["content-range"], f"bytes {start}-{end}/{size}")
            self.assertEqual(int(r.headers["content-length"]), end - start + 1)
            self.assertEqual(r.content, self.content[start : end + 1])
        r = self.api.get(self.url, headers={"Range": "bytes=0-2", "If-Range": '"stale"'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, self.content)

    def test_invalid_ranges(self):
        size = len(self.content)
        r = self.api.get(self.url, headers={"Range": f"bytes={size}-"})
        self.assertEqual(r.status_code, 416)
        self.assertEqual(r.headers["content-range"], f"bytes */{size}")
        self.assertEqual(
            self.api.get(self.url, headers={"Range": "bytes=invalid"}).status_code, 400
        )

    def test_unknown_or_invalid_record(self):
        self.assertEqual(self.api.get(f"/api/videos/{uuid4()}/stream").status_code, 404)
        self.db.get.return_value = None
        self.assertEqual(self.api.get(self.url).status_code, 404)
        self.db.get.side_effect = SQLAlchemyError("private")
        r = self.api.get(self.url)
        self.assertEqual(r.status_code, 503)
        self.assertNotIn("private", r.text)

    def test_unsafe_or_missing_file(self):
        for field, value in [
            ("stored_filename", "../original.mp4"),
            ("mime_type", "text/html"),
            ("storage_path", str(self.path)),
            ("file_size_bytes", 1),
        ]:
            with patch.object(self.row, field, value):
                self.assertEqual(self.api.get(self.url).status_code, 404, field)
        self.path.unlink()
        self.assertEqual(self.api.get(self.url).status_code, 404)

    def test_no_user_path(self):
        for path in [
            "/api/videos/%2e%2e%2foriginal.mp4/stream",
            self.url + "/original.mp4",
            "/api/videos/bad/stream",
            self.url + "/%2e%2e%5c.env",
        ]:
            self.assertIn(self.api.get(path).status_code, (404, 422))
        self.assertEqual(self.api.get(self.url + "?file=../../.env").content, self.content)

    def test_link_escape(self):
        outside = self.root / "private"
        self.path.rename(outside)
        try:
            self.path.symlink_to(outside)
        except OSError:
            self.skipTest("Creating symlinks requires OS permission")
        self.assertEqual(self.api.get(self.url).status_code, 404)

    def test_hard_link(self):
        outside = self.root / "private"
        outside.hardlink_to(self.path)
        self.assertEqual(self.api.get(self.url).status_code, 404)

    def test_cors(self):
        origin = app.state.settings.frontend_origin
        result = self.api.options(
            self.url,
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "range, if-range",
            },
        )
        self.assertEqual(result.status_code, 200)
        self.assertEqual(
            self.api.get(self.url, headers={"Origin": "https://invalid.example"}).status_code, 403
        )

    def test_replacement_before_transfer(self):
        from starlette.responses import FileResponse

        original_call = FileResponse.__call__
        path = self.path
        replacement = self.root / "replacement"
        replacement.write_bytes(b"x" * len(self.content))

        async def replace_then_send(response, scope, receive, send):
            replacement.replace(path)
            await original_call(response, scope, receive, send)

        with patch.object(FileResponse, "__call__", replace_then_send):
            result = self.api.get(self.url, headers={"Range": "bytes=0-15"})
        self.assertEqual(result.status_code, 404)
        self.assertNotIn("content-range", result.headers)
        self.assertNotIn(str(path), result.text)

    def test_deleted_before_transfer(self):
        from starlette.responses import FileResponse

        original_call = FileResponse.__call__
        path = self.path

        async def remove_then_send(response, scope, receive, send):
            path.unlink()
            await original_call(response, scope, receive, send)

        with patch.object(FileResponse, "__call__", remove_then_send):
            result = self.api.get(self.url)
        self.assertEqual(result.status_code, 404)
        self.assertEqual(result.json(), {"detail": "Original unavailable."})

    def test_path_offload_uses_verified_handle(self):
        import asyncio
        from unittest.mock import AsyncMock

        from backend.app.media import OriginalResponse

        response = OriginalResponse(self.path, stat_result=self.path.stat())
        send = AsyncMock()
        scope = {
            "type": "http",
            "method": "GET",
            "asgi": {"spec_version": "2.4"},
            "headers": [],
            "extensions": {"http.response.pathsend": {}},
        }
        asyncio.run(response(scope, AsyncMock(), send))
        messages = [call.args[0] for call in send.await_args_list]
        self.assertFalse(any(m["type"] == "http.response.pathsend" for m in messages))
        self.assertEqual(b"".join(m.get("body", b"") for m in messages), self.content)

    def test_unverified_transfer_stops_before_headers(self):
        from starlette.responses import FileResponse

        async def skip_open(response, scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})

        with patch.object(FileResponse, "__call__", skip_open):
            self.assertEqual(self.api.get(self.url).status_code, 404)
