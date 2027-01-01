# VidIntel AI architecture

VidIntel finds moments in local videos by comparing a text description with
sampled images. Search returns links to the original video. It does not
generate a new clip for each result.

Start with [Windows setup](setup.md) to run the application. For a concrete
example, follow the photographer at six seconds in the
[evaluation clips](../evaluation/README.md) through the diagrams below.

## 1. Local system

```mermaid
flowchart TB
    UI["React and Vite · localhost:5173"] -->|HTTP| API["FastAPI · 127.0.0.1:8000"]
    API -->|SQLAlchemy| PG[("PostgreSQL · 5432")]
    API -->|REST| Q[("Qdrant · 6333")]
    API -->|Read and write| FS["Local media storage"]
    API -->|Subprocesses| FF["FFprobe and FFmpeg"]
    FF -->|Inspect and decode| FS
    API -->|In process| ML["CLIP with PyTorch"]
```

[Compose](../docker-compose.yml) runs the two databases with persistent
volumes. Python, the media tools and the development frontend run on the
host. The browser talks to the API. It needs no database credentials.

Keep the services on loopback for one trusted local user. Host and origin
checks in [main.py](../backend/app/main.py) do not authenticate users.
Liveness at `/api/health` can succeed while `/api/v1/ready` reports a
database outage. Readiness does not exercise GPU inference.

## 2. Upload and validation

```mermaid
flowchart TD
    U["POST /api/videos"] --> M["Bound multipart input and check file metadata"]
    M --> F["Create original under a generated video UUID"]
    F --> P["Check header, FFprobe stream and media limits"]
    P -->|Accepted| D["Commit queued video in PostgreSQL"]
    D -->|Acknowledged| R["201 · show Process action"]
    D -->|Commit error| T["Check transaction status and video UUID"]
    T -->|Committed and row present| R
    T -->|Aborted and row absent| C
    T -->|Unresolved| K["Keep original and return 503"]
    P -->|Rejected| C["Remove new original and its directory"]
```

[uploads.py](../backend/app/uploads.py) bounds streamed input, even without
a known content length. [videos.py](../backend/app/videos.py) uses the
original filename for display and a generated path for storage. The
default upload limit is 500 MB. A successful upload registers the file.
The user selects **Process** separately. A queued row does not launch a worker.

## 3. Extraction and publication

```mermaid
flowchart TD
    A["POST /api/videos/{video_id}/process"] --> B["Acquire processing slot and PostgreSQL lock"]
    B --> C{"Already completed?"}
    C -->|Yes| D["Return existing result"]
    C -->|No| E["Commit processing status"]
    E --> F{"Published previews exist?"}
    F -->|No| G["Decode samples into a temporary directory"]
    G --> H["Validate JPEGs, write manifest and rename directory"]
    H --> I["Validate published manifest for indexing"]
    F -->|Yes| I
```

[processing.py](../backend/app/processing.py) keeps the HTTP request open
through indexing. [extraction.py](../backend/app/extraction.py) uses the
first decoded frame in each sampling interval and records its measured
timestamp. The default interval is two seconds. A scene between samples
can be missed even when a user can see it during playback.

Publishing a complete directory keeps partial decodes out of the normal
preview path. A published directory alone does not make a video searchable.

## 4. Shared embedding space

```mermaid
flowchart LR
    J["JPEG batch"] --> I["Image preprocessing"]
    I --> V["CLIP image encoder"]
    T["Query"] --> K["Tokenization"]
    K --> L["CLIP text encoder"]
    V --> N["Normalize each 512-value vector"]
    L --> N
    N -->|Images| W["Index frames"]
    N -->|Text| S["Query the index"]
```

[embeddings.py](../backend/app/embeddings.py) loads ViT-B/32 on demand and
reuses the service. The tested CUDA configuration processes batches of
four. The [setup guide](setup.md#embedding-service) covers device selection
and model caching. Search encodes the query once per request and reuses
stored frame vectors. The model compares visual appearance, with no audio
transcription or explicit motion analysis in this path.

## 5. Vector indexing

```mermaid
flowchart TD
    M["Published manifest"] --> B["Read and encode a frame batch"]
    B --> U["Upsert stable point IDs and wait for confirmation"]
    U --> C{"More batches?"}
    C -->|Yes| B
    C -->|No| P["Prune obsolete points for this video"]
    P --> D["Commit completed status and frame count"]
```

[indexing.py](../backend/app/indexing.py) reads previews in batches.
[frame_index.py](../backend/app/frame_index.py) derives each point ID with
`uuid5(video_id, f"source:{frame.source_index}")`. A retry can replace a
previous write to the same source frame. A failed intermediate batch
does not authorize pruning. The default collection is `vidintel_frames`.

## 6. Semantic search and ranking

```mermaid
flowchart TD
    Q["POST /api/search"] --> E["Encode text and choose threshold"]
    E --> V["Qdrant cosine search with optional video filter"]
    V --> P["Validate payload, point ID, score and model"]
    P --> D["Keep completed PostgreSQL records"]
    D --> M["Match source frame and time against local previews"]
    M --> R["Sort by descending score and apply result limit"]
```

[search.py](../backend/app/search.py) asks for up to four times the
requested limit, capped at 100 candidates. This leaves room to discard
stale records. The response may still have fewer matches than requested.
The default limit is 10. With a baseline of 0.23, Broad uses 0.20,
Balanced 0.23 and Strict 0.26. Scores are similarities, not probabilities.

## 7. Playback and timestamp navigation

```mermaid
sequenceDiagram
    participant UI as Result card
    participant API as FastAPI
    participant Tab as Browser player
    UI->>API: GET thumbnail for the sample
    API-->>UI: JPEG preview
    UI->>Tab: Open playback link at the matched time
    Tab->>API: GET original stream
    API-->>Tab: Video bytes
    opt Player requests a byte range
        Tab->>API: GET stream with Range header
        API-->>Tab: 206 Partial Content
    end
```

[Library.tsx](../frontend/src/Library.tsx) opens the result in a new tab.
For the photographer example the playback link ends in `/stream#t=6`.
The browser interprets the fragment locally. The HTTP request excludes
the fragment. [media.py](../backend/app/media.py) serves the original
using file identity checks and byte ranges. Seeking depends on browser
codec support and the source file.

## 8. How the stores relate

```mermaid
flowchart TB
    V["PostgreSQL videos.id"] -->|One original| O["videos/UUID/original.mp4 or original.webm"]
    V -->|Published previews| M["thumbnails/UUID/manifest.json"]
    M -->|Sample ordinal| J["frame_000003.jpg"]
    V -->|Payload video_id| Q["Qdrant frame points"]
    Q -->|Relative frame_path| J
    Q -->|Source frame and timestamp| M
```

The paths above are relative to the configured storage root. For a
regular sequence sampled at 0, 2, 4 and 6 seconds, the fourth preview
has sample ordinal 3. Its source frame number depends on the decoded
video. Do not use the ordinal as a source frame number or elapsed time.

[models.py](../backend/app/models.py) defines the video record. The UUID
connects independent stores through application checks. PostgreSQL cannot
enforce foreign keys into Qdrant or the filesystem. Back up all three
together as described in [recovery.md](recovery.md).

## 9. Failure recovery and retries

```mermaid
flowchart TD
    P["Processing"] -->|Success| C["Completed"]
    P -->|Handled error| F["Failed if the database write succeeds"]
    P -->|Worker exit or lost database| U["Status may still show processing"]
    F --> R["Restore services and retry the same video ID"]
    U --> R
    R --> L{"Processing lock available?"}
    L -->|No| W["409 · wait for the active request"]
    L -->|Yes| A["Recheck status and published previews"]
    A -->|Incomplete| P
    A -->|Already complete| C
```

[admission.py](../backend/app/admission.py) allows one upload, one search
and one processing request per worker at a time. A second upload or search
of the same kind gets 429. A PostgreSQL advisory lock also serializes
processing across cooperating workers.

On a fresh extraction attempt, [staging.py](../backend/app/staging.py)
checks for eligible abandoned previews for that video. A marker and an
exclusive lock distinguish the post-decode validation stage. Busy,
unmarked or unexpected entries can remain. There is no background sweep.
Follow [manual recovery](recovery.md#interrupted-preview-publication)
before moving anything. Check [acceptance results](development-status.md#phase-18-acceptance)
for tested behavior and limits.
