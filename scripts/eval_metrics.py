"""Frame-ranked query success, evaluated on exactly one ranked list per query."""

import json
import math
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "evaluation"


def first_rank(label, ranking):
    """One-based first frame with matching video and time, or None."""
    for rank, (video, t) in enumerate(ranking, 1):
        if video == label["video"] and any(abs(t - s) <= 0.05 for s in label["seconds"]):
            return rank
    return None


def evaluate(labels, rankings):
    if not labels or len(labels) != len(rankings):
        raise ValueError("Expected one ranking per label")
    ranks = []
    negatives = []
    for label, hits in zip(labels, rankings, strict=True):
        times = label["seconds"]
        if (
            not label["query"].strip()
            or bool(times) != (label["video"] is not None)
            or any(not math.isfinite(s) or s < 0 for s in times)
        ):
            raise ValueError("Invalid judgment")
        if times:
            ranks.append(first_rank(label, hits))
        else:
            negatives.append(bool(hits))
    return {
        "positive_queries": len(ranks),
        "first_ranks": ranks,
        **{f"hits@{k}": sum(r is not None and r <= k for r in ranks) for k in (5, 10)},
        "negative_queries": len(negatives),
        "negatives_with_hits": sum(negatives),
    }


if __name__ == "__main__":
    labels = json.loads((DATA / "recorded.json").read_text())
    print(
        json.dumps(
            evaluate(labels, [[(r["video"], t) for t in r["ranking"]] for r in labels]), indent=2
        )
    )
