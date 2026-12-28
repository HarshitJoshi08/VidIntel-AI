import { useEffect, useRef, useState } from "react";
import { Icon } from "./Art";
import { api, type Video } from "./api";

export function Upload({
  finish,
  disabled,
}: {
  finish: (video: Video) => void;
  disabled: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [file, select] = useState<File>();
  const [progress, setProgress] = useState<number | null>(null);
  const transfer = useRef<AbortController | null>(null);
  useEffect(() => () => transfer.current?.abort(), []);
  const limit = Number(import.meta.env.VITE_UPLOAD_HINT_MB);
  const mb = Number.isFinite(limit) && limit > 0 ? limit : 500;
  return (
    <>
      <button
        type="button"
        id="upload"
        disabled={disabled}
        className="primary"
        onClick={() => {
          setError("");
          dialog.current?.querySelector("form")?.reset();
          select(undefined);
          dialog.current?.showModal();
        }}
      >
        <Icon name="upload" />
        Upload video
      </button>
      <dialog
        ref={dialog}
        onClose={() => {
          select(undefined);
          dialog.current?.querySelector("form")?.reset();
        }}
        aria-labelledby="title"
        onCancel={(e) => {
          if (busy) e.preventDefault();
        }}
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (transfer.current) return;
            if (!(file instanceof File) || !file.size)
              return setError("Choose a non-empty video.");
            setError("");
            setBusy(true);
            setProgress(null);
            transfer.current = new AbortController();
            try {
              const video = await api.upload(
                file,
                setProgress,
                transfer.current.signal,
              );
              dialog.current?.close();
              finish(video);
            } catch (err) {
              setError((err as Error).message);
            } finally {
              transfer.current = null;
              setBusy(false);
            }
          }}
        >
          <h2 id="title">Upload video</h2>
          <p>
            MP4 or WebM · Suggested maximum {mb} MB. The server checks the
            actual format and size.
          </p>
          <input
            type="file"
            name="file"
            onChange={(e) => {
              select(e.target.files?.[0]);
              setError("");
            }}
            aria-label="Video file"
            accept=".mp4,.webm"
            required
            disabled={busy}
          />
          {file && (
            <div className="fileInfo">
              <strong>{file.name}</strong>
              {file.size < 1000
                ? `${file.size} bytes`
                : `${(file.size / 1e6).toLocaleString(undefined, { maximumFractionDigits: 3 })} MB`}
              {!/\.(mp4|webm)$/i.test(file.name) && (
                <p>Choose a file with an MP4 or WebM extension.</p>
              )}
              {file.size > mb * 1e6 && (
                <p>This exceeds the size hint. The server may reject it.</p>
              )}
            </div>
          )}
          {busy && (
            <div className="transfer" role="status">
              <progress
                aria-label="Upload transfer"
                max={100}
                value={progress ?? undefined}
              />
              {progress === 100
                ? "Transfer finished. Waiting for server validation…"
                : progress === null
                  ? "Sending video…"
                  : `Uploading ${progress}%`}
            </div>
          )}
          {error && <p role="alert">{error}</p>}
          <div className="line">
            <button
              type="button"
              onClick={() =>
                busy ? transfer.current?.abort() : dialog.current?.close()
              }
            >
              {busy ? "Stop waiting" : "Cancel"}
            </button>
            <button className="primary" type="submit" disabled={busy || !file}>
              {busy ? "Uploading…" : "Upload"}
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}
