# VidIntel AI

Search your local videos by describing a scene. Type **“a photographer using a camera on a tripod”**, inspect the ranked previews and select a match to open the original video near that moment.

**Phase 18 · Security and reliability** · Designed for one trusted local user. Keep services on loopback.

[Windows setup](docs/setup.md) · [Milestones](#project-history) · [Test evidence](docs/development-status.md) · [Evaluation](evaluation/README.md) · [Backup and recovery](docs/recovery.md)

> **Local use only.** The API has no authentication. Keep the frontend, backend, PostgreSQL and Qdrant on loopback. Keep credentials in an untracked `.env` and private media, backups and model weights out of Git.

## Find a moment

[See the library, upload dialog and search results](docs/screenshots/README.md) with sample data.

1. **Upload** an MP4 or WebM from the library. The API validates the file, stores the original locally and registers a queued video in PostgreSQL.
2. **Process** the video. FFmpeg samples frames every two seconds by default. The backend records measured timestamps, creates JPEG previews and indexes normalized CLIP image embeddings in Qdrant. The processing request waits for completion.
3. **Search** completed videos across the library or filter to one video. Press Enter or click Search. Start with **Balanced**, try **Broad** for more candidates or **Strict** for fewer weak matches.
4. **Play** a result. Each card shows the filename, thumbnail, rank, time in `HH:MM:SS` and cosine similarity. Higher scores indicate closer matches within the query. They do not represent probabilities.

For example, the Windows test with `outdoors.mp4` ranked the photographer at **00:00:06** and grass at **00:00:04** first for their respective queries. “A dog swimming in a lake” returned no matches.

## Run locally on Windows

For a fresh installation, follow [Windows 11 installation and first search](docs/windows-install.md). It covers prerequisites, isolated setup, migrations and a generated sample video. Check for existing Docker volumes before creating new credentials.

If something stops working, use the [Windows troubleshooting guide](docs/troubleshooting.md) before changing settings or storage.

For an already configured checkout, run these commands from the repository root in PowerShell.

**Terminal 1 — databases and API**

```powershell
docker compose up -d --wait
docker compose ps
$py = ".\backend\.venv\Scripts\python.exe"
& $py -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

**Terminal 2 — readiness and frontend**

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/ready"
npm.cmd --prefix frontend run dev
```

Check that `ready`, `postgres` and `qdrant` are true. Open [the workspace](http://localhost:5173) or [the API docs](http://127.0.0.1:8000/docs). The frontend origin must match `FRONTEND_ORIGIN`. See the [upload walkthrough](docs/setup.md#upload-and-status-walkthrough).

## How search works

See the [architecture guide](docs/architecture.md) for nine diagrams tracing upload, processing, search, playback and recovery.

| Component | Responsibility |
| --- | --- |
| React, TypeScript and Vite | Library, upload progress, processing status, search and playback |
| FastAPI, SQLAlchemy and Alembic | Validate requests, coordinate processing and manage the PostgreSQL schema |
| PostgreSQL | Track video IDs, metadata, status and processed frame counts |
| FFprobe, FFmpeg and local storage | Inspect media, retain originals and generate timestamped previews |
| OpenAI CLIP ViT-B/32 and PyTorch | Encode images and text as normalized 512-dimensional vectors |
| Qdrant | Rank sampled frames by cosine similarity and support per-video filtering |
| Docker Compose | Run PostgreSQL and Qdrant with persistent named volumes |

A [local extraction command](docs/setup.md#frame-extraction) reads a registered video,
writes JPEG previews and records measured timestamps without changing its row.
The [frame index CLI](docs/setup.md#qdrant-frame-index) embeds these previews in batches,
stores them in Qdrant and searches them by text across all videos or one UUID.
The CLI can also remove a video's vectors without deleting its media.

## API reference

See the [local API guide](docs/api.md) for request examples, response fields and retry rules.

| Method | Path | Behavior |
|---|---|---|
| POST | `/api/videos` | Accept one multipart field named `file`. Return 201 with a UUID and metadata. |
| POST | `/api/videos/{video_id}/process` | Start or retry synchronously. Return 200 with completed metadata or 409 while busy. |
| POST | `/api/search` | Rank frames by text similarity, optionally within one video. Default 10, maximum 50. |
| GET | `/api/videos/{video_id}/thumbnails/{sample}` | Return a JPEG by zero-based preview number. |
| GET, HEAD | `/api/videos/{video_id}/stream` | Stream a registered MP4 or WebM with byte ranges. |
| GET | `/api/videos` | List newest first. Default limit 50, maximum 100, offset 0. |
| GET | `/api/videos/{video_id}` | Return metadata and status. Unknown UUIDs return 404. |
| GET | `/api/health`, `/api/v1/health` | Check liveness. |
| GET | `/api/v1/ready` | Check PostgreSQL and Qdrant connectivity. Return 503 when unavailable. |

## Project history

| Phase | Delivered |
| --- | --- |
| 1 | Defined the MVP around searching visual moments in a local video library. |
| 2 | Established the Windows environment, database services, pinned dependencies, CUDA and CLIP smoke tests, and frontend tooling. |
| 3 | Built the repository foundation with validated settings, structured logs, request IDs, database sessions, migrations, health checks and integration tests. |
| 4 | Added FastAPI routing, CORS validation and centralized error responses. |
| 5 | Added PostgreSQL video metadata and the Alembic video migration. |
| 6 | Implemented validated uploads, local storage, paginated listing and video details. |
| 7 | Extracted JPEG previews with measured timestamps and configurable sampling. |
| 8 | Added batched CLIP image and text embeddings and verified normalization on CUDA. |
| 9 | Implemented Qdrant indexing, similarity search, video filtering and vector removal. |
| 10 | Connected synchronous processing, status transitions and retries. |
| 11 | Added semantic search and controlled thumbnail access through the API. |
| 12 | Enabled byte-range streaming and playback near matched timestamps. |
| 13 | Built the responsive React workspace for the library, upload, search and playback. |
| 14 | Added upload progress, processing feedback, retry handling and MP4 edit-list support. |
| 14.1 | Introduced configurable relevance thresholds and Broad, Balanced and Strict sensitivity. |
| 15 | Completed the keyboard-accessible ranked gallery with video filtering, duplicate-submit prevention, loading, empty and error states. |
| 16 | Verified the full upload-to-playback workflow and aligned sampling validation with extraction limits. |
| 17 | Expanded backend and browser tests and added judged queries, repeatable retrieval metrics and GPU benchmarks. Preserved the verified MVP as [baseline-phase17](https://github.com/HarshitJoshi08/VidIntel-AI/tree/baseline-phase17). |
| 18.1 | Added a read-only consistency checker and verified backup and isolated restoration of the databases and media. |
| 18.2 | Enforced duration, pixel and disk limits, shared processing deadlines, timeout cleanup, retry handling and user-facing errors. |
| 18.3 | Restricted API hosts to loopback names and addresses, centralized browser origin checks and tested CORS preflight and error handling. See [local access rules](docs/setup.md#phase-183--local-api-access). |
| 18.4 | Omitted private settings from dumps, restricted Qdrant URLs to service origins, limited structured log fields by event and expanded Git exclusions. See [configuration and log privacy](docs/setup.md#phase-184--configuration-and-log-privacy). |
| 18.5 | Verified file identity when opening original videos, bounded manifest and thumbnail reads, and tested byte ranges. See [media file verification](docs/setup.md#phase-185--media-file-verification). |
| 18.6 | Added Qdrant readiness checks, bounded Docker logs, restricted container privileges and pinned Biome and Windows packaging tools. See [setup](docs/setup.md#phase-186--container-and-dependency-maintenance) and [open advisories](docs/development-status.md#phase-1866--gpu-dependency-review). |
| 18.7 | Limited each API worker to one upload, one search and one processing request at a time. Added [retry guidance](docs/setup.md#phase-187--concurrent-requests) and handled interrupted uploads. |
| 18.8 | Tested retries after interrupted processing, database outages and injected CUDA memory failures. Added [recovery steps](docs/recovery.md#interrupted-indexing) and guarded CUDA cache cleanup. |
| 18.9 | Compared CUDA performance, reviewed open advisories and verified the Windows build, tests and library integrity. See [results and limitations](docs/development-status.md#phase-189-review). |
| 18 follow-up | Verified that rejected uploads leave no new rows or files. Retrying extraction now cleans up eligible abandoned previews. See the [acceptance checklist](docs/development-status.md#phase-18-acceptance). |

## Resource limits and recovery

| Default | Value |
| --- | ---: |
| Upload size | 500 MB |
| Video duration | 20,000 seconds |
| Pixels per frame | 33,177,600 |
| Samples per video | 10,000 |
| Minimum free disk space | 256 MB |
| Processing deadline | 900 seconds |

A duration or resolution rejection (422) calls for a shorter or smaller video. For insufficient space (507), free disk space before retrying. A processing timeout (503) stops the decoder. In-flight model or database calls can exceed the deadline. See [limits and timeout behavior](docs/setup.md#phase-182--local-processing-limits).

With both databases running and processing idle, check the library from the repository root.

```powershell
.\backend\.venv\Scripts\python.exe -m scripts.check_library
```

The checker reports inconsistencies without repairing or deleting data. Back up PostgreSQL, Qdrant and local storage together. The [recovery drill](docs/recovery.md) restored seven videos and 37 points in isolation and verified search, thumbnails and streaming.

## Evaluation and limitations

The [evaluation guide](evaluation/README.md) covers the two test clips, [judged timestamps](evaluation/queries.json), sampling intervals and batch sizes. The Windows comparison used an RTX 3050 Laptop GPU (6 GB), PyTorch 2.11.0 with CUDA 12.8, two-second sampling and batches of four.

| Measurement | Phase 17 baseline | Phase 18.2 |
| --- | ---: | ---: |
| Runs / timed search requests | 1 / 33 | 3 / 99 |
| Frames per run | 12 | 12 |
| Hit@1, Hit@5 and Hit@10 | 7/9 each | 7/9 each |
| Negative queries returning results | 0/2 | 0/2 |
| Outdoors processing | 927.870 ms | 801.856 ms |
| Studio processing | 436.948 ms | 393.077 ms |
| Median search latency | 65.962 ms | 66.365 ms |
| P95 search latency | 107.239 ms | 133.375 ms |
| Peak PyTorch allocation during processing | 371.22 MiB | 371.22 MiB |
| Peak PyTorch allocation during search | 362.41 MiB | 362.41 MiB |

Phase 18.2 reports median processing times across three runs and pooled warm FastAPI TestClient latencies. P95 rose in every run. A matched comparison is needed to determine why. See [detailed results](docs/development-status.md).

The same nine positive and two negative queries were reused. This small test cannot establish accuracy across other libraries. The two-second samples missed the rocket and cat moments. CLIP compares individual frames with text, so it can miss brief events and cannot reliably infer motion.

## Development checks

Follow the [testing guide](docs/testing.md) for all five backend test groups, browser checks and CUDA evaluation.

At `23a3a45`, Linux passed all 166 backend tests. Windows passed 164 and skipped two symlink checks due to permissions. The Windows library matched the backup before and after testing. The earlier frontend build and Playwright smoke test passed. Neither follow-up changed frontend code.

[Dependency advisories remain open](docs/development-status.md#phase-189-review). If preview extraction stops during decoding, see [manual recovery](docs/recovery.md#interrupted-preview-publication).

Phase 18.8 verified search recovery after separate PostgreSQL and Qdrant outages. On Windows, image and text inference reproduced the reference vectors after simulated second-batch failures. See [test coverage and limits](docs/development-status.md#phase-188--failure-recovery).

Phase 18.7 passed 157 of 159 Windows backend tests. Two symlink checks skipped due to permissions. The [CUDA evaluation](docs/development-status.md#phase-187--concurrent-requests) reproduced all baseline ranks with a median of 56.967 ms across 33 sequential searches.

Phase 18.6 passed 154 backend tests on Windows after upgrading the working environment. Two symlink tests required additional permissions. CUDA embeddings, frontend lint, the production build and Playwright passed. Library checks matched the backup for seven videos and 37 points. The [maintenance notes](docs/development-status.md) cover the remaining advisory findings.

Phase 18.5 passed 156 backend tests on Linux and 154 on Windows. Windows skipped two symlink checks due to permissions. Live Windows checks verified all seven original video hashes, 21 byte ranges and 37 thumbnails. The [verification notes](docs/development-status.md) include the CUDA results and test boundaries.

Phase 18.3 also passed frontend lint, TypeScript, the production build and the Playwright UI test. Phases 18.4 and 18.5 changed no frontend code.

Run the standard checks from the repository root after setup.

```powershell
$py = ".\backend\.venv\Scripts\python.exe"
& $py -m pip install -r backend/requirements-dev.txt
& $py -m unittest discover -s tests -v
& $py -m ruff check backend/app backend/migrations tests scripts
& $py -m ruff format --check backend/app backend/migrations tests scripts
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run lint
docker compose config --quiet
```

Run the [read-only integration tests](docs/setup.md#service-integration-tests)
separately with PostgreSQL and Qdrant running. Default unit discovery skips them.
The [Phase 6 checks](docs/development-status.md#repeat-verification-on-windows) also cover PostgreSQL writes and real media uploads.

See [CLIP verification](docs/setup.md#embedding-service) for model checks. Build the frontend before running `tests/ui_states.py` in a Playwright environment.

## Repository guide

| Directory | Contents |
| --- | --- |
| [backend](backend/) | FastAPI application, migrations and Python dependency locks |
| [frontend](frontend/) | React application, API client, styles and build configuration |
| [scripts](scripts/) | Connectivity, GPU, extraction, indexing, evaluation and library checks |
| [tests](tests/) | Unit, integration, media, API and browser tests |
| [evaluation](evaluation/) | Evaluation protocol, queries and recorded results |
| [docs](docs/) | Setup, development history and recovery instructions |

## Contributing and security

See the [contribution guide](CONTRIBUTING.md) for setup, testing and pull requests.
For sensitive findings, follow the [security policy](SECURITY.md) before opening an issue.

## License and third-party materials

VidIntel AI is available under the [MIT License](LICENSE), copyright
2026 Harshit Joshi. Include the copyright and permission notices when
redistributing copies or substantial portions of the software.

See [third-party notices](THIRD_PARTY_NOTICES.md) for dependencies,
CLIP weights and evaluation images. Uploaded videos remain subject to
their owners' rights.
