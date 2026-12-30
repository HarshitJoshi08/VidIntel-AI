"""Opt-in OpenAI CLIP inference. Import only in processes that need embeddings."""

import gc
import logging
import warnings
from collections.abc import Sequence
from contextlib import contextmanager
from threading import Lock
from typing import Any, Iterator

import clip
import numpy as np
import torch
from numpy.typing import NDArray
from PIL import Image

from .config import Settings
from .observability import create_logger, emit

DIMENSION = 512
_MAX_TEXT_CHARS = 4096
_lock = Lock()
_shared: "_ClipService | None" = None


class EmbeddingError(RuntimeError):
    """An operational failure with a safe message for the caller."""


@contextmanager
def _guard(device: str, logger: logging.Logger) -> Iterator[None]:
    """Unwind the failed call before releasing unused CUDA allocations."""
    try:
        yield
        return
    except torch.cuda.OutOfMemoryError:
        if device == "cpu":
            raise EmbeddingError("Insufficient CPU memory for CLIP.") from None
    except (EmbeddingError, ValueError):
        raise
    except Exception:
        raise EmbeddingError("CLIP failed. Check model cache, installation and device.") from None
    gc.collect()
    emit(logger, "clip.out_of_memory", logging.WARNING, device=device)
    try:
        torch.cuda.empty_cache()
    except RuntimeError:
        raise EmbeddingError(
            "CUDA memory exhausted and cache cleanup failed. Free GPU memory and restart."
        ) from None
    raise EmbeddingError(
        "CUDA memory exhausted. Free GPU memory or lower CLIP_BATCH_SIZE to 1 and restart. "
        "For CPU inference set CLIP_DEVICE=cpu."
    )


def _vectors(features: torch.Tensor, rows: int, device: str) -> NDArray[np.float32]:
    if (
        not isinstance(features, torch.Tensor)
        or not features.is_floating_point()
        or features.shape != (rows, DIMENSION)
        or str(features.device) != device
    ):
        raise EmbeddingError("Unexpected CLIP output shape, dtype or device.")
    values = features.float()
    norms = torch.linalg.vector_norm(values, dim=1, keepdim=True)
    if not (torch.isfinite(norms) & (norms > 0)).all().item():
        raise EmbeddingError("CLIP returned invalid or zero vectors.")
    result = (values / norms).cpu().numpy()
    if not np.allclose(np.linalg.norm(result, axis=1), 1.0, atol=1e-5):
        raise EmbeddingError("CLIP normalization failed.")
    return result


class _ClipService:
    """Obtain via get_clip_service. Calls share one serialized inference stream."""

    def __init__(self, settings: Settings, device: str, logger: logging.Logger) -> None:
        self.device = device
        self.batch_size = settings.clip_batch_size
        self._logger = logger
        self._config = _key(settings)
        cache = settings.clip_cache_dir
        try:
            # The pinned loader includes the local path in a corrupt-cache warning.
            # Stop before it can overwrite a damaged file or disclose the path.
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore",
                    message="unclosed file.*",
                    category=ResourceWarning,
                    module=r"clip\.clip",
                )
                warnings.filterwarnings(
                    "error",
                    message=r".*SHA256 checksum does not match.*",
                    category=UserWarning,
                    module=r"clip\.clip",
                )
                self._model, self._preprocess = clip.load(
                    settings.clip_model,
                    device=device,
                    jit=False,
                    download_root=str(cache) if cache else None,
                )
            self._model.eval()
        except UserWarning:
            raise EmbeddingError(
                "CLIP cache checksum failed. Check the cached ViT-B-32.pt file."
            ) from None
        except torch.cuda.OutOfMemoryError:
            raise
        except Exception:
            raise EmbeddingError(
                "Cannot load ViT-B/32. Check CLIP_CACHE_DIR, weights and device."
            ) from None
        emit(
            logger,
            "clip.loaded",
            model=settings.clip_model,
            dimension=DIMENSION,
            device=device,
            requested_device=settings.clip_device,
            batch_size=self.batch_size,
            cache_configured=cache is not None,
            dtype="float32",
            normalized=True,
        )

    def embed_images(self, images: Sequence[Image.Image]) -> NDArray[np.float32]:
        """Return one ordered unit vector per caller-owned Pillow image."""
        if (
            not isinstance(images, (list, tuple))
            or not images
            or any(not isinstance(image, Image.Image) or min(image.size) <= 0 for image in images)
        ):
            raise ValueError("Provide a nonempty list or tuple of Pillow images.")
        return self._embed(images, image=True)

    def embed_texts(self, texts: Sequence[str]) -> NDArray[np.float32]:
        """Reject blanks and overlong token sequences without logging text."""
        if (
            not isinstance(texts, (list, tuple))
            or not texts
            or any(
                not isinstance(t, str) or len(t) > _MAX_TEXT_CHARS or not t.strip() for t in texts
            )
        ):
            raise ValueError(
                "Provide nonblank strings of at most 4096 characters in a list or tuple."
            )
        return self._embed(texts, image=False)

    def _embed(self, items: Sequence[Any], *, image: bool) -> NDArray[np.float32]:
        with _lock, _guard(self.device, self._logger), torch.inference_mode():
            output = np.empty((len(items), DIMENSION), dtype=np.float32)
            for start in range(0, len(items), self.batch_size):
                batch = items[start : start + self.batch_size]
                output[start : start + len(batch)] = self._batch(batch, image=image)
            return output

    def _batch(self, batch: Sequence[Any], *, image: bool) -> NDArray[np.float32]:
        # Keep all GPU references in this short-lived frame, including on failure.
        if image:
            try:
                inputs = torch.stack([self._preprocess(im.convert("RGB")) for im in batch])
            except (OSError, ValueError, TypeError):
                raise ValueError(
                    "Cannot preprocess image. Check that it is open and readable."
                ) from None
            features = self._model.encode_image(inputs.to(self.device))
        else:
            try:
                inputs = clip.tokenize([t.strip() for t in batch], truncate=False)
            except torch.cuda.OutOfMemoryError:
                raise
            except (RuntimeError, UnicodeError, ValueError):
                raise ValueError(
                    "Invalid text or CLIP context exceeded (77 tokens including markers)."
                ) from None
            features = self._model.encode_text(inputs.to(self.device))
        return _vectors(features, len(batch), self.device)


def _key(settings: Settings) -> tuple[object, ...]:
    return (
        settings.clip_model,
        settings.clip_device,
        settings.clip_batch_size,
        settings.clip_cache_dir,
    )


def get_clip_service(settings: Settings) -> _ClipService:
    """Load on first use only. Restart to change model settings in this process."""
    global _shared
    with _lock:
        if _shared is not None:
            if _shared._config != _key(settings):
                raise EmbeddingError("CLIP configuration changed. Restart the process.")
            return _shared
        logger = create_logger(settings.log_level)
        device = (
            "cuda:0" if settings.clip_device == "cuda:0" and torch.cuda.is_available() else "cpu"
        )
        with _guard(device, logger):
            _shared = _ClipService(settings, device, logger)
        return _shared
