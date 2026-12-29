"""Run the four pretrained configurations in separate processes."""

import argparse
import json
import subprocess
import sys
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("media", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--require-cuda", action="store_true")
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    for interval, batch in [(2, 4), (1, 1), (2, 1), (1, 4)]:
        output = args.output / f"interval{interval}-batch{batch}.json"
        cmd = [
            sys.executable,
            "-m",
            "scripts.evaluate",
            str(args.media),
            "--interval",
            str(interval),
            "--batch",
            str(batch),
            "--output",
            str(output),
        ]
        if args.require_cuda:
            cmd.append("--require-cuda")
        subprocess.run(cmd, check=True)
    print("interval batch frames hits@5 hits@10 positives neg_hits median_ms peak_MiB")
    for path in sorted(args.output.glob("interval*-batch*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        quality = row["quality"]
        clips = row["clips"].values()
        print(
            row["interval"],
            row["batch"],
            sum(v["frames"] for v in clips),
            quality["hits@5"],
            quality["hits@10"],
            quality["positive_queries"],
            quality["negatives_with_hits"],
            row["median_search_ms"],
            max([row["search_peak_allocated_MiB"]] + [v["peak_allocated_MiB"] for v in clips])
            if row["gpu"]
            else "n/a",
        )


if __name__ == "__main__":
    main()
