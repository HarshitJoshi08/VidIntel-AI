import { useState } from "react";
import { EmptyArt, Icon } from "./Art";
import { type Match, media, resourceMessage, type Video } from "./api";

function clock(seconds: number) {
  const s = Math.floor(seconds);
  return [Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
}
function Preview({ src, time }: { src?: string; time: number }) {
  const [broken, setBroken] = useState("");
  return (
    <div className="preview">
      {src && broken !== src ? (
        <img src={src} alt="" loading="lazy" onError={() => setBroken(src)} />
      ) : (
        <Icon name="play" />
      )}
      <time>{clock(time)}</time>
    </div>
  );
}
export function Results({ hits }: { hits: Match[] }) {
  if (!hits.length)
    return (
      <div className="empty" role="status">
        <Icon name="search" />
        <h3>No relevant moments found</h3>Try another description or check that
        your video has finished processing.
      </div>
    );
  return (
    <>
      <p className="summary" role="status">
        {hits.length} {hits.length === 1 ? "match" : "matches"} · Ranked by
        cosine similarity, highest first
      </p>
      <div className="cards">
        {hits.map((hit, index) => (
          <a
            className="card"
            key={hit.point_id}
            aria-label={`Rank ${index + 1}. Play ${hit.original_filename} at ${clock(hit.timestamp_seconds)}. Similarity score ${hit.score.toFixed(3)}. Opens in a new tab.`}
            href={media(hit.playback_url)}
            target="_blank"
            rel="noreferrer"
          >
            <Preview
              src={media(hit.thumbnail_url)}
              time={hit.timestamp_seconds}
            />
            <div className="info">
              <strong title={hit.original_filename}>
                {hit.original_filename}
              </strong>
              <small>
                Rank {index + 1} · Similarity score {hit.score.toFixed(3)}
              </small>
            </div>
          </a>
        ))}
      </div>
    </>
  );
}
type Props = {
  videos: Video[];
  busy: string;
  process: (v: Video) => void;
  upload: () => void;
  filter: (v: Video) => void;
};
export function Library({ videos, busy, process, upload, filter }: Props) {
  const [grid, setGrid] = useState(true);
  const [status, setStatus] = useState("");
  const visible = videos.filter((v) => !status || v.status === status);
  if (!videos.length)
    return (
      <div className="empty">
        <EmptyArt />
        <h3>Your library is empty</h3>
        <p>Upload your first video to start finding moments.</p>
        <button type="button" className="outline" onClick={upload}>
          <Icon name="upload" />
          Upload video
        </button>
      </div>
    );
  return (
    <>
      <div className="tools">
        <select
          aria-label="Filter this page by status"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
        >
          <option value="">All statuses on page</option>
          {["queued", "processing", "completed", "failed"].map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
        <button
          type="button"
          aria-label="Grid view"
          aria-pressed={grid}
          onClick={() => setGrid(true)}
        >
          <Icon name="grid" />
        </button>
        <button
          type="button"
          aria-label="List view"
          aria-pressed={!grid}
          onClick={() => setGrid(false)}
        >
          <Icon name="list" />
        </button>
      </div>
      {!visible.length && (
        <p role="status">No videos with that status on this page.</p>
      )}
      <div className={grid ? "cards" : "rows"}>
        {visible.map((v) => {
          const path = `/api/videos/${encodeURIComponent(v.id)}`;
          const done = v.status === "completed";
          const running = busy === v.id;
          return (
            <article key={v.id} className="card">
              <a
                href={media(`${path}/stream`)}
                target="_blank"
                rel="noreferrer"
                aria-label={`Play ${v.original_filename}`}
              >
                <Preview
                  src={done ? media(`${path}/thumbnails/0`) : undefined}
                  time={v.duration_ms / 1000}
                />
              </a>
              <div className="info">
                <strong title={v.original_filename}>
                  {v.original_filename}
                </strong>
                <small>
                  {new Date(v.uploaded_at).toLocaleDateString()} ·{" "}
                  {v.processed_frame_count} frames
                </small>
                {v.error_code && (
                  <small className="error">
                    {resourceMessage(v.error_code)}
                  </small>
                )}
              </div>
              <div className="actions">
                <span className={v.status}>{v.status}</span>
                {done ? (
                  <button
                    type="button"
                    aria-label={`Search in ${v.original_filename}`}
                    onClick={() => filter(v)}
                  >
                    <Icon name="search" />
                    Search
                  </button>
                ) : (
                  <button
                    type="button"
                    disabled={!!busy}
                    onClick={() => process(v)}
                  >
                    {running
                      ? "Working…"
                      : v.status === "queued"
                        ? "Process"
                        : "Retry"}
                  </button>
                )}
              </div>
            </article>
          );
        })}
      </div>
    </>
  );
}
