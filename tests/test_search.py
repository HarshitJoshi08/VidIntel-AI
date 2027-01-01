"""Search API tests with mocked inference, database and vector lookup."""

import json
import unittest
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID, uuid4, uuid5

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

from backend.app.config import Settings
from backend.app.database import get_session
from backend.app.frame_index import IndexFailure
from backend.app.main import app
from backend.app.models import Video
from backend.app.search import _rank_matches


class SearchTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        settings = Settings(
            _env_file=None, postgres_password="unused", storage_dir=root, search_min_score=0.23
        )
        self.enterContext(patch("backend.app.main.load_settings", return_value=settings))
        self.enterContext(patch("backend.app.main.build_engine"))
        self.enterContext(patch("backend.app.main.build_qdrant_client"))
        self.db = Mock()
        self.enterContext(patch.dict(app.dependency_overrides, {get_session: lambda: self.db}))
        self.encoder = self.enterContext(
            patch("backend.app.embeddings.get_clip_service")
        ).return_value
        self.encoder.embed_texts.return_value = np.ones((1, 512), dtype=np.float32)
        self.index_factory = self.enterContext(patch("backend.app.frame_index.FrameIndex"))
        self.index = self.index_factory.return_value
        self.api = self.enterContext(TestClient(app, base_url="http://127.0.0.1:8000"))
        self.uid = uuid4()
        self.video = Video(
            id=self.uid,
            original_filename="clip.mp4",
            width=160,
            height=120,
            duration_ms=4000,
            status="completed",
            sampling_interval_seconds=2,
            processed_frame_count=2,
        )
        self.db.scalars.return_value = [self.video]
        self.folder = settings.thumbnails_dir / str(self.uid)
        self.folder.mkdir(parents=True)
        frames = []
        for i in range(2):
            name = f"frame_{i:06d}.jpg"
            Image.new("RGB", (160, 120), "red").save(self.folder / name)
            frames.append(dict(source_index=i * 48, timestamp_seconds=i * 2.0, filename=name))
        data = dict(
            video_id=str(self.uid),
            width=160,
            height=120,
            duration_seconds=4.0,
            frame_count=96,
            interval_seconds=2.0,
            fps=24.0,
            frames=frames,
        )
        (self.folder / "manifest.json").write_text(json.dumps(data), encoding="utf-8")

    def hit(self, i, score, uid=None, **changes):
        uid = uid or self.uid
        payload = dict(
            video_id=str(uid),
            frame_number=i * 48,
            timestamp_seconds=i * 2.0,
            frame_path=f"thumbnails/{uid}/frame_{i:06d}.jpg",
            model="ViT-B/32",
            dimension=512,
        )
        payload.update(changes)
        return SimpleNamespace(id=str(uuid5(uid, f"source:{i * 48}")), score=score, payload=payload)

    def search(self, **kwargs):
        return self.api.post("/api/search", json={"query": "  red   car\n", **kwargs})

    def test_window_after_validation(self):
        self.index.search.return_value = [
            self.hit(0, 0.99, timestamp_seconds=0.001),
            self.hit(0, 0.30),
            self.hit(1, 0.50),
        ]
        settings = app.state.settings.model_copy(update={"search_duplicate_window_seconds": 2})
        with patch.object(app.state, "settings", settings):
            rows = self.search(limit=2, video_id=str(self.uid)).json()
        self.assertEqual([row["score"] for row in rows], [0.50])
        self.index.search.assert_called_once()
        self.assertIs(self.index_factory.call_args.kwargs["for_search"], True)
        self.assertEqual(self.index.search.call_args.kwargs["limit"], 8)

    def test_rank_window(self):
        def hit(t, score, uid=self.uid):
            return SimpleNamespace(video_id=uid, timestamp_seconds=t, score=score, point_id=uuid4())

        early, late, adjacent = hit(3, 0.3), hit(4, 0.3), hit(5, 0.29)
        for pair in ([late, early], [early, late]):
            self.assertEqual(_rank_matches(pair, 2, 0), [early, late])
            self.assertEqual(_rank_matches([*pair, adjacent], 2, 1), [early, adjacent])
        other = hit(3, 0.28, uuid4())
        self.assertEqual(_rank_matches([early, late, other], 2, 1), [early, other])
        self.assertEqual(_rank_matches([], 5, 1), [])

    def test_exact_ties_before_limit_without_suppression(self):
        def hit(video, timestamp, point, score=0.5):
            return SimpleNamespace(
                video_id=UUID(int=video),
                timestamp_seconds=timestamp,
                point_id=UUID(int=point),
                score=score,
            )

        tied = [hit(1, 2, 3), hit(1, 2, 4), hit(1, 3, 2), hit(2, 0, 1)]
        stronger = hit(3, 4, 5, 0.5000000000000001)
        for order in permutations(tied):
            self.assertEqual(_rank_matches(list(order), 1, 0), tied[:1])
            self.assertEqual(_rank_matches(list(order), 4, 0), tied)
            self.assertEqual(_rank_matches([*order, stronger], 2, 0), [stronger, tied[0]])

    def test_fractional_boundary_and_rapid_cut(self):
        def hit(t, score):
            return SimpleNamespace(
                video_id=self.uid, timestamp_seconds=t, score=score, point_id=uuid4()
            )

        best = hit(1.01, 0.5)
        outside = hit(2.010001, 0.25)
        # A distinct rapid cut is also suppressed. Time alone cannot identify scene changes.
        rows = [hit(0.51, 0.4), best, hit(2.01, 0.3), outside]
        self.assertEqual(_rank_matches(rows, 5, 1), [best, outside])

    def test_invalid_queries(self):
        for text in ["", " \t ", None, 23, "a" * 513, "x\x00y"]:
            self.assertEqual(self.search(query=text).status_code, 422)
        self.assertEqual(self.search(video_id="bad").status_code, 422)
        self.assertEqual(self.search(offset=1).status_code, 422)
        self.encoder.embed_texts.assert_not_called()

    def test_invalid_limits(self):
        for limit in (0, -1, 51, True, "2", 2.5):
            self.assertEqual(self.search(limit=limit).status_code, 422)
        self.encoder.embed_texts.assert_not_called()

    def test_calibration_and_boundary(self):
        self.index.search.return_value = [self.hit(0, 0.226), self.hit(1, 0.2155)]
        self.assertEqual(self.search().json(), [])
        self.db.scalars.assert_not_called()
        self.assertEqual(self.index.search.call_args.kwargs["min_score"], 0.23)
        self.index.search.return_value = [self.hit(0, 0.23), self.hit(1, 0.2356)]
        self.assertEqual([r["score"] for r in self.search().json()], [0.2356, 0.23])

    def test_sensitivity(self):
        self.index.search.return_value = [self.hit(0, 0.226), self.hit(1, 0.2586)]
        for mode, cutoff, count in [("broad", 0.20, 2), ("balanced", 0.23, 1), ("strict", 0.26, 0)]:
            rows = self.search(video_id=str(self.uid), sensitivity=mode).json()
            self.assertEqual(len(rows), count)
            self.assertEqual(self.index.search.call_args.kwargs["min_score"], cutoff)
            self.assertEqual(self.index.search.call_args.kwargs["video_id"], self.uid)

    def test_invalid_sensitivity(self):
        for value in ["unknown", None, False, 0.23]:
            self.assertEqual(self.search(sensitivity=value).status_code, 422)
        self.encoder.embed_texts.assert_not_called()

    def test_custom_cutoff(self):
        self.index.search.return_value = [self.hit(0, 0.28)]
        with patch.object(
            app.state, "settings", app.state.settings.model_copy(update={"search_min_score": 0.30})
        ):
            self.assertEqual(self.search().json(), [])
            self.assertEqual(len(self.search(sensitivity="broad").json()), 1)

    def test_empty(self):
        self.index.search.return_value = []
        self.assertEqual(self.search().json(), [])
        self.db.scalars.assert_not_called()

    def test_ranking_and_thumbnail(self):
        self.index.search.return_value = [self.hit(0, 0.3), self.hit(1, 0.5)]
        response = self.search()
        self.assertEqual(response.status_code, 200, response.text)
        self.encoder.embed_texts.assert_called_once_with(["red car"])
        rows = response.json()
        self.assertEqual([row["score"] for row in rows], [0.5, 0.3])
        self.assertEqual(rows[0]["frame_number"], 48)
        self.assertEqual(rows[0]["original_filename"], "clip.mp4")
        self.assertNotIn("frame_path", response.text)
        self.assertNotIn(str(self.folder), response.text)
        self.assertEqual(rows[0]["playback_url"], f"/api/videos/{self.uid}/stream#t=2")
        self.assertEqual(rows[1]["playback_url"], f"/api/videos/{self.uid}/stream#t=0")
        image = self.api.get(rows[0]["thumbnail_url"])
        self.assertEqual(image.headers["content-type"], "image/jpeg")
        self.assertEqual(image.content, (self.folder / "frame_000001.jpg").read_bytes())
        self.assertEqual(self.search(limit=1).json(), rows[:1])

    def test_stale_top_hit_cannot_displace_valid_result(self):
        self.index.search.return_value = [
            self.hit(0, 0.99, timestamp_seconds=0.001),
            self.hit(1, 0.33),
            self.hit(0, 0.48),
        ]
        rows = self.search(limit=1).json()
        self.assertEqual([r["score"] for r in rows], [0.48])
        url = rows[0]["thumbnail_url"]
        denied = self.api.get(url, headers={"Origin": "https://other.example"})
        self.assertEqual(denied.status_code, 403)
        self.assertNotIn("access-control-allow-origin", denied.headers)
        self.assertNotIn(str(self.folder), denied.text)

    def test_filtered(self):
        self.index.search.return_value = [self.hit(1, 0.9, uuid4()), self.hit(0, 0.28)]
        rows = self.search(video_id=str(self.uid)).json()
        self.assertEqual(self.index.search.call_args.kwargs["video_id"], self.uid)
        self.assertEqual([r["video_id"] for r in rows], [str(self.uid)])

    def test_stale_points_and_deleted_record(self):
        wrong = self.hit(0, 0.8)
        wrong.id = str(uuid4())
        self.index.search.return_value = [
            wrong,
            self.hit(1, 0.8, frame_path="../../private"),
            self.hit(0, 0.7, timestamp_seconds=1.0),
            self.hit(1, 0.6, dimension=32),
            self.hit(0, 0.5, model="other"),
            self.hit(1, 0.4, video_id=None),
            self.hit(0, 0.3),
        ]
        rows = self.search(limit=1).json()
        self.assertEqual([row["score"] for row in rows], [0.3])
        self.db.scalars.return_value = []
        self.assertEqual(self.search().json(), [])
        self.assertEqual(self.api.get(rows[0]["thumbnail_url"]).status_code, 404)

    def test_unavailable_thumbnail(self):
        self.index.search.return_value = [self.hit(0, 0.4)]
        path = self.folder / "frame_000000.jpg"
        path.unlink()
        url = f"/api/videos/{self.uid}/thumbnails/"
        self.assertEqual(self.search().json(), [])
        self.assertEqual(self.api.get(url + "0").status_code, 404)
        self.assertEqual(self.api.get(url + "2").status_code, 404)
        self.assertEqual(self.api.get(url + "-1").status_code, 422)
        self.assertEqual(self.api.get(url + "manifest.json").status_code, 422)

    def test_safe_failures(self):
        self.encoder.embed_texts.side_effect = ValueError("private")
        result = self.search()
        self.assertEqual(result.status_code, 422)
        self.assertNotIn("private", result.text)
        self.encoder.embed_texts.side_effect = None
        self.index.search.side_effect = IndexFailure("private")
        result = self.search()
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("private", result.text)

    def test_linked_thumbnail_and_manifest(self):
        url = f"/api/videos/{self.uid}/thumbnails/0"
        for name in ["frame_000000.jpg", "manifest.json"]:
            link = self.folder.parent / "other"
            link.hardlink_to(self.folder / name)
            self.assertEqual(self.api.get(url).status_code, 404)
            link.unlink()

    def test_changed_file_identity_before_read(self):
        from backend.app.media_files import media_stat

        url = f"/api/videos/{self.uid}/thumbnails/0"
        for name in ("manifest.json", "frame_000000.jpg"):
            target = self.folder / name
            replacement = self.folder / "copy"
            replacement.write_bytes(target.read_bytes())

            def check_then_replace(path):
                info = media_stat(path)
                if path == target:
                    replacement.replace(path)
                return info

            with patch("backend.app.media_files.media_stat", side_effect=check_then_replace):
                response = self.api.get(url)
            self.assertEqual(response.status_code, 404)
            self.assertEqual(self.api.get(url).status_code, 200)

    def test_oversized_files(self):
        url = f"/api/videos/{self.uid}/thumbnails/0"
        self.index.search.return_value = [self.hit(0, 0.4)]
        for name, limit in (("manifest.json", 4_000_000), ("frame_000000.jpg", 512_000)):
            path = self.folder / name
            original = path.read_bytes()
            path.write_bytes(original + b" " * (limit + 1 - len(original)))
            self.assertEqual(self.api.get(url).status_code, 404)
            self.assertEqual(self.search().json(), [])
            path.write_bytes(original)
