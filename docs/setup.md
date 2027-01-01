# VidIntel AI — Windows Development Setup

New checkout? Start with [Windows 11 installation and first search](windows-install.md). For an existing installation, use [daily startup](windows-install.md#daily-startup).

For service, library, GPU or browser problems, start with [troubleshooting](troubleshooting.md).

Use the [local API guide](api.md) to check readiness, submit a video and search for a moment.

See the [testing guide](testing.md) for regression checks after setup.

See [Library inspection, backup and recovery](recovery.md) before changing local data.

## 1. Validated environment

The initial development environment was tested with:

| Component | Version |
|---|---|
| Operating system | Windows 11 Home x64 |
| Python | 3.11.9 |
| Node.js | 24.21.0 |
| npm | 11.19.0 |
| Git | 2.51.2.windows.1 |
| FFmpeg | 9.1 |
| Docker Engine | 29.10.2 |
| Docker Compose | 5.8.1 |
| WSL | 3.0.5.0 |
| NVIDIA driver | 617.71 |
| GPU | NVIDIA RTX 3050 6GB Laptop GPU |
| PyTorch | 2.11.0+cu128 |
| Torchvision | 0.26.0+cu128 |

These are recorded development versions. Verify compatibility before
changing the Python, PyTorch or CUDA versions.

Use Windows PowerShell for the following instructions.

## 2. Install prerequisites

Skip tools that are already installed and compatible.

```powershell
winget install --id Git.Git --exact --source winget
winget install --id Python.Python.3.11 --exact --version 3.11.9 --source winget
winget install --id OpenJS.NodeJS.LTS --exact --source winget
winget install --id Gyan.FFmpeg --exact --source winget
```

WinGet may install newer releases for packages without explicit versions.

Reopen PowerShell and verify:

```powershell
git --version
py -3.11 --version
node --version
npm.cmd --version
ffmpeg -version
ffprobe -version
nvidia-smi
```

## 3. Configure WSL 2 and Docker Desktop

Run in Administrator PowerShell if WSL is missing:

```powershell
wsl --install --no-distribution
```

Restart Windows.

```powershell
wsl --update
wsl --set-default-version 2
wsl --version
wsl --status
```

Install Docker Desktop:

```powershell
winget install --id Docker.DockerDesktop --exact --source winget
```

Launch Docker Desktop and enable the WSL 2 engine.

Verify:

```powershell
docker --version
docker compose version
docker info --format '{{.ServerVersion}} {{.OSType}}'
docker run --rm hello-world
```

The Docker server should report Linux container support.

The Python GPU runtime runs directly on Windows.

## 4. Clone the repository

```powershell
git clone https://github.com/HarshitJoshi08/VidIntel-AI.git
Set-Location VidIntel-AI
```

Run all remaining commands from the repository root.

## 5. Configure environment variables

Create a private `.env` file from the template.

Run the following command only when `.env` does not already exist:

```powershell
py -3.11 -c "from pathlib import Path; import secrets; template = Path('.env.example').read_text(encoding='utf-8-sig'); config = template.replace('POSTGRES_PASSWORD=', 'POSTGRES_PASSWORD=' + secrets.token_hex(32)); f = Path('.env').open('x', encoding='utf-8'); f.write(config); f.close()"
```

Verify that Git ignores the file:

```powershell
git check-ignore -v .env
```

Never commit or share `.env`.

## 6. Start PostgreSQL and Qdrant

```powershell
docker compose config --quiet
docker compose pull
docker compose up -d --wait
docker compose ps
```

Verify PostgreSQL:

```powershell
docker compose exec -T postgres psql -U vidintel -d vidintel -c "SELECT 1;"
```

Verify Qdrant:

```powershell
(Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:6333/readyz").StatusCode
```

Expected SQL result: 1.

Expected Qdrant response: HTTP 200.

Database ports:

| Service | Port |
|---|---:|
| PostgreSQL | 5432 |
| Qdrant | 6333 |

To stop services:

```powershell
docker compose stop
```

Avoid `docker compose down -v` unless permanent deletion of database
volumes is intended.

Changing POSTGRES_PASSWORD after PostgreSQL initialization does not
automatically update the stored database password.

## 7. Create the Python environment

```powershell
py -3.11 -m venv backend\.venv
```

Use the virtual environment interpreter directly:

```powershell
$python = ".\backend\.venv\Scripts\python.exe"
& $python --version
```

Reassign `$python` when opening a new terminal.

Optional activation:

```powershell
.\backend\.venv\Scripts\Activate.ps1
```

## 8. Install backend dependencies

Install the hashed packaging tools first. The tested PyTorch 2.11.0+cu128
wheel requires setuptools below 82. The GPU constraints file alone does
not install or upgrade the packaging tools. Use a fresh environment when
testing a different toolchain.

```powershell
& $python -m pip install --only-binary=:all: --no-deps --require-hashes -r backend/windows-tools.lock
if ($LASTEXITCODE -ne 0) { throw "Packaging tools installation failed." }
& $python -m pip install --only-binary=:all: -r backend/windows-base.lock
& $python -m pip check
```

Verify imports:

```powershell
& $python -c "import fastapi, uvicorn, cv2, numpy, pydantic; print('Backend imports successful')"
```

## 9. Install CUDA-enabled PyTorch

The supplied GPU dependencies target Windows x64 and CPython 3.11.

The NVIDIA driver must support the CUDA runtime used by PyTorch.
The CUDA capability reported by nvidia-smi may differ from the
runtime version bundled with PyTorch.

A separate CUDA Toolkit installation was unnecessary for the
validated configuration.

```powershell
& $python -m pip install --only-binary=:all: -r backend/requirements-gpu.txt -c backend/windows-gpu.lock
& $python -m pip check
```

Verify GPU computation:

```powershell
& $python scripts/check_gpu.py
```

Confirm successful CUDA allocation and exit code 0 before continuing.

## 10. Install OpenAI CLIP

Use the setuptools version installed in step 8 to build the pinned Git
revision. Keep this option specific to the trusted CLIP installation.

```powershell
& $python -m pip install --no-cache-dir --no-build-isolation -r backend/requirements-clip.txt
& $python -m pip check
```

Configure the model cache. Adjust the drive if necessary.

```powershell
$env:CLIP_CACHE_DIR = "D:\DevCache\clip"
New-Item -ItemType Directory -Path $env:CLIP_CACHE_DIR -Force
```

Run the real-model smoke test:

```powershell
& $python scripts/smoke_test_clip.py
```

The smoke test loads ViT-B/32 directly. If the checkpoint is missing,
the pinned CLIP loader downloads approximately 338 MiB. With no custom
cache, it uses `%USERPROFILE%\.cache\clip\ViT-B-32.pt` on Windows.
The smoke test reads `CLIP_CACHE_DIR` from the process environment.
Setting it only in the repository's `.env` does not configure this script.

The API reads its settings when it starts and loads the model on demand.
Use the same absolute cache directory in the API terminal and the smoke
test terminal. Keep model files out of Git and use trusted weights.
Review the [model and software notices](../THIRD_PARTY_NOTICES.md)
before bundling a cache with any distribution.

Expected behavior:

- CUDA is available.
- Image embedding shape is (1, 512).
- Text embedding shape is (2, 512).
- The red description outranks the blue description.
- The script exits successfully.

Set CLIP_CACHE_DIR again in new terminal sessions to reuse the
same model cache.

## 11. Install frontend dependencies

```powershell
npm.cmd --prefix frontend ci
```

Check formatting, lint rules, TypeScript and production bundling. Run npm ci in frontend after lockfile changes. Lint uses the locally installed Biome 2.6.12 from the lockfile and works offline after installation.

```powershell
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend run build
```

Start the frontend:

```powershell
npm.cmd --prefix frontend run dev
```

Open http://localhost:5173 with the API running in a separate terminal.
The browser origin must match FRONTEND_ORIGIN exactly. If Vite chooses a
different port, free 5173 or adjust the backend origin and restart it.

The API defaults to http://127.0.0.1:8000. To override it, put
`VITE_API_BASE_URL=http://127.0.0.1:8000` with the desired origin in
`frontend/.env.local` before starting Vite or building. Omit /api.
Vite variables are public. Keep secrets out of them.

1. Upload an MP4 or WebM. Look for a queued card in the library.
2. Select Process and wait for the synchronous request to finish. Refresh
   the library after a disconnect. Retry only after the previous attempt stops.
3. Search by visual description across completed videos or use Search on
   one completed card. Verify up to 12 ranked frames. Similarity is a
   cosine score. Sampling can miss short events.
4. Open a result in a new tab and check playback near its timestamp.
   Browser support depends on the original codec. Try H.264 MP4 first.
5. Check grid and list views, status filtering within each page and
   keyboard navigation. Stop the API and refresh to test error recovery.
   Restart the API and select Try again.

Press Ctrl+C to stop the development server.

### Upload and status walkthrough

For a configured Windows checkout, start PostgreSQL, Qdrant and FastAPI
from the project root in PowerShell. Adjust the cache location if needed.

```powershell
Set-Location "D:\Projects\VidIntel-AI"
$env:CLIP_CACHE_DIR = "D:\DevCache\clip"
docker compose up -d --wait
if ($LASTEXITCODE -ne 0) { throw "Docker startup failed" }
$py = ".\backend\.venv\Scripts\python.exe"
& $py -m alembic current
if ($LASTEXITCODE -ne 0) { throw "Check database setup" }
& $py -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Leave this running. In a second PowerShell terminal, run

```powershell
Set-Location "D:\Projects\VidIntel-AI"
$ready = Invoke-RestMethod "http://127.0.0.1:8000/api/v1/ready" -ErrorAction Stop
if (!$ready.ready) { throw "Backend unavailable" }
$env:VITE_API_BASE_URL = "http://127.0.0.1:8000"
npm.cmd --prefix frontend run dev -- --port 5173 --strictPort
```

Visit http://localhost:5173 and choose Upload video. Confirm the filename
and size. Set VITE_UPLOAD_HINT_MB in frontend/.env.local to match a custom
MAX_UPLOAD_MB and restart Vite. Both default to 500 decimal MB. The API
enforces the actual limit and inspects the file.

- Send a valid MP4 or WebM. The progress bar tracks the multipart request
  when the browser reports its length. Otherwise it stays indeterminate.
  Small uploads can finish too quickly to see percentages. Only HTTP 201
  with a queued record confirms success. Stop waiting or a 15-minute
  timeout can leave the server handling a request. Refresh before resending.
- Check the new queued card and select Process. The POST waits for indexing.
  While the request is pending or a row on the current page is processing,
  the visible tab refreshes the page of records every four seconds. Reads
  do not overlap. Returning to the tab triggers a check. Manual Refresh
  picks up external changes on idle pages.
- Compare the badge and frame count with GET /api/videos/{video_id}.
  The count is committed at completion. Short runs can skip the intermediate
  display. A failed record shows its error code. After fixing the cause,
  select Retry. For an interrupted run, retry only after the old request
  stops. The backend lock rejects competing requests.
- Try a disposable invalid MP4 and check the error. Cancel the dialog and
  verify the library. Disconnect the network in browser developer tools
  to test connection errors, then reconnect and refresh.


## 12. Troubleshooting

### Docker Engine unavailable

Start Docker Desktop and wait for the engine to become ready.

### Python interpreter mismatch

Run the virtual environment interpreter directly.

```powershell
.\backend\.venv\Scripts\python.exe --version
```

### CUDA unavailable

Check the NVIDIA driver and installed PyTorch build.

```powershell
nvidia-smi
& $python -c "import torch; print(torch.__version__); print(torch.version.cuda); print(torch.cuda.is_available())"
```

### CLIP model downloads repeatedly

Check the CLIP_CACHE_DIR environment variable and available disk space.

### Database port conflict

```powershell
Get-NetTCPConnection -LocalPort 5432,6333 -State Listen -ErrorAction SilentlyContinue
```

Identify the existing listener before changing configuration.

## 13. Official references

- [Python](https://www.python.org/)
- [Node.js](https://nodejs.org/)
- [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)
- [Microsoft WSL](https://learn.microsoft.com/en-us/windows/wsl/)
- [PyTorch](https://pytorch.org/)
- [OpenAI CLIP](https://github.com/openai/CLIP)
- [Qdrant](https://qdrant.tech/documentation/)
- [PostgreSQL](https://www.postgresql.org/docs/)
- [FFmpeg](https://ffmpeg.org/download.html)
## 14. FastAPI configuration

Run from the repository root. Keep your existing private .env file.
The host API reads the root .env as UTF-8. Process environment variables
take precedence. Restart the server after changes. Unknown .env keys fail
validation. POSTGRES_PASSWORD must be nonblank. The other settings default
to the values in .env.example. Changing a client address does not change
the ports published by Docker.

STORAGE_DIR defaults to storage under the repository root, with videos and
thumbnails subdirectories. Relative paths resolve from the repository root.
Use an ignored directory or an absolute path outside the checkout. The API
creates no directories at startup. MAX_UPLOAD_MB (decimal MB) and
Set `ADAPTIVE_SAMPLING=true` in the local .env and restart the API to try
duration-based sampling for new uploads. The default is false. When enabled,
this setting overrides FRAME_INTERVAL_SECONDS. Videos up to 10,000 seconds
use one second. Longer videos use the reported duration divided by 10,000,
rounded up to the next whole microsecond when necessary. A 15,000-second
video uses 1.5 seconds. This uses duration alone and can miss brief events.

The upload saves the selected interval. Retries and existing records keep
their stored values. Set ADAPTIVE_SAMPLING=false and restart to resume fixed
intervals for future uploads. No migration or reindexing is required.
Compared with two seconds, one second can double previews and vector counts.
Allow for additional disk space and processing time. The decoder still
enforces the sample cap even if metadata understates the duration. Existing
deadlines and disk checks remain in force. The evaluation CLI always uses
its explicit interval for reproducibility.

FRAME_INTERVAL_SECONDS must be between 0.000001 and 1,000,000,000 seconds inclusive. CLIP_MODEL is ViT-B/32.
CLIP_DEVICE accepts cuda:0 or cpu. CLIP_BATCH_SIZE accepts 1 through 8.
CLIP_CACHE_DIR is optional. Export it in PowerShell for the standalone smoke
test, which does not read .env. These processing settings are validated only.
No media processing, database connection or model loading occurs on startup.

For an existing Phase 3A environment, refresh the base packages and verify:

```powershell
$py = ".\backend\.venv\Scripts\python.exe"
& $py -m pip install --only-binary=:all: -r backend/windows-base.lock
& $py -m pip check
& $py -m unittest discover -s tests -v
& $py -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Check /openapi.json for the VidIntel AI title. Stop with Ctrl+C.

## 15. Application logging

LOG_LEVEL accepts DEBUG, INFO (default), WARNING or ERROR. Restart after
changing it. Application events go to stderr as one JSON object per line.
Uvicorn lifecycle messages remain separate. Use --no-access-log as shown
above to avoid a second request log containing raw paths and query strings.
Other servers and proxies need their own logging policies.

Each HTTP response carries a fresh X-Request-ID, also available through
request.state.request_id. Match it to request_id in the log. The route
is a template when available and null for unmatched paths. Logs omit raw
paths, queries, headers, bodies and exception text. Duration measures the
ASGI call in milliseconds, including streaming and background work.
Unhandled errors before headers produce a generic 500. A failure after
headers aborts the response and retains the original status in the log.

With the server running, use a second PowerShell window:

```powershell
$r = Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8000/openapi.json?probe=omit-me'
$r.StatusCode
$r.Headers['X-Request-ID']
```

Expect 200 and a matching request.completed event at INFO level without
the query value. Ctrl+C emits app.stopped on normal shutdown.

## API liveness

With Uvicorn running, use a second PowerShell terminal.

```powershell
$r = Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8000/api/v1/health'
$r.StatusCode
$r.Content
$r.Headers['X-Request-ID']
```

Expect HTTP 200 and `{"status":"ok"}`. At INFO level the request ID should
match the log entry for `/api/v1/health`. This confirms the API can respond.
PostgreSQL, Qdrant and GPU availability are outside this check.

## PostgreSQL host connection

Start Docker Desktop and run from the repository root with the backend
virtual environment active and the existing root `.env` configured.

```powershell
docker compose up -d --wait postgres
python -m pip install --only-binary=:all: -r .\backend\windows-base.lock
python -m pip check
python -m scripts.check_postgres
$LASTEXITCODE
```

Expect `PASS: PostgreSQL SELECT 1 returned 1` and exit code 0. This checks
host TCP authentication without creating tables. On failure, verify the
published port and the credentials used when the volume was initialized.
Keep the existing volume and keep the password private.

Each API process creates a lazy synchronous SQLAlchemy pool with two
persistent slots and one overflow slot. Pool checkout and connection
attempts each have a five-second timeout. Shutdown disposes the pool.
Use `Depends(get_session)` in synchronous handlers and explicitly commit
successful writes. Session cleanup rolls back outstanding transactions.

## PostgreSQL migration history

Use the repository root and activated backend environment. The API and Alembic
share settings and engine construction. Keep credentials in the local .env.
FastAPI never runs migrations automatically. Check that the target is your
development database. Back up valuable data before migration.

```powershell
docker compose up -d --wait
python -m alembic current
python -m alembic history
python -m alembic upgrade 0001_baseline:0002_videos --sql
docker compose exec -T postgres psql -U vidintel -d vidintel -c "SELECT to_regclass('public.videos');"
```

For a fresh database or 0001_baseline, expect no videos relation.
Stop for an unexpected revision or existing table. If already at 0002_videos,
skip the upgrade. Review the SQL before applying it. A fresh upgrade includes
the empty baseline automatically.

```powershell
python -m alembic upgrade 0002_videos
python -m alembic current
python -m alembic check
docker compose exec -T postgres psql -U vidintel -d vidintel -c "\d+ public.videos"
python -m unittest discover -s tests -p "persistence_videos.py" -v
```

Expect 0002_videos (head), no pending model changes and three passing tests.
These opt-in tests write sample rows in a development transaction and roll
it back. They require only PostgreSQL. The downgrade to 0001_baseline takes
an exclusive lock and refuses to drop a populated table. Exercise rollback
only on a disposable database.

### Video metadata

Use Video.for_upload with a verified lowercase container extension and probed
metadata. Pass frame_interval_seconds as sampling_interval_seconds. Never use
the original display name for disk access. The UUID is allocated before saving.
The relative_path property gives videos/<uuid>/original.<extension> before
flush. PostgreSQL generates the same storage_path under STORAGE_DIR. The UUID
primary key makes these paths unique. Check file contents and containment in
the upload implementation before writing. Filename syntax alone cannot
validate a container. Qdrant owns embeddings and can reference the video UUID.

Use the existing get_session dependency and an explicit session.begin() block
for writes. Read by primary key with session.get(Video, video_id).
Duration is in milliseconds. Unknown FPS is nullable. Timestamps use time zones.
The upload time defaults to insertion time and can be provided separately.
A database trigger maintains updated_at. The upload time and UUID index supports
stable newest-first listing. Queued records start at zero frames. Only failed
rows carry a short machine-readable error code. Keep exception text and paths
out of this field. The schema validates states. Processing transitions and
retry orchestration belong to the future processing implementation.

### Creating future revisions

Start from a database at head. Edit the ORM metadata and run
`python -m alembic revision --autogenerate -m "describe change"`.
Review both functions in backend/migrations/versions and manually account for
checks, triggers and data transformations that Alembic can miss. Preview with
`python -m alembic upgrade CURRENT_ID:NEW_ID --sql` using actual revision IDs.
Test on a disposable database before applying the reviewed revision.
Never edit an already applied migration.

## Qdrant REST connectivity

Use the activated backend environment and existing root configuration.
The default QDRANT_URL is http://127.0.0.1:6333. From the repository root run

```powershell
python -m pip install --only-binary=:all: -r .\backend\windows-base.lock
python -m pip check
docker compose up -d qdrant
python -m scripts.check_qdrant
$LASTEXITCODE
```

Expect exit code 0 and a collection count. Zero is valid. The check lists
collections without displaying names or writing vectors. On failure check
Docker Desktop, the published port and QDRANT_URL.

Each API process owns one synchronous REST client with a five-second timeout.
It bypasses environment proxies for local access and skips the startup version
probe so liveness stays independent of Qdrant. The client closes at shutdown.
Recheck client compatibility when changing the server or Python package.

## API readiness

With Uvicorn running, use a second PowerShell window. This command shows
the response headers and JSON even when a dependency is unavailable.

```powershell
curl.exe -i http://127.0.0.1:8000/api/v1/ready
```

Expect HTTP 200 and `{"ready":true,"postgres":true,"qdrant":true}` when
both services respond. HTTP 503 sets ready and each failing service to false.
Check the affected service with `python -m scripts.check_postgres` or
`python -m scripts.check_qdrant`.

Each request runs SELECT 1 and lists Qdrant collections in sequence.
Timeouts can add up. An empty collection list is valid. This check covers
connectivity only. It skips schema, vector contents, CLIP and GPU checks.
Use GET /api/v1/health for independent API liveness.

## Service integration tests

Use the repository root, activated backend environment and development
settings. Start Docker Desktop and confirm the database is at the repository
migration head. The tests never apply migrations or create collections.

```powershell
docker compose up -d --wait
python -m alembic current
python -m alembic heads
python -m unittest discover -s tests -p "integration_*.py" -v
```

The suite reads PostgreSQL and Qdrant, checks migration state, runs FastAPI
in process, matches response IDs to JSON logs and verifies cleanup. An empty
collection list is valid. No Uvicorn process, GPU or model download is needed.
If a service fails, run its check script from the connectivity sections above.
If revisions differ, review migration history before making database changes.

Use `python -m unittest discover -s tests -v` for unit tests without Docker.

## Video uploads

Use Python 3.11 from the activated backend environment at the repository root.
Start Docker Desktop. Confirm the database is at 0002_videos using the migration
section above. Existing Phase 5 installations need the updated multipart pin.

```powershell
python -m pip install --only-binary=:all: -r backend/windows-base.lock
python -m pip check
Get-Command ffmpeg,ffprobe
docker compose up -d --wait
python -m alembic current
python -m unittest discover -s tests -v
python -m unittest discover -s tests -p "upload_api.py" -v
```

The upload test generates tiny MP4 and WebM clips using the mpeg4 and libvpx
encoders. It uses temporary storage and rolls back its PostgreSQL writes.
For a persistent example, run the API in the first terminal.

```powershell
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Run these commands from the repository root in another PowerShell terminal.
Each successful POST keeps a new original and a database row.

```powershell
$base = "http://127.0.0.1:8000/api/videos"
$sample = Join-Path $env:TEMP ("vidintel-" + [guid]::NewGuid() + ".mp4")
ffmpeg -v error -f lavfi -i "color=red:s=160x120:r=5:d=1" -c:v mpeg4 "$sample"
if ($LASTEXITCODE -ne 0) { throw "Could not create test video" }
$result = curl.exe -sS --fail-with-body -F "file=@$sample;type=video/mp4" $base
if ($LASTEXITCODE -ne 0) { throw $result }
$video = $result | ConvertFrom-Json
$video
Invoke-RestMethod "$base/$($video.id)"
Invoke-RestMethod $base | ConvertTo-Json -Depth 4
$id = [guid]$video.id
docker compose exec -T postgres psql -U vidintel -d vidintel -c "SELECT id,status,storage_path FROM videos WHERE id='$id';"
```

- POST /api/videos accepts one multipart field named file. Expect 201 with
  the UUID, queued status and metadata. No processing starts.
- GET /api/videos returns a newest-first array ordered by upload time and UUID.
  The default limit is 50, range 1 through 100. Offset defaults to zero.
- GET /api/videos/{video_id} returns the same public metadata including status,
  frame count and error code. Unknown UUIDs return 404.
- Use .mp4 with video/mp4 or .webm with video/webm. Common MP4 ftyp brands
  and WebM with a standard early DocType are supported. Unusual headers may
  be rejected. FFprobe needs a video stream, dimensions and finite duration.
  The 20-second probe checks metadata only. Later corruption or codec
  incompatibilities can still prevent playback or decoding.
- Invalid multipart input or filenames return 400, disallowed browser origins
  403, oversize files 413, unsupported types 415 and unreadable metadata 422.
  Use the API origin or FRONTEND_ORIGIN in browsers. Keep this unauthenticated
  development service on loopback.
- MAX_UPLOAD_MB defaults to 500 decimal MB per file, with 16 KiB extra for
  multipart framing. Large files spool to the OS temp directory before copying
  in 1 MiB chunks to STORAGE_DIR/videos/<uuid>/original.<ext>. Allow space for
  both copies. Use a private writable root. Restart after changing settings.
- Copy, probe and database failures trigger file cleanup. A crash, blocked
  deletion or lost commit acknowledgement can still leave inconsistent state.
  Check the listing before resubmitting. Repeated uploads create separate IDs.

## Frame extraction

From the repository root with your existing environment, PostgreSQL at 0002_videos
and FFmpeg plus FFprobe on PATH, run the isolated tests first. Generated clips
live in temporary directories. The link test can skip on Windows without symlink
permission. Check for skipped media tests if tools are missing.

```powershell
$py = ".\backend\.venv\Scripts\python.exe"
Get-Command ffmpeg,ffprobe
& $py -m unittest discover -s tests -p "test_extraction.py" -v
```

Use the preserved five-second fixture only if its row and original still exist.
For a different registered video substitute its UUID. The command reads the
stored sampling interval and closes its session before decoding.

```powershell
$id = "2fe08329-a61d-4d7e-98b7-d7ca20c911a0"
& $py -m scripts.extract_frames $id
if ($LASTEXITCODE -ne 0) { throw "Check the extraction error before proceeding." }
$root = & $py -c "from backend.app.config import load_settings; print(load_settings().storage_dir)"
$out = Join-Path $root "thumbnails\$id"
$m = Get-Content -Raw (Join-Path $out "manifest.json") | ConvertFrom-Json
$m.frames | Format-Table source_index,timestamp_seconds,filename
Get-ChildItem $out
```

For this MP4 expect 120 decoded frames, 640 × 360, 24 FPS and three 320 × 180
JPEGs at 0, 2 and 4 seconds (zero-based source indices 0, 48 and 96).
Verify against the original presentation timestamps with this short-clip check.
This check assumes a newly extracted MP4 with a reported container start.
For older manifests or WebM, use the first video frame as the origin.
Avoid collecting a long video's
entire timestamp list in PowerShell.

```powershell
$src = Join-Path $root "videos\$id\original.mp4"
$probe = ffprobe -v error -select_streams V:0 -show_entries format=start_time:frame=best_effort_timestamp_time -of json $src | Out-String | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $probe.frames.Count -ne $m.frame_count) { throw "Frame count mismatch" }
$first = [double]$probe.frames[0].best_effort_timestamp_time
if ($null -eq $probe.format.start_time) { throw "Missing container start" }
$origin = [Math]::Min($first, [double]$probe.format.start_time)
foreach ($f in $m.frames) {
    $actual = [double]$probe.frames[$f.source_index].best_effort_timestamp_time - $origin
    if ([Math]::Abs($actual - $f.timestamp_seconds) -gt 0.000002) { throw "Timestamp mismatch" }
    if (!(Test-Path (Join-Path $out $f.filename))) { throw "Missing thumbnail" }
    Write-Output "$($f.filename) verified at $actual seconds"
}
```

For a visual comparison, export source frame 48 to a new temporary PNG and
open it beside frame_000001.jpg. Expect the same scene at different sizes.

```powershell
$reference = Join-Path $env:TEMP ("vidintel-" + [guid]::NewGuid() + ".png")
ffmpeg -v error -i $src -map 0:V:0 -vf "select=eq(n\,48)" -frames:v 1 $reference
Invoke-Item $reference
Invoke-Item (Join-Path $out "frame_000001.jpg")
```

FFprobe reads container duration and coded dimensions. FPS can be null.
FFmpeg uses the first ordinary video stream and applies display rotation.
Sampling uses microsecond presentation times relative to the first decoded
video frame. Each nonempty interval contributes its first frame. Gaps produce
no duplicate images. The manifest contains actual times, including fractional
seconds. Audio offsets and player-specific timelines may differ.

The decoder is limited to 900 seconds, 33,177,600 pixels per frame and 10,000
previews. Intervals round to microseconds. Preview images fit within 320 × 320.
Only metadata accumulates across samples. OpenCV checks each JPEG before
publication. FFmpeg showinfo output supplies frame timing, so rerun fixture
tests after tool upgrades. Explicit decode failures, invalid timing and reported
frame-count discrepancies abort publication. Silent damage can escape detection.

Use private storage. Output goes to STORAGE_DIR/thumbnails/<uuid>/, with
frame_000000.jpg onward and manifest.json. An existing destination yields
output_exists. Inspect it before deciding whether to archive it outside the
destination. A hard interruption can leave a hidden staging directory. No
automatic retry, stale-directory removal or database transition is performed.

## Embedding service

Use the existing PyTorch, Torchvision and pinned OpenAI CLIP installation.
The service reads the existing Settings object. The CLI needs the normal valid
root configuration but opens no database connection. No Docker services,
media files or running API are needed for the focused checks.

From Windows PowerShell at the repository root, inspect the current environment
and run the mock tests. Check for skips if a package is missing.

```powershell
$py = ".\backend\.venv\Scripts\python.exe"
$env:CLIP_CACHE_DIR = "D:\DevCache\clip"
& $py -m pip check
& $py -c "import torch, torchvision, clip; print(torch.__version__, torchvision.__version__, torch.version.cuda, torch.cuda.is_available())"
& $py -m unittest discover -s tests -p "test_embeddings.py" -v
```

For the verified laptop, confirm that the existing cache is present first.
Use the strict device check to catch an unexpected CPU fallback.

```powershell
if (!(Test-Path -LiteralPath (Join-Path $env:CLIP_CACHE_DIR "ViT-B-32.pt") -PathType Leaf)) {
    throw "Check the existing CLIP cache location first."
}
& $py -m scripts.check_embeddings --expect-device cuda:0
if ($LASTEXITCODE -ne 0) { throw "CLIP service verification failed." }
```

A successful run prints the selected device, image and text shapes, unit norms,
synthetic cosine scores and PASS. With batch size 4 it encodes five red images
in two batches and two text prompts. Each red score should exceed its blue
counterpart. CUDA peak allocation includes loading. This checks the wiring.
CLIP image-text similarity ranks visual resemblance and cannot guarantee
action recognition, temporal order or real-world search accuracy.

For an intentional CPU check set CLIP_DEVICE to cpu in a separate PowerShell
session and use --expect-device cpu. With the default cuda:0 preference the
service selects CPU when CUDA is unavailable. CUDA out-of-memory errors abort
the call without returning partial results. After unwinding the failed batch,
the service releases unused allocator cache. Live weights still occupy memory.
Free other GPU allocations or lower CLIP_BATCH_SIZE to 1 and restart. Use CPU
explicitly if the model itself does not fit.

### Python usage

```python
from PIL import Image
from backend.app.config import load_settings
from backend.app.embeddings import get_clip_service

service = get_clip_service(load_settings())
with Image.new("RGB", (320, 180), "red") as image:
    images = service.embed_images([image])
texts = service.embed_texts(["the color red", "the color blue"])
scores = images @ texts.T
```

Pass nonempty lists or tuples. Convert OpenCV BGR arrays to RGB before
constructing Pillow images. Keep input images open until the call returns.
Callers should stream large jobs in small groups since input lists and the
returned matrix use host memory. The service uses the official preprocessing
and tokenizer, rejects blank prompts, limits raw strings to 4096 characters
and enforces 77 tokens including markers without truncation. Both methods
return ordered, finite, unit-normalized NumPy float32 arrays of shape (N, 512).
Invalid input raises ValueError. Model and output failures raise EmbeddingError.

One process shares one model and serializes inference. Restart after changing
CLIP settings. Use a single GPU process. CLIP_BATCH_SIZE accepts 1 through 8.
The official loader checks cached weights at CLIP_CACHE_DIR or ~/.cache/clip.
Missing weights can trigger a first download. A failed checksum stops loading
so the operator can check the file. Structured load logs omit paths, prompts,
image contents and embeddings. FastAPI startup and upload never invoke CLIP.

## Qdrant frame index

Use the existing Windows CLIP environment, root configuration and Docker
Compose Qdrant service. Commands run from the repository root. Keep the
service on loopback. The examples assume the default URL and collection.
QDRANT_COLLECTION may contain 1–64 letters, digits, underscores or hyphens.
Existing installations need no .env edits. Use a dedicated collection for
each embedding space. A matching width alone cannot identify a model.

### Isolated checks

```powershell
$py = ".\backend\.venv\Scripts\python.exe"
$env:CLIP_CACHE_DIR = "D:\DevCache\clip"
& $py -m unittest discover -s tests -p "test_frame_index.py" -v
docker compose up -d --wait qdrant
& $py -m scripts.check_qdrant
& $py -m scripts.frames smoke
```

Stop on an error. Expect ten tests and the smoke test PASS line. The smoke
command encodes a fixed prompt and constructs controlled vectors from it.
It creates a uniquely named temporary collection and checks two videos,
batch replay, exact count, cosine ordering, payloads, filtering, pruning,
repeated deletion and isolation. It drops only its own collection in a
finally block. Abrupt termination can leave a vidintel_smoke_ collection.

### Index and search the existing fixture

Each CLI invocation loads CLIP once, using the existing cache. Initialization
measures a real encoded text vector. Image batches must match that width.
The Phase 8 service currently produces 512 components. Initialization accepts
one unnamed dense float32 cosine vector and refuses incompatible schemas.
It never recreates an existing collection. Use a new name on mismatch.
FastAPI startup performs no collection writes or model loading.

```powershell
$id = "2fe08329-a61d-4d7e-98b7-d7ca20c911a0"
& $py -m scripts.frames init
& $py -m scripts.frames index $id
& $py -m scripts.frames index $id
& $py -m scripts.frames search --video-id $id --limit 3
```

Use the UUID of a video with a complete local Phase 7 extraction. At the
prompt enter "a colorful television test pattern" without quotes. For global
search use `& $py -m scripts.frames search --limit 10`. The CLI embeds the
query and calls FrameIndex.search with one vector. Scores rank similarity.
They cannot guarantee action recognition. No HTTP search endpoint is added.

### Verify payloads and replay

Open http://127.0.0.1:6333/dashboard or run this read-only inspection.
For custom settings substitute the actual local endpoint and collection.

```powershell
$url = "http://127.0.0.1:6333/collections/vidintel_frames"
(Invoke-RestMethod $url).result.config.params.vectors
$filter = @{must = @(@{key = "video_id"; match = @{value = $id}})}
$body = @{filter = $filter; exact = $true} | ConvertTo-Json -Depth 8
(Invoke-RestMethod -Method Post -Uri "$url/points/count" -ContentType "application/json" -Body $body).result.count
$body = @{filter = $filter; limit = 10; with_payload = $true; with_vector = $false} | ConvertTo-Json -Depth 8
$page = Invoke-RestMethod -Method Post -Uri "$url/points/scroll" -ContentType "application/json" -Body $body
$page.result.points | ConvertTo-Json -Depth 6
```

For the five-second fixture expect an exact filtered count of three after
either run. Compare IDs before and after replay. Scroll order can vary.
Check video_id, model ViT-B/32, dimension 512 and these payload values.

| frame_number (source index) | timestamp_seconds | frame_path under STORAGE_DIR |
|---:|---:|---|
| 0 | 0 | thumbnails/&lt;uuid&gt;/frame_000000.jpg |
| 48 | 2 | thumbnails/&lt;uuid&gt;/frame_000001.jpg |
| 96 | 4 | thumbnails/&lt;uuid&gt;/frame_000002.jpg |

UUIDv5 uses the video UUID as namespace and source:<zero-based index> as
the name. The same source frame overwrites the same point across retries.
The indexer validates manifest order and generated filenames, embeds at most
CLIP_BATCH_SIZE thumbnails at once, waits for each write, then removes stale
IDs for that video. A failed job may expose a partial index. Rerun the full
index command after resolving the error. Avoid concurrent reindex and delete
for the same video. Keep the local extraction immutable during indexing.

### Optional deletion

Only when you intend to remove the selected video's vectors, verify the UUID
then run `& $py -m scripts.frames delete $id --confirm`. Repeat the filtered
count check and expect zero. Other videos, thumbnails, original media and SQL
rows are preserved. The index command restores vectors from the extraction.
The isolated smoke test already verifies deletion without changing your index.

## Video processing

After upload, send an empty POST to `/api/videos/{video_id}/process`.
The server runs synchronously in a FastAPI worker thread. Allow time for
the model, full decode and all writes. A client timeout can leave work running.
Check GET `/api/videos/{video_id}` before retrying. No job runs automatically.

- The processor takes one PostgreSQL session advisory lock across videos
  and API workers. A competing request receives 409. Run one local API worker
  to limit model copies. Use a direct PostgreSQL connection, without transaction
  pooling. The claim commits before media work, leaving no transaction open
  during inference. An unknown UUID returns 404. Completed videos return
  their existing metadata with 200 and skip all work.
- Queued, failed and abandoned processing rows enter `processing` with zero
  count and no error. The service checks the original path and byte size.
  FFprobe reads media metadata. FFmpeg samples at the interval stored at
  upload. Published previews from a previous run are reused after manifest
  and file checks, including UUID, interval, dimensions and duration. Treat
  local media as immutable. Same-size replacements cannot be ruled out.
- CLIP measures vector width and the API creates a missing collection or
  validates the existing schema. JPEGs and embeddings are handled in
  CLIP_BATCH_SIZE batches. Only sample metadata and IDs accumulate up to
  10,000 samples. Every payload uses the PostgreSQL UUID. The count represents
  the last fully committed result. It changes to the sample total together
  with `completed` after every upsert and stale-point prune is confirmed.
- GET exposes `failed` and a safe error_code after ordinary failures.
  For 422 check the original, FFmpeg tools and extraction limits. For
  `invalid_previews`, inspect and move aside only the affected UUID preview
  folder while idle. For 503 `clip_failed` check weights and GPU memory.
  For `frame_index_failed` check Qdrant readiness and collection schema.
  For 500 `processing_failed` check the runtime installation and service logs.
  Fix the cause and POST again. Never edit status manually.
- A hard stop can leave `processing`, a hidden thumbnails/.$UUID-* staging
  folder and partial searchable points. PostgreSQL releases the lock on
  disconnect. Once the old worker has stopped, retry the POST. Unpublished
  stages are ignored and can be removed manually while idle. Normal failures
  clean up staging files. A database outage can prevent recording a failure.
  After connection loss ensure the old worker has exited before retrying.
- PostgreSQL and Qdrant have no shared transaction. CLI searches can see
  partial points until recovery. Retries replay batches with the same
  video/source-frame UUIDs and prune only after all writes succeed. Keep
  CLI mutations separate from API processing. If completed vectors were
  externally deleted, restore them with the Phase 9 index command.

### Real video checkpoint on Windows

From the repository root in PowerShell, use the verified Phase 8 environment,
migrated PostgreSQL and local Qdrant. The opt-in test uses unique temporary
schemas and collections with cleanup and requires permission to create both.
It mocks CLIP. The server command below uses pretrained weights.

```powershell
Set-Location "D:\Projects\VidIntel-AI"
$py = ".\backend\.venv\Scripts\python.exe"
$env:CLIP_CACHE_DIR = "D:\DevCache\clip"
if (!(Test-Path "$env:CLIP_CACHE_DIR\ViT-B-32.pt")) { throw "Check cached weights" }
docker compose up -d --wait
if ($LASTEXITCODE) { throw "Check Docker" }
& $py -m unittest discover -s tests -p processing_api.py -v
if ($LASTEXITCODE) { throw "Processing tests failed" }
& $py -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

In a second PowerShell window use the default two-second interval and
vidintel_frames collection. This creates a persistent new upload and leaves
previous videos alone. Check the server's clip.loaded event for cuda:0.

```powershell
Set-Location "D:\Projects\VidIntel-AI"
$file = Join-Path $env:TEMP ("vidintel-" + [guid]::NewGuid() + ".mp4")
ffmpeg -v error -f lavfi -i "testsrc2=size=640x360:rate=24:duration=5" -c:v mpeg4 "$file"
if ($LASTEXITCODE) { throw "Fixture failed" }
$base = "http://127.0.0.1:8000/api/videos"
$upload = curl.exe -fsS -F "file=@$file;type=video/mp4" $base | ConvertFrom-Json
if ($LASTEXITCODE -or !$upload.id -or $upload.status -ne "queued") { throw "Upload failed" }
$id = $upload.id
$q = "http://127.0.0.1:6333/collections/vidintel_frames/points/scroll"
$filter = @{must=@(@{key="video_id"; match=@{value=$id}})}
$body = @{filter=$filter; limit=4; with_payload=$true; with_vector=$false} | ConvertTo-Json -Depth 8
foreach ($attempt in 1,2) {
    $result = Invoke-RestMethod -Method Post -Uri "$base/$id/process" -ErrorAction Stop
    $row = Invoke-RestMethod -Uri "$base/$id" -ErrorAction Stop
    foreach ($v in @($result,$row)) {
        if ($v.id -ne $id -or $v.status -ne "completed" -or $v.processed_frame_count -ne 3 -or $v.error_code) { throw "Unexpected video status" }
    }
    $page = Invoke-RestMethod -Method Post -Uri $q -ContentType "application/json" -Body $body -ErrorAction Stop
    $points = @($page.result.points | Sort-Object { $_.payload.timestamp_seconds })
    if ($points.Count -ne 3) { throw "Expected exactly three points" }
    for ($i=0; $i -lt 3; $i++) {
        $p = $points[$i].payload
        if ($p.video_id -ne $id -or $p.timestamp_seconds -ne (2*$i) -or $p.frame_number -ne (48*$i) -or $p.dimension -ne 512) { throw "Unexpected payload" }
    }
    if ($attempt -eq 1) { $ids = @($points.id) }
    elseif (Compare-Object $ids $points.id) { throw "Point IDs changed" }
    $row | Select-Object id,status,processed_frame_count,error_code
    $points.payload | Format-Table frame_number,timestamp_seconds,dimension
}
```

Expect the same three points twice. The generated video checks timing and
storage. CLIP similarity on individual images cannot establish action recognition.

## Semantic video search

Start the API as described under [Video processing](#video-processing).
Use a completed upload and the same CLIP configuration and Qdrant collection
used to process it. The interactive API reference is at
http://127.0.0.1:8000/docs. Keep this unauthenticated API on loopback.

### POST /api/search

Send JSON with a required string `query` (1–512 characters before trimming).
Whitespace collapses to single spaces. Blank queries, remaining nonprintable
characters, extra fields, invalid UUIDs and invalid limits return 422.
The model accepts up to 77 tokens including its two markers. Shorten the
query if tokenization exceeds that context. Queries are never truncated.

`limit` is an integer from 1 to 50, default 10. Omit `video_id` or send null
for all completed videos. Supply a UUID to restrict the Qdrant lookup.
The optional `sensitivity` selects an inclusive minimum cosine similarity
for each frame. Other values return HTTP 422.

| Mode | Default cutoff | Effect |
|---|---:|---|
| `broad` | 0.20 | Includes weaker matches |
| `balanced` (default) | 0.23 | Applies the configured baseline |
| `strict` | 0.26 | Excludes more weak matches |

Set `SEARCH_MIN_SCORE` in the backend environment (0 to 1) and restart
the API to change the baseline. Broad subtracts 0.03 and Strict adds 0.03,
clamped to [0, 1]. Existing vectors need no reindexing. Requests that omit
sensitivity now use Balanced. Filtering precedes display rounding.
An empty HTTP 200 response array `[]` means no eligible matches cleared
the cutoff. Sampling and model limitations can hide relevant moments.

### Temporal suppression

The optional backend setting `SEARCH_DUPLICATE_WINDOW_SECONDS` accepts finite,
nonnegative seconds. Try `1` in the local .env and restart the API. Set it to
`0` and restart to disable it. Existing videos need no reindexing.
At one second, matches exactly one second apart compete. Frames two seconds
apart on the default sampling grid generally remain visible. This rule can
hide a rapid cut or retain a repeated scene separated by a longer gap.

### Restoring the Phase 20 search defaults

For a one-off comparison, select Broad or Strict in the UI and then return
to Balanced. Strict can hide a useful result and still return a wrong one.
See the [real-world results](../evaluation/README.md#phase-20-real-world-retrieval).

If you changed backend settings, restore their previous values and restart
the API. The project defaults are `SEARCH_MIN_SCORE=0.23` and
`SEARCH_DUPLICATE_WINDOW_SECONDS=0`. Both apply to existing indexes.
To restore default sampling for future uploads, use `ADAPTIVE_SAMPLING=false`
and `FRAME_INTERVAL_SECONDS=2`. Existing uploads keep their saved interval.
No database migration, collection reset or re-embedding is needed.

### Manual search check

For a manual check, select a completed street video containing a yellow
car. Search for “yellow car”, then “a whale underwater”. Try all three
modes and verify the video filter stays selected. With the same query,
Strict should never add matches over Balanced. Check the browser network
panel for the selected mode and video UUID. An empty array should display
“No relevant moments found”. Results depend on the footage.

Example request for a single video

```json
{
  "query": "a bicycle on a street",
  "limit": 1,
  "video_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
}
```

Example 200 response with illustrative values

```json
[
  {
    "point_id": "f1fd77d7-9afd-512d-9987-83773a2f5998",
    "video_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    "frame_number": 48,
    "timestamp_seconds": 2.0,
    "thumbnail_url": "/api/videos/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/thumbnails/1",
    "playback_url": "/api/videos/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/stream#t=2",
    "score": 0.31,
    "original_filename": "street.mp4",
    "duration_ms": 5000,
    "width": 640,
    "height": 360
  }
]
```

Scores are cosine similarities in descending order. Higher values indicate
closer matches for this query. Even weak matches can rank first. CLIP compares
individual frames and cannot reliably establish motion or action.

The API uses normalized CLIP text embeddings and reads up to four times
the requested limit, capped at 100 Qdrant candidates. It checks completed
PostgreSQL rows, point identity, model, dimension and sampled frame metadata
against local manifests. Deleted, unfinished, incompatible and unavailable
matches are skipped. This can return fewer results than requested, including
an empty array even when lower-ranked candidates exist. There is no pagination.
An empty collection or unknown video returns 200 with `[]` when services are
ready. Missing or incompatible collections and service outages return 503.
Initialize a missing collection with `python -m scripts.frames init` or process
a video. Search never writes to the index.

### GET /api/videos/{video_id}/thumbnails/{sample}

Resolve the returned URL against the API origin. The final integer is the
zero-based preview number. The example refers to the second sample, source
frame 48. The server accepts no filename, verifies the completed row and
manifest, and checks the generated file under the local thumbnail folder.
Expect 200 image/jpeg, 404 for an unavailable preview or 422 for invalid
parameters. No static storage directory is mounted.

### Windows search checkpoint

With the API running, use a second PowerShell terminal. This selects the most
recent completed upload among the first 100 records. Replace the query with
a visual description appropriate to your video.

```powershell
$api = "http://127.0.0.1:8000"
$videos = Invoke-RestMethod "$api/api/videos?limit=100" -ErrorAction Stop
$video = $videos | Where-Object status -eq "completed" | Select-Object -First 1
if (!$video) { throw "Process a video first" }
$body = @{query="a colorful television test pattern"; limit=3; video_id=$video.id} | ConvertTo-Json
$hits = Invoke-RestMethod "$api/api/search" -Method Post -ContentType "application/json" -Body $body -ErrorAction Stop
if (!$hits -or $hits.Count -gt 3) { throw "Unexpected result count" }
$previous = [double]::PositiveInfinity
foreach ($hit in $hits) {
    if ($hit.video_id -ne $video.id -or $hit.score -gt $previous) { throw "Filter or ranking failed" }
    $previous = $hit.score
    if ($hit.thumbnail_url -notmatch "^/api/videos/$($video.id)/thumbnails/[0-9]+$") { throw "Unexpected URL" }
    $preview = Invoke-WebRequest -UseBasicParsing -Uri "$api$($hit.thumbnail_url)" -ErrorAction Stop
    if ($preview.Headers["Content-Type"] -ne "image/jpeg" -or !$preview.RawContentLength) { throw "Invalid preview" }
}
$hits | Format-Table frame_number,timestamp_seconds,score,thumbnail_url
```

For the five-second processing fixture expect frames 0, 48 and 96 at 0, 2
and 4 seconds in similarity order. Run the mocked tests with
`python -m unittest discover -s tests -p test_search.py -v`. The opt-in
`processing_api.py` suite also checks HTTP search against real Qdrant
and PostgreSQL with controlled encoder outputs.

## Media playback

Search returns two relative URLs for each match. Resolve them against the
API origin. The thumbnail URL identifies a zero-based sample. The
`playback_url` identifies the original video and supplies the matching
time in decimal seconds, for example `/api/videos/{uuid}/stream#t=2.5`.
The browser handles the fragment locally. A byte offset cannot be derived
directly from a time or a frame number.

### Browser integration

Use the returned URLs directly. For an HTML video element with native
controls, this example also seeks explicitly if the browser ignores the
fragment. Use the current result when the user selects a match.

```js
function openMatch(player, hit, apiOrigin) {
  player.pause()
  player.controls = true
  player.preload = "auto"
  player.poster = new URL(hit.thumbnail_url, apiOrigin).href
  player.onloadedmetadata = () => {
    const time = hit.timestamp_seconds
    if (Number.isFinite(time) && time >= 0 && time < player.duration) {
      player.currentTime = time
    }
  }
  player.src = new URL(hit.playback_url, apiOrigin).href
  player.load()
}
```

Callers building a stream URL from a video record should use
`/api/videos/${encodeURIComponent(video.id)}/stream` as the path in a
JavaScript template literal. Filenames never enter the route. Render the
original display name as plain text. A user gesture may be required to play.
Seeking is approximate and depends on container timestamps, keyframes and
browser decoding. Newly processed MP4s retain positive video start delays in
the saved timestamps. Older results can still open early on delayed tracks.
Keep existing manifests and Qdrant points together. Editing one independently
can cause search to reject mismatched frames.

### HTTP and storage rules

- GET and HEAD `/api/videos/{video_id}/stream` allow any registered upload,
  including queued videos. The original exists independently of indexing.
  Search and thumbnail access still require a completed video.
- The service looks up the UUID in PostgreSQL, verifies the generated
  storage path, MIME type and byte count, then releases the database
  session before streaming. Only original.mp4 and original.webm under the
  matching UUID folder qualify. No user-supplied path is accepted.
- Starlette serves video/mp4 or video/webm inline with Accept-Ranges set
  to bytes. Expect 200 for a full file, 206 and Content-Range for a
  satisfiable range, 416 for an out-of-bounds start and 400 for malformed
  range syntax. A stale If-Range validator requests the full file.
- Unknown, missing or inconsistent originals return 404. Invalid UUIDs
  return 422. A disallowed Origin returns 403. The frontend origin can
  send Range and If-Range and read Content-Range, Accept-Ranges and ETag.
- Originals, manifests and previews must be regular files with canonical
  paths and a single hard link. Keep storage private, immutable and writable
  only by the trusted application user. These checks assume no concurrent
  local replacement of files or directories. There is no authentication.
  Keep the server on loopback. Anyone with local access and a known UUID
  can request that video.
- The server streams original bytes without transcoding. H.264 with
  yuv420p in MP4 is a useful first choice. VP8 WebM also works in many
  browsers. Codec availability varies by browser, OS and audio format.
  The Phase 10 FFmpeg mpeg4 fixture uses MPEG-4 Part 2 and can fail in
  browsers even when the server returns 206. Use the fixture below.

### Windows browser checkpoint

Run the API with the cached CLIP model as in the Phase 10 guide. In a
second PowerShell window run the following from the project root. This
creates a fresh persistent upload. Use the default two-second interval.

```powershell
$base = "http://127.0.0.1:8000"
$file = Join-Path $env:TEMP ("playback-" + [guid]::NewGuid() + ".mp4")
ffmpeg -v error -f lavfi -i "testsrc2=size=640x360:rate=24:duration=5" -c:v libx264 -pix_fmt yuv420p -g 24 -movflags +faststart "$file"
if ($LASTEXITCODE) { throw "Fixture generation failed" }
$upload = curl.exe -fsS -F "file=@$file;type=video/mp4" "$base/api/videos" | ConvertFrom-Json
if ($LASTEXITCODE -or !$upload.id) { throw "Upload failed" }
$id = $upload.id
$row = Invoke-RestMethod -Method Post -Uri "$base/api/videos/$id/process" -TimeoutSec 900 -ErrorAction Stop
if ($row.status -ne "completed") { throw "Processing failed" }
$body = @{query="a colorful television test pattern"; limit=3; video_id=$id} | ConvertTo-Json
$hits = Invoke-RestMethod -Method Post -Uri "$base/api/search" -ContentType "application/json" -Body $body -ErrorAction Stop
$hit = $hits | Where-Object timestamp_seconds -eq 2 | Select-Object -First 1
if ($hit.playback_url -ne "/api/videos/$id/stream#t=2" -or $hit.thumbnail_url -ne "/api/videos/$id/thumbnails/1") { throw "Unexpected match" }
curl.exe -fsS -D - -o NUL -H "Range: bytes=0-31" "$base/api/videos/$id/stream"
if ($LASTEXITCODE) { throw "Range check failed" }
Start-Process "$base$($hit.thumbnail_url)"
Start-Process "$base$($hit.playback_url)"
```

Expect HTTP 206, a 32-byte response and a Content-Range beginning with
bytes 0-31/. Check the second thumbnail and the video near two seconds.
Press Play if paused, then drag the timeline forward and backward. Use
the browser console or network panel to distinguish a decoder failure
from a missing file. Run the focused HTTP tests with
`python -m unittest discover -s tests -p test_media.py -v`.

## Phase 18.2 · Local processing limits

These optional environment settings take effect on API restart. Existing
.env files can omit them. Existing completed records remain untouched.

| Setting | Default | Accepted integer range | Scope |
|---|---:|---:|---|
| MAX_VIDEO_SECONDS | 20000 | 1–604800 | Metadata at upload and processing, plus decoded timestamps |
| MAX_VIDEO_PIXELS | 33177600 | 1–33177600 | Width times height and FFmpeg decoder ceiling |
| MIN_FREE_DISK_MB | 256 | 1–1000000 | Free space reserve in decimal MB |
| PROCESSING_TIMEOUT_SECONDS | 900 | 1–86400 | Shared processing deadline |

The time default reuses the previous decode ceiling. The duration default
corresponds to 10,000 two-second intervals. The independent 10,000-sample
cap still applies at every interval. The pixel maximum preserves the existing
decoder ceiling. The disk reserve is an operational default, not a measured
optimum. The existing upload limit still applies independently.

- Metadata duration is rounded to milliseconds. Decoded frame timestamps
  must fall in the half-open interval from zero to the configured duration.
  HTTP 422 duration_limit or resolution_limit calls for a shorter or smaller
  file. A policy change can affect previously queued videos.
- The upload stream checks the temporary drive per chunk. Original storage
  must fit the file plus reserve before copying. Extraction checks its output
  drive before staging, on sampled frame events and before publication.
  HTTP 507 insufficient_disk_space means free space and retry. HTTP 503
  storage_unavailable means check access. Concurrent writes can still
  consume space between checks. This does not reserve space for Docker
  volumes or enforce OS-level disk, memory or GPU quotas.
- Upload inspection has its own 20-second timeout (503 probe_timeout).
  After the processing claim, one monotonic deadline covers probing,
  FFmpeg, MP4 count verification, preview validation, model preparation,
  encoding and vector writes. Each subprocess receives only remaining time,
  capped at 20 seconds for the initial probe. FFmpeg is killed on expiry.
  The budget is cooperative around library calls. In-flight CLIP, filesystem
  and database calls can finish after expiry. Lock acquisition, upload and
  final SQL bookkeeping are outside this budget. Separate CLI extraction
  and indexing invocations have independent budgets.
- HTTP 503 processing_timeout marks processing failed when PostgreSQL is
  available. Retry after correcting the cause. Staging is removed on normal
  exceptions. Published previews and partial points can survive for replay.
  Search filters unfinished records. Do not manually change status or
  delete source data. See [recovery](recovery.md) after abrupt shutdowns.

For verification run the standard unittest suite and processing_api.py
with the isolated fixtures described above. test_limits.py checks shared
time and disk boundaries. test_extraction.py checks decoder cleanup.
processing_api.py simulates expiry after encoding and verifies a successful
retry without extra points. Build the frontend before tests/ui_states.py.

## Phase 18.3 · Local API access

Keep Uvicorn bound to 127.0.0.1 and Vite on localhost. Host and Origin
checks complement the socket binding. They do not authenticate callers.
Local programs can omit Origin and supply their own Host header.

- Use localhost, 127.0.0.1 or [::1] with an optional decimal port
  (1–65535, no leading zeros). IPv6 requires a matching listener.
  Missing, repeated or unsupported Host values return 400 before routing.
- Set FRONTEND_ORIGIN to exactly one local HTTP or HTTPS origin. The
  default is http://localhost:5173. Other hostnames, including custom
  aliases, are unsupported. Restart the backend after changing settings.
- Requests without Origin remain available to command-line clients.
  Browser requests must use the configured frontend or the API's own
  origin. Null, repeated or mismatched origins return 403 on regular
  requests and 400 on CORS preflight. CORS permits GET, HEAD and POST
  from the configured frontend, including Range and If-Range headers.
- If Vite changes port, stop the conflicting process or align the setting.
  For external test or recovery scripts use
  `TestClient(app, base_url="http://127.0.0.1:8000")`. The default
  TestClient hostname is intentionally rejected.

Run `python -m unittest discover -s tests -p test_foundation.py -v` from
the repository root in the backend environment. With the stack running,
check readiness, open the configured frontend and verify library listing,
search, thumbnails and playback. No schema or media changes are required.

## Phase 18.4 · Configuration and log privacy

Keep credentials in a private local environment. Git ignores .env, .env.*
(except .env.example), names ending in .env and the .env~ editor backup.
Ignore rules do not protect already tracked files or old commits. Use
`git ls-files -ci --exclude-standard` to inspect filenames without printing
contents. If a credential was shared, rotate it at the service first.

Use a plain HTTP(S) origin for QDRANT_URL. The default
`http://127.0.0.1:6333` works unchanged. Credentials, non-root paths,
query strings and fragments are unsupported. Check custom configurations
before upgrading. Do not remove authentication from a protected deployment
to make it compatible. Keep this development stack on loopback.

Settings representations and Pydantic dumps omit the database password,
Qdrant URL, storage directory and CLIP cache path. Code needing those
values must access the settings attributes directly. Never publish full
configuration dumps, raw exception objects or rendered Compose settings.
Use `docker compose config --quiet` to check syntax.

Application JSON logs use a field list for each event. An unregistered
event produces unknown_event without extra fields. Register new events in
backend/app/observability.py and use controlled values for allowed fields.
The filter cannot scrub arbitrary text in an allowed field or control
third-party logs. Keep Uvicorn access logging disabled as shown above.

Run these checks from the repository root in the backend environment.
They use synthetic test values and require no live credentials.

```powershell
python -m unittest discover -s tests -p test_config.py -v
python -m unittest discover -s tests -p test_logging.py -v
python -m unittest discover -s tests -p test_structure.py -v
```

## Phase 18.5 · Media file verification

Keep the storage root on a local filesystem with stable file identifiers
and restrict write access to the trusted local account. Leave published
media unchanged while the application is running. The API checks canonical
paths, regular files and single links. It compares device, file ID, size
and modification time against the opened handle before streaming bytes.
A missing or replaced file at open time returns 404. HEAD remains a
metadata check. Original video URLs and byte ranges are unchanged.

Search and indexing use bounded reads for manifests (4,000,000 bytes)
and preview JPEGs (512,000 bytes). Indexing checks every preview size
before its first vector write. Unsafe previews are omitted from search
and unavailable at their thumbnail URLs. If valid media disappears from
results, run the read-only library checker and consult [recovery](recovery.md)
before changing files.

Streaming uses the FileResponse open hook in Starlette 1.11.2 from the
Windows lock. Path-based transfer offload is disabled for this response.
Run the media regression tests after dependency or filesystem changes.
A filesystem without reliable file IDs may reject otherwise valid files.
These checks cannot authenticate content replaced before inspection,
prevent concurrent in-place writes or replace operating system permissions.

From the repository root in the backend environment, run:

```powershell
python -m unittest discover -s tests -p test_media.py -v
python -m unittest discover -s tests -p test_search.py -v
python -m unittest discover -s tests -p test_frame_index.py -v
```


## Phase 18.6 · Container and dependency maintenance

Stop application writers and verify a recent backup before applying Compose
changes. Keep the same project name and volumes. Run the following from
the project root with the existing local images.

```powershell
docker compose config --quiet
docker compose up -d --pull never --wait --wait-timeout 90
docker compose ps
docker compose exec -T postgres pg_isready
(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:6333/readyz).StatusCode
```

Compose can recreate the containers. Both should become healthy. Compare
the library checker report with the pre-change report before resuming writes.
If startup fails, keep the volumes and investigate health status. Avoid
sharing rendered configuration or full container inspection output.

Qdrant readiness requires HTTP 200 from /readyz via Bash TCP redirection.
Retest Bash availability before changing the image. Both services set
no-new-privileges and rotate Docker JSON logs at 10 MB with three files
per container. This does not limit database or application storage.

Use npm audit in frontend to check registry advisories for the locked tree.
Review changes individually. This check excludes Python, CUDA and images.

## Phase 18.7 · Concurrent requests

Run one backend worker for the local library. Each application instance admits
one upload, one search and one processing request at a time. Different operations
can overlap. A second upload or search receives HTTP 429 with Retry-After set
to one second. Wait at least that long before retrying. A busy processor
returns HTTP 409. Check the library status before retrying processing.

The upload check precedes multipart parsing. Search admission follows JSON
decoding. A slow upload can occupy the upload slot until it finishes or the
server detects cancellation. These limits do not impose a time-based quota
or a network body limit. Only the PostgreSQL processing lock spans workers.
The existing model lock can still delay search during inference.
