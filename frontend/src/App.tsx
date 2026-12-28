import { useCallback, useEffect, useRef, useState } from "react";
import { Icon, Wave } from "./Art";
import { api, type Match, pageSize, type Video } from "./api";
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
  const [hits, setHits] = useState<Match[]>();
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const listVersion = useRef(0);
  const searchVersion = useRef(0);
  const load = useCallback(async (start: number) => {
    const version = ++listVersion.current;
    setLoading(true);
    setError("");
    try {
      const rows = await api.list(start);
      if (version === listVersion.current) {
        setVideos(rows);
        setOffset(start);
      }
    } catch (e) {
      if (version === listVersion.current) setError((e as Error).message);
    } finally {
      if (version === listVersion.current) setLoading(false);
    }
  }, []);
  useEffect(() => {
    void load(0);
  }, [load]);
  async function process(video: Video) {
    setFailure("");
    setBusy(video.id);
    try {
      await api.process(video.id);
    } catch (e) {
      setFailure((e as Error).message);
    } finally {
      await load(offset);
      setBusy("");
    }
  }
  function reset(video?: Video) {
    searchVersion.current++;
    setScope(video);
    setHits(undefined);
    setSearching(false);
    setSearchError("");
    setQuery("");
    if (video) input.current?.focus();
  }
  async function search() {
    const text = query.trim();
    if (!text || searching) return;
    const version = ++searchVersion.current;
    setSearching(true);
    setSearchError("");
    setHits(undefined);
    try {
      const results = await api.search(text, scope?.id);
      if (version === searchVersion.current) setHits(results);
    } catch (e) {
      if (version === searchVersion.current)
        setSearchError((e as Error).message);
    } finally {
      if (version === searchVersion.current) setSearching(false);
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
            finish={() => {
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
                onChange={(e) => setQuery(e.target.value)}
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
          {scope && (
            <button
              className="scope"
              type="button"
              onClick={() => reset()}
              aria-label="Clear video filter"
            >
              {scope.original_filename}
              <Icon name="close" />
            </button>
          )}
        </section>
        {busy && (
          <p role="status">
            Processing video. This request can take several minutes.
          </p>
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
