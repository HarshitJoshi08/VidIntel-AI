# From a fresh Windows 11 checkout to a searchable video

Use this guide for a new local library on Windows 11 x64. For an installed
checkout, skip to [daily startup](#daily-startup). Keep the application
on loopback. Anyone with access to this local API can use it.

The commands below were checked against the project files at `0a65725`.
The complete sequence still needs a clean Windows run. Run one block at
a time in PowerShell. Stop if a command fails. Keep the same terminal
through installation so the interpreter variable stays available.

## 1. Prepare Windows

Install Git, 64-bit CPython 3.11 with the Python launcher, Node.js with
npm, and FFmpeg with FFprobe on PATH. See the [WinGet commands](setup.md#2-install-prerequisites).
The tested combination used Python 3.11.9 and Node 24.21.0. The frontend
requires Node 22.12.0 or newer. The pinned GPU wheels target CPython
3.11 on 64-bit Windows.

Follow [WSL 2 and Docker Desktop setup](setup.md#3-configure-wsl-2-and-docker-desktop).
Enable hardware virtualization, restart Windows if prompted and start
Docker Desktop with Linux containers. Run the API on Windows. Only the
two database services depend on Docker.

For GPU inference, install an NVIDIA driver compatible with CUDA 12.8.
The reference laptop has an RTX 3050 with 6 GB of VRAM. This is a tested
configuration, not a measured minimum. Allow room for Docker images,
PyTorch wheels, the model cache, originals and previews. The default
256 MB disk reserve is a processing guard, not an installation estimate.

Open a new PowerShell window and check the tools.

```powershell
git --version
py -3.11 -c "import platform,sys; print(sys.version,platform.machine()); assert sys.maxsize > 2**32"
node --version
npm.cmd --version
ffmpeg -version
ffprobe -version
wsl --status
docker compose version
docker info --format '{{.OSType}}'
```

Expect `linux` from Docker. For the GPU path also run `nvidia-smi`.
A driver report alone does not verify PyTorch inference.

## 2. Clone and check for an existing library

From a writable parent folder, run the following once.

```powershell
git clone https://github.com/HarshitJoshi08/VidIntel-AI.git
if ($LASTEXITCODE -ne 0) { throw "Clone failed" }
Set-Location .\VidIntel-AI
git rev-parse HEAD
git status --short --branch
```

Record the commit for future comparisons. All remaining commands assume
the repository root. [Compose](../docker-compose.yml) sets the project
name to `vidintel`. A second checkout on the same Docker engine can see
the same database volumes even when its local media directory is empty.

```powershell
$volumes = docker volume ls --format '{{.Name}}'
if ($LASTEXITCODE -ne 0) { throw "Check Docker Desktop" }
if ($volumes -match '^vidintel_(pgdata|vectors)$') {
    throw "Existing library volumes found. Review recovery.md before continuing."
}
if (Test-Path .env) { throw "Existing configuration found" }
git check-ignore --quiet .env
if ($LASTEXITCODE -ne 0) { throw "Check .gitignore before creating .env" }
```

If volumes already exist, return to the original checkout with its
matching configuration and storage, or use a separate Docker engine
for a clean installation. Follow the [recovery guide](recovery.md) if
the original checkout is unavailable. Never remove volumes to bypass
this check. Changing a password in a new file will not reset PostgreSQL.

## 3. Create local settings

Use the [template](../.env.example) once. This generates a random password
without printing it and refuses to overwrite an existing file.

```powershell
py -3.11 -c "from pathlib import Path; import secrets; s=Path('.env.example').read_text(encoding='utf-8-sig'); assert s.splitlines().count('POSTGRES_PASSWORD=')==1; Path('.env').open('x',encoding='utf-8').write(s.replace('POSTGRES_PASSWORD=', 'POSTGRES_PASSWORD='+secrets.token_hex(32)))"
if ($LASTEXITCODE -ne 0) { throw "Configuration creation failed" }
docker compose config --quiet
if ($LASTEXITCODE -ne 0) { throw "Invalid Compose configuration" }
```

Keep the defaults together. Shell environment variables can override
file settings. Use a clean terminal if another project sets these names.

| Setting | Purpose |
|---|---|
| `POSTGRES_USER`, `POSTGRES_DB`, `POSTGRES_PASSWORD` | Initial database identity and private credential |
| `POSTGRES_HOST`, `POSTGRES_PORT`, `QDRANT_URL` | Loopback database endpoints on ports 5432 and 6333 |
| `QDRANT_COLLECTION`, `STORAGE_DIR` | Frame index and local media root |
| `FRONTEND_ORIGIN` | Browser origin, normally `http://localhost:5173` |
| `CLIP_DEVICE`, `CLIP_BATCH_SIZE` | Default GPU device `cuda:0` and batch of four |
| `CLIP_CACHE_DIR` | Optional absolute cache path shared by API and model checks |

Keep credentials, personal videos, caches and backups out of Git.
Avoid sharing expanded Compose configuration because it can include secrets.

## 4. Install dependencies

```powershell
py -3.11 -m venv backend\.venv
if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed" }
$py = ".\backend\.venv\Scripts\python.exe"
& $py -m pip install --only-binary=:all: --no-deps --require-hashes -r backend/windows-tools.lock
if ($LASTEXITCODE -ne 0) { throw "Packaging tools failed" }
& $py -m pip install --only-binary=:all: -r backend/windows-base.lock
if ($LASTEXITCODE -ne 0) { throw "Backend installation failed" }
& $py -m pip install --only-binary=:all: -r backend/requirements-gpu.txt -c backend/windows-gpu.lock
if ($LASTEXITCODE -ne 0) { throw "PyTorch installation failed" }
& $py -m pip install --no-cache-dir --no-build-isolation -r backend/requirements-clip.txt
if ($LASTEXITCODE -ne 0) { throw "CLIP installation failed" }
& $py -m pip check
if ($LASTEXITCODE -ne 0) { throw "Dependency mismatch" }
npm.cmd --prefix frontend ci
if ($LASTEXITCODE -ne 0) { throw "Frontend installation failed" }
```

No virtual environment activation or execution policy change is needed.
Keep the pinned packaging tools. This PyTorch build requires setuptools
below 82. Review [open advisories](development-status.md#phase-189-review)
before changing the dependency set.

## 5. Verify the model

The first run can download about 338 MiB to the user's default
`~/.cache/clip` directory. Use trusted weights. For a custom location,
see [the cache instructions](setup.md#10-install-openai-clip).

```powershell
& $py -m scripts.check_embeddings --expect-device cuda:0
```

Look for normalized 512-dimensional image and text embeddings and a
PASS on the selected device. The separate `scripts/check_gpu.py` and
`scripts/smoke_test_clip.py` checks require an RTX 3050 by name.

For an intentional CPU check with the installed wheels, set
`CLIP_DEVICE=cpu` in the local `.env` and run
`& $py -m scripts.check_embeddings --expect-device cpu`. This changes
inference selection only. A CPU-only wheel installation is outside
this Windows recipe.

## 6. Initialize the databases

Only continue on the fresh volumes from step 2. For an existing database
use the [migration checks](setup.md#postgresql-migration-history) instead.

```powershell
docker compose up -d --wait
if ($LASTEXITCODE -ne 0) { throw "Database startup failed" }
docker compose ps
& $py -m scripts.check_postgres
if ($LASTEXITCODE -ne 0) { throw "PostgreSQL unavailable" }
& $py -m scripts.check_qdrant
if ($LASTEXITCODE -ne 0) { throw "Qdrant unavailable" }
& $py -m alembic current
```

Expect healthy containers and no applied revision on a new database.
Stop for an unexpected existing revision. The API does not migrate
the schema automatically.

```powershell
& $py -m alembic upgrade 0002_videos
if ($LASTEXITCODE -ne 0) { throw "Migration failed" }
& $py -m alembic current
& $py -m alembic check
if ($LASTEXITCODE -ne 0) { throw "Review schema differences" }
```

Expect `0002_videos (head)` at the documented revision. The first
successful processing run initializes the frame collection if needed.

## Daily startup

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

## First searchable video

Use a short MP4 or WebM you have permission to process, or create a
six-second test pattern in a third terminal with an FFmpeg build that
includes libx264. The command refuses to overwrite an existing file.

```powershell
$sample = Join-Path $env:TEMP "vidintel-color-bars.mp4"
ffmpeg -n -v error -f lavfi -i "smptebars=size=480x320:rate=24" -t 6 -c:v libx264 -pix_fmt yuv420p $sample
if ($LASTEXITCODE -ne 0) { throw "Check the output path and encoder" }
Write-Host $sample
```

1. Upload the file. Confirm the new video is queued.
2. Select **Process** and wait for **completed**. The generated clip
   should produce three samples with the default two-second interval.
3. Filter to the video and search for **television color bars**.
   Try **Broad** if Balanced returns nothing. A particular CLIP rank
   or match is not guaranteed. Use the [evaluation protocol](../evaluation/README.md)
   for measured retrieval checks.
4. Select a match to open the original video near the sample time.
   For a video with changing scenes, check that the selected scene plays.
5. With writes idle, run `& .\backend\.venv\Scripts\python.exe -m scripts.check_library`
   from the root. Expect a clean report. The upload persists in this library.

## If setup stops

| Symptom | First check |
|---|---|
| Docker cannot connect | Start Docker Desktop and confirm Linux container mode. |
| Database login fails | Check for older volumes or shell overrides. Preserve the existing password and volumes. |
| No compatible GPU wheel | Verify Windows x64 and CPython 3.11. Check the driver and interpreter before changing pins. |
| Model downloads again | Compare the cache path in the API and test terminals. |
| Frontend cannot start | Check port 5173 and the configured origin. Do not expose the server on all interfaces. |
| Service is ready but search is empty | Check processing status, the selected video, threshold and model check. Readiness only probes databases. |

See [troubleshooting](setup.md#12-troubleshooting) and
[recovery](recovery.md) before attempting repairs.
