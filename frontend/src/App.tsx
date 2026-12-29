import { useCallback, useEffect, useRef, useState } from "react";
import { Icon, Wave } from "./Art";
import { api, type Match, pageSize, type Sensitivity, type Video } from "./api";
import { Library, Results } from "./Library";
import { Upload } from "./Upload";

export function App() {
  const [videos, setVideos] = useState<Video[]>([]);
  const [loading, setLoading] = useState(true);
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [failure, setFailure] = useState("");
  const [query, setQuery] = useState("");
  const [scope, setScope] = useState<Video>();
  const [sensitivity, setSensitivity] = useState<Sensitivity>("balanced");
  const [hits, setHits] = useState<Match[]>();
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const listRequest = useRef<AbortController | null>(null);
  const [notice, setNotice] = useState("");
  const [stale, setStale] = useState(false);
  const searchRequest = useRef<AbortController | null>(null);
  const load = useCallback(async (start: number, quiet = false) => {
    if (quiet && listRequest.current) return;
    listRequest.current?.abort();
    const controller = new AbortController();
    listRequest.current = controller;
    const timeout = window.setTimeout(() => controller.abort(), 15000);
    if (!quiet) {
      setLoading(true);
      setError("");
      setStale(false);
    }
    try {
      const rows = await api.list(start, controller.signal);
      if (listRequest.current === controller) {
        setVideos(rows);
        setOffset(start);
        setStale(false);
      }
    } catch (e) {
      if (listRequest.current === controller) {
        if (quiet) setStale(true);
        else setError((e as Error).message);
      }
    } finally {
      clearTimeout(timeout);
      if (listRequest.current === controller) {
        listRequest.current = null;
        if (!quiet) setLoading(false);
      }
    }
  }, []);
  useEffect(() => {
    void load(0);
    return () => {
      searchRequest.current?.abort();
      listRequest.current = null;
    };
  }, [load]);

  const watching =
    !!busy || videos.slice(0, pageSize).some((v) => v.status === "processing");
  useEffect(() => {
    if (!watching || loading || error) return;
    const refresh = () => {
      if (!document.hidden) void load(offset, true);
    };
    const timer = window.setInterval(refresh, 4000);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [watching, loading, error, offset, load]);
  async function process(video: Video) {
    setFailure("");
    setBusy(video.id);
    setNotice("");
    try {
      const row = await api.process(video.id);
      if (row.status === "completed")
        setNotice(
          `${row.original_filename} completed · ${row.processed_frame_count} frames indexed.`,
        );
    } catch (e) {
      setFailure((e as Error).message);
    } finally {
      await load(offset);
      setBusy("");
    }
  }
  function changeQuery(value: string) {
    searchRequest.current?.abort();
    searchRequest.current = null;
    setQuery(value);
    setHits(undefined);
    setSearching(false);
    setSearchError("");
  }
  function reset(video?: Video) {
    changeQuery("");
    setScope(video);
    if (video) input.current?.focus();
  }
  async function search(mode: Sensitivity = sensitivity) {
    const text = query.trim();
    if (!text || searchRequest.current) return;
    const controller = new AbortController();
    searchRequest.current = controller;
    const timeout = window.setTimeout(() => controller.abort(), 90000);
    setSearching(true);
    setSearchError("");
    setHits(undefined);
    try {
      const results = await api.search(
        text,
        scope?.id,
        mode,
        controller.signal,
      );
      if (searchRequest.current === controller) setHits(results);
    } catch (e) {
      if (searchRequest.current === controller)
        setSearchError(
          controller.signal.aborted
            ? "Search timed out. Try again after the model loads."
            : (e as Error).message,
        );
    } finally {
      clearTimeout(timeout);
      if (searchRequest.current === controller) {
        searchRequest.current = null;
        setSearching(false);
      }
    }
  }
  const results = hits !== undefined || searching || !!searchError;
  const upload = () => document.getElementById("upload")?.click();
  return (
    <>
      <header>
        <div className="wrap line">
          <div className="brand">
            <span>
              <Icon name="play" />
            </span>
            VidIntel AI
          </div>
          <nav aria-label="Main">
            <button
              type="button"
              aria-current={!results && !scope ? "page" : undefined}
              onClick={() => reset()}
            >
              <Icon name="library" />
              Library
            </button>
            <button
              type="button"
              aria-current={results || scope ? "page" : undefined}
              onClick={() => input.current?.focus()}
            >
              <Icon name="search" />
              Search
            </button>
          </nav>
          <Upload
            disabled={!!busy}
            finish={(video) => {
              setNotice(
                `${video.original_filename} uploaded. Select Process to make it searchable.`,
              );
              reset();
              setFailure("");
              void load(0);
            }}
          />
        </div>
      </header>
      <main className="wrap">
        <section className="hero">
          <Wave />
          <h1>
            <Icon name="spark" />
            Search your videos
          </h1>
          <p>Describe a scene to find matching moments in your library.</p>
          <search>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void search();
              }}
            >
              <Icon name="search" />
              <input
                ref={input}
                type="search"
                aria-label="Describe a scene"
                placeholder="Try “a red bicycle”"
                value={query}
                onChange={(e) => changeQuery(e.target.value)}
                required
                maxLength={512}
              />
              <button
                type="submit"
                className="primary"
                disabled={searching || !query.trim()}
              >
                {searching ? "Searching…" : "Search"}
              </button>
            </form>
          </search>
          <fieldset className="sensitivity" aria-label="Match sensitivity">
            <span>Match sensitivity</span>
            {(["broad", "balanced", "strict"] as const).map((mode) => (
              <button
                type="button"
                key={mode}
                disabled={searching}
                aria-pressed={sensitivity === mode}
                onClick={() => {
                  if (mode === sensitivity) return;
                  setSensitivity(mode);
                  if (hits !== undefined) void search(mode);
                }}
              >
                {mode}
              </button>
            ))}
          </fieldset>
          {scope && (
            <button
              className="scope"
              type="button"
              onClick={() => {
                setScope(undefined);
                changeQuery(query);
                input.current?.focus();
              }}
              aria-label={`Clear video filter: ${scope.original_filename}`}
            >
              {scope.original_filename}
              <Icon name="close" />
            </button>
          )}
        </section>
        {busy && (
          <p role="status">
            Processing requested. Status refreshes every 4 seconds. This can
            take several minutes.
          </p>
        )}
        {notice && (
          <div className="notice" role="status">
            <span>{notice}</span>
            <button
              type="button"
              aria-label="Dismiss"
              onClick={() => setNotice("")}
            >
              <Icon name="close" />
            </button>
          </div>
        )}
        {stale && (
          <p role="alert">Status may be outdated. Retrying automatically.</p>
        )}
        {failure && <p role="alert">{failure}</p>}
        <div className="line heading">
          <h2>{results ? "Search results" : "Video library"}</h2>
          {results ? (
            <button type="button" onClick={() => reset()}>
              Back to library
            </button>
          ) : (
            <button
              type="button"
              disabled={loading || !!busy}
              onClick={() => {
                setFailure("");
                void load(offset);
              }}
            >
              <Icon name="refresh" />
              Refresh
            </button>
          )}
        </div>
        {results ? (
          searching ? (
            <p className="empty" role="status">
              Searching completed videos…
            </p>
          ) : searchError ? (
            <p className="empty" role="alert">
              {searchError}
            </p>
          ) : (
            <Results hits={hits ?? []} />
          )
        ) : loading ? (
          <p className="empty" role="status">
            Loading videos…
          </p>
        ) : error ? (
          <div className="empty" role="alert">
            <h3>Library unavailable</h3>
            <p>{error}</p>
            <button
              className="outline"
              type="button"
              onClick={() => load(offset)}
            >
              Try again
            </button>
          </div>
        ) : (
          <>
            <Library
              videos={videos.slice(0, pageSize)}
              busy={busy}
              process={process}
              filter={reset}
              upload={upload}
            />
            {(offset > 0 || videos.length > pageSize) && (
              <div className="line pages">
                <button
                  type="button"
                  disabled={!offset || !!busy}
                  onClick={() => load(offset - pageSize)}
                >
                  Previous
                </button>
                Page {1 + offset / pageSize}
                <button
                  type="button"
                  disabled={videos.length <= pageSize || !!busy}
                  onClick={() => load(offset + pageSize)}
                >
                  Next
                </button>
              </div>
            )}
          </>
        )}
      </main>
    </>
  );
}
