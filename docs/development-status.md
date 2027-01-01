# VidIntel AI development status

## Phase 21.2 Deterministic search ranking

Restarts and independent restores could reorder equal-scoring frames even
on Qdrant 1.15.5. Search now uses the same tie-breaking rules at every
suppression setting. The default window remains zero.

An isolated 1.15.5 to 1.16.3 trial preserved 37 IDs, their payloads and all
18,944 float32 values across seven videos. In the Balanced migration replay,
29 of 37 raw orderings changed. After ranking, all 37 ordered top tens
matched with both zero and one-second windows. The same checks held after
restart and independent restore. The deployment still uses 1.15.5.

Windows regression recorded 183 passes and two skips due to symlink
permissions. Both skipped tests passed separately on Linux. See the
[paired CUDA benchmark](../evaluation/README.md#paired-qdrant-benchmark).

## Phase 21.1 Upload recovery

An isolated PostgreSQL 17.12 experiment reproduced a committed video row
whose file was removed after a simulated loss of the commit acknowledgement.
The handler now reads the transaction ID before commit, adding one query
to a successful upload. After a commit error it checks transaction status
and the video UUID on a separate connection. Unresolved outcomes retain
the file for [manual review](api.md#uncertain-upload-outcome).

The patched handler passed four isolated cases with real transactions and
injected faults. Success and lost acknowledgement returned 201 with both
row and file. Rollback returned 503 with neither. A failed recovery lookup
after commit returned 503 with both. These checks cover handler errors.
Process crashes and repeated submissions remain separate risks.

Windows regression recorded 182 passes and two skips across 184 tests.
Windows denied symlink creation for the extraction and media escape checks.
Both ran in the Linux unit suite (163 passes). The CUDA control ranked all
nine positive targets first and returned no hits for either negative.
Library checks matched the backup before and after regression.

## Phase 20.8 Regression

Windows 11 verification at `0e1113b` ran 181 tests across the repository
and a standalone disconnect check. Of 160 backend tests, 158 passed.
Windows denied symlink creation for the extraction and media link escape
tests. Both passed on Linux. The 19 additional upload, persistence, service
and processing tests passed, including rejection of malformed and oversized
uploads, partial processing recovery and retry. The Chrome smoke test passed
with intercepted API responses and the installed browser via `CHROMIUM_PATH`.

The standalone check simulated a client disconnect during multipart upload
through the ASGI transport. It verified HTTP 400, unchanged video IDs, no
residual video files and a successful retry with identical bytes. A physical
network interruption was outside this test. The library matched the backup
before and after the run with seven videos and 37 points.

Dependency checks, Ruff, frontend lint, TypeScript and the production build
passed. [Hosted CI run 8](https://github.com/HarshitJoshi08/VidIntel-AI/actions/runs/53054629256)
passed its backend, integration and frontend jobs. The Windows runner added
the disconnect check and local CUDA control. At one-second sampling with
batch size four and suppression off, all nine positive control queries ranked
first and both negatives returned no hits. The [real-world evaluation](../evaluation/README.md#phase-20-real-world-retrieval)
shows why these control results cannot predict precision on unfamiliar clips.

## Phase 20.7 Search validation

Search reads the collection schema directly and checks existence separately
only if that lookup returns HTTP 404. Each request validates the current vector
configuration. Search cannot create collections. Processing and administrative
commands retain their existing checks. No migration or reindexing is required.

The [paired benchmark](../evaluation/README.md#search-validation-latency)
recorded identical responses across 110 pairs. On Windows, 158 of 160 backend
tests passed. Two link escape tests skipped because Windows denied symlink
creation. Both passed separately on Linux. All 19 additional API, persistence
and integration tests passed. Frontend lint and build succeeded. The browser
smoke test passed on retry with the installed Chrome executable supplied via
`CHROMIUM_PATH`. The library matched its backup before and after regression
with seven videos and 37 points.

## Phase 20.6 Playback timing

Sampling still starts at the first decoded video frame. For new MP4 extractions,
the manifest and index include any positive initial video offset reported by
FFmpeg after it adjusts for container start. WebM timing is unchanged. Older
indexes remain readable and can still open early on delayed video tracks.
No existing manifests or points are rewritten.

In the Windows Chrome 159 benchmark, a variable-rate clip with a 500 ms
video delay matched 1 of 11 preview markers before the change and 11 of 11
after it. Median absolute frame error fell from 583.333 ms to zero on that
fixture. The other five fixtures matched all 46 previews in both Windows runs.
The standalone harness opened timestamped URLs on a temporary loopback
server and read the paused frame using a canvas. It did not exercise the
React gallery. In two patched Linux Chromium runs, 55 and 57 of 57 frames
matched. Two edit-list observations varied as playback advanced before
pausing. These synthetic results do not guarantee frame-exact browser seeks.

## Phase 20.5 Optional duplicate suppression

The default window is zero. On two one-second-sampled clips, a one-second
window reduced repeated Balanced top-five slots from 22/41 to 4/25.
Across the 12 positive queries, total Balanced results at limit 10 fell
from 51 to 25. No judged target fell out of the top five in four paired
repetitions. These clips cannot establish performance on arbitrary rapid
cuts. See the [CUDA comparison](../evaluation/README.md#temporal-suppression-trial).

## Phase 20.3 Adaptive sampling

Fixed sampling remains the default at two seconds. Set `ADAPTIVE_SAMPLING=true`
and restart the API to override `FRAME_INTERVAL_SECONDS` for new uploads.
The API saves the interval when it validates the upload. Processing and
retries use that value. To return to fixed sampling for future uploads,
set the flag to false and restart. No migration or reindexing is required.

### Short scenes and CUDA

On Windows with an RTX 3050 Laptop GPU, the original two clips produced
12 indexed frames at two seconds and 24 with adaptive sampling. The expected
scene ranked first for 7 of 9 positive queries with fixed sampling and
9 of 9 with adaptive sampling. The extra frames captured the rocket at
3 seconds and the cat at 5 seconds. The reversed clips returned the expected
scene first for all 18 positive prompts, including nine paraphrases.
No negative prompt returned a match. The reversed clips reuse the same
subjects. See the [timing comparison](../evaluation/README.md#phase-20-timing-control).

Changing the flag after upload preserved the saved intervals. Repeating
processing on completed videos left the point counts unchanged. The original
library matched its backup after each run with seven videos and 37 points.

### Extraction boundaries

Linux and Windows produced the same results on synthetic 32 × 32 MP4 clips
at one frame per second. Each accepted case produced 10,000 JPEG previews.
The checks compared every timestamp against the first available frame in
each interval.

| Duration (s) | Interval (s) | Last timestamp (s) |
| ---: | ---: | ---: |
| 10,000 | 1 | 9,999 |
| 10,001 | 1.0001 | 10,000 |
| 15,000 | 1.5 | 14,999 |
| 20,000 | 2 | 19,998 |

The extractor rejected 20,001 seconds with `duration_limit` (422).
These checks covered extraction only. They did not measure long-video CUDA
indexing or high-resolution throughput. One-second sampling can double
preview and vector counts. Disk space and processing deadlines still apply.

Linux passed 152 unit tests. Windows passed 169 of 171 backend tests.
Two symlink checks skipped because the account lacked permission.

## Phase 19.10 Windows installation

A fresh checkout of `a24e8e4` ran on an existing Windows development machine
with a GeForce RTX 3050 Laptop GPU. The trial used a new Python 3.11 virtual
environment, a separate frontend installation and the existing Docker Desktop
and NVIDIA driver. It did not test provisioning a new Windows machine.

### Database setup and recovery

A separate Compose project used fresh credentials, storage and named volumes.
PostgreSQL and Qdrant listened on loopback ports 55432 and 56333 respectively.
The trial used a modified copy of the Compose file to avoid port conflicts.
A second checkout alone does not isolate the default Compose project.

The first startup timed out after 120 seconds. Docker later stopped responding.
After Docker Desktop recovered, the existing containers started successfully.
The cause of the timeout remains unknown. Alembic reached `0002_videos` and
reported no pending schema changes. The trial began with zero videos and points.

### Search and playback

The FastAPI test client uploaded the evaluation clip `outdoors.mp4`. CLIP
ViT-B/32 ran on CUDA and indexed six frames at two-second intervals.
With balanced sensitivity, “a wall made of bricks” returned the frame at
2 seconds first (similarity 0.26077068). The JPEG preview loaded, the first
100 bytes matched the requested range with HTTP 206 and the complete video
matched the uploaded bytes. This single query checks the workflow. See the
[evaluation](../evaluation/README.md) for broader retrieval measurements.

### Regression results

The [five backend test groups](testing.md#full-regression) ran 166 tests.
164 passed. Windows skipped the extraction and media link escape checks
because the account lacked permission to create symbolic links.
Dependency checks, Ruff lint and formatting, Biome, TypeScript and the
production build passed. One Playwright test ran against the built frontend
using the existing browser test environment and intercepted API responses.
The CUDA check exercised the API separately.

The trial integrity report stayed unchanged at one video and six points.
The original library report matched the verified backup before and after
regression with seven videos and 37 points.

## Phase 19.9 CI configuration

The [workflow](../.github/workflows/ci.yml) separates backend, integration and browser checks. See [verification instructions](testing.md#github-actions).

[GitHub Actions run 1](https://github.com/HarshitJoshi08/VidIntel-AI/actions/runs/52946698815)
passed all three Ubuntu jobs on commit `c3ba358`.

- Backend installed the Python 3.11 CPU dependencies and passed Ruff and unit discovery.
- Integration started PostgreSQL and Qdrant on a fresh runner, applied migrations,
  checked schema consistency and passed all four service and API groups.
- Frontend installed from the npm lockfile, passed Biome and TypeScript,
  built the production bundle and passed Playwright with intercepted API responses.

The hosted run did not exercise Windows installation, CUDA inference or live
retrieval quality. Those require separate checks.

## Phase 18 acceptance

The original checkpoint is `baseline-phase18` at `684e108`. Two follow-ups
added PostgreSQL rejection tests (`7823fd9`) and preview recovery on retry
(`23a3a45`). The results below cover one trusted local user.

| Check | Evidence and limits |
|---|---|
| Server-side size limit | Oversized and chunked requests returned 413. |
| File validation | Unsupported extensions and mismatched media returned 415. A truncated MP4 returned 422. The tests checked that video IDs and storage stayed unchanged, then verified a valid retry. |
| Filenames and storage | Uploads use generated IDs. Path rejection and link tests cover storage boundaries. Windows link coverage remains incomplete. |
| FFmpeg invocation | Extraction passes arguments directly without a shell. |
| Resource limits | Tests cover media dimensions, duration, disk reserve and processing deadlines. A deadline cannot immediately interrupt every GPU operation. |
| Cleanup | Decode failures and timeouts clean up staging. The forced-exit test verifies recovery after decoding and preservation of original bytes. See the limits below. |
| Secrets and logs | Ignore rules, a limited history scan at the original checkpoint and synthetic privacy checks found no tested credential patterns or marker leakage. These checks cannot exclude every secret. |
| Local access | Loopback binding and browser origin checks passed. Callers are not authenticated. |
| Media access | Tests cover file identity, bounded reads, thumbnails and byte ranges. |
| Error responses | Tested validation and service failures returned controlled responses. |
| Security tests | Tests cover rejected uploads, active locks, unknown files and interrupted publication. |
| Backend | Linux passed 166 of 166 with an isolated 48 MB free-space reserve. Windows passed 164 with two permission skips. Ruff passed on 61 files. |
| Frontend | Phase 18.9 passed Biome, TypeScript, Vite and a Playwright smoke test with intercepted responses. The follow-ups did not change the frontend. |
| Remaining limits | Review the dependency findings below and the [recovery guide](recovery.md#interrupted-preview-publication). |

### Recovery boundaries

The Windows library reports matched the backup before and after the
regression run with seven videos and 37 points. The two skipped Windows
tests were the extraction and media link escape checks. Both ran on Linux.

Retry checks only marked, unlocked stages for the same video after decoding.
There is no background sweep. A crash during decoding or publication can
leave an unmarked stage. Inspect older or uncertain entries manually.
Use trusted local storage with working file locks.

## Phase 18.9 review

Windows verification on 31 December 2026 used revision `bd5eb2c`.
The application remains intended for one trusted local user.

### CUDA comparison

Eight fresh processes compared the 18.7 and 18.8 embedding modules
in ABBA BAAB order on an RTX 3050 Laptop GPU with 6 GB of memory.
Each used ViT-B/32, batch size four and two-second sampling.
Each process timed 33 in-process API searches after warmup.

| Module | Requests | Pooled median (ms) | Pooled p95 (ms) |
|---|---:|---:|---:|
| 18.7 | 132 | 93.2265 | 152.602 |
| 18.8 | 132 | 81.7515 | 145.810 |

The second run in every pair had lower median latency. Each module
won twice, so the comparison establishes no consistent speed change.
All eight runs reproduced the baseline ranks. Seven of nine positives
hit at both five and ten. Neither negative returned a match. This small
fixture does not establish accuracy on a larger library.

### Operating limits

Keep the API and database ports on loopback. Origin and host checks
do not authenticate callers. Per-worker concurrency limits do not
enforce a time-based quota. A hard stop can leave unpublished files.
Follow the [recovery procedure](recovery.md#interrupted-preview-publication)
before moving them. CUDA recovery tests injected exceptions. Physical
memory exhaustion and driver resets remain untested.

### Dependency review

The Windows inventory matched 56 pinned versions and the CLIP revision.
The npm lockfile audit reported zero advisories. Public Python release
metadata identified four distinct advisory groups across Pillow,
setuptools and PyTorch. CUDA builds were compared by upstream version.
See the Phase 18.6 notes below for the packaging constraint and GPU
coverage limits. Continue testing compatible updates in isolation.

Docker Scout high and critical rows matched Phase 18.6 by package,
advisory ID, severity, affected range and fixed version. Neither image
had added or removed rows under this filter.

| Image | Critical | High | Distinct IDs |
|---|---:|---:|---:|
| PostgreSQL 17.12 | 6 | 38 | 44 |
| Qdrant 1.15.5 | 18 | 143 | 153 |

Eight Qdrant IDs appeared twice. The findings remain open. Package
matches alone do not establish application exposure. Test replacement
images on restored volumes before changing the working library.

### Windows regression before the acceptance follow-ups

| Suite | Passed | Skipped |
|---|---:|---:|
| `test*.py` | 145 | 2 |
| `upload_api.py` | 1 | 0 |
| `persistence_videos.py` | 3 | 0 |
| `integration_*.py` | 3 | 0 |
| `processing_api.py` | 10 | 0 |
| Total | 162 | 2 |

Windows lacked permission to create symlinks for the extraction and
media link escape tests. Repeat both in a symlink-enabled Windows
environment. Dependency consistency, Compose validation, Ruff lint
and formatting passed. Both database containers were healthy.

Biome, TypeScript and the Vite build passed. Playwright passed one
browser smoke test against the built bundle with intercepted API
responses. Library reports matched the verified backup before and
after testing with seven videos and 37 points. Git remained clean.

## Phase 18.8 · Failure recovery

### Processing and service interruptions

All ten Windows processing tests passed using synthetic media and a test
encoder. New cases covered a worker exiting after the first vector batch,
a simulated lost acknowledgement after a successful Qdrant write and a
failure before flushing the PostgreSQL completion update. Filtered search
hid unfinished records. Retrying the same video preserved the original bytes
and existing point IDs, completed three samples and restored search.

A separate Windows drill stopped disposable PostgreSQL 17.12 and Qdrant
1.15.5 containers one at a time during indexing. Processing and readiness
returned 503 while health returned 200. After each restart, retry restored
three stable points. Both drills passed in 11.897 seconds. Temporary
containers were removed and both library reports matched the backup
(seven videos and 37 points).

### Preview publication

The extraction suite passed 16 Windows tests and skipped one symlink test
due to permissions. A worker exited after decoding but before publication.
Retry ignored a deliberately damaged stale JPEG. Abandoned staging folders
can remain on disk. Follow the [manual quarantine procedure](recovery.md#interrupted-preview-publication).

### GPU recovery

A second runtime error while clearing the CUDA cache could escape CLIP
error handling. The service now converts it to a sanitized embedding error
with restart guidance. All 12 Windows embedding tests passed, including
the simulated cleanup failure and lock release.

On a GeForce RTX 3050 Laptop GPU (6 GB), PyTorch 2.11.0+cu128 ran CLIP
ViT-B/32 with batch size four. The embedding smoke test recorded 360.8 MiB
peak PyTorch allocation. In a separate run, `python -m scripts.check_gpu_recovery`
injected an out-of-memory exception before the second batch for each
modality. Image and text retries reused the model and produced five
normalized 512-dimensional vectors each, matching reference outputs within
tolerance. Physical VRAM exhaustion and driver resets remain untested.

## Phase 18.7 · Concurrent requests

Three event-controlled ASGI tests held one request open. Before the change,
a second upload reached parsing, a second search reached the mocked candidate
function and a second processing request entered the mocked dispatcher.
The existing database lock already handled processing exclusion.

After the change, overlapping requests of the same kind returned early.
Health responded during upload and search, and a mocked search completed
during upload. Tests covered cancellation, failure and retry. A separate
processing call bypassed HTTP admission to verify PostgreSQL exclusion.

Before the disconnect correction, Linux verification passed 145 discovery tests and 14 additional API,
persistence and integration tests across five suites. Ruff passed. Tests used
CPU dependencies and mocked inference. GPU contention, pool saturation and
sustained throughput remain unmeasured.

### Windows verification

A loopback HTTP test exposed a 500 log entry when the client disconnected
during multipart parsing. The handler now records 400 and releases the upload
slot. The disconnected client cannot receive the response. All three loopback
checks passed after the correction on Windows and Linux with mocked services.
Busy uploads and searches returned 429 with a one-second retry hint. Busy
processing returned 409. The simulated search failure returned 503 and the
next search succeeded.

The corrected Windows backend passed 157 of 159 tests. Two symlink checks
skipped because Windows denied link creation. Ruff passed. Library reports
matched the verified backup before and after regression and CUDA evaluation
(seven videos and 37 points).

### Sequential CUDA evaluation

Windows used an RTX 3050 Laptop GPU with 6 GB, PyTorch 2.11.0+cu128,
CUDA 12.8 and CLIP ViT-B/32 on cuda:0. Image and text embeddings had
512 dimensions and unit norms. Both fixtures sampled seconds 0, 2, 4, 6,
8 and 10 with batch size four.

| Clip | Processing (ms) | Frames | Peak PyTorch allocation (MiB) |
| --- | ---: | ---: | ---: |
| outdoors.mp4 | 738.310 | 6 | 371.22 |
| studio.mp4 | 432.232 | 6 | 371.22 |

Model loading and first text encoding took 3368.173 ms. After a separate
45.532 ms warmup, the isolated FastAPI evaluation ran 11 balanced queries
three times each at threshold 0.23. The median was 56.967 ms and nearest-rank
p95 was 107.026 ms. Peak search allocation was 362.41 MiB.

The first response per query reproduced the baseline. Seven of nine positives
had a relevant result at rank one, giving 7/9 at both top five and top ten.
Neither negative returned results. Only seven positives had a relevant
sampled frame. This single run cannot establish a speedup or predict latency
under simultaneous GPU workloads.

Benchmark JSON SHA-256 was
`7d14ce67770caab491a0b03160d9921c53fb78e749cc4fadd3c3f119341b6e1c`.

## Phase 18.6 · Container and dependency maintenance

Linux checks used an isolated Compose project, fresh volumes and dynamic
loopback ports. PostgreSQL 17.12 and Qdrant v1.15.5 passed startup checks.
PID 1 reported NoNewPrivs enabled in each container. Docker reported the
configured log limits. A SQL row and a Qdrant collection survived restart.
Log rollover under load was not tested.

Biome 2.6.12 moved from npx to the frontend lockfile. A clean npm ci
with lifecycle scripts disabled, offline lint and the production build
passed. npm audit reported zero advisories for the frontend at check time.
Windows verified local Biome, offline lint, the production build and
Playwright. Both services became healthy with unchanged images, volumes,
loopback ports, log limits configured and NoNewPrivs enabled. The new
settings did not address the image advisories. Image upgrades were deferred after review.

### Phase 18.6.4 · Windows packaging trial

PyTorch 2.11.0+cu128 requires setuptools below 82. The trial rejected
84.1.0 and passed with 81.0.0 and pip 26.2. A clean Python 3.11.9 install
built the pinned CLIP revision and passed the CUDA embedding check.
The clean environment passed 154 backend tests. Windows permissions
prevented two symlink checks. Ruff passed. Library reports matched the
backup before and after the run, with seven videos and 37 points.

The trial audit matched 57 inventory entries. Distinct package and
advisory pairs fell from 12 to 3. PYSEC-2026-3447 appeared twice.
It and GHSA-xmj3-9gf7-h52w require setuptools releases outside the
current PyTorch constraint. The scan listed no fix for Pillow 13.0.0
(CVE-2026-137940). CLIP, torch and torchvision were skipped. Recheck
publisher guidance and repeat the audit before changing the GPU stack.

The working backend then adopted both pins. All 57 installed package
versions matched the clean installation. The same 154 tests passed with
two permission skips. CUDA produced normalized 512-dimensional embeddings
with a peak PyTorch allocation of 360.8 MiB in the smoke test. The library
report matched the backup before and after adoption.

### Phase 18.6.5 · Database image review

Docker Scout filtered for high and critical findings on Linux amd64.
PostgreSQL 17.12 reported six critical and 38 high rows. Keep it on
loopback and review maintained builds as they become available.

| Qdrant image | Critical rows | High rows | Distinct IDs |
|---|---:|---:|---:|
| v1.15.5 | 18 | 143 | 153 |
| v1.16.3 | 17 | 144 | 153 |

The reports shared 152 IDs. CVE-2025-9230 appeared only in the current
image and GHSA-36hh-v3qg-5jq4 only in the candidate. Counts alone cannot
establish runtime risk. The candidate was scanned without a migration
trial. Retain v1.15.5 provisionally. Test future updates on restored
copies before attaching any live data.

### Phase 18.6.6 · GPU dependency review

The installed metadata and repository pins matched the Windows CPython
3.11 CUDA 12.8 wheel hashes in the official [torch](https://download.pytorch.org/whl/cu128/torch/)
and [torchvision](https://download.pytorch.org/whl/cu128/torchvision/) indexes.
CLIP recorded the [pinned commit](https://github.com/openai/CLIP/tree/d05afc436d78f1c48dc0dbf8e5980a9d471f35f6).
This comparison did not rehash installed files or check every bundled library.

The earlier pip-audit skipped these three packages. A separate check of
[torch 2.11.0](https://pypi.org/pypi/torch/2.11.0/json) identified
[GHSA-rrmf-rvhw-rf47](https://github.com/advisories/GHSA-rrmf-rvhw-rf47).
The published range includes 2.11.0 and lists 2.13.0 as the first patched
release. Treat this as an open dependency finding. No direct call to
torch.jit.script was found in backend or scripts. The application loads
ViT-B/32 with jit=False. Neither observation rules out indirect use.
Follow [PyTorch guidance](https://github.com/pytorch/pytorch/blob/main/SECURITY.md)
and use only trusted weights. Evaluate a patched torch and matching
torchvision build in isolation, checking Windows and GPU support,
CLIP, regression tests and retrieval results before adoption.

The [torchvision 0.26.0 release feed](https://pypi.org/pypi/torchvision/0.26.0/json)
and [CLIP repository advisory list](https://github.com/openai/CLIP/security/advisories)
returned no entries at review time. These sources do not establish full
coverage of CUDA, cuDNN, drivers or individual Git revisions.

## Phase 18.5 · Media file verification

In a temporary fixture, replacing an original after the endpoint checked it
but before transfer produced HTTP 206 on the Phase 18.4 baseline. The same
test now returns 404. See [media file verification](setup.md#phase-185--media-file-verification)
for the filesystem assumptions and limits.

Linux passed 142 standard tests and 14 opt-in tests. Ruff lint and format
checks passed. A separate isolated TestClient check used outdoors.mp4,
FFmpeg, PostgreSQL, Qdrant and a test encoder. The full response matched
the upload, HEAD reported its size, three byte ranges matched, an invalid
offset returned 416 and all six JPEGs passed Pillow verification. The
timeout and retry drill retained six points after a repeated request.

Windows passed 154 of 156 backend tests. Two symlink tests required
permissions unavailable on the test machine. Ruff lint and formatting
passed. On NTFS, the file check accepted the original handle and rejected
a same-size replacement. The read limit accepted the exact boundary and
rejected an oversized read.

Live HTTP checks verified seven HEAD responses and all seven original
SHA-256 hashes (75,767,035 bytes total). All 21 beginning, middle and end
ranges matched the source bytes. All seven invalid ranges were rejected
and 37 JPEG thumbnails passed verification. The user reported successful
browser playback and seeking. Range verification came from the HTTP
checks. The library report remained identical across regression, live
media and CUDA checks, with seven videos and 37 Qdrant points.

### Windows CUDA evaluation

One isolated run used an RTX 3050 Laptop GPU (6 GB), PyTorch 2.11.0+cu128
and CLIP ViT-B/32 with batch size four. The embedding check confirmed
normalized 512-dimensional float32 vectors. Both fixtures yielded six
frames at 0, 2, 4, 6, 8 and 10 seconds. An initial PowerShell timestamp
comparison failed. Numeric verification of the saved JSON confirmed
all 12 timestamps without rerunning the benchmark.

| Measurement | Result |
| --- | ---: |
| Model load and first text embedding | 3,098.832 ms |
| outdoors.mp4 processing | 842.080 ms |
| studio.mp4 processing | 377.469 ms |
| Median warm TestClient search | 58.368 ms |
| Peak PyTorch allocation during processing | 371.22 MiB |
| Peak PyTorch allocation during search | 362.41 MiB |

All nine positive queries reproduced their baseline first relevant ranks.
Seven ranked first and two missed, giving 7/9 at each of Hit@1, Hit@5
and Hit@10. Neither negative query returned matches. This single run
does not establish a speed improvement.

## Phase 18.4 · Configuration and log privacy

[Configuration and logging guidance](setup.md#phase-184--configuration-and-log-privacy)
covers Qdrant origin validation, settings serialization, error messages,
event fields and ignored local environment files. Synthetic checks confirmed
that the previous implementation serialized a query in the Qdrant URL and
accepted arbitrary event fields. These checks provide no evidence of an
actual credential disclosure.

### Verification across Linux and Windows

- Linux passed all 149 backend tests. Windows passed 147 and skipped two
  symlink tests because of OS permissions. The totals include 12 configuration,
  five logging and four repository safety tests. Ruff checks passed.
- Windows loaded the existing configuration. Settings dumps omitted the
  PostgreSQL password, Qdrant URL, storage directory and CLIP cache directory.
  All nine Git exclusion checks passed. No tracked files matched the active
  ignore rules. This check did not inspect past commits.
- A separate Uvicorn loopback check on each platform returned 200 for health,
  404 for an unknown path and 422 for both an invalid video ID and an invalid
  search body. Each response ID matched one log event. The synthetic marker
  was absent from captured output and responses. Both servers shut down.
  The check used INFO level with access logs disabled. Other loggers and
  arbitrary values in allowed fields remain outside this guarantee.

### Windows CUDA verification

One isolated run on an RTX 3050 Laptop GPU (6 GB) used PyTorch 2.11.0+cu128,
CLIP ViT-B/32, batch size four and two-second sampling. The embedding check
confirmed unit norms for five image and two text vectors of dimension 512.
Each clip yielded six frames at 0, 2, 4, 6, 8 and 10 seconds.

| Metric | Phase 18.3 | Phase 18.4 |
| --- | ---: | ---: |
| Model and first text (ms) | 3116.958 | 3116.806 |
| Outdoors processing (ms) | 1983.357 | 2020.535 |
| Studio processing (ms) | 453.729 | 404.067 |
| Median warm TestClient search (ms) | 72.136 | 69.226 |
| Peak PyTorch processing allocation (MiB) | 371.22 | 371.22 |
| Peak PyTorch search allocation (MiB) | 362.41 | 362.41 |

All nine first relevant ranks matched the baseline. Seven queries ranked
a relevant moment first and two missed, giving 7/9 at each of Hit@1, Hit@5
and Hit@10. Neither negative query returned results. The library report
hash remained unchanged across regression, logging and CUDA checks
(seven videos and 37 points). Each column represents one run, so the
timings cannot establish a performance trend. Starlette emitted a TestClient
deprecation warning for httpx during evaluation.

## Phase 18.3 · Local API access

The [local access policy](setup.md#phase-183--local-api-access) checks Host
before accepting a same-origin request. One middleware now handles browser
origins for all HTTP routes, including metadata, health and preflight.
Linux verification covered accepted and rejected requests through ASGI
and a loopback Uvicorn server. Linux passed all 143 backend tests.

### Windows verification

- 141 backend tests passed. Two symlink checks skipped because Windows
  denied link creation. The eight foundation tests are included in that
  count. Ruff, frontend lint, TypeScript and the production build passed.
- Playwright passed with CHROMIUM_PATH set to installed Chrome. The UI
  test intercepted API responses. Separate manual checks of the running
  stack covered the library, filtered and global search, empty results,
  thumbnails, playback and seeking. The browser requested a missing
  favicon and received HTTP 404.
- Uvicorn listened on 127.0.0.1:8000. PostgreSQL and Qdrant reported
  ready. A search preflight from http://localhost:5173 returned HTTP 200
  with that exact allowed origin and GET, HEAD and POST. Windows rejection
  tests ran in process. Separate live rejection checks ran on Linux.
- One isolated CUDA run used pretrained ViT-B/32, a two-second interval
  and batch size four. Each clip yielded six frames. Hit@1, Hit@5 and
  Hit@10 each matched the baseline at 7/9. Neither negative query
  returned matches. The library report hash stayed unchanged across
  the run with seven videos and 37 points.

| Measurement | Phase 18.3 Windows run |
| --- | ---: |
| Model and first text | 3116.958 ms |
| Outdoors processing | 1983.357 ms |
| Studio processing | 453.729 ms |
| Median warm TestClient search | 72.136 ms |
| Peak PyTorch allocation during processing | 371.22 MiB |
| Peak PyTorch allocation during search | 362.41 MiB |

Outdoors processing took 2.47 times the Phase 18.2 median. The single
run cannot establish the cause or a sustained performance change.

## Phase 18.2 · Processing limits

See [setup](setup.md#phase-182--local-processing-limits) for defaults and
deadline semantics. Linux verification on an isolated development stack
passed 125 standard tests and 14 opt-in backend tests. Processing API tests
use a test encoder. Ruff, Biome, TypeScript, Vite and the intercepted Chromium
UI check passed. A separate stalled child process stopped in 1.007 s with
a one-second budget. The stage was empty and real FFmpeg retry returned
samples at 0, 2 and 4 seconds.

### Windows verification

Of 139 backend tests, 137 passed and two symlink checks skipped for lack of
permission. Ruff, frontend lint, production build and the Playwright UI test
with intercepted responses passed. An isolated drill rejected excess duration
and resolution (422) and insufficient disk space (507) without upload residue.
A deliberately stalled child triggered a 503 after 2.069 s on a 2 s budget.
The record showed failure, the child stopped, staging cleared and the original
survived. Retry with FFmpeg and a test encoder produced six frames and six
points. Repeating the completed request kept both counts at six.

### Windows CUDA comparison

Three fresh processes ran scripts.evaluate with pretrained ViT-B/32 on an
RTX 3050 Laptop GPU (6 GB), PyTorch 2.11.0+cu128, interval 2 s and batch 4.
Each run sampled 12 frames across outdoors.mp4 and studio.mp4. All reproduced
the baseline first relevant ranks. Hit@1, Hit@5 and Hit@10 each remained
7/9 (77.78%). Rocket and cat remained misses. Neither negative returned hits.
The original library report remained unchanged (7 videos, 37 points).

| Metric | baseline-phase17 (one run) | Phase 18.2 (three runs) |
| --- | ---: | ---: |
| Model and first text (ms) | 3322.745 | 3348.637 |
| Outdoors processing (ms) | 927.870 | 801.856 |
| Studio processing (ms) | 436.948 | 393.077 |
| Search mean (ms) | 66.329 | 71.363 |
| Search median (ms) | 65.962 | 66.365 |
| Search p95 (ms) | 107.239 | 133.375 |
| Processing peak allocation (MiB) | 371.22 | 371.22 |
| Search peak allocation (MiB) | 362.41 | 362.41 |

Phase 18.2 uses median startup and processing times and maximum PyTorch
allocations. Search statistics pool warmed TestClient requests (33 baseline,
99 current, three repeats of 11 queries per run). Per-run p95 values were
133.375, 117.707 and 134.059 ms. All exceeded the single baseline p95.
Repeat both versions under matched conditions before attributing timing
differences to the changes.

## Phase 18.1 · Library consistency and recovery

[Recovery guide](recovery.md) and read-only checker
(`python -m scripts.check_library`). The checker reports original file hashes,
manifest and preview availability, PostgreSQL status and Qdrant point counts,
IDs and payload consistency. Stop writers during inspection.

### Windows verification · 30 December 2026

- Windows backend regression ran 131 tests. 129 passed and two symlink
  tests skipped for OS permissions. All seven new tests passed. Ruff checks
  passed. The library report matched before and after regression.
- A cold backup covered the PostgreSQL 17.12 and Qdrant 1.15.5 volumes and
  application storage. The initial checksum command tried to read its own
  output. Independent SHA256 checks confirmed all three archives and the
  source report against the four manifest entries. The guide now hashes
  explicit inputs before opening the CSV.
- A separate drill used new volumes, a separate storage directory and
  dynamic loopback ports with the original services running. The restored
  checker report matched the source across seven videos and 37 points.
- FastAPI TestClient with pretrained CLIP ViT-B/32 on CUDA and Balanced
  sensitivity searched the restored outdoors.mp4. The photographer query
  returned one result at 6 s. Grass returned five with the first at 4 s.
  The swimming dog query returned none. Both top hits served thumbnails,
  linked to the expected timestamp and streamed the original SHA256-matched
  MP4. Browser seeking was outside this drill.
- The drill stopped its containers and retained its private copies. The
  original library report still matched. Keep private archives, reports,
  credentials and machine-specific drill scripts outside Git.

Linux regression passed 131 tests. The isolated Linux recovery check used
a deterministic color encoder and a three-frame fixture index. Only the
Windows drill above verified pretrained search on the restored collection.

## Phase 17 · Test coverage and retrieval evaluation

Linux passed 124 backend tests and one Chromium test. Windows passed the
regression script, four metric tests and the Chrome UI check. The pretrained
GPU benchmark found both one-second scenes with 1 s sampling and missed
both with 2 s sampling. See the [evaluation plan and results](../evaluation/README.md)
for hardware, per-clip timings, memory, labels and limitations. Defaults
remain unchanged.

## Phase 16 · End-to-end integration verified on Windows

Settings now enforce the same inclusive interval limits as extraction
(0.000001 to 1,000,000,000 seconds). Previously, settings accepted values
such as 1e-7 and 1e10 that caused processing to fail after upload. Boundary
tests cover both limits and values outside them. The default remains two
seconds. No migration or reindexing is required.

### Windows checklist and evidence

1. Start PostgreSQL and Qdrant, then FastAPI and Vite. The browser upload,
   direct database reads and scoped vector queries exercised all four.
2. Upload a six-second 25 fps H.264 MP4 with red, green and blue sections
   lasting two seconds each. For phase16-colors.mp4 the API and PostgreSQL
   agreed on the queued UUID and zero frames. The original SHA256 matched.
3. Process the video. CLIP ViT-B/32 ran on cuda:0 with normalized float32
   image and text embeddings. The same UUID reached completed with three
   frames. The manifest and downloaded JPEGs matched the samples below.
4. Check the three Qdrant cosine points. UUIDv5 IDs, source indices, times,
   paths, model and dimensions matched. All 512-value vectors had unit norm.
   Repeating the completed POST preserved the points and database update time.
5. Search within the video. Verify the ranked cards, thumbnails and playback
   links. The full stream matched the original. Browser playback opened at
   the expected colors, including keyboard activation.

| Query | Top source frame | Playback | Cosine score |
|---|---:|---:|---:|
| a solid red background | 0 | 00:00:00 | 0.299004 |
| a solid green background | 50 | 00:00:02 | 0.314484 |
| a solid blue background | 100 | 00:00:04 | 0.296365 |

Balanced returned all three colors for each query. Strict retained only
the correct top match. This small fixture checks integration and leaves
general retrieval quality and attribute binding open for evaluation.

### Regression evidence and limits

The Windows regression script, Ruff, frontend lint and production build
passed. The focused Windows run skipped one symlink test due to OS
permissions. Full Windows suite counts were unavailable.

Linux passed 113 automated tests. The isolated browser run used a temporary
color encoder because CUDA was unavailable and the weights download returned
HTTP 403. One intermediate retry returned HTTP 500 for an undetermined
reason. After restart, retry and a fresh run passed. File descriptor counts
were stable across 20 range and thumbnail request pairs. Longer runs remain
untested.

## Phase 15 · Search interface · Windows verification passed

The frontend submits to POST /api/search and uses the returned thumbnail
and playback URLs. Editing a query cancels the browser request and clears
outdated results. Clearing a video filter retains the query for resubmission.
Cards show the API order, cosine score and HH:MM:SS timestamp.

Cloud Chromium checks used two generated MP4s, five indexed frames, real
FastAPI, FFmpeg, PostgreSQL and Qdrant, and a temporary color encoder
outside the repository. The official CLIP weights download returned HTTP
403. This run verifies integration only. Keyboard playback opened the
four-second result at 4.12 seconds. Checks covered duplicate Enter presses,
button submission, query edits, scoped and global results, empty results,
422 feedback, sensitivity changes and a 320 px viewport.

### Windows verification with pretrained CLIP

The local library contained five completed videos with 28 recorded frames.
Six live API searches matched the expected results. Balanced returned the
same three yellow-car frames globally and within the traffic video, ranked
at 14, 12 and 16 seconds. Strict retained the first two. Balanced returned
one black-car match on the traffic video, eight autumn-tree matches on the
walkway video and no stadium matches on that video. The cold request took
13.803 seconds. Five warm requests ranged from 42 to 201 ms (median 72 ms).

Manual browser checks confirmed the displayed ranks and scores, sensitivity
changes, filter clearing, empty-state recovery, keyboard navigation and
responsive layouts. The three traffic links opened near their respective
timestamps. Frontend lint, TypeScript and the Vite build passed. The final
processing suite passed all five tests. Ruff and Qdrant checks passed.

### Repeat with pretrained CLIP

1. Start the configured backend and frontend using the setup guide.
   Upload a browser-compatible H.264 MP4 with a known scene after the
   first two seconds. Select Process and wait for completed status.
2. Select Search on that video. Describe the scene and press Enter twice
   during loading. Check for a single search request with the video UUID.
3. Compare the gallery against the response in order. Verify the filename,
   thumbnail, timestamp and decimal score. Tab to a nonzero match and press
   Enter. Compare the playback position with the returned timestamp.
4. Clear the filter and click Search. Verify the request omits video_id.
   Change sensitivity and check that the query runs again. Edit the text
   during a request and confirm the previous hits do not reappear.

## Phase 14.1 · Search relevance · Windows regression passed

The Windows regression script passed. The live API handled 84 searches
across three videos with 22 indexed frames. Each of 28 queries ran once
per mode with a video filter. Median latency was 78.10 ms and mean
latency was 80.77 ms in this local run.

| Mode | Minimum cosine similarity | Relevant queries with hits | Unrelated queries with no hits |
|---|---:|---:|---:|
| Broad | 0.20 | 13/13 | 9/15 |
| Balanced (default) | 0.23 | 13/13 | 15/15 |
| Strict | 0.26 | 11/13 | 15/15 |

These queries also informed the cutoffs. The counts measure whether any
frame matched each query. They do not measure individual frame accuracy
or performance on unseen videos.

### Known limitation

A separate library-wide search for “red car” returned nine Balanced
matches, including a solid red frame scoring 0.2644. Even Strict would
keep that frame. Whole-frame similarity can associate a background color
with a vehicle. An experimental comparison of object and color prompts
removed all nine candidates on this sample. Phase 14.1 does not apply
that rule. Testing genuine red cars and mixed-color scenes remains open.

All 112 Linux backend tests passed. Ruff, Biome, TypeScript and the Vite
production build passed. See the search section in setup.md for manual checks.

## Phase 14 · Upload progress and processing status · Windows upload and retry verified

The frontend now distinguishes file transfer, server validation and processing.
The library displays backend status and frame counts during synchronous requests.
The backend now verifies MP4 frame-count discrepancies during extraction.
No dependency or schema changes.

Cloud verification included npm ci, Biome, TypeScript and Vite. Chromium used
a running FastAPI instance with temporary storage, PostgreSQL, Qdrant and a
delayed test encoder. A corrupt file returned 415. A valid upload returned
201. A throttled upload displayed intermediate progress.
A temporarily missing test original caused a failed record. Restoring
it and choosing Retry showed processing with zero frames, then completed
with three frames. Polling stopped on completion. Offline upload feedback
also appeared.

All 108 backend tests passed in the isolated Linux regression run.
Ruff checked 46 files, Alembic found no schema drift, Qdrant responded,
and the frontend lint and production build passed.

### Windows verification

Biome checked eight files and TypeScript passed. Vite built 20 modules
in 174 ms. The extraction suite ran 14 tests with 13 passing and one
skipped. Ruff passed for both updated Python files.

A 4K HEVC MP4 uploaded through the browser initially failed extraction.
The container declared 479 frames while FFprobe decoded 478. Strict
FFmpeg decoding succeeded. On a short count, the extractor now checks
the decoded frame count and stored packet count before accepting an MP4.
This extra verification can increase processing time. Tests cover edited
MP4s, unconfirmed counts and truncated files.

Retrying the same video succeeded. The manifest recorded 478 decoded
frames and eight samples at a two-second interval. PostgreSQL reported
completed with eight frames and no error. Qdrant returned exactly eight
points for the original video ID. The library displayed the thumbnail
and completion message, and the user confirmed search worked.

Search still ranks the nearest available frames even for unrelated queries.
Relevance filtering remains a separate follow-up.

## Phase 13 · React workspace · Windows checkpoint passed

The Vite starter now uses the Phase 12 API for uploads, processing,
library browsing, text search and timestamped media links. No new
dependencies or backend changes. Library pages show 12 videos at a time.

Cloud checks passed with Node 24.22.3, npm ci, Biome and the TypeScript
production build. Headless Chromium exercised the empty library, MP4 upload,
processing, filtered search, three result cards and an offline library error.
Results fit 320 and 390 pixel viewports without horizontal scrolling.
The isolated FastAPI test used PostgreSQL, Qdrant and a stand-in encoder.

### Windows verification

The application started with Node 24.21.0 and npm 11.19.0. After CSS
line endings were normalized to LF, Biome checked eight files without
changes. Git now enforces LF for frontend CSS alongside TypeScript.
TypeScript passed and Vite 8.4.6 built 20 modules in 178 ms.

Browser checks covered upload, processing, library thumbnails, filtered
search and playback near a selected timestamp. Red and blue searches
ranked the matching frames first in the synthetic clip. A street video
showed 11 processed frames. For "yellow car", the first three results
showed the car at 14, 12 and 16 seconds with cosine similarities of
0.283, 0.271 and 0.255. Playback opened near 16 seconds when selected.
These examples cover two clips and do not establish general accuracy.
At 390 × 844, the processing filter displayed the empty state.

The backend suite ran 105 tests with 103 passing, two skipped and zero
failures. Ruff lint passed and all 46 files were formatted. Dependency
checks passed. Alembic reported 0002_videos at head with no schema
changes. Qdrant was reachable with one collection.

## Phase 12 · Media playback · Windows verification complete

[Playback guide and browser check](setup.md#media-playback). The API serves
registered originals with GET, HEAD and HTTP byte ranges. Search hits include
a playback URL with a time fragment. Thumbnail and manifest validation now
also rejects multiply linked files. No new dependencies or migrations.

Cloud verification passed 105 tests (93 default, one upload, three
persistence, three service and five processing). Ruff passed for 46 files.
Alembic reported 0002_videos at head with no pending schema changes.

With disposable PostgreSQL and Qdrant services, FFmpeg and controlled
encoder outputs, headless Chromium 156 loaded a JPEG from each search
result selected for testing. Both H.264 MP4 and VP8 WebM opened at 2.0 s
and advanced beyond 2.3 s during playback. Each generated clip was five
seconds long. This test covered media delivery and seeking. Windows verification covered H.264 MP4.

### Windows verification

A six-second H.264 MP4 with red, green and blue scenes produced matching
thumbnails and playback URLs at 0, 2 and 4 seconds. All three color queries
ranked the expected scene first. The developer confirmed browser playback
and seeking. Codec support still depends on the browser and operating system.

The live API returned the original MP4 with a matching SHA256 digest.
Four byte ranges returned HTTP 206 with exact byte matches. Malformed
and unsatisfiable ranges returned 400 and 416 respectively. Checks for
unknown records, invalid identifiers, filename access, disallowed origins
and response headers passed. Keep the unauthenticated API on loopback.

Windows ran 105 tests with 103 passing, two skipped and zero failures.
Dependency checks, Ruff lint and formatting across 46 files, and Git
whitespace checks passed. Alembic reported 0002_videos at head with no
pending changes. Qdrant remained reachable with one collection.

## Phase 11 · Semantic video search · Windows verification complete

The [search API guide](setup.md#semantic-video-search) covers ranked text
queries, optional video filtering and JPEG retrieval. Only completed rows
with matching preview metadata qualify. The bounded candidate pool can
produce short result lists. No dependency or migration changes were needed.

All 94 cloud tests passed (82 default, one upload, three persistence,
three service and five processing). Eight mocked search tests cover
validation, ranking, filtering, stale points, missing previews, empty
responses and service failures. The processing suite also verifies search
and thumbnail access with real PostgreSQL and Qdrant and a fake encoder.
Ruff passed for 44 files. Alembic detected no schema changes.

A separate CPU run with randomly initialized ViT-B/32 weights processed a
five-second MP4, returned three ranked matches and fetched all three JPEGs.
The Windows verification below used pretrained CLIP weights.

### Windows verification

The semantic search API successfully queried existing Phase 10 vectors
using OpenAI CLIP ViT-B/32 on CUDA device cuda:0. The model produced
normalized 512-dimensional text embeddings.

A filtered search for a colorful television test pattern returned three
ranked frames at 4, 0 and 2 seconds. Their cosine similarity scores were
0.321089, 0.314924 and 0.311890 respectively.

All three thumbnail endpoints returned HTTP 200 and valid 320 x 180 JPEGs.
The downloaded images matched the stored files byte-for-byte using SHA256.
The nosniff and no-store response headers were verified.

Five subsequent queries produced the following local measurements.

| Measurement | Duration |
|---|---:|
| Initial search including model initialization | 11.179 s |
| Minimum warm search | 84.15 ms |
| Maximum warm search | 138.92 ms |
| Average warm search | 104.35 ms |
| Median warm search | 94.39 ms |

The two descriptions most closely related to the synthetic test pattern
received the highest scores among the five queries. These observations
cover a small local fixture. Larger collections and real-world relevance
require separate evaluation.

Manual API checks passed for invalid inputs, result limits, unknown UUIDs,
queued-video exclusion, unfiltered search, whitespace normalization and
protected thumbnail access.

The Windows regression suite ran 94 tests with 93 passing, one skipped
and zero failures. All eight search unit tests and five processing and
search integration tests passed. Ruff lint and formatting passed across
44 files. Dependency checks passed. Alembic remained at 0002_videos with
no pending schema changes. Qdrant remained reachable with one collection.

## Phase 10 · Synchronous processing verified on Windows

The [processing endpoint and recovery guide](setup.md#video-processing) covers
upload through confirmed Qdrant indexing. No new dependencies or migrations.
One database-wide processing slot limits GPU use. API search and job queues
remain outside this phase.

Cloud checks passed on the Phase 9 baseline plus this patch. The 85 tests
include 74 default, one upload, three persistence, three service and four
processing tests. The latter use FFmpeg, isolated PostgreSQL 17.12 and Qdrant
1.15.5 data and fake CLIP outputs. They cover interrupted claims, concurrent
requests, partial writes, failed pruning, retries, completion, missing input
and mismatched manifests. Ruff passed for 42 files. Alembic reported
0002_videos at head with no pending operations.

A separate API run used the migrated database, real Qdrant and the CPU
ViT-B/32 architecture with random weights. A five-second MP4 yielded three
512-dimensional points at 0, 2 and 4 seconds. A repeat POST returned the same
completed record. This cloud run checked the integration only.

### Windows verification

A fresh five-second 640 × 360 MP4 at 24 fps started queued. The synchronous
POST loaded pretrained CLIP ViT-B/32 on cuda:0 with a batch size of four.
PostgreSQL recorded completion with three frames and no error. The original
SHA256 stayed unchanged. FFprobe confirmed the preview timestamps of 0, 2
and 4 seconds at source frames 0, 48 and 96.

Qdrant returned exactly three finite 512-dimensional vectors with unit norms.
The payloads matched the database UUID, thumbnail paths, timestamps and model.
Repeating the POST preserved all deterministic point IDs, the exact count
and the database update timestamp. The first request took 13.18 seconds
including startup. The 18 ms repeat returned the existing record and gives
no estimate of processing time for a new video.

Of 85 tests, 84 passed and one was skipped in the default suite. All four
processing tests passed. Dependency checks, Ruff lint and formatting for
42 files, and Git whitespace checks passed. Alembic reported 0002_videos
at head with no pending changes. Qdrant reported one collection afterward.

## Phase 9 · Qdrant frame index verified on Windows

The [CLI and verification guide](setup.md#qdrant-frame-index) covers explicit
initialization, thumbnail indexing, query-vector search, filtering and scoped
deletion. No migration, API endpoint, dependency or automatic upload processing
was added. PostgreSQL status remains unchanged. The existing REST client uses
QDRANT_URL. QDRANT_COLLECTION defaults to vidintel_frames.

Cloud verification passed 81 tests (74 default, 1 upload, 3 persistence and
3 service), Ruff checks for 40 files and Alembic checks at 0002_videos.
Ten new tests cover mocked REST operations, local cosine queries, retry IDs,
manifest validation and interrupted batches. A disposable Qdrant 1.15.5 server
with client 1.15.1 passed the two-video smoke test. A separate point survived
a server restart and was searchable before deletion.

A generated five-second video yielded three thumbnails. The cloud CLI test
used the Phase 8 encoder with randomly initialized ViT-B/32 weights on CPU.
Initialization twice succeeded, two index runs left exactly three points,
filtered search returned the expected frame references and deletion left no
hits. This cloud run verified the data path only.

### Windows verification

The developer used pretrained ViT-B/32 on cuda:0 with batch size 4. The
isolated two-video smoke test verified scoped deletion and removed its
temporary collection. The persistent vidintel_frames collection used 512
dimensions and cosine distance. Indexing the five-second synthetic video
twice preserved exactly three points and all three deterministic IDs.

After a Qdrant container restart, the filtered count and IDs were unchanged.
The query “a colorful television test pattern” returned the same ranking and
scores before and after the restart without another indexing run.

| Rank | Source frame | Time | Cosine score |
|---|---:|---:|---:|
| 1 | 96 | 4 s | 0.32241237 |
| 2 | 48 | 2 s | 0.31548455 |
| 3 | 0 | 0 s | 0.31356305 |

The scores match the Phase 8 in-memory results to four decimal places on
this fixture. This comparison does not establish general retrieval quality.
The Windows regression run recorded 80 passes, one skip and no failures.
All ten frame index tests passed. Dependency checks, Ruff lint and formatting
for 40 files passed. Alembic reported 0002_videos with no pending changes.

### Operational limits

Partial writes can be visible until a successful retry. Serialize operations
on a given video. No atomic cross-store lifecycle is implemented.

Changed files relative to 64c5072 include `.env.example`, `backend/app/config.py`,
`backend/app/frame_index.py`, `backend/app/indexing.py`, `scripts/frames.py`,
`tests/test_frame_index.py`, `README.md`, `docs/setup.md` and this report.

## Phase 8 · CLIP image and text embeddings verified on Windows CUDA

The [service and smoke test](setup.md#embedding-service) add opt-in image and
text inference with OpenAI ViT-B/32. The factory shares one model per process.
The output is a normalized 512-dimensional float32 vector per input. Upload,
extraction, database status and Qdrant remain unchanged. No dependencies or
migrations were added. Automatic video embedding and indexing remain future work.

Cloud checks used Python 3.12, PyTorch 2.11.0+cpu, Torchvision 0.26.0+cpu
and the pinned OpenAI CLIP source. All 71 tests passed (64 default, 1 upload,
3 persistence and 3 service). The ten new tests use mocked inference, including
simulated CUDA memory errors. Ruff lint and formatting passed for 36 files.
A separate randomly initialized ViT-B/32 forward pass checked CPU shapes and
normalization only. The official weights endpoint returned HTTP 403 in the
cloud.

### Windows verification

The developer ran the pretrained service on an RTX 3050 Laptop GPU with
Python 3.11.9, PyTorch 2.11.0+cu128 and CUDA 12.8. With batch size 4, the
smoke test encoded five images and two prompts on cuda:0. All seven vectors
had unit length within float32 tolerance. Red ranked above blue (0.2910 vs
0.2288). Peak PyTorch allocation was 360.8 MiB for that run, including loading.

The Windows regression suites recorded 70 passes and one skip. All ten new
embedding tests passed. Ruff lint and formatting passed for 36 files. Alembic
reported 0002_videos at head with no pending operations.

A separate in-memory check used the three Phase 7 thumbnails from the synthetic
test video and four prompts. The image and text matrices had shapes (3, 512)
and (4, 512). All values were finite and each vector had unit length within
tolerance. The prompt “a colorful television test pattern” ranked first for
every thumbnail.

| Timestamp | Test pattern | Bicycle | Dog | City street |
|---|---:|---:|---:|---:|
| 0 s | 0.3136 | 0.2063 | 0.1812 | 0.1753 |
| 2 s | 0.3155 | 0.2130 | 0.1783 | 0.1736 |
| 4 s | 0.3224 | 0.2040 | 0.1791 | 0.1621 |

These cosine scores compare four prompts on one synthetic clip. They do not
establish action recognition or real-world retrieval quality. This check did
not persist vectors or query Qdrant.

Changed files relative to d6bd57e are `backend/app/embeddings.py`,
`scripts/check_embeddings.py`, `tests/test_embeddings.py`, `README.md`,
`docs/setup.md` and `docs/development-status.md`.

## Phase 7 · Frame extraction verified on Windows

The [manual extraction command](setup.md#frame-extraction) writes per-video
JPEGs and a timestamp manifest. Upload behavior and database status stay
unchanged. There is no CLIP inference, indexing or automatic processing.
No dependency or migration changes are required.

Cloud verification with Python 3.12, FFmpeg 7.1.5, PostgreSQL 17.12 and Qdrant
1.15.5 passed 54 default tests including 11 extraction tests, plus the 1 upload,
3 persistence and 3 service tests. Ruff lint and format checks passed. An in-process
API upload and CLI check produced three previews at 0, 2 and 4 seconds from 120
frames and preserved the API record. Variable-rate timing matched FFprobe.

Windows verification with Python 3.11.9 and OpenCV 4.13.0 recorded 60 passes,
one skip and no failures. The default suite passed 53 tests and skipped the
symlink escape test because Windows denied link creation. That test passed
in the cloud. All seven opt-in tests passed. Ruff lint and formatting passed
for 33 files. Alembic reported 0002_videos at head with no pending changes.

The stored five-second 640 × 360 MP4 decoded to 120 frames at 24 FPS.
OpenCV read three 320 × 180 JPEGs. FFprobe independently confirmed the
manifest times with zero measured difference for this fixture.

| Preview | Source index | Seconds |
|---|---:|---:|
| frame_000000.jpg | 0 | 0 |
| frame_000001.jpg | 48 | 2 |
| frame_000002.jpg | 96 | 4 |

The original SHA-256 stayed unchanged. PostgreSQL retained queued status,
zero processed frames, a two-second interval and no error code. Git ignored
the original, previews, manifest and private environment file.

The service lives in `backend/app/extraction.py`, the command in
`scripts/extract_frames.py` and the tests in `tests/test_extraction.py`.
See [setup](setup.md#frame-extraction) for limits and verification commands.

## Phase 6 verified behavior

**27 December 2026 · Phase 6 accepted** · [Implementation commit](https://github.com/HarshitJoshi08/VidIntel-AI/commit/4248a28cb89bfec51a41d59db25cf499630838c1)

The Windows checkout and origin/main matched at `4248a28` after the push.
The working tree was clean. Git did not track .env or storage.
The Phase 6 checkpoint was a successful upload visible in the list and PostgreSQL.

- The API accepts one multipart file. Allowed pairs are .mp4 with video/mp4
  and .webm with video/webm. It checks filename syntax, size, container header
  and FFprobe stream metadata. The probe times out after 20 seconds.
- MAX_UPLOAD_MB defaults to 500 decimal MB. Streaming limits also cover requests
  without Content-Length. Multipart framing has an extra 16 KiB allowance.
  Large files spool to temporary storage and copy in 1 MiB chunks.
- Each original goes under STORAGE_DIR/videos/&lt;uuid&gt;/original.&lt;extension&gt;.
  The submitted filename is display metadata. Failed copies, probes or database
  writes trigger cleanup. Processing stays queued. No CLIP or Qdrant indexing runs.
- POST /api/videos returns 201 with public metadata. GET /api/videos lists
  results by descending upload timestamp and UUID. GET /api/videos/{video_id}
  returns one record. Internal paths are excluded.
- The existing SQLAlchemy session and Alembic revision 0002_videos are reused.
  No new migrations, frontend changes or GPU dependencies were introduced.

## Evidence

The assistant ran the four suites in a Python 3.12 cloud environment with
disposable PostgreSQL 17.12 and Qdrant 1.15.5 services. The developer ran the
same suites on Windows 11 with Python 3.11.9 and FFmpeg 9.1. Both passed 50 tests.

| Suite | Passed | Coverage |
|---|---:|---|
| Default discovery | 43 | Existing backend checks plus upload rejection, chunked limits, simulated write and database failures, browsing and origin checks |
| upload_api.py | 1 | Generated MP4 and WebM, byte comparison, list, detail and PostgreSQL lookup |
| persistence_videos.py | 3 | Constraints, failed state and round trip |
| integration_services.py | 3 | API request IDs, database revision, Qdrant connectivity and shutdown |

The cloud Uvicorn smoke test returned 201 and the same UUID in the list and
a committed PostgreSQL row. The Windows live test stored a 1,046,557-byte
MP4 (640 × 360, 24 FPS, 5 seconds). Upload, detail, list, database and storage
agreed on the UUID. Source and stored SHA-256 hashes matched. The list grew
from zero to one. Rejected requests left one row and one original.

Windows live checks returned 415 for text and a disguised MP4, 400 for the
missing file, 404 for an unknown UUID and 422 for malformed UUID and limit 101.
With one row, limit 1 returned one result at offset 0 and none at offset 1.
Oversize rejection and simulated cleanup failures were automated checks.

## Phase 6 file inventory

Compared with 75a34ab, Git recorded 544 insertions and 3 deletions across
ten files. No files were deleted.

| Change | Path | Purpose |
|---|---|---|
| Added | `backend/app/uploads.py` | Multipart limits, filename, type and FFprobe checks |
| Added | `backend/app/videos.py` | Routes, response schema, storage and transaction handling |
| Added | `tests/test_videos.py` | Five isolated API tests |
| Added | `tests/upload_api.py` | Real upload test with rollback and temporary files |
| Modified | `backend/app/api.py` | Register video router |
| Modified | `backend/app/main.py` | POST CORS and controlled video errors |
| Modified | `backend/requirements.txt` | Pin python-multipart 0.0.37 |
| Modified | `backend/windows-base.lock` | Match Windows dependency pin |
| Modified | `README.md` | Describe upload and listing |
| Modified | `docs/setup.md` | Document setup, checks and limits |

This follow-up updates README.md and adds docs/development-status.md separately.

## Repeat verification on Windows

The existing verified checkout needs no reinstall or migration. For a new
checkout follow [setup](setup.md) first. Run from the repository root with
Docker Desktop running. Stop at any failure.

```powershell
Set-Location "D:\Projects\VidIntel-AI"
$py = ".\backend\.venv\Scripts\python.exe"
docker compose up -d --wait
& $py -m pip check
Get-Command ffmpeg,ffprobe
& $py -m alembic current
& $py -m alembic check
& $py -m unittest discover -s tests -v
& $py -m unittest discover -s tests -p "upload_api.py" -v
& $py -m unittest discover -s tests -p "persistence_videos.py" -v
& $py -m unittest discover -s tests -p "integration_*.py" -v
& $py -m ruff check backend/app backend/migrations tests scripts
& $py -m ruff format --check backend/app backend/migrations tests scripts
```

Expect no broken dependencies, both executables, 0002_videos at head,
no pending operations, four OK summaries and clean Ruff checks. Tests roll
back sample writes. Existing uploads should remain. The [optional live example](setup.md#video-uploads)
creates a new persistent row and file on every successful POST.

## Phase 6 limitations at handoff

- Cloud request logs show the nested route as /videos or /videos/{video_id},
  omitting the /api prefix. The public URLs include /api.
- Returning a generic 422 for invalid UUIDs and pagination makes those errors
  less specific. No failure blocked the upload checkpoint.
- FFprobe inspects metadata. It cannot guarantee full decoding or browser
  playback. Some uncommon headers are rejected. Large uploads can temporarily
  occupy space on both the OS temporary drive and storage drive.
- File and database operations are separate. A crash, a blocked cleanup or
  an uncertain commit outcome can leave a missing file or orphan. Duplicate
  submissions allocate new UUIDs. Reconciliation and retry policy remain open.
- No authentication, automatic processing, thumbnail generation, video search
  or playback is available. No production load or crash-recovery claim is made.
  Codec expansion, duration and resolution limits, and retention policy remain open.
