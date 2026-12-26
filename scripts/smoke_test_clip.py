"""Check real CLIP inference with a synthetic red image on the verified GPU."""

import os

import clip
import torch
from PIL import Image
from torch.nn.functional import normalize

from check_gpu import verify_gpu


def main() -> None:
    device = verify_gpu()
    torch.cuda.reset_peak_memory_stats(device)

    model, preprocess = clip.load(
        "ViT-B/32",
        device=device,
        download_root=os.getenv("CLIP_CACHE_DIR"),
    )

    model.eval()

    image = preprocess(
        Image.new("RGB", (224, 224), "red")
    ).unsqueeze(0)

    tokens = clip.tokenize([
        "the color red",
        "the color blue",
    ])

    with torch.inference_mode():
        x = normalize(model.encode_image(image.to(device)).float())
        y = normalize(model.encode_text(tokens.to(device)).float())

        for features, rows in [(x, 1), (y, 2)]:
            if features.device != device or features.shape != (rows, 512):
                raise SystemExit(
                    "Unexpected embedding device or dimensions."
                )

            torch.testing.assert_close(
                features.norm(dim=1),
                torch.ones(rows, device=device),
            )

        red, blue = (x @ y.T)[0].tolist()

    print(f"Image {tuple(x.shape)}, text {tuple(y.shape)}, device {x.device}")

    peak = torch.cuda.max_memory_allocated(device) / 2**20

    print(f"Peak PyTorch allocation including model load {peak:.1f} MiB")
    print(f"Cosine scores red={red:.4f} blue={blue:.4f}")

    if not red > blue:
        raise SystemExit(
            "Red did not outrank blue. Review preprocessing and weights."
        )

    print("PASS: ViT-B/32 image and text embeddings on CUDA")


if __name__ == "__main__":
    main()