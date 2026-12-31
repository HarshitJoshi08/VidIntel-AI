"""Frame vector contracts without a server, GPU, network or model weights."""

import json
import unittest
from contextlib import closing
from dataclasses import asdict
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock
from uuid import uuid4

import numpy as np
from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from backend.app.config import Settings
from backend.app.extraction import Extraction, Frame
from backend.app.frame_index import FrameIndex, IndexFailure

if find_spec("PIL"):
    from PIL import Image

    from backend.app.indexing import index_video


class IndexTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            _env_file=None,
            postgres_password="unused",
            qdrant_collection="test_frames",
            storage_dir=Path(self.enterContext(TemporaryDirectory())),
            clip_batch_size=2,
        )
        self.client = Mock()
        self.params = self.client.get_collection.return_value.config.params
        self.params.vectors = models.VectorParams(size=3, distance=models.Distance.COSINE)
        self.client.upsert.return_value.status = models.UpdateStatus.COMPLETED
        self.client.delete.return_value.status = models.UpdateStatus.COMPLETED
        self.video = uuid4()
        self.vectors = np.eye(3, dtype=np.float32)
        self.frames = tuple(Frame(i * 48, i * 2.0, f"frame_{i:06d}.jpg") for i in range(3))

    def index(self, initialize=False):
        return FrameIndex(self.client, self.settings, self.vectors[0], initialize=initialize)

    def search_index(self):
        return FrameIndex(self.client, self.settings, self.vectors[0], for_search=True)

    def test_search_revalidates_schema_without_preflight(self):
        self.search_index()
        self.params.vectors = models.VectorParams(size=3, distance=models.Distance.DOT)
        with self.assertRaisesRegex(IndexFailure, "cosine"):
            self.search_index()
        self.assertEqual(self.client.get_collection.call_count, 2)
        self.client.collection_exists.assert_not_called()
        self.client.create_collection.assert_not_called()

    def test_search_collection_errors(self):
        for status, present, message in (
            (404, False, "collection missing"),
            (404, True, "HTTP 404"),
            (403, False, "HTTP 403"),
            (500, False, "HTTP 500"),
        ):
            with self.subTest(status=status, present=present):
                self.client.reset_mock()
                self.client.collection_exists.return_value = present
                self.client.get_collection.side_effect = UnexpectedResponse(
                    status, "error", b"private", {}
                )
                with self.assertRaisesRegex(IndexFailure, message) as error:
                    self.search_index()
                self.assertNotIn("private", str(error.exception))
                self.assertEqual(self.client.collection_exists.call_count, int(status == 404))
                self.client.create_collection.assert_not_called()

    def test_search_cannot_initialize(self):
        with self.assertRaises(ValueError):
            FrameIndex(
                self.client, self.settings, self.vectors[0], initialize=True, for_search=True
            )
        self.client.create_collection.assert_not_called()

    def test_explicit_init_measures_width(self):
        self.client.collection_exists.return_value = False
        with self.assertRaisesRegex(IndexFailure, "missing"):
            self.index()
        self.client.create_collection.assert_not_called()
        self.index(True)
        config = self.client.create_collection.call_args.kwargs
        self.assertEqual(config["collection_name"], "test_frames")
        self.assertEqual(config["vectors_config"], self.params.vectors)

    def test_incompatible_schema_preserved(self):
        for value in (
            None,
            {"named": self.params.vectors},
            models.VectorParams(size=4, distance="Cosine"),
            models.VectorParams(size=3, distance="Dot"),
        ):
            self.params.vectors = value
            with self.assertRaises(IndexFailure):
                self.index(True)
        self.client.delete_collection.assert_not_called()
        self.client.create_collection.assert_not_called()

    def test_safe_connection_error(self):
        self.client.collection_exists.side_effect = ResponseHandlingException(
            TimeoutError("private")
        )
        with self.assertRaisesRegex(IndexFailure, "QDRANT_URL") as error:
            self.index()
        self.assertNotIn("private", str(error.exception))

    def test_payload_and_retries(self):
        index = self.index()
        ids = index.upsert(self.video, self.frames, self.vectors)
        self.assertEqual(ids, index.upsert(self.video, self.frames, self.vectors))
        self.assertEqual(len(set(ids)), 3)
        call = self.client.upsert.call_args.kwargs
        self.assertTrue(call["wait"])
        self.assertEqual(
            call["points"][1].payload,
            dict(
                video_id=str(self.video),
                frame_number=48,
                timestamp_seconds=2.0,
                frame_path=f"thumbnails/{self.video}/frame_000001.jpg",
                model="ViT-B/32",
                dimension=3,
            ),
        )
        self.assertTrue(set(ids).isdisjoint(index.upsert(uuid4(), self.frames, self.vectors)))

    def test_invalid_input_never_writes(self):
        index = self.index()
        for vector in (np.zeros(3), np.ones(4), np.full(3, np.inf), np.full(3, np.nan)):
            with self.assertRaises(ValueError):
                index.search(vector)
            with self.assertRaises(ValueError):
                index.upsert(self.video, self.frames[:1], vector[None, :])
        for frame in (Frame(0, 0, "../frame_000000.jpg"), Frame(-1, 0, "frame_000000.jpg")):
            with self.assertRaises(ValueError):
                index.upsert(self.video, [frame], self.vectors[:1])
        self.client.upsert.assert_not_called()
        self.client.query_points.assert_not_called()

    def test_delete_requires_uuid(self):
        index = self.index()
        with self.assertRaises(ValueError):
            index.delete_video(None)
        with self.assertRaises(ValueError):
            index.prune(self.video, [])
        self.client.delete.assert_not_called()
        index.delete_video(self.video)
        options = self.client.delete.call_args.kwargs
        self.assertTrue(options["wait"])
        self.assertEqual(options["points_selector"].filter.must[0].match.value, str(self.video))

    def test_local_cosine_filter_and_cleanup(self):
        with closing(QdrantClient(":memory:")) as client:
            index = FrameIndex(client, self.settings, self.vectors[0], initialize=True)
            other = uuid4()
            ids = index.upsert(self.video, self.frames, self.vectors)
            index.upsert(other, self.frames[:1], -self.vectors[:1])
            self.assertEqual(index.search(self.vectors[2], limit=1)[0].id, ids[2])
            self.assertEqual(len(index.search(self.vectors[0], video_id=other)), 1)
            self.assertEqual(index.search(self.vectors[0], video_id=other, min_score=0.23), [])
            index.prune(self.video, ids[:1])
            self.assertEqual(len(index.search(self.vectors[0])), 2)
            index.delete_video(other)
            self.assertEqual([p.id for p in index.search(self.vectors[0])], ids[:1])

    def test_upsert_replaces_one_video_without_affecting_another(self):
        with closing(QdrantClient(":memory:")) as client:
            index = FrameIndex(client, self.settings, self.vectors[0], initialize=True)
            other = uuid4()
            ids = index.upsert(self.video, self.frames[:1], self.vectors[:1])
            other_ids = index.upsert(other, self.frames[:1], self.vectors[:1])
            self.assertEqual(index.upsert(self.video, self.frames[:1], self.vectors[1:2]), ids)
            self.assertEqual(index.search(self.vectors[0], video_id=self.video, min_score=0.5), [])
            self.assertEqual([p.id for p in index.search(self.vectors[1], min_score=0.5)], ids)
            index.delete_video(self.video)
            index.delete_video(self.video)
            self.assertEqual([p.id for p in index.search(self.vectors[0])], other_ids)

    def prepare(self):
        folder = self.settings.thumbnails_dir / str(self.video)
        folder.mkdir(parents=True)
        for f in self.frames:
            Image.new("RGB", (32, 16)).save(folder / f.filename)
        data = Extraction(str(self.video), 5.0, 24.0, 120, 640, 360, 2.0, self.frames)
        path = folder / "manifest.json"
        path.write_text(json.dumps(asdict(data)), encoding="utf-8")
        return path

    @unittest.skipUnless(find_spec("PIL"), "Requires the existing Pillow installation")
    def test_manifest_batches_and_pruning(self):
        self.prepare()
        encoder = Mock()
        encoder.embed_images.side_effect = [self.vectors[:2], self.vectors[2:]]
        self.assertEqual(index_video(self.index(), self.settings, self.video, encoder), 3)
        self.assertEqual(
            [len(c.kwargs["points"]) for c in self.client.upsert.call_args_list], [2, 1]
        )
        scope = self.client.delete.call_args.kwargs["points_selector"].filter
        self.assertEqual(scope.must[0].match.value, str(self.video))
        self.assertEqual(len(scope.must_not[0].has_id), 3)

    @unittest.skipUnless(find_spec("PIL"), "Requires the existing Pillow installation")
    def test_failure_does_not_prune(self):
        self.prepare()
        encoder = Mock()
        encoder.embed_images.side_effect = [self.vectors[:2], self.vectors[2:]]
        self.client.upsert.side_effect = [
            Mock(status=models.UpdateStatus.COMPLETED),
            Mock(status=models.UpdateStatus.ACKNOWLEDGED),
        ]
        with self.assertRaisesRegex(IndexFailure, "unconfirmed"):
            index_video(self.index(), self.settings, self.video, encoder)
        self.client.delete.assert_not_called()

    @unittest.skipUnless(find_spec("PIL"), "Requires the existing Pillow installation")
    def test_bad_manifest_before_first_write(self):
        path = self.prepare()
        data = json.loads(path.read_text())
        data["frames"][-1]["filename"] = "../other.jpg"
        path.write_text(json.dumps(data))
        with self.assertRaises(IndexFailure):
            index_video(self.index(), self.settings, self.video, Mock())
        self.client.upsert.assert_not_called()
        self.client.delete.assert_not_called()

    @unittest.skipUnless(find_spec("PIL"), "Requires the existing Pillow installation")
    def test_oversized_last_preview_before_first_write(self):
        folder = self.prepare().parent
        (folder / self.frames[-1].filename).write_bytes(bytes(512_001))
        with self.assertRaises(IndexFailure):
            index_video(self.index(), self.settings, self.video, Mock())
        self.client.upsert.assert_not_called()
        self.client.delete.assert_not_called()
