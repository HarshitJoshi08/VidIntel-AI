/// <reference types="vite/client" />
export type Sensitivity = "broad" | "balanced" | "strict";

export type Video = {
  id: string;
  original_filename: string;
  uploaded_at: string;
  duration_ms: number;
  processed_frame_count: number;
  status: "queued" | "processing" | "completed" | "failed";
  error_code: string | null;
};
export type Match = Pick<Video, "original_filename" | "duration_ms"> & {
  point_id: string;
  video_id: string;
  timestamp_seconds: number;
  thumbnail_url: string;
  playback_url: string;
  score: number;
};

const base = (
  import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000"
).replace(/\/+$/, "");
export const media = (path: string) =>
  path.startsWith("/api/videos/") ? base + path : undefined;

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`${base}/api/${path}`, options).catch(() => {
    throw new Error(
      "Cannot reach VidIntel. Check the API server and frontend origin.",
    );
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(
      typeof data?.detail === "string"
        ? data.detail
        : response.status === 422
          ? "Check your input and try again."
          : `Request failed (HTTP ${response.status}). Try again.`,
    );
  }
  if (!response.headers.get("content-type")?.includes("application/json"))
    throw new Error("Check the configured API address.");
  return response.json();
}

export const pageSize = 12;
export const api = {
  list: (offset: number, signal: AbortSignal) =>
    request<Video[]>(`videos?limit=${pageSize + 1}&offset=${offset}`, {
      signal,
    }),
  upload(
    file: File,
    report: (percent: number | null) => void,
    signal: AbortSignal,
  ) {
    return new Promise<Video>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      const abort = () => xhr.abort();
      xhr.open("POST", `${base}/api/videos`);
      xhr.responseType = "json";
      xhr.timeout = 15 * 60 * 1000;
      // Upload events measure multipart transfer only. Wait for the API's 201.
      xhr.upload.onprogress = ({ lengthComputable, loaded, total }) => {
        if (lengthComputable && total)
          report(Math.floor((100 * loaded) / total));
      };
      xhr.upload.onload = () => report(100);
      xhr.onerror = xhr.ontimeout = () =>
        reject(
          new Error(
            "Upload connection lost or timed out. Refresh the library before retrying.",
          ),
        );
      xhr.onabort = () =>
        reject(
          new Error("Upload stopped. Refresh the library before retrying."),
        );
      xhr.onload = () => {
        const data = xhr.response;
        if (xhr.status === 201 && data?.id && data.status === "queued")
          resolve(data);
        else
          reject(
            new Error(
              typeof data?.detail === "string"
                ? data.detail
                : `Upload could not be confirmed (HTTP ${xhr.status}). Refresh before retrying.`,
            ),
          );
      };
      xhr.onloadend = () => signal.removeEventListener("abort", abort);
      signal.addEventListener("abort", abort);
      const body = new FormData();
      body.append("file", file);
      xhr.send(body);
    });
  },
  process: (id: string) =>
    request<Video>(`videos/${encodeURIComponent(id)}/process`, {
      method: "POST",
    }),
  search: (
    query: string,
    video_id: string | undefined,
    sensitivity: Sensitivity,
    signal: AbortSignal,
  ) =>
    request<Match[]>("search", {
      signal,
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, limit: 12, video_id, sensitivity }),
    }),
};
