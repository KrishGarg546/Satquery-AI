import type {
  ChatStructured, CompareResult, DashboardData, ImageInfo, ReportInfo, SampleInfo, SessionInfo, SystemInfo,
  ToolResult, TraceEvent, ChatMessage,
} from "@/types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  code: string;
  status: number;
  constructor(message: string, code = "error", status = 0) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

/** Turn a backend-relative URL ("/api/...") into an absolute one. */
export const assetUrl = (path: string) => (path.startsWith("http") ? path : `${API_URL}${path}`);

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new ApiError(
      `Cannot reach the SatQuery backend at ${API_URL}. Start it with scripts/run_backend.sh.`, "backend_offline");
  }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    let code = "error";
    try {
      const body = await res.json();
      if (body?.error) { msg = body.error.message; code = body.error.code; }
    } catch { /* non-JSON error body */ }
    throw new ApiError(msg, code, res.status);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

const json = (body: unknown): RequestInit => ({
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

export const api = {
  health: () => request<{ status: string }>("/api/health"),
  system: () => request<SystemInfo>("/api/system"),
  checkEmbedder: () => request<{ ok: boolean; message?: string }>("/api/system/check-embedder", { method: "POST" }),
  dashboard: () => request<DashboardData>("/api/dashboard"),

  images: () => request<ImageInfo[]>("/api/images"),
  image: (id: string) => request<ImageInfo>(`/api/images/${id}`),
  upload: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<ImageInfo>("/api/images", { method: "POST", body: fd });
  },
  uploadSentinel2Safe: (files: FileList | File[]) => {
    const fd = new FormData();
    for (const file of Array.from(files)) {
      const relativePath = (file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name;
      fd.append("files", file, relativePath);
    }
    return request<ImageInfo>("/api/images/sentinel2-safe", { method: "POST", body: fd });
  },
  uploadSentinel2Zip: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<ImageInfo>("/api/images/sentinel2-safe/zip", { method: "POST", body: fd });
  },
  deleteImage: (id: string) => request<void>(`/api/images/${id}`, { method: "DELETE" }),
  reindex: (id: string) => request<ImageInfo>(`/api/images/${id}/reindex`, { method: "POST" }),
  patches: (id: string) =>
    request<{ patch_id: string; idx: number; x: number; y: number; w: number; h: number; label: string | null }[]>(
      `/api/images/${id}/patches`),
  runTool: (id: string, tool: string, body: Record<string, unknown> = {}) =>
    request<ToolResult>(`/api/images/${id}/tools/${tool}`, json(body)),
  samples: () => request<SampleInfo[]>("/api/samples"),
  loadSample: (name: string) => request<ImageInfo>(`/api/samples/${encodeURIComponent(name)}/load`, { method: "POST" }),

  sessions: () => request<SessionInfo[]>("/api/sessions"),
  sessionMessages: (id: string) =>
    request<{ session: SessionInfo; messages: ChatMessage[] }>(`/api/sessions/${id}/messages`),
  deleteSession: (id: string) => request<void>(`/api/sessions/${id}`, { method: "DELETE" }),

  compare: (a: string, b: string) => request<CompareResult>("/api/compare", json({ image_a: a, image_b: b })),

  reports: () => request<ReportInfo[]>("/api/reports"),
  report: (id: string) => request<ReportInfo>(`/api/reports/${id}`),
  createReport: (image_id: string, image_id_b?: string) =>
    request<ReportInfo>("/api/reports", json({ image_id, image_id_b: image_id_b || null })),
  deleteReport: (id: string) => request<void>(`/api/reports/${id}`, { method: "DELETE" }),
  reportExportUrl: (id: string, format: "md" | "pdf") => `${API_URL}/api/reports/${id}/export?format=${format}`,
};

export type StreamEvent =
  | (TraceEvent & { type: "intent" | "tool" | "synthesis" | "evidence" })
  | { type: "token"; text: string }
  | { type: "token_reset" }
  | { type: "final"; result: ChatStructured & { session_id: string; message_id: number; answer: string } }
  | { type: "error"; code: string; message: string };

/** POST /api/chat/stream and call onEvent for every Server-Sent Event. */
export async function streamChat(
  body: { message: string; session_id?: string | null; image_ids?: string[] },
  onEvent: (e: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}/api/chat/stream`, { ...json(body), signal });
  } catch (e) {
    if ((e as Error).name === "AbortError") return;
    throw new ApiError(`Cannot reach the SatQuery backend at ${API_URL}.`, "backend_offline");
  }
  if (!res.ok || !res.body) {
    let msg = `Request failed (${res.status})`;
    try { msg = (await res.json())?.error?.message ?? msg; } catch { /* ignore */ }
    throw new ApiError(msg, "error", res.status);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, i).trim();
      buf = buf.slice(i + 2);
      if (chunk.startsWith("data:")) onEvent(JSON.parse(chunk.slice(5).trim()) as StreamEvent);
    }
  }
}

export const fmtBytes = (n: number) =>
  n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : n > 1e3 ? `${(n / 1e3).toFixed(0)} KB` : `${n} B`;

export const fmtDate = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
