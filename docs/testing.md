# Testing VidIntel AI on Windows

Use PowerShell from the repository root after [Windows setup](windows-install.md).
Run the blocks in order in one session for a full check. For a quick change,
start with the relevant group below. Stop on errors and keep reports private.

| What changed | Start here |
| --- | --- |
| API, validation or extraction | [Backend checks](#backend-checks) |
| Storage, uploads or processing | [Full regression](#full-regression) |
| Frontend or API responses | [Browser checks](#browser-checks) |
| Encoder, sampling or ranking | [CUDA and retrieval](#cuda-and-retrieval) |

The [Phase 18 results](development-status.md#phase-18-acceptance) describe
earlier runs. The PowerShell sequences below were checked against the source
but have not been run end to end as written. Counts are reference values.

## Backend checks

Use the project Python with the application dependencies installed. Keep
FFmpeg and FFprobe on PATH. Install the developer tools once per environment.

~~~powershell
$py = ".\backend\.venv\Scripts\python.exe"
function Assert-TestExit {
    if ($LASTEXITCODE -ne 0) { throw "Command failed with exit code $LASTEXITCODE" }
}
& $py -m pip install -r backend/requirements-dev.txt
Assert-TestExit
& $py -m pip check
Assert-TestExit
& $py -m ruff check backend/app backend/migrations scripts tests
Assert-TestExit
& $py -m ruff format --check backend/app backend/migrations scripts tests
Assert-TestExit
& $py -m unittest discover -s tests -p 'test*.py' -v
Assert-TestExit
~~~

For a quicker rerun, replace the pattern with a filename such as
`test_extraction.py`. The default pattern covers only the first row below.

## Full regression

Use initialized local databases with the migrations applied. Confirm the
intended settings and [backup](recovery.md) first. A second checkout can
share the same Compose volumes. Pause uploads and processing throughout.
Keep services on loopback. Leave existing credentials and volumes intact.

| Discovery pattern | Tests at 23a3a45 | Scope |
| --- | ---: | --- |
| test*.py | 148 | Default discovery, including local media fixtures |
| upload_api.py | 2 | Real media, temporary files and database rollback |
| persistence_videos.py | 3 | PostgreSQL persistence with rollback |
| integration_*.py | 3 | Read-only service checks |
| processing_api.py | 10 | Processing and recovery with temporary database resources |

The loop repeats the default group so the two library reports bracket all
five groups. The checker returns 0 for a consistent library, 1 for issues
and 2 for an incomplete check. The comparison covers the fields in its
report. It cannot verify a full restore.

~~~powershell
docker compose config --quiet
Assert-TestExit
docker compose up -d --wait
Assert-TestExit
docker compose ps
Assert-TestExit

function Get-LibraryReport {
    $raw = & $py -m scripts.check_library
    Assert-TestExit
    $report = ($raw -join "`n") | ConvertFrom-Json -ErrorAction Stop
    if ($report.ok -ne $true) { throw "Review library integrity before continuing" }
    $report | ConvertTo-Json -Depth 20 -Compress
}
$before = Get-LibraryReport
try {
    foreach ($pattern in 'test*.py','upload_api.py','persistence_videos.py','integration_*.py','processing_api.py') {
        Write-Host "Running $pattern"
        & $py -m unittest discover -s tests -p $pattern -v
        Assert-TestExit
    }
} finally {
    $after = Get-LibraryReport
    if ($after -cne $before) { throw "Library report changed. Review recovery.md" }
    Write-Host "Library reports match"
}
~~~

Check every group for failures, errors and skips. At `23a3a45`, Windows
passed 164 of 166 tests. Two link-escape checks in `test_media.py` and
`test_extraction.py` skipped because symlink creation required permission.
Linux passed all 166. Record any skips separately. If a run is interrupted,
consult [recovery](recovery.md) before removing any temporary resources.

## Browser checks

Use Node and npm from Windows setup. Stop the dev server before `npm ci`,
which replaces the frontend dependency directory. Build before testing.

~~~powershell
npm.cmd --prefix frontend ci
Assert-TestExit
npm.cmd --prefix frontend run lint
Assert-TestExit
npm.cmd --prefix frontend run build
Assert-TestExit
~~~

Create a separate browser environment once. Reuse its Python on later runs.

~~~powershell
$uiDir = Join-Path $env:LOCALAPPDATA 'VidIntel-UI-Tests'
py -3.11 -m venv $uiDir
Assert-TestExit
$ui = Join-Path $uiDir 'Scripts\python.exe'
& $ui -m pip install playwright==1.66.1
Assert-TestExit
& $ui -m playwright install chromium
Assert-TestExit
~~~

For managed Chromium, leave `CHROMIUM_PATH` unset. To use an existing
Chrome installation instead, skip the browser download and set
`$env:CHROMIUM_PATH` to the full path of its executable in this session.

~~~powershell
& $ui tests/ui_states.py -v
Assert-TestExit
~~~

The smoke test serves `frontend/dist` on loopback and intercepts API
responses. For a live check, follow [first searchable video](windows-install.md#first-searchable-video)
in a disposable installation. That workflow adds data to the library.

## CUDA and retrieval

To score the saved evaluation without loading the model, run
`& $py -m scripts.eval_metrics`. This smaller recorded set has five
positive queries. The live benchmark below uses nine.

For GPU checks use a CUDA installation with ViT-B/32, batch size 4 and
`CLIP_DEVICE=cuda:0`. Allow space for the model cache on first use.
Run each check in a separate Python process.

~~~powershell
& $py -m scripts.check_embeddings --expect-device cuda:0
Assert-TestExit
& $py -m scripts.check_gpu_recovery
Assert-TestExit
~~~

Expect normalized 512-dimensional embeddings. The recovery check injects
second-batch memory errors and retries real image and text inference.
It does not exhaust physical GPU memory.

For a fresh evaluation, keep both databases running and processing idle.
Use a folder containing the reference `outdoors.mp4` and `studio.mp4`.
The clips are external to the checkout. See [clip regeneration](../evaluation/README.md#clip-sources-and-regeneration)
if needed. Re-encoding can change hashes. Record those differences before
comparing results. A forced stop can leave a temporary schema or collection.

~~~powershell
$media = Read-Host 'Folder containing both evaluation clips'
$out = Join-Path $env:TEMP ("vidintel-" + [guid]::NewGuid() + ".json")
$before = Get-LibraryReport
try {
    & $py -m scripts.evaluate $media --interval 2 --batch 4 --require-cuda --output $out
    Assert-TestExit
    Write-Host "Results saved to $out"
} finally {
    if ((Get-LibraryReport) -cne $before) { throw "Library report changed" }
}
~~~

The reference run sampled six frames per clip at 0, 2, 4, 6, 8 and 10
seconds. Seven of nine positive queries found the expected result at
rank one. Neither negative query returned a match. Compare the individual
ranks as well as the totals. The median covers 33 timed requests and
varies with hardware and load. See [evaluation notes](../evaluation/README.md)
for the full matrix and scoring rules.

## GitHub Actions

The [CI workflow](../.github/workflows/ci.yml) runs on pushes to main,
pull requests targeting main and manual dispatch. Open **Actions → CI**
and select the run for your commit. Check all three Ubuntu jobs.

| Job | What to verify |
| --- | --- |
| backend | Python 3.11, CPU-only PyTorch, FFmpeg, Ruff and default discovery |
| integration | Compose readiness, migration to head, schema check and four separate service and API suites |
| frontend | Node 24, npm ci, Biome, TypeScript, Vite and the Playwright Chromium smoke test |

The [test runner](../.github/run_tests.py) fails on errors, failures,
skips and empty groups. Open the group named for the discovery pattern
to see individual results. A cancelled run may have been superseded by
a newer commit. Check the commit ID before reporting a pass.

The [CI requirements](../backend/requirements-ci.txt) target CPython 3.11
on Linux x86-64. They reuse the base lock, whose Windows-only entries
have platform markers. Keep the CLIP revision and CPU wheel versions in
sync with the Windows pins. Never install the Linux wheels in the Windows
environment. Both backend jobs install the CPU stack independently so
they can run in parallel. Model calls use test doubles. CUDA, checkpoint
downloads and live retrieval quality remain separate local checks.

The integration job uses loopback ports on a disposable hosted runner,
a separate Compose project and a generated password. The runner and its
volumes are discarded after the job. No repository secrets are required.
Avoid running the integration job against an existing personal library.
