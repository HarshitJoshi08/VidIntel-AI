"""Build an independent reversed timeline from the two verified evaluation clips."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from scripts.eval_metrics import DATA

HASHES = {
    "outdoors": "b4568fce0e80ae490cd5b7089aea696ad58bd4a523e690adc38af5ed25a3dfa7",
    "studio": "996fca008b36676c7eefe2ddac33d491b302a1c3cbdc6cd5f1c55d0a7c8aba6f",
}
ALTERNATES = {
    ("outdoors", 0): "brickwork",
    ("outdoors", 3): "a space rocket before liftoff",
    ("outdoors", 4): "green blades of grass",
    ("outdoors", 6): "a person standing behind a tripod",
    ("outdoors", 8): "a surface covered in gravel",
    ("studio", 0): "a hot drink in a cup",
    ("studio", 2): "the outline of a horse",
    ("studio", 5): "a tabby cat's face",
    ("studio", 6): "a portrait of an astronaut",
}


def labels():
    rows = json.loads((DATA / "queries.json").read_text())
    result = []
    for row in rows:
        times = row["seconds"]
        mapped = dict(row, seconds=sorted(11 - t for t in times))
        result.append(mapped)
        if times:
            result.append(dict(mapped, query=ALTERNATES[row["video"], times[0]]))
    return result + [
        dict(query=q, video=None, seconds=[])
        for q in ("a sailboat at sea", "a snowy mountain peak")
    ]


def frames(path):
    data = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(path), "-an", "-f", "framemd5", "-"], timeout=90
    ).decode()
    rows = [line.split(",") for line in data.splitlines() if line and not line.startswith("#")]
    if "#tb 0: 1/24" not in data or [int(r[2]) for r in rows] != list(range(288)):
        raise ValueError("Expected 288 consecutive frames at 24 fps")
    return [r[-1].strip() for r in rows]


def build(source, dest):
    for name, digest in HASHES.items():
        if hashlib.sha256((source / f"{name}.mp4").read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected source {name}")
    dest.mkdir()
    for name in HASHES:
        src = source / f"{name}.mp4"
        out = dest / src.name
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-n",
                "-i",
                str(src),
                "-vf",
                "reverse",
                "-an",
                "-c:v",
                "libx264",
                "-qp",
                "0",
                "-pix_fmt",
                "yuv420p",
                str(out),
            ],
            check=True,
            timeout=120,
        )
        if frames(out) != frames(src)[::-1]:
            raise ValueError(f"Decoded frame mismatch for {name}")
        print(name, "288 frames verified", hashlib.sha256(out.read_bytes()).hexdigest())
    rows = labels()
    (dest / "queries.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf8")
    print(dest, len(rows), "queries")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    build(args.source, args.dest)
