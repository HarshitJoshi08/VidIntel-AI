# Local library backup and recovery

This cold backup is for the stock Windows Compose project (vidintel), default
storage folder, Linux containers and a dedicated local Docker engine. Use the
same image versions, platform and project source on restore. This is a full
physical copy, including database users and any other collections in these
volumes. Only restore your own trusted archives. Keep encrypted offline copies
on separate media. Save .env separately in a secret manager, along with the
commit, Docker image IDs, model revision and local settings. Never commit the
backup, reports, credentials or customer media. A Git tag protects code only.

## Inspect without changing application data

Stop the API and all writers including evaluation and CLI jobs. Leave both
databases up. From the repository root in PowerShell run

~~~powershell
$py = '.\backend\.venv\Scripts\python.exe'
& $py -m scripts.check_library
$LASTEXITCODE
~~~

The checker uses a read-only PostgreSQL transaction and Qdrant collection,
count and paginated payload reads. It hashes originals and checks paths,
sizes, completed manifests, listed preview files, collection schema, point
IDs and metadata. It reports unexpected top-level storage entries and
unmatched point counts. A queued upload without previews or points is normal.
Interrupted and failed jobs need review. An unused collection may be absent.
Compare IDs, totals and hashes with a trusted previous report. A clean empty
library by itself cannot prove that you selected the correct databases.

- 0 means the inspected relationships agree.
- 1 means review the issues. Preserve the originals and investigate before
  considering this a verified backup. See setup.md for existing retry and
  reindex instructions. Do not delete anything automatically.
- 2 means the check was incomplete. Verify settings, connectivity, migrations
  and read permissions. Unexpected CLI failures also invalidate the report.

There is no shared snapshot across the three stores. Run while idle. Large
libraries require a full sequential read of originals. The checker does not
decode all media, compare embedding values or attest file authenticity.
Keep separate media hashes and test search and playback after restoration.

## Make a cold copy

Use a dedicated PowerShell session. Set $vault to a fresh private folder on
an encrypted backup drive accessible to Docker Desktop. Verify capacity for
both volumes and storage, including Qdrant preallocated files. Use a path
without commas. The example assumes E: is that drive. Confirm the actual
source mounts with Docker Desktop before stopping services. If your project
name, storage location or volume names differ, adapt them first.

~~~powershell
$ErrorActionPreference = 'Stop'
$vault = 'E:\VidIntel-' + (Get-Date -Format yyyyMMdd-HHmmss)
$py = '.\backend\.venv\Scripts\python.exe'
function Invoke-CheckedDocker {
    docker @args
    if ($LASTEXITCODE -ne 0) { throw 'Docker operation failed' }
}
function Save-LibraryReport($target) {
    $lines = & $py -m scripts.check_library
    $lines | Set-Content -Encoding UTF8 -LiteralPath $target
    if ($LASTEXITCODE -ne 0) { throw 'Review the library report' }
}
New-Item -ItemType Directory -Path $vault | Out-Null
$store = (Resolve-Path .\storage).Path
$actual = & $py -c "from backend.app.config import load_settings; print(load_settings().storage_dir)"
if ($LASTEXITCODE -ne 0 -or $actual -ne $store) { throw 'Check STORAGE_DIR' }
Save-LibraryReport "$vault\before.json"
$vols = @('pgdata','vectors')
foreach ($v in $vols) { Invoke-CheckedDocker volume inspect "vidintel_$v" --format '{{.Name}}' }
Invoke-CheckedDocker compose -p vidintel stop -t 60 postgres qdrant
foreach ($v in $vols) {
    $active = Invoke-CheckedDocker ps -q --filter "volume=vidintel_$v"
    if ($active) { throw 'Volume still in use' }
    Invoke-CheckedDocker run --rm --network none --mount "type=volume,src=vidintel_$v,dst=/source,readonly" --mount "type=bind,src=$vault,dst=/backup" --entrypoint tar postgres:17.12 -C /source -cf "/backup/$v.tar" .
}
tar.exe -C $store -cf "$vault\storage.tar" .
if ($LASTEXITCODE -ne 0) { throw 'Media archive failed' }
$manifest = "$vault\checksums.csv"
if (Test-Path $manifest) { throw 'Manifest already exists' }
$entries = @(foreach ($name in @('before.json','pgdata.tar','vectors.tar','storage.tar')) {
    $hash = Get-FileHash -LiteralPath (Join-Path $vault $name) -Algorithm SHA256 -ErrorAction Stop
    [pscustomobject]@{File=$name; Hash=$hash.Hash}
})
$entries | Export-Csv -LiteralPath $manifest -NoTypeInformation -NoClobber -ErrorAction Stop
~~~

Keep a trusted copy of checksums.csv separately. If a command fails, label
the copy incomplete. Restart only the original services with
`docker compose -p vidintel start postgres qdrant` when appropriate. Never
remove the source volumes. For a same-machine drill leave the original
services stopped until the drill ends because Qdrant uses port 6333.

## Restore into a fresh project

Use the same shell and functions above. For a later restore set $vault to
the existing backup folder and $vols to @('pgdata','vectors'). Use a trusted
copy of the checksum list. Verify both default ports are free and the original
services remain stopped. Restore into new volumes only. Keep the same .env
credentials and local endpoints. Do not run migrations or start workers.

~~~powershell
$checks = @(Import-Csv "$vault\checksums.csv")
foreach ($file in @('before.json','storage.tar','pgdata.tar','vectors.tar')) {
    $row = @($checks | Where-Object { $_.File -eq $file })
    if ($row.Count -ne 1 -or (Get-FileHash "$vault\$file").Hash -ne $row[0].Hash) {
        throw "Archive verification failed for $file"
    }
}
$project = 'restore' + [guid]::NewGuid().ToString('N')
$work = Join-Path $env:LOCALAPPDATA $project
New-Item -ItemType Directory -Path "$work\storage" | Out-Null
$env:STORAGE_DIR = "$work\storage"
tar.exe -C $env:STORAGE_DIR -xf "$vault\storage.tar"
if ($LASTEXITCODE -ne 0) { throw 'Storage restore failed' }
foreach ($v in $vols) {
    $target = "${project}_$v"
    if ((Invoke-CheckedDocker volume ls -q) -contains $target) { throw 'Target exists' }
    Invoke-CheckedDocker volume create $target
    Invoke-CheckedDocker run --rm --network none --mount "type=volume,src=$target,dst=/target,volume-nocopy" --mount "type=bind,src=$vault,dst=/backup,readonly" --entrypoint tar postgres:17.12 -C /target -xpf "/backup/$v.tar"
}
Invoke-CheckedDocker compose -p $project up -d --wait postgres qdrant
Invoke-CheckedDocker compose -p $project ps
Save-LibraryReport "$work\after.json"
if (Compare-Object (Get-Content "$vault\before.json") (Get-Content "$work\after.json")) {
    throw 'Source and restored library differ'
}
$project
$work
~~~

Compose can warn that the two volumes were created outside Compose. Confirm
the names belong to the new project. Check restored mounts and report totals.
From this same shell start the loopback API using the setup.md command.
Use the existing UI to repeat a known filtered query. For the Phase 17
outdoors fixture use Balanced and “a photographer using a camera on a tripod”.
Check the matching UUID, 6 s thumbnail, original playback and hash. Record
the observation and compare with the source. Keep writers idle.

Stop the drill API with Ctrl+C. Run `docker compose -p $project stop` before
closing this dedicated shell. In a fresh shell from the project root run
`docker compose -p vidintel start postgres qdrant` and repeat the read-only
check against the original. Keep the isolated copies private until results
are accepted. This procedure never replaces the original volumes.

## Phase 18.8 · Interrupted indexing

If processing stops unexpectedly, pause new uploads and check service
readiness. Confirm the original is intact and review the library report.
A processing status alone cannot distinguish an active worker from a lost
one. If a worker may still be active, wait for it to finish. When the services
are healthy and no worker remains, retry processing the same video ID.
A busy processor returns 409. Avoid uploading a duplicate or deleting points
by hand. After completion check the reported frame count, per-video points,
original hash and a known search. If discrepancies persist, stop writes and
retain the report and backup for investigation.

### Reproduce the recovery checks

With the backend environment active, FFmpeg installed, the local services
ready and the processor idle, run from the project root:

```powershell
python -m unittest discover -s tests -p processing_api.py -v
```

Each test uses a synthetic clip, temporary storage, a unique PostgreSQL
schema and a dedicated Qdrant collection. The database advisory lock is
shared with the local application. One test starts a separate Python worker
that exits deliberately after writing two points. The parent verifies
recovery through the API. Other tests simulate a lost acknowledgement after
a real Qdrant write and a SQLAlchemy failure before flushing completion.
The encoder is a test double. The tests leave both database services running.

These failures occur after preview publication. A hard exit during decoding
can bypass normal cleanup. Preserve unexpected staging directories for
inspection. The tests do not establish recovery from disk damage, a database
server crash or an actual CUDA outage.

### Interrupted preview publication

Retrying extraction for the same video checks for abandoned previews
before creating a new stage. After FFmpeg exits, the worker holds an
exclusive lock on a marker while validating and writing the manifest.
On a hard exit the OS releases the lock. Retry removes only recognized
preview files in a matching, marked stage with an available lock.
The marker is cleared before publication. Published UUID directories
and original videos are outside the cleanup scope.

Use a trusted local filesystem with working file locks. Keep other
writers out of the storage tree. Path checks cannot protect against
a hostile local process replacing directories during cleanup.

Stages left during decoding, before marking, during publication or
by older versions may lack a usable marker. Busy stages, links,
unexpected entries and failed cleanup can also require manual review.
There is no scheduled sweep. If the library checker still reports
`thumbnails_unregistered_entries`, follow these steps.

1. Stop all writers, including command-line extractors, and retain the
   library report. Check the video ID and confirm a current backup.
2. Inspect the exact candidate. A matching name alone does not establish
   ownership. Leave links, reparse points and uncertain entries untouched.
3. For a confirmed abandoned stage, move only that directory to a private,
   unique location outside application storage on the same drive. Preserve
   the original path. Never overwrite another directory or move the published
   UUID folder. Retain the quarantined copy until recovery is verified.
4. If processing is incomplete, restart the local API and retry the same
   video. Check the library again and verify playback and search.

The temporary fixture in `test_exit_before_publication` exits during
JPEG validation. It checks that a retry removes the abandoned directory,
rebuilds the previews and preserves the original bytes.

### GPU memory failures

If CLIP reports insufficient CUDA memory, stop other GPU workloads and retry
the same video. For repeated failures, lower CLIP_BATCH_SIZE to 1 and restart
the backend. If CUDA cache cleanup itself fails, restart before retrying.
Check the video status and the library report after recovery.

Run `python -m scripts.check_gpu_recovery` in a separate process with CUDA
enabled. The check uses a synthetic image and text. For each input type it
runs a reference inference, injects a PyTorch out-of-memory exception before
the second batch and compares the retry with the reference. The warning is
expected. The check uses real inference without attempting to exhaust VRAM.
It does not exercise a GPU reset, driver failure or physical memory exhaustion.
