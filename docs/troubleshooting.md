# Troubleshooting VidIntel AI on Windows

Run PowerShell from the repository root. Start with the symptom you see.
The commands below were checked against the repository. This exact sequence
has not been run on Windows.

| Symptom | Start here |
| --- | --- |
| Previously uploaded videos are missing | [Locate the library](#locate-the-library) |
| Connection refused, blank library or readiness failure | [Check services](#check-services) |
| Upload rejected or processing stuck | [Check the video](#check-the-video) |
| CLIP fails to load or runs out of memory | [Check inference](#check-inference) |
| Search returns nothing or playback fails | [Check results](#check-results) |
| Browser blocks requests or tests fail to launch | [Check the browser](#check-the-browser) |

## Locate the library

Pause uploads and processing. If a library appears empty, avoid initializing
a new one, changing credentials, deleting containers or pruning volumes.
A Git checkout restores source files only.

~~~powershell
$py = '.\backend\.venv\Scripts\python.exe'
Test-Path -LiteralPath $py
Test-Path -LiteralPath '.env'
docker context show
docker volume ls
docker compose ps -a
~~~

If either path is missing, check the checkout and [installation guide](windows-install.md)
before proceeding. Docker Hub sign-in enables registry services such as
Scout. Signing in alone does not delete local videos. Check the active
Docker engine and context if the expected volumes disappear.

| Data | Where to look |
| --- | --- |
| Video records and status | PostgreSQL, normally the volume `vidintel_pgdata` |
| Search vectors | Qdrant, normally the volume `vidintel_vectors` |
| Originals and previews | The configured `STORAGE_DIR` on the host |

The Compose project is named `vidintel`. Two checkouts can share database
volumes while using different host storage. Compare the local settings
privately with the last working installation. An empty top-level file
listing can miss originals stored in video-specific subdirectories.

With both databases running, stop the API and other writers, including
evaluation jobs. Run the read-only check in the same terminal.

~~~powershell
$raw = & $py -m scripts.check_library
$code = $LASTEXITCODE
if ($code -in 0,1) {
    $report = ($raw -join "`n") | ConvertFrom-Json -ErrorAction Stop
    $report | Select-Object ok,video_count,point_count,collection_present
}
Write-Host "Library checker exit code $code"
~~~

- **0** means the inspected data agrees. Compare counts, IDs and hashes
  privately with a trusted report. An empty library can also pass.
- **1** means inconsistencies were found. Inspect `$report.issues` and
  per-video issues locally. Preserve the originals.
- **2** means the inspection was incomplete. Check services, permissions
  and migrations. Treat other unexpected failures as inconclusive.

If data differs, follow [backup and recovery](recovery.md). Restore into
an isolated project first. Otherwise resume [daily startup](windows-install.md#daily-startup).

## Check services

If Docker cannot reach its engine, start Docker Desktop in Linux container
mode and check the context. Confirm the intended project and volumes before
starting services. With the backend running, check each layer separately.

~~~powershell
$py = '.\backend\.venv\Scripts\python.exe'
$base = 'http://127.0.0.1:8000'
docker compose config --quiet
docker compose ps -a
curl.exe -i "$base/api/health"
curl.exe -i "$base/api/v1/ready"
~~~

| Observation | What to do |
| --- | --- |
| Configuration check fails | Verify required local settings against `.env.example`. Keep expanded Compose output private. |
| API connection refused | Follow daily startup. Check whether another process occupies port 8000. Keep the API bound to loopback. |
| Health is 200, readiness is 503 | Read the two dependency flags. Health checks only the API process. |
| `postgres` is false | Check the service, port 5432 and credentials used when the volume was initialized. Editing `.env` alone cannot reset an existing database password. |
| `qdrant` is false | Check the service and `QDRANT_URL` on port 6333. Verify `QDRANT_COLLECTION` separately if search is empty. |
| Both are true but tables are missing | Check the selected database and migration revision before applying any migration. |

Run these diagnostics individually. A successful connection does not
verify the schema, collection contents or GPU.

~~~powershell
& $py -m scripts.check_postgres
& $py -m scripts.check_qdrant
& $py -m alembic current
~~~

The documented revision is `0002_videos`. For an existing library, verify
a backup before migration. See [database setup](windows-install.md#6-initialize-the-databases).

## Check the video

Check the binaries in the terminal used to start the API. If you changed
PATH, open a new terminal and restart the backend.

~~~powershell
ffmpeg -version
ffprobe -version
~~~

| Response or symptom | Next action |
| --- | --- |
| 400 or 415 on upload | Send one multipart field named `file`. Match MP4 with `video/mp4` or WebM with `video/webm`. Renaming a file cannot convert its contents. |
| 413 | Check the file size against the configured limit, normally 500 MB. |
| 422 on upload | Check for a truncated stream, invalid metadata, `duration_limit` or `resolution_limit`. Try a known-good generated sample in a disposable library. |
| 507 | Check free space on the storage drive. Allow for incoming data and the configured reserve, normally 256 MB. |
| 429 | Wait for the other upload or search. Honor the Retry-After header. |
| 409 during processing | Let the active processor finish. Check video status before submitting another request. |
| 503 with `processing_timeout` | Check machine load and input duration. Inspect status and retry the same video once the cause is resolved. |

A successful upload leaves the video queued. Use the [processing request](api.md#upload-and-process-a-video)
to index it. After a connection drops, check the library before uploading
again. A client timeout alone cannot tell you whether the server finished.
For abandoned previews, follow [interrupted publication](recovery.md#interrupted-preview-publication).
Leave unknown directories and active jobs alone.

## Check inference

Run these checks with the same Python interpreter and settings as the API.
The embedding test may download model weights on first use.

~~~powershell
$py = '.\backend\.venv\Scripts\python.exe'
& $py -m pip check
nvidia-smi
& $py -c "import torch; print(torch.__version__, torch.version.cuda, torch.cuda.is_available())"
& $py -m scripts.check_embeddings --expect-device cuda:0
~~~

- If the driver sees the GPU but PyTorch reports false, check the selected
  environment and [Windows dependency pins](windows-install.md#4-install-dependencies).
  Avoid upgrading individual packages blindly. The pinned PyTorch build
  requires setuptools below 82.
- If the model downloads repeatedly, compare the account and `CLIP_CACHE_DIR`
  across terminals. For a checksum failure, preserve the suspect file and
  verify the model in a fresh, writable cache using [model setup](windows-install.md#5-verify-the-model).
- For CUDA memory errors, close competing GPU workloads. If necessary,
  lower `CLIP_BATCH_SIZE` to 1 and restart the API. See [GPU recovery](recovery.md#gpu-memory-failures).
- For intentional CPU use, set `CLIP_DEVICE=cpu`, restart the API and run
  `& $py -m scripts.check_embeddings --expect-device cpu`. Skip GPU-only checks.

## Check results

**Search returns 200 with an empty array.** Confirm the video is completed,
remove any video filter and try a short description of a visible object.
Try broad sensitivity. A brief event can fall between sampled frames.
Frame search cannot reliably answer questions about spoken dialogue.
If previously successful queries all fail, [check the library](#locate-the-library).

**Thumbnails work but playback fails.** Open DevTools before opening the
video. In Network, select All, clear filters and enable Disable cache.
Open the video again and seek. A full response can be 200 and a byte range
can be 206. If no request appears, use the [direct media checks](api.md#preview-and-play)
with a search hit. A 404 warrants checking the registered original. If
the bytes arrive but playback fails, check browser support for the codec.

## Check the browser

- If PowerShell succeeds but the browser reports a blocked origin, compare
  the address bar with `FRONTEND_ORIGIN`. The default is `http://localhost:5173`.
  An origin using 127.0.0.1 is different. Check `VITE_API_BASE_URL` against
  the API base and restart the affected processes. Keep host checks enabled.
- A 404 for `favicon.ico` concerns the tab icon. Check the actual API requests
  separately. A 101 for the Vite development WebSocket is expected.
- If Playwright reports a missing executable, use the browser test environment
  to install Chromium or point `CHROMIUM_PATH` at an installed Chrome executable.
  Build the frontend first. See [browser checks](testing.md#browser-checks).
- If PowerShell prints a count of one for a list with several rows, assign
  the result of Invoke-RestMethod directly to a variable and then count
  the items with `@($page).Count`. This counts the current page only.

When asking for help, share the failing step, status, sanitized error code
and request ID if available. Omit credentials, private filenames, full paths,
raw library reports and browser exports.
