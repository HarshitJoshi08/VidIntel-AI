# VidIntel AI

**Find a moment in your local videos by describing what you remember.** Search for *a photographer using a camera on a tripod*, compare ranked previews and open the original video at the matching timestamp.

[![CI](https://github.com/HarshitJoshi08/VidIntel-AI/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/HarshitJoshi08/VidIntel-AI/actions/workflows/ci.yml)
![Python 3.11](https://img.shields.io/badge/Python-3.11-326899)
![FastAPI](https://img.shields.io/badge/API-FastAPI-00796B)
![React and TypeScript](https://img.shields.io/badge/React-TypeScript-3056A3)
![CLIP ViT-B/32](https://img.shields.io/badge/CLIP-ViT--B%2F32-5945B5)
[![MIT License](https://img.shields.io/badge/License-MIT-33754A)](LICENSE)

[Install on Windows](docs/windows-install.md) · [Architecture](#how-search-works) · [Benchmarks](#evaluation-and-limitations) · [API](docs/api.md) · [Project history](#project-history)

![Balanced search for a person working with equipment returns timestamped previews of an astronaut and a photographer](docs/screenshots/search.png)

*Production frontend with simulated responses. The example scores are illustrative. [Screenshot details and image credits](docs/screenshots/README.md).*

> **Local use only.** The API has no user authentication. Keep all services on loopback and use trusted media. Read the [security policy](SECURITY.md) before deployment.

## Find a moment

| Browse your library | Select a video |
| --- | --- |
| ![Library showing three completed videos](docs/screenshots/library.png) | ![Upload dialog with an MP4 selected](docs/screenshots/upload.png) |

1. **Upload** an MP4 or WebM from the library. The API validates the file, stores the original locally and registers a queued video in PostgreSQL.
2. **Process** the video. FFmpeg samples frames every two seconds by default. The backend records measured timestamps, creates JPEG previews and indexes normalized CLIP image embeddings in Qdrant. The processing request waits for completion.
3. **Search** completed videos across the library or filter to one video. Press Enter or click Search. Start with **Balanced**, try **Broad** for more candidates or **Strict** for fewer weak matches.
4. **Play** a result. Each card shows the filename, thumbnail, rank, time in `HH:MM:SS` and cosine similarity. Higher scores indicate closer matches within the query. They do not represent probabilities.

For example, the Windows test with `outdoors.mp4` ranked the photographer at **00:00:06** and grass at **00:00:04** first for their respective queries. “A dog swimming in a lake” returned no matches.

## Run locally on Windows

For a first installation, follow the [Windows 11 guide](docs/windows-install.md) to set up Python 3.11, Node.js, Docker Desktop, FFmpeg, FFprobe and CLIP. It covers database migrations, CUDA and CPU settings, and a generated sample video. Check for existing Docker volumes before creating credentials.

**Already set up?** Use the [daily startup commands](docs/windows-install.md#daily-startup) below. If a service fails, start with [troubleshooting](docs/troubleshooting.md).

<details>
<summary>Start the databases, API and frontend in PowerShell</summary>

Start Docker Desktop. Open two PowerShell terminals at the repository
root. For the first session, the database startup command can safely be
repeated with the same settings.

**Terminal 1 — API**

```powershell
docker compose up -d --wait
if ($LASTEXITCODE -ne 0) { throw "Database startup failed" }
$py = ".\backend\.venv\Scripts\python.exe"
& $py -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

**Terminal 2 — readiness and frontend**

```powershell
$r = Invoke-RestMethod "http://127.0.0.1:8000/api/v1/ready" -ErrorAction Stop
if (-not ($r.ready -and $r.postgres -and $r.qdrant)) { throw "API not ready" }
npm.cmd --prefix frontend run dev -- --host localhost --port 5173 --strictPort
```

Open [the library](http://localhost:5173). To stop, finish any active
processing, press Ctrl+C in each terminal and optionally run
`docker compose stop`. Keep the database volumes and local storage together.

</details>

## How search works

During processing, FFmpeg samples the original video every two seconds by default. CLIP turns each preview into a normalized 512-dimensional vector. At search time, CLIP encodes the description in the same space, so the application can compare it with the stored vectors without decoding every video again.

Search checks the Qdrant vector schema on every request. It uses one collection lookup before the vector query when the collection is healthy. See the [paired latency measurements](evaluation/README.md#search-validation-latency).

Newly processed MP4s preserve a delayed video start in preview and playback timestamps. Existing indexes keep their saved times. See [playback timing](docs/development-status.md#phase-206-playback-timing).

For brief scenes, set `ADAPTIVE_SAMPLING=true` in your local `.env` and restart the API before uploading. New videos up to 10,000 seconds use one-second intervals. Longer videos use wider intervals to stay within the sample budget. Existing videos keep their saved interval. See [sampling results and limits](docs/development-status.md#phase-203-adaptive-sampling).

For a fixed set of candidates, exact score ties sort by video ID, then timestamp and point ID. This also applies when duplicate suppression is off.

To reduce adjacent matches in the same video, set `SEARCH_DUPLICATE_WINDOW_SECONDS=1` and restart the API. The default is `0` (off). A short cut can disappear along with repeated frames. See [search settings](docs/setup.md#temporal-suppression).

```mermaid
flowchart LR
    A[Video] --> B[FFmpeg previews]
    B --> C[CLIP image encoder]
    C --> D[(Qdrant)]
    E[Text query] --> F[CLIP text encoder]
    F --> D
    D --> G[FastAPI validates matches]
    H[(PostgreSQL)] --> G
    G --> I[Timestamped results]
```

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

## Evaluation and limitations

On the two evaluation clips, the expected moment ranked first for **7 of 9 positive queries**. Neither negative query returned a match. Two-second sampling missed the rocket and cat scenes. Short events can fall between frames, and individual images give limited evidence about motion or speech.

With one-second sampling, the [Phase 20 regression](docs/development-status.md#phase-208-regression) recovered all nine control moments at rank one. On [separate real-world footage](evaluation/README.md#phase-20-real-world-retrieval), Balanced ranked four of eight development targets first and all four held-out targets first. It also returned results for all six queries describing absent scenes. Check the preview before relying on a match, especially for actions, counts and orientation.

The Windows tests used a 6 GB RTX 3050 Laptop GPU, ViT-B/32 and batches of four. In the [Phase 18.9 comparison](docs/development-status.md#cuda-comparison), each module handled 132 warm, in-process API searches across four runs.

| Embedding module | Median latency | 95th percentile |
| --- | ---: | ---: |
| Phase 18.7 | 93.23 ms | 152.60 ms |
| Phase 18.8 | 81.75 ms | 145.81 ms |

The second process in each pair ran faster, and each module won twice. These measurements show no consistent speed advantage. The small, reused query set cannot predict retrieval quality on a larger library.

<details>
<summary>Earlier measurements, processing times and GPU memory</summary>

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

</details>

## Resource limits and recovery

If an upload reports an uncertain outcome, refresh the library before retrying. A second upload can create a duplicate. See [upload recovery](docs/api.md#uncertain-upload-outcome).

Each API worker accepts one upload, one search and one processing request at a time. A busy upload or search returns HTTP 429. A busy processor returns 409. See [retry guidance](docs/api.md#handle-failures).

<details>
<summary>Default limits and the read-only library check</summary>

| Default | Value |
| --- | ---: |
| Upload size | 500 MB |
| Video duration | 20,000 seconds |
| Pixels per frame | 33,177,600 |
| Samples per video | 10,000 |
| Minimum free disk space | 256 MB |
| Processing deadline | 900 seconds |

A duration or resolution rejection (422) calls for a shorter or smaller video. For insufficient space (507), free disk space before retrying. A processing timeout (503) stops the decoder. In-flight model or database calls can exceed the deadline. See [limits and timeout behavior](docs/setup.md#phase-182--local-processing-limits).

With both databases running and all writers including the API stopped, check the library from the repository root.

```powershell
.\backend\.venv\Scripts\python.exe -m scripts.check_library
```

The checker reports inconsistencies without repairing or deleting data. Back up PostgreSQL, Qdrant and local storage together. The [recovery drill](docs/recovery.md) restored seven videos and 37 points in isolation and verified search, thumbnails and streaming.

</details>

## Development checks

[GitHub Actions](docs/testing.md#github-actions) checks the backend, database integration and frontend on pushes and pull requests to `main`. CUDA recovery and retrieval benchmarks run separately on local hardware.

A [fresh Windows checkout](docs/development-status.md#phase-1910-windows-installation) at `a24e8e4` passed 164 of 166 backend tests. Windows skipped two symlink checks because the account lacked permission. The frontend build, Playwright smoke test and a separate CUDA search test passed. Linux previously passed all 166 backend tests at `23a3a45`.

[Dependency advisories remain open](docs/development-status.md#phase-189-review). If preview extraction stops during decoding, see [manual recovery](docs/recovery.md#interrupted-preview-publication).

Follow the [testing guide](docs/testing.md) for the five backend test groups, frontend build, Playwright smoke test and CUDA checks. Default unit discovery alone skips the separate service and API groups.

<details>
<summary>Earlier verification results by phase</summary>

Phase 18.8 verified search recovery after separate PostgreSQL and Qdrant outages. On Windows, image and text inference reproduced the reference vectors after simulated second-batch failures. See [test coverage and limits](docs/development-status.md#phase-188--failure-recovery).

Phase 18.7 passed 157 of 159 Windows backend tests. Two symlink checks skipped due to permissions. The [CUDA evaluation](docs/development-status.md#phase-187--concurrent-requests) reproduced all baseline ranks with a median of 56.967 ms across 33 sequential searches.

Phase 18.6 passed 154 backend tests on Windows after upgrading the working environment. Two symlink tests required additional permissions. CUDA embeddings, frontend lint, the production build and Playwright passed. Library checks matched the backup for seven videos and 37 points. The [maintenance notes](docs/development-status.md) cover the remaining advisory findings.

Phase 18.5 passed 156 backend tests on Linux and 154 on Windows. Windows skipped two symlink checks due to permissions. Live Windows checks verified all seven original video hashes, 21 byte ranges and 37 thumbnails. The [verification notes](docs/development-status.md) include the CUDA results and test boundaries.

Phase 18.3 also passed frontend lint, TypeScript, the production build and the Playwright UI test. Phases 18.4 and 18.5 changed no frontend code.

</details>

## API reference

The [local API guide](docs/api.md) covers all 11 operations, request examples, response fields, validation errors and byte ranges. With the backend running, open [Swagger UI](http://127.0.0.1:8000/docs).

<details>
<summary>Endpoint summary</summary>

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

</details>

## Project history

Phase 19 covers installation, reproducible checks and project documentation. See the [verification notes](docs/development-status.md) for test environments and known limitations.

<details>
<summary>View the full development timeline</summary>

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
| 18.8 | Tested retries after interrupted processing, database outages and injected CUDA memory failures. Added [recovery steps](docs/recovery.md#phase-188--interrupted-indexing) and guarded CUDA cache cleanup. |
| 18.9 | Compared CUDA performance, reviewed open advisories and verified the Windows build, tests and library integrity. See [results and limitations](docs/development-status.md#phase-189-review). |
| 18 follow-up | Verified that rejected uploads leave no new rows or files. Retrying extraction now cleans up eligible abandoned previews. See the [acceptance checklist](docs/development-status.md#phase-18-acceptance). |
| 19.1 | Reviewed the repository and documentation gaps. |
| 19.2 | Completed the MIT license and documented third-party attribution and the CLIP cache. |
| 19.3 | Added nine architecture diagrams. |
| 19.4 | Documented Windows installation and first search. |
| 19.5.1 | Added the testing and benchmark guide. |
| 19.5.2 | Documented local API operations and error handling. |
| 19.5.3 | Added Windows troubleshooting and data protection guidance. |
| 19.6 | Added security reporting and contribution guidelines. |
| 19.7 | Published the library, upload and search screenshots with illustrative data. |
| 19.8 | Reorganized the README around the search workflow, setup and measured results. |
| 19.9 | Added CPU-based CI, fresh database migrations and a Chromium smoke test. [First successful run](https://github.com/HarshitJoshi08/VidIntel-AI/actions/runs/52946698815). |
| 19.10 | Verified a fresh Windows checkout with isolated databases, CUDA search and [regression checks](docs/development-status.md#phase-1910-windows-installation). |
| 20.1–20.2 | Compared sampling intervals on [original and reversed timelines](evaluation/README.md#phase-20-timing-control) with additional query wording. |
| 20.3 | Added optional duration-based sampling for new uploads and tested the 10,000-preview limit. |

</details>

### Next steps

Test subsecond events and natural motion across a wider range of videos, then measure processing time and storage on longer, high-resolution clips.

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
