"""Opt-in service check with synthetic data and real OpenAI weights."""

import argparse

import numpy as np
import torch
from PIL import Image

from backend.app.config import load_settings
from backend.app.embeddings import EmbeddingError, get_clip_service


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expect-device", choices=["cuda:0", "cpu"])
    args = parser.parse_args()
    settings = load_settings()
    selected = "cuda:0" if settings.clip_device == "cuda:0" and torch.cuda.is_available() else "cpu"
    print(f"torch={torch.__version__} CUDA runtime={torch.version.cuda} selected={selected}")
    if args.expect_device and selected != args.expect_device:
        parser.error("Unexpected device. Check CLIP_DEVICE, PyTorch and GPU availability.")
    if selected == "cuda:0":
        torch.cuda.reset_peak_memory_stats()
    try:
        service = get_clip_service(settings)
        if service.device != selected or service is not get_clip_service(settings):
            raise SystemExit("Unexpected device or model reuse failure.")
        with Image.new("RGB", (224, 224), "red") as red:
            images = service.embed_images([red] * (service.batch_size + 1))
        texts = service.embed_texts(["the color red", "the color blue"])
    except (EmbeddingError, ValueError) as error:
        parser.error(str(error))
    for label, matrix, rows in (("images", images, service.batch_size + 1), ("texts", texts, 2)):
        if (
            matrix.shape != (rows, 512)
            or matrix.dtype != np.float32
            or not np.isfinite(matrix).all()
        ):
            raise SystemExit("Invalid embeddings.")
        norms = np.linalg.norm(matrix, axis=1)
        if not np.allclose(norms, 1, atol=1e-5):
            raise SystemExit("Unexpected vector length.")
        print(f"{label} {matrix.shape} float32 norms={norms.min():.6f}..{norms.max():.6f}")
    scores = images @ texts.T
    if not (scores[:, 0] > scores[:, 1]).all():
        raise SystemExit("Red did not outrank blue. Check preprocessing and model weights.")
    print(f"red={scores[0, 0]:.4f} blue={scores[0, 1]:.4f}")
    if selected == "cuda:0":
        print(f"Peak PyTorch allocation {torch.cuda.max_memory_allocated() / 2**20:.1f} MiB")
    print(f"PASS ViT-B/32 normalized image and text embeddings on {selected}")


if __name__ == "__main__":
    main()
