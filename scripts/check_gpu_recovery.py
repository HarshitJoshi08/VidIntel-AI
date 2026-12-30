"""Opt-in real CUDA inference with injected failures. Run as a separate process."""

from unittest.mock import patch

import numpy as np
import torch
from PIL import Image

from backend.app.config import load_settings
from backend.app.embeddings import EmbeddingError, get_clip_service


def main():
    settings = load_settings()
    if settings.clip_device != "cuda:0" or not torch.cuda.is_available():
        raise SystemExit("Requires configured cuda:0 and available CUDA")
    service = get_clip_service(settings)
    if service.device != "cuda:0":
        raise SystemExit("Unexpected inference device")
    print(torch.cuda.get_device_name(0), torch.__version__, "batch", service.batch_size)
    with Image.new("RGB", (224, 224), "red") as image:
        for name, encode, item in [
            ("image", service.embed_images, image),
            ("text", service.embed_texts, "a red image"),
        ]:
            items = [item] * (service.batch_size + 1)
            expected = encode(items)
            real = service._batch
            calls = 0

            def interrupt(batch, *, image):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise torch.cuda.OutOfMemoryError("synthetic-oom-marker")
                return real(batch, image=image)

            with patch.object(service, "_batch", side_effect=interrupt):
                try:
                    encode(items)
                except EmbeddingError as exc:
                    if (
                        calls != 2
                        or "CLIP_BATCH_SIZE" not in str(exc)
                        or "synthetic-oom-marker" in str(exc)
                    ):
                        raise SystemExit("Unexpected error handling") from None
                else:
                    raise SystemExit("Injected failure was ignored")
            if get_clip_service(settings) is not service:
                raise SystemExit("Unexpected model replacement")
            actual = encode(items)
            if actual.shape != (len(items), 512) or not np.isfinite(actual).all():
                raise SystemExit("Unexpected retry output")
            np.testing.assert_allclose(np.linalg.norm(actual, axis=1), 1, atol=1e-5)
            np.testing.assert_allclose(actual, expected, atol=1e-5, rtol=1e-4)
            print("PASS", name, "injected second-batch OOM and real CUDA retry", actual.shape)


if __name__ == "__main__":
    main()
