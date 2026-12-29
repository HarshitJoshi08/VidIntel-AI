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
