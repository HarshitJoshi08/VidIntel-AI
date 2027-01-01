# Phase 17 · Video retrieval evaluation

## Question and test design

Can a user find a judged scene within five or ten ranked frames? Compare 1 s
and 2 s sampling at CLIP batch sizes 1 and 4. Keep ViT-B/32, cosine distance,
Balanced (0.23), limit 10 and the same two videos fixed. Search both clips
together. There are 24 or 12 indexed frames, so both cutoffs are meaningful.
These clips exercise visual retrieval and short scenes. They do not measure
motion understanding or performance at library scale.

The supplied MP4s are 12 s, 480×320, 24 fps H.264 slideshows. A reviewer
inspected one frame per second in the decoded clips and assigned the
timestamps before any new model ranking. Each image occupies a full second.

| Clip | Scenes in seconds, end excluded |
|---|---|
| outdoors | bricks [0,3), rocket [3,4), grass [4,6), photographer [6,8), gravel [8,12) |
| studio | coffee [0,2), horse [2,5), cat [5,6), astronaut [6,9), coffee [9,12) |

Each row of queries.json contains natural-language query text, the target
video basename without extension and all relevant sample times in seconds.
Use one target video per positive query. Use null and [] for an absent
concept. Keep distractors in the search pool. To extend this set, choose
clips with distinct names, review them without viewing scores, label every
relevant grid position and freeze the query set before comparing runs.
Include each clip in at least one positive row. Version changes separately.

Hit@K is the fraction of positive queries with at least one correct video
and timestamp within ±0.05 s in the first K results. The denominator includes
empty responses and scenes lost to sampling. Duplicates occupy ranks but give
no extra credit. Divide hits@5 and hits@10 by positive_queries. Report absent
queries with any returned frame separately. sampled_queries counts positives
with at least one eligible frame before retrieval. Never treat this ceiling
as a measured hit rate. The runner aborts on HTTP errors.

## Evidence recorded so far

### Previously recorded Windows CLIP rankings

Run `python -m scripts.eval_metrics` to score recorded.json. These are
transcribed video-scoped Balanced responses from Phases 15 and 16, shortened
to timestamps in original order. Red, green and blue use the six-second
color clip. Traffic and walkway judgments come from visible yellow-car and
autumn thumbnails. The walkway labels cover the three visible matches only.
The negative stadium query used the walkway video. These judgments are
retrospective, selected and partially calibrated on the same material.

| Positive queries | Hit@5 | Hit@10 | Negative queries with hits |
|---:|---:|---:|---:|
| 5 | 5/5 | 5/5 | 0/1 |

All five first matches ranked first. No list exceeded eight results.
This cannot distinguish the two cutoffs or establish general quality.
Balanced also returned incorrect colors below the correct first result.

The Windows RTX 3050 Laptop (6 GB), PyTorch 2.11.0+cu128, CUDA 12.8
and ViT-B/32 produced the prior results. PowerShell measured 13,803 ms
on the first request and 83, 201, 42, 67 and 72 ms on five warm requests
(median 72 ms, mixed scopes and modes, Phase 15). Phase 16 measured
360.8 MiB peak PyTorch allocation during the embedding service smoke test.
These are historical context. Neither measures the new two-clip matrix.

### New Linux pipeline measurements

Intel Xeon Platinum 8573C host, two CPU quota, Python 3.12.14, torch
2.8.0+cpu, PostgreSQL 17.12 and Qdrant 1.15.5. No CUDA. The official
CLIP weight download returned HTTP 403. Four isolated runs used
`--pipeline-only`, a constant 512-dimensional unit vector for both modalities.
Real FFmpeg, JPEG reads, API validation, SQL, Qdrant and ranking ran.
The probe always yields matching vectors. Its latency includes validation
of many candidates and excludes model inference. Its quality and GPU
measurements are deliberately null.

| Interval | Batch | Frames per clip | Outdoors ms | Studio ms | Median search ms | Targets sampled |
|---:|---:|---:|---:|---:|---:|---:|
| 1 s | 1 | 12 | 830.178 | 613.538 | 35.044 | 9/9 |
| 1 s | 4 | 12 | 818.684 | 572.830 | 37.682 | 9/9 |
| 2 s | 1 | 6 | 781.764 | 559.817 | 33.919 | 7/9 |
| 2 s | 4 | 6 | 839.187 | 545.093 | 34.575 | 7/9 |

Two-second sampling omitted the rocket and cat completely. For this test
set, one-second sampling makes both searchable at double the frame count.
The limited timing data do not justify a batch-size or default change.
Raw reports accompany the download under evidence. The first clip pays
collection creation cost. One processing observation per cell cannot
establish speed differences.

### Windows pretrained benchmark · 29 December 2026

One run per configuration on an RTX 3050 Laptop (6 GB), PyTorch
2.11.0+cu128 and CUDA 12.8 using ViT-B/32 on cuda:0. Values come from
the Windows console summaries. Search medians cover 33 timed requests
per run. Processing times exclude upload and model startup.

| Interval | Batch | Frames per clip | Outdoors ms | Studio ms | Median search ms | Peak processing MiB | Hit@5 | Hit@10 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 s | 4 | 6 | 890.170 | 380.292 | 54.269 | 371.22 | 7/9 | 7/9 |
| 1 s | 1 | 12 | 1705.630 | 961.157 | 126.834 | 367.00 | 9/9 | 9/9 |
| 2 s | 1 | 6 | 864.256 | 500.738 | 53.979 | 367.00 | 7/9 | 7/9 |
| 1 s | 4 | 12 | 772.712 | 434.620 | 64.730 | 371.22 | 9/9 | 9/9 |

Search peaked at 362.41 MiB allocated by PyTorch in all runs. Model
load plus first text took 3.144–5.414 s. Neither negative query returned a
hit in any run. Every sampled positive ranked first. Both two-second runs
missed the rocket at 3 s and cat at 5 s because neither frame was indexed.
Increasing K cannot recover those moments. Hit rates do not measure
irrelevant lower-ranked frames.

For short scenes, evaluate 1 s with batch 4 first. It recovered both
targets at double the frame count. Against 2 s with batch 4, median
search increased by 10.461 ms. At 1 s, batch 4 used 4.22 MiB more peak
processing memory than batch 1 and processed the pair in 1.207 s versus
2.667 s. Batch size did not change hit counts. Search encodes a single
query at a time. Fixed run order, startup variation and one processing
observation per clip limit timing conclusions. Keep the defaults until
repeated trials on representative footage justify a change.

### Raw Windows results audit

All four JSON summaries matched the console output. Recalculation against
queries.json reproduced the first ranks, both hit counts and negative
counts. Each cell has 33 warm timings and 11 first-response rankings.
P95 uses nearest rank (32nd of 33 sorted observations). Throughput divides
total sampled frames by combined processing seconds, including collection
creation on the first clip. It excludes upload and model startup.

| Interval | Batch | Min ms | Mean ms | Median ms | P95 ms | Max ms | Samples/s |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 s | 1 | 60.787 | 131.408 | 126.834 | 227.358 | 301.274 | 9.00 |
| 1 s | 4 | 40.254 | 65.195 | 64.730 | 91.206 | 204.522 | 19.88 |
| 2 s | 1 | 29.840 | 60.194 | 53.979 | 117.948 | 171.104 | 8.79 |
| 2 s | 4 | 34.458 | 61.942 | 54.269 | 95.700 | 239.457 | 9.45 |

At either interval both batches returned identical sets of video and time
pairs per query. Some near ties changed order. No list repeated an exact
pair. Counting additional hits from the same contiguous slide within a
query, 24 of 40 results at 1 s and 9 of 23 at 2 s repeated a scene per
batch. The two separate coffee slides count as distinct scenes.

Pooling the first-response lists per configuration, 24/40 returned frames
at 1 s and 12/23 at 2 s matched a judgment. These fractions use actual list
lengths. For grass at 1 s only the first two of ten frames were relevant.
At 2 s the rocket query returned nothing while the cat query returned two
brick frames. Both queries count as misses. The two intentionally absent
queries still returned nothing. Report these distinctions alongside Hit@K.
A single small run cannot establish a latency advantage or justify tuning
the threshold.

## Reproduce

Use the configured development environment with no other processing.
Start PostgreSQL and Qdrant with `docker compose up -d --wait`. The runner
uses FastAPI TestClient in process, a random PostgreSQL schema, a separate
random Qdrant collection and a temporary media directory. It creates and
drops only its own evaluation resources in normal and exception exits.
The database processing lock is shared. A hard kill can leave test resources.
No running UI, API server or existing uploads are needed.

From the project root in PowerShell, using the extracted package folder:

~~~powershell
$py = ".\backend\.venv\Scripts\python.exe"
$env:CLIP_CACHE_DIR = "D:\DevCache\clip"
$env:CLIP_DEVICE = "cuda:0"
$dir = "$HOME\Downloads\Phase17"
$out = Join-Path $dir ("results-" + (Get-Date -Format yyyyMMdd-HHmmss))
& $py -m scripts.eval_metrics
& $py -m scripts.eval_matrix $dir $out --require-cuda
~~~

Each cell starts a new process because the encoder caches its batch size.
The driver runs (2,4), (1,1), (2,1), (1,4). Use an unused output directory.
To reproduce the Linux probe for a single cell, use
`python -m scripts.evaluate MEDIA --interval 1 --batch 4 --pipeline-only --output probe.json`.
Repeat for both intervals and batches. Run pretrained measurements without
the probe flag. Keep hardware, clip hashes and system load comparable.
Repeat the matrix at least three times before comparing timing trends.

The timer uses perf_counter around each in-process POST through response
serialization. Processing excludes upload and initial model load, includes
extraction, image encoding and indexing, and runs outdoors before studio.
Model startup plus one text encoding is recorded separately. After one
unscored search warmup, each of eleven queries runs three times in file order.
The first ranking is scored. The latency median includes all 33 requests.
GPU peaks reset per clip and before the measured searches and include
resident weights. Values are PyTorch allocated MiB, excluding other processes
and driver overhead. Inspect the raw rankings, scores, timestamps, hashes
and timings before interpreting the summary.

## Regression commands

Use the development database and isolated test collections as in docs/setup.md.
Run all five discovery patterns. The opt-in UI check serves the built bundle
on loopback and intercepts API calls, including delayed responses, empty
results, a 503, unavailable thumbnails, filter changes and recovery. It checks
keyboard submission, duplicate prevention, score formatting, fractional
playback links and width at 320 px. Production code has no mock responses.

~~~powershell
foreach ($pattern in @("test*.py","upload_api.py","persistence_videos.py","integration_*.py","processing_api.py")) {
    & $py -m unittest discover -s tests -p $pattern
    if ($LASTEXITCODE) { throw "Failed $pattern" }
}
& $py -m ruff check backend/app backend/migrations scripts tests
& $py -m ruff format --check backend/app backend/migrations scripts tests
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend run build
~~~

For the separate UI check use a Python environment with Playwright and
Chromium (`python -m playwright install chromium` or set CHROMIUM_PATH to an
installed executable), then run `python tests/ui_states.py`. Build first.
Linux results were 111 general, 1 upload, 3 persistence, 3 service and
6 processing tests passed plus one Playwright test. Ruff, frontend lint,
TypeScript and Vite passed. The Windows regression script and Chrome UI test passed.
Windows frontend lint, TypeScript compilation and the Vite production build passed. Exact Windows backend suite totals were unavailable.

## Clip sources and regeneration

Use the bundled MP4s for identical bytes. Alternatively extract the
scikit-image 0.24.0 wheel to a scratch directory and run
`python -m scripts.make_eval_clips SCRATCH/skimage/data MEDIA` with Pillow
and FFmpeg/libx264. No scikit-image runtime import is needed. Encoder
versions can change file hashes. Source and license details are in
[scikit-image data](https://github.com/scikit-image/scikit-image/blob/v0.24.0/skimage/data/_fetchers.py).
Brick, grass, gravel, camera (Lav Varshney), horse (Andreas Preuss),
Chelsea (Stefan van der Walt) and coffee (Rachel Michetti) are CC0.
Rocket (SpaceX) and astronaut (NASA) are public domain.

## Phase 20 timing control

Run from the repository root. Use the original Phase 17 clips and a fresh
destination outside the checkout. The generator checks the source hashes,
reverses each 12-second clip with lossless H.264 and compares all 288 decoded
frames per clip in reverse order. It requires FFmpeg with libx264.

```powershell
$source = "$HOME\Downloads\Phase17"
$dest = "$HOME\Downloads\VidIntel-Timing"
python -m scripts.timing_set $source $dest
```

For a subsequent CUDA run, follow the [testing guide](../docs/testing.md#cuda-and-retrieval)
and pass the generated directory and `--reversed-timing` to `scripts.evaluate`.
Keep the two timelines in separate runs. Compare the original 11 queries
by text across runs and report the nine paraphrases and two extra negatives
separately. The reversed set has 18 positive prompts for nine scenes and
four negatives. Its prompts reuse the same visual subjects.

The rocket moves from second 3 to 8 and the cat from 5 to 6. Two-second
sampling from zero covers seven original scenes and all nine reversed scenes.
Starting at one second swaps these counts. One-second sampling covers all
nine on each timeline. These are coverage counts. Retrieval also depends
on scores and ranking. This fixture tests timing sensitivity and cannot
establish performance on unseen subjects or natural motion.

### Windows CUDA timing results

On an RTX 3050 6 GB Laptop GPU with ViT-B/32, batch 4 and balanced
sensitivity, one-second sampling recovered both short scenes on the original
timeline. Reversing the clips put both scenes on even seconds, where both
intervals captured them. All sampled positive targets ranked first.

| Timeline | Interval | Prompt group | Hit@1 | Negatives with hits | Median ms | P95 ms |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Original | 2 s | Shared | 7/9 | 0/2 | 65.472 | 111.592 |
| Original | 1 s | Shared | 9/9 | 0/2 | 64.000 | 98.901 |
| Reversed | 2 s | Shared | 9/9 | 0/2 | 59.523 | 92.443 |
| Reversed | 1 s | Shared | 9/9 | 0/2 | 65.438 | 101.274 |
| Reversed | 2 s | Additional | 9/9 | 0/2 | 59.148 | 95.181 |
| Reversed | 1 s | Additional | 9/9 | 0/2 | 65.476 | 106.913 |

Each row summarizes 33 sequential requests across 11 prompts. Timing uses
three requests per prompt and nearest-rank P95. Quality uses the first
ranking per prompt. Hit@5 and Hit@10 matched Hit@1 throughout. The additional
group covers nine paraphrases and two new negatives on the reversed clips only.

Processing both clips took 2798.293, 1410.827, 1214.721 and 1380.282 ms
in run order (original 2 s, reversed 1 s, reversed 2 s, original 1 s).
Peak PyTorch allocations were 371.22 MiB for processing and 362.41 MiB for
search in each run. A single run per configuration cannot establish a speedup.

The default remains two seconds. One-second sampling doubled the indexed
frames per clip from six to twelve. On longer videos it can exceed the
10,000-sample extraction cap within the 20,000-second duration limit.
Test long clips and events shorter than one second before changing defaults.

## Temporal suppression trial

A separate Phase 20.5 CUDA harness used the original two clips, 24 indexed
frames, ViT-B/32, batch 4 and limit 10 on a Windows RTX 3050 Laptop GPU.
Each mode used 12 positive and 6 absent prompts, four paired repetitions
with alternating order and the same temporary index (432 searches).
The table compares off and one second. Rankings repeated exactly. Latencies
use all 72 requests per setting and mode, measured through TestClient.
Repeated slots count additional instances of a scene label within each
positive query's first five results. The denominator counts returned slots.

| Mode | Hit@5 | MRR@10 | Repeated slots | Median ms | P95 ms |
| --- | --- | --- | --- | --- | --- |
| Broad | 11 to 12 | 0.9306 to 0.9444 | 28/54 to 10/47 | 83.249 to 80.743 | 122.984 to 118.224 |
| Balanced | 11 to 11 | 0.9167 to 0.9167 | 22/41 to 4/25 | 79.005 to 79.087 | 125.372 to 109.394 |
| Strict | 8 to 8 | 0.6667 to 0.6667 | 16/26 to 2/12 | 75.493 to 80.025 | 121.646 to 115.944 |

In table order, Hit@1 stayed at 11, 11 and 8 of 12. Both-scene coverage
stayed at 2, 2 and 0 of 3. Absent prompts with hits stayed at 6, 4 and 1
of 6. Timing varied by query. Four repetitions on reused subjects give
limited evidence about latency or unseen clips. The standalone challenge
report has SHA-256
`a6c1ece2facb17bb4929ead15247fbc4c10722d66e1f1e3ef1795169ddd06722`.
The standard evaluation command runs the control queries only.

## Search validation latency

A local Windows 11 run on an RTX 3050 Laptop GPU compared the two validation
paths in the same patched process. The baseline used the original existence
check followed by the schema lookup. The candidate used the search path with
a direct schema lookup. Both performed the same vector query.

The standalone harness used FastAPI TestClient, local PostgreSQL and Qdrant,
and two isolated clips sampled once per second. After warmup it shuffled
11 prompts over ten rounds, alternating which path ran first for each prompt.
Search used Balanced sensitivity, a limit of ten and duplicate suppression off.

| Validation path | Median (ms) | P95 (ms) |
| --- | ---: | ---: |
| Existence check and schema lookup | 97.84 | 134.19 |
| Direct schema lookup | 83.45 | 123.57 |

The candidate was faster in 40 of 55 pairs in each order. Median savings
within pairs were 14.14 ms overall, 14.31 ms with the candidate first and
9.88 ms with the baseline first. All 110 pairs had identical response bodies.
All nine positive controls ranked first and both negative controls returned
no hits. These timings cover warm in-process API requests on a small fixture.
Browser latency, concurrent traffic and larger libraries remain unmeasured.

## Phase 20 real-world retrieval

Standalone Windows CUDA runs at `0e1113b` used the first 24 seconds of
[Intel sample footage](https://github.com/intel-iot-devkit/sample-videos)
converted to 12 fps and 640 pixels wide. Each clip contributed 24 samples
at one-second intervals. Development used `person-bicycle-car-detection`
and `store-aisle-detection`. The held-out run added `fruit-and-vegetable-detection`
and kept the first two clips as distractors. The six produce prompts and
time labels were fixed before scoring the development queries.

A hit requires the labeled clip and a judged sample time in the top k
results. Each row compares suppression off with a one-second window.
Negative counts measure queries returning any hits. Lower is better.

| Mode | Development hits@5 off / on (8) | Development hits@10 off / on (8) | Development negatives with hits (4) | Held-out negatives with hits (2) |
| --- | --- | --- | --- | --- |
| Broad (0.20) | 7 / 8 | 8 / 8 | 4 | 2 |
| Balanced (0.23) | 6 / 7 | 7 / 7 | 4 | 2 |
| Strict (0.26) | 5 / 6 | 6 / 6 | 4 | 1 |

All six configurations ranked four of eight development targets and four
of four held-out targets first. Suppression left negative counts unchanged.
At Balanced it reduced same-video result pairs within one second from 57
to zero in development and from 17 to zero on the holdout. These counts
measure temporal proximity, not visual identity.

The best frame for a shopper bending down scored 0.2130 at 22 seconds,
below Balanced. Broad recovered it at rank five with suppression off and
rank three with suppression on. Strict rejected the absent bananas but
matched an upright pineapple to a query for one lying on its side (0.3282).
The two small sets used different candidate pools. These results support
keeping suppression optional and do not establish a universal threshold.

## Paired Qdrant benchmark

On Windows 11 with an RTX 3050 Laptop GPU (6 GB), two disposable Qdrant
servers received the same 24 points from two clips. The API used one CUDA
CLIP encoder, qdrant-client 1.15.1, Balanced sensitivity and limit 10.
After 44 warm-up requests, each of 11 queries ran in ten pairs per window,
five with each version first. All 440 measured responses matched their
per-query, per-window controls. All nine positives ranked first and both
negative queries returned no hits on this control set.

API latency in milliseconds, measured with FastAPI TestClient

| Window (s) | 1.15.5 median / p95 | 1.16.3 median / p95 | Median paired change | 1.16.3 slower |
| --- | --- | --- | --- | --- |
| 0 | 65.191 / 97.876 | 69.239 / 96.779 | +1.276 | 61/110 |
| 1 | 65.987 / 108.704 | 69.669 / 100.308 | -3.345 | 45/110 |

Each paired change subtracts the 1.15.5 time from the 1.16.3 time for the
same query and window. Its median can differ in sign from the difference
between separate medians. With suppression off, the median paired change
was +1.109 ms when 1.15.5 ran first and +2.815 ms in reverse order.
With a one-second window the corresponding values were -2.918 and -4.776 ms.

The earlier sequential run showed a 33% increase in median latency with
suppression off. The paired run did not reproduce that magnitude. Block
medians varied in both directions. This small single-machine trial cannot
establish performance equivalence or predict latency on larger collections.

Local pairs.json SHA-256
`4a3301065c51cba52f5934bec4c8a6fe4bde00c9554e70098a17c4b5d15a5d99`
