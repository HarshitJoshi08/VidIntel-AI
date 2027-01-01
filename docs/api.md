# VidIntel AI local API

Start the backend using [daily startup](windows-install.md#daily-startup).
Use `http://127.0.0.1:8000` as the base URL. FastAPI serves interactive
documentation at [Swagger UI](http://127.0.0.1:8000/docs) and the schema at
[openapi.json](http://127.0.0.1:8000/openapi.json). Executing a request
from Swagger UI can change the library.

This API assumes one trusted local user. It has no user authentication.
Keep it on loopback. A valid Host uses `localhost`, `127.0.0.1` or `[::1]`
with an optional port. Browser requests must come from the API's own origin
or the configured `FRONTEND_ORIGIN` (default `http://localhost:5173`).
Cross-origin access allows GET, HEAD and POST, including Range and If-Range
headers. Command-line clients can omit Origin. See [local access rules](setup.md#phase-183--local-api-access).

The examples use one PowerShell session. They were checked against the
routes and models but have not been executed together on Windows. IDs,
timestamps and scores below are illustrative. Keep filenames, search text
and responses private.

## Check the services

~~~powershell
$base = 'http://127.0.0.1:8000'
Invoke-RestMethod "$base/api/health" -ErrorAction Stop
Invoke-RestMethod "$base/api/v1/ready" -ErrorAction Stop
~~~

| Method | Path | Response |
| --- | --- | --- |
| GET | `/api/health` | 200 with `{"status":"ok"}` when the API responds |
| GET | `/api/v1/health` | Same liveness check |
| GET | `/api/v1/ready` | 200 if both databases respond, otherwise 503 |

Readiness returns the same fields on both outcomes. For example, if only
Qdrant is unavailable, the response is
`{"ready":false,"postgres":true,"qdrant":false}`. Neither check runs CLIP.

## Browse existing videos

| Method | Path | Success |
| --- | --- | --- |
| GET | `/api/videos` | 200 with an array, newest first |
| GET | `/api/videos/{video_id}` | 200 with one video object |

Use a UUID for `video_id`. The list accepts `limit` from 1 to 100 (default 50)
and `offset` from 0 to 2147483647 (default 0). Increase the offset by the
page size until a short or empty page arrives.

~~~powershell
$page = Invoke-RestMethod "$base/api/videos?limit=10&offset=0" -ErrorAction Stop
$page | Select-Object id, status, processed_frame_count
~~~

To search an existing library, skip the next section.

## Upload and process a video

**These calls write data.** Use a disposable library for experiments.
The [installation guide](windows-install.md#first-searchable-video) shows
how to generate a sample. Use a plain filename such as `sample.mp4`.

| Method | Path | Success |
| --- | --- | --- |
| POST | `/api/videos` | 201 with a queued video |
| POST | `/api/videos/{video_id}/process` | 200 with completed video metadata |

Upload exactly one multipart file field named `file`. Use `.mp4` with
`video/mp4` or `.webm` with `video/webm`. The server checks the file
header and probes the video stream. The default file limit is 500 MB.
Use the matching MIME type in the command below.

~~~powershell
$clip = Get-Item -LiteralPath (Read-Host 'Path to a sample MP4') -ErrorAction Stop
$raw = curl.exe --silent --show-error --fail --form "file=@$($clip.FullName);type=video/mp4" "$base/api/videos"
if ($LASTEXITCODE -ne 0) { throw 'Upload failed. Check the HTTP status.' }
$video = $raw | ConvertFrom-Json -ErrorAction Stop
$id = [guid]$video.id
$completed = Invoke-RestMethod -Method Post -Uri "$base/api/videos/$id/process" -ErrorAction Stop
$completed | Select-Object id, status, processed_frame_count
~~~

Processing takes no request body and waits for extraction and indexing.
A queued video needs this explicit step. Repeating it for a completed video
returns the existing metadata. After a timeout, check the detail endpoint
before retrying the same ID. See [recovery](recovery.md) if processing
was interrupted.

Example video object after processing. Duration is in milliseconds,
sampling interval in seconds. FPS and the error code can be null.

~~~json
{
  "id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
  "original_filename": "street.mp4",
  "mime_type": "video/mp4",
  "file_size_bytes": 240000,
  "duration_ms": 5000,
  "width": 640,
  "height": 360,
  "fps": 24.0,
  "uploaded_at": "2026-01-01T12:00:00Z",
  "status": "completed",
  "processed_frame_count": 3,
  "sampling_interval_seconds": 2.0,
  "error_code": null,
  "created_at": "2026-01-01T12:00:00Z",
  "updated_at": "2026-01-01T12:00:05Z"
}
~~~

## Search for a moment

Send JSON to **POST** `/api/search`. Unknown fields are rejected.

| Field | Accepted values |
| --- | --- |
| `query` | Required string of 1–512 characters. Whitespace is collapsed. The result must be printable and nonblank. |
| `limit` | Integer from 1 to 50, default 10. A quoted number fails validation. |
| `video_id` | Optional UUID. Omit or send null to search across completed videos. |
| `sensitivity` | `balanced` uses the configured minimum score (default 0.23). `broad` lowers it by 0.03 and `strict` raises it by 0.03, bounded to 0–1. |

~~~powershell
$body = @{ query = 'a bicycle on a street'; limit = 5 } | ConvertTo-Json
$hits = Invoke-RestMethod -Method Post -Uri "$base/api/search" -ContentType 'application/json' -Body $body -ErrorAction Stop
$hits | Select-Object original_filename, timestamp_seconds, score
~~~

The API sorts validated matches by descending score. Exact ties sort by
ascending video UUID, timestamp and point UUID before applying the result
limit, even when temporal suppression is off. This stabilizes the order for
a fixed candidate set. If a tie spans the Qdrant retrieval cutoff, a different
subset can still reach the API.

With temporal suppression enabled, within each video the API skips a
validated match if its timestamp falls within the configured distance of any
already retained match, including the boundary. Skipped frames cannot suppress
other frames. Search examines at most `min(100, 4 * limit)` candidates and
may return fewer than requested. The request fields are unchanged.

For newly processed MP4s, `timestamp_seconds` and the `playback_url` time
fragment include any positive initial video delay. Previously indexed
results retain their stored timestamps. Use the returned link directly.

A 200 response contains an array ranked by descending cosine similarity.
A score measures similarity, not probability. An empty array is a valid
result. Several frames can come from one video.

~~~json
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
~~~

## Preview and play

| Method | Path | Response |
| --- | --- | --- |
| GET | `/api/videos/{video_id}/thumbnails/{sample}` | JPEG for an available sample of a completed video |
| HEAD | `/api/videos/{video_id}/stream` | Original media headers without a body |
| GET | `/api/videos/{video_id}/stream` | MP4 or WebM, 200 for full content or 206 for a satisfiable byte range |

Resolve both URLs against the API base. The thumbnail number is a zero-based
sample index from 0 to 9999. In the example, frame 48 is sample 1. Use the
returned URL. The player interprets `#t=2` as two seconds and omits that
fragment from the HTTP request.

~~~powershell
if ($hits) {
    $stream = "$base/api/videos/$($hits[0].video_id)/stream"
    curl.exe --head "$stream"
    curl.exe --range 0-99 --dump-header - --output NUL "$stream"
}
~~~

Look for `Content-Range` on the second response. An unsatisfiable range
returns 416.

## Handle failures

A request validation error returns 422 with `{"detail":"Invalid request"}`.
Use the status code first. Readiness has its own JSON shape and some
protocol errors return plain text. Record the `X-Request-ID` header when
available for local troubleshooting.

| HTTP | Next action |
| --- | --- |
| 400 or 403 | Check Host, browser origin, preflight headers and multipart structure. |
| 404 | Check the UUID and media availability. A missing preview can have a valid sample number. |
| 409 | Check processing status. Wait for an active job to finish before retrying. |
| 413 | Choose a smaller file. |
| 415 | Check the multipart type, extension, MIME type and actual container. |
| 422 | Check path and body values, stream readability and video limits. |
| 429 | Another upload or search of the same kind is active. Honor `Retry-After: 1` and avoid tight retry loops. |
| 500 or 503 | Check readiness, storage, FFmpeg, model availability and video status before retrying. |
| 507 | Restore the configured free-space reserve without deleting library files. |

### Uncertain upload outcome

If `POST /api/videos` returns HTTP 503 with
`Upload outcome uncertain. Check the library before retrying.`, pause
automatic retries. The server kept the original because it could not
confirm whether PostgreSQL committed the upload.

1. Once the service is healthy, refresh the library or call `GET /api/videos`.
2. Check recent entries against the filename, size and upload time. If the
   upload is present, use that entry. A new POST creates a new UUID.
3. If the outcome remains unclear, preserve the stored files for inspection.
   A rolled-back transaction can leave an unregistered copy. A missing
   entry alone does not prove that deletion is safe.

Each worker admits one upload, one search and one processing request at a
time. For automated checks see the [testing guide](testing.md).
