import { useRef, useState } from "react";
import { Icon } from "./Art";
import { api } from "./api";

export function Upload({
  finish,
  disabled,
}: {
  finish: () => void;
  disabled: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <>
      <button
        type="button"
        id="upload"
        disabled={disabled}
        className="primary"
        onClick={() => {
          setError("");
          dialog.current?.showModal();
        }}
      >
        <Icon name="upload" />
        Upload video
      </button>
      <dialog
        ref={dialog}
        aria-labelledby="title"
        onCancel={(e) => {
          if (busy) e.preventDefault();
        }}
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            const form = e.currentTarget;
            const file = new FormData(form).get("file");
            if (!(file instanceof File) || !file.size)
              return setError("Choose a non-empty video.");
            setError("");
            setBusy(true);
            try {
              await api.upload(file);
              form.reset();
              dialog.current?.close();
              finish();
            } catch (err) {
              setError((err as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          <h2 id="title">Upload video</h2>
          <p>
            Choose an MP4 or WebM file. After upload, select Process in your
            library to make it searchable.
          </p>
          <input
            type="file"
            name="file"
            aria-label="Video file"
            accept=".mp4,.webm"
            required
            disabled={busy}
          />
          {error && <p role="alert">{error}</p>}
          <div className="line">
            <button
              type="button"
              disabled={busy}
              onClick={() => dialog.current?.close()}
            >
              Cancel
            </button>
            <button className="primary" type="submit" disabled={busy}>
              {busy ? "Uploading…" : "Upload"}
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}
