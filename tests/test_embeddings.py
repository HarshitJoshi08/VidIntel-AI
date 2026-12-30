"""Mock model weights and inference. No downloads, GPU or private inputs."""

import io
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np

from backend.app.config import Settings

AVAILABLE = all(find_spec(name) for name in ("clip", "torch", "PIL"))
if AVAILABLE:
    import torch
    from PIL import Image

    from backend.app import embeddings as api


@unittest.skipUnless(AVAILABLE, "Install the existing CLIP and PyTorch requirements")
class EmbeddingTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            _env_file=None,
            postgres_password="unused",
            clip_device="cuda:0",
            clip_batch_size=2,
            clip_cache_dir="private-cache",
            log_level="INFO",
        )
        self.logs = self.enterContext(redirect_stderr(io.StringIO()))
        self.enterContext(patch.object(api, "_shared", None))
        self.cuda = self.enterContext(patch("torch.cuda.is_available", return_value=False))
        self.model = Mock()
        self.preprocess = Mock(return_value=torch.ones(3, 224, 224))
        self.real_load = api.clip.load
        self.load = self.enterContext(
            patch("clip.load", return_value=(self.model, self.preprocess))
        )
        self.model.encode_image.side_effect = self.encode
        self.model.encode_text.side_effect = self.encode

    @staticmethod
    def encode(inputs):
        if not torch.is_inference_mode_enabled() or torch.is_grad_enabled():
            raise AssertionError("Inference mode missing")
        return torch.tensor([[3, 4] + [0] * 510] * len(inputs), dtype=torch.float16)

    def test_image_batches_and_normalization(self):
        service = api.get_clip_service(self.settings)
        with Image.new("L", (20, 10)) as image:
            out = service.embed_images([image] * 5)
        self.assertEqual(out.shape, (5, 512))
        self.assertEqual(out.dtype, np.float32)
        np.testing.assert_allclose(out[:, :2], [[0.6, 0.8]] * 5)
        self.assertEqual(
            [len(c.args[0]) for c in self.model.encode_image.call_args_list], [2, 2, 1]
        )
        self.assertTrue(all(c.args[0].mode == "RGB" for c in self.preprocess.call_args_list))
        self.model.eval.assert_called_once()

    def test_text_order_and_batching(self):
        service = api.get_clip_service(self.settings)

        def encode(tokens):
            return torch.nn.functional.one_hot(tokens[:, 0].long(), 512).float()

        self.model.encode_text.side_effect = encode
        with patch(
            "clip.tokenize", side_effect=lambda t, truncate: torch.tensor([[int(x)] for x in t])
        ):
            out = service.embed_texts([" 3 ", "1", "4"])
        self.assertEqual(out.argmax(axis=1).tolist(), [3, 1, 4])
        self.assertEqual(out.dtype, np.float32)
        self.assertEqual(self.model.encode_text.call_count, 2)

    def test_modalities_normalize_each_row_independently(self):
        def mixed(inputs):
            rows = torch.zeros(len(inputs), 512)
            rows[0, 0] = 0.5
            rows[1, 511] = -9
            return rows

        self.model.encode_image.side_effect = mixed
        self.model.encode_text.side_effect = mixed
        service = api.get_clip_service(self.settings)
        with Image.new("RGB", (16, 16)) as im:
            images = service.embed_images([im, im])
        texts = service.embed_texts(["first", "second"])
        for matrix in (images, texts):
            self.assertEqual(matrix.shape, (2, 512))
            np.testing.assert_allclose(np.linalg.norm(matrix, axis=1), [1, 1])
        np.testing.assert_allclose(images @ texts.T, np.eye(2))

    def test_reuse_fallback_and_safe_log(self):
        with ThreadPoolExecutor(max_workers=4) as executor:
            services = list(executor.map(api.get_clip_service, [self.settings] * 8))
        self.assertTrue(all(s is services[0] for s in services))
        self.load.assert_called_once_with(
            "ViT-B/32", device="cpu", jit=False, download_root=str(self.settings.clip_cache_dir)
        )
        services[0].embed_texts(["private query"])
        raw = self.logs.getvalue()
        self.assertNotIn("private", raw)
        event = json.loads(raw)
        self.assertEqual(
            (event["device"], event["dimension"], event["batch_size"], event["model"]),
            ("cpu", 512, 2, "ViT-B/32"),
        )
        with self.assertRaises(api.EmbeddingError):
            api.get_clip_service(self.settings.model_copy(update={"clip_batch_size": 1}))

    def test_explicit_cpu(self):
        self.cuda.return_value = True
        service = api.get_clip_service(self.settings.model_copy(update={"clip_device": "cpu"}))
        self.assertEqual(service.device, "cpu")

    def test_invalid_inputs(self):
        service = api.get_clip_service(self.settings)
        for value in ([], None, "query", [" "], [1], ["a" * 4097]):
            with self.assertRaises(ValueError):
                service.embed_texts(value)
        for value in ([], None, ["path"], [Image.new("RGB", (0, 1))]):
            with self.assertRaises(ValueError):
                service.embed_images(value)
        with self.assertRaises(ValueError) as failure:
            service.embed_texts(["private " * 100])
        self.assertNotIn("private", str(failure.exception))
        self.model.encode_text.assert_not_called()
        self.model.encode_image.assert_not_called()

    def test_bad_model_results(self):
        service = api.get_clip_service(self.settings)
        for result in (
            None,
            torch.ones(1, 511),
            torch.ones(2, 512),
            torch.zeros(1, 512),
            torch.ones(1, 512, dtype=torch.int32),
            torch.full((1, 512), float("nan")),
            torch.full((1, 512), float("inf")),
        ):
            self.model.encode_text.side_effect = None
            self.model.encode_text.return_value = result
            with self.assertRaises(api.EmbeddingError):
                service.embed_texts(["sample"])

    def test_corrupt_cache_stops_before_download(self):
        with TemporaryDirectory() as folder, patch("urllib.request.urlopen") as network:
            cache = Path(folder)
            weights = cache / "ViT-B-32.pt"
            weights.write_bytes(b"broken")
            self.load.side_effect = self.real_load
            with self.assertRaisesRegex(api.EmbeddingError, "checksum"):
                api.get_clip_service(self.settings.model_copy(update={"clip_cache_dir": cache}))
            network.assert_not_called()
            self.assertNotIn(folder, self.logs.getvalue())
            self.assertEqual(weights.read_bytes(), b"broken")

    def test_failed_load_is_retryable(self):
        self.load.side_effect = OSError("private path")
        with self.assertRaises(api.EmbeddingError) as failure:
            api.get_clip_service(self.settings)
        self.assertNotIn("private", str(failure.exception))
        self.load.side_effect = None
        self.assertEqual(api.get_clip_service(self.settings).device, "cpu")

    def test_cuda_load_oom(self):
        self.cuda.return_value = True
        self.load.side_effect = torch.cuda.OutOfMemoryError("private")
        with (
            patch("torch.cuda.empty_cache") as clear,
            self.assertRaisesRegex(api.EmbeddingError, "CLIP_BATCH_SIZE"),
        ):
            api.get_clip_service(self.settings)
        clear.assert_called_once()
        self.assertIsNone(api._shared)
        self.assertNotIn("private", self.logs.getvalue())

    def test_cuda_batch_oom(self):
        self.cuda.return_value = True
        service = api.get_clip_service(self.settings)
        self.assertEqual(service.device, "cuda:0")
        with (
            patch.object(service, "_batch", side_effect=torch.cuda.OutOfMemoryError()),
            patch("torch.cuda.empty_cache") as clear,
            self.assertRaisesRegex(api.EmbeddingError, "CUDA memory"),
        ):
            service.embed_texts(["example"])
        clear.assert_called_once()
        with patch.object(service, "_batch", return_value=np.eye(1, 512, dtype=np.float32)):
            self.assertEqual(service.embed_texts(["example"]).shape, (1, 512))
        self.load.assert_called_once()

    def test_oom_cleanup_error_preserves_safe_failure(self):
        self.cuda.return_value = True
        service = api.get_clip_service(self.settings)
        row = np.eye(1, 512, dtype=np.float32)
        with (
            patch.object(
                service,
                "_batch",
                side_effect=[
                    np.repeat(row, 2, axis=0),
                    torch.cuda.OutOfMemoryError("private batch"),
                ],
            ) as batch,
            patch("torch.cuda.empty_cache", side_effect=RuntimeError("private cleanup")) as clear,
            self.assertRaisesRegex(api.EmbeddingError, "restart") as failure,
        ):
            service.embed_images([Image.new("RGB", (2, 2))] * 3)
        self.assertEqual(batch.call_count, 2)
        clear.assert_called_once()
        self.assertNotIn("private", str(failure.exception))
        self.assertNotIn("private", self.logs.getvalue())
        self.assertFalse(api._lock.locked())
