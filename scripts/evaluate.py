"""Run one isolated FastAPI evaluation. Use a new process for each configuration."""

import argparse
import json
import platform
import time
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import numpy as np
import torch
from fastapi.testclient import TestClient
from sqlalchemy.schema import CreateSchema, DropSchema

from backend.app import embeddings
from backend.app.config import load_settings
from backend.app.main import app
from backend.app.models import Video
from scripts.eval_metrics import DATA, evaluate, first_rank


class PipelineProbe:
    """Constant unit vectors exercise storage/transport only. Never score these."""

    device = "probe"

    def embed_texts(self, items):
        return np.eye(1, 512, dtype=np.float32).repeat(len(items), axis=0)

    embed_images = embed_texts


@contextmanager
def isolated(settings):
    name = settings.qdrant_collection
    with (
        patch("backend.app.main.load_settings", return_value=settings),
        TestClient(app, base_url="http://127.0.0.1:8000") as api,
    ):
        q = app.state.qdrant
        if q.collection_exists(name):
            raise RuntimeError("Collection collision")
        engine = app.state.engine.execution_options(schema_translate_map={None: name})
        with engine.begin() as conn:
            conn.execute(CreateSchema(name))
            Video.__table__.create(conn)
        try:
            with patch.object(app.state, "engine", engine):
                yield api
        finally:
            try:
                if q.collection_exists(name):
                    q.delete_collection(name)
            finally:
                with engine.begin() as conn:
                    Video.__table__.drop(conn)
                    conn.execute(DropSchema(name))


def post(api, path, **kwargs):
    start = time.perf_counter()
    res = api.post("/api/" + path, **kwargs)
    elapsed = (time.perf_counter() - start) * 1000
    if not res.is_success:
        raise RuntimeError(f"{path} HTTP {res.status_code}: {res.text[:200]}")
    return res.json(), round(elapsed, 3)


def run(args):
    labels = json.loads((DATA / "queries.json").read_text())
    if getattr(args, "reversed_timing", False):
        from scripts.timing_set import labels as timing_labels

        labels = timing_labels()
        if json.loads((args.media / "queries.json").read_text(encoding="utf8")) != labels:
            raise ValueError("Rebuild the timing set before evaluation")
    clips = {
        v: (args.media / (v + ".mp4")).read_bytes()
        for v in sorted({r["video"] for r in labels if r["video"]})
    }
    with ExitStack() as stack:
        folder = Path(stack.enter_context(TemporaryDirectory())).resolve()
        settings = load_settings().model_copy(
            update=dict(
                storage_dir=folder,
                qdrant_collection="eval_" + uuid4().hex,
                adaptive_sampling=False,
                frame_interval_seconds=args.interval,
                clip_batch_size=args.batch,
                search_min_score=0.23,
                log_level="WARNING",
            )
        )
        if args.require_cuda and (
            args.pipeline_only or settings.clip_device != "cuda:0" or not torch.cuda.is_available()
        ):
            raise SystemExit("CUDA required. Check CLIP_DEVICE and the PyTorch installation.")
        if args.pipeline_only:
            stack.enter_context(
                patch.object(embeddings, "get_clip_service", return_value=PipelineProbe())
            )
        api = stack.enter_context(isolated(settings))
        start = time.perf_counter()
        encoder = embeddings.get_clip_service(settings)
        gpu = encoder.device == "cuda:0"
        if args.require_cuda and not gpu:
            raise RuntimeError("CUDA required")
        encoder.embed_texts(["a video frame"])
        if gpu:
            torch.cuda.synchronize()
        report = dict(
            device=encoder.device,
            encoder="constant probe" if args.pipeline_only else settings.clip_model,
            gpu=torch.cuda.get_device_name(0) if gpu else None,
            host=platform.system(),
            cpu=platform.processor(),
            torch=str(torch.__version__),
            interval=args.interval,
            batch=args.batch,
            model_and_first_text_ms=round((time.perf_counter() - start) * 1000, 3)
            if not args.pipeline_only
            else None,
            clips={},
            searches=[],
        )
        names = {}
        samples = []
        for name, content in clips.items():
            row, _ = post(api, "videos", files={"file": (name + ".mp4", content, "video/mp4")})
            uid = row["id"]
            names[uid] = name
            if gpu:
                torch.cuda.reset_peak_memory_stats()
            result, elapsed = post(api, f"videos/{uid}/process")
            manifest = json.loads((settings.thumbnails_dir / uid / "manifest.json").read_text())
            times = [f["timestamp_seconds"] for f in manifest["frames"]]
            if (
                result["status"] != "completed"
                or result["processed_frame_count"] != len(times)
                or manifest["video_id"] != uid
            ):
                raise RuntimeError("Processing/manifest disagreement")
            samples.extend((name, t) for t in times)
            report["clips"][name] = dict(
                sha256=sha256(content).hexdigest(),
                process_ms=elapsed,
                frames=len(times),
                timestamps=times,
                peak_allocated_MiB=round(torch.cuda.max_memory_allocated() / 2**20, 2)
                if gpu
                else None,
            )
        report["sampled_queries"] = sum(
            first_rank(r, samples) is not None for r in labels if r["seconds"]
        )

        def search(query):
            return post(api, "search", json=dict(query=query, limit=10, sensitivity="balanced"))

        _, report["warmup_ms"] = search("an outdoor scene")
        rankings = []
        latencies = []
        if gpu:
            torch.cuda.reset_peak_memory_stats()
        for label in labels:
            runs = [search(label["query"]) for _ in range(3)]
            hits = runs[0][0]
            times = [t for _, t in runs]
            latencies.extend(times)
            ranks = [(names[h["video_id"]], h["timestamp_seconds"]) for h in hits]
            rankings.append(ranks)
            report["searches"].append(
                dict(
                    query=label["query"],
                    ms=times,
                    ranking=None if args.pipeline_only else ranks,
                    scores=None if args.pipeline_only else [h["score"] for h in hits],
                )
            )
        report["median_search_ms"] = median(latencies)
        report["search_peak_allocated_MiB"] = (
            round(torch.cuda.max_memory_allocated() / 2**20, 2) if gpu else None
        )
        report["quality"] = None if args.pipeline_only else evaluate(labels, rankings)
        if getattr(args, "reversed_timing", False):
            report["dataset"] = "reversed-timing"
        return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("media", type=Path)
    p.add_argument("--interval", type=int, choices=[1, 2], required=True)
    p.add_argument("--batch", type=int, choices=[1, 4], required=True)
    p.add_argument("--reversed-timing", action="store_true", help="Use scripts.timing_set output")
    p.add_argument("--pipeline-only", action="store_true")
    p.add_argument("--require-cuda", action="store_true")
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if args.output.exists():
        p.error("Choose a fresh output path")
    report = run(args)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(report, out, indent=2)
    print(json.dumps({k: v for k, v in report.items() if k != "searches"}))
