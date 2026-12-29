"""Build deterministic scene sequences from the scikit-image 0.24 sample files."""

import argparse
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageOps

SEQUENCES = {
    "outdoors": "brick brick brick rocket grass grass camera camera gravel gravel gravel gravel",
    "studio": "coffee coffee horse horse horse chelsea astronaut astronaut astronaut coffee coffee coffee",
}


def generate(data, output):
    output.mkdir(parents=True, exist_ok=True)
    for name, sequence in SEQUENCES.items():
        with TemporaryDirectory() as folder:
            for i, asset in enumerate(sequence.split()):
                with Image.open(
                    data / Path(asset).with_suffix(".jpg" if asset == "rocket" else ".png")
                ) as image:
                    ImageOps.pad(image.convert("RGB"), (480, 320)).save(
                        Path(folder) / f"{i:02}.png"
                    )
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-n",
                    "-framerate",
                    "1",
                    "-i",
                    str(Path(folder) / "%02d.png"),
                    "-vf",
                    "fps=24",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:v",
                    "libx264",
                    "-crf",
                    "18",
                    "-movflags",
                    "+faststart",
                    str(output / f"{name}.mp4"),
                ],
                check=True,
                timeout=120,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    generate(args.data, args.output)
