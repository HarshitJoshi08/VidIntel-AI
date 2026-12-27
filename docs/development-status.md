# VidIntel AI development status

**27 December 2026 · Phase 6 accepted** · [Implementation commit](https://github.com/HarshitJoshi08/VidIntel-AI/commit/4248a28cb89bfec51a41d59db25cf499630838c1)

The Windows checkout and origin/main matched at `4248a28` after the push.
The working tree was clean. Git did not track .env or storage.
The Phase 6 checkpoint was a successful upload visible in the list and PostgreSQL.

## Verified behavior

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

## Known issues and open decisions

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
