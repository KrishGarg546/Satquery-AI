export type MeasurementKind = "computed" | "model_estimate" | "metadata";

export interface Measurement {
  label: string;
  value: number | string;
  unit: string;
  kind: MeasurementKind;
  method: string;
  image_id?: string | null;
}

export interface BBox { x: number; y: number; w: number; h: number }

export interface Evidence {
  image_id: string;
  patch_id: string;
  idx: number;
  score: number;
  rank: number;
  bbox: BBox;
  thumb_url: string;
  label?: string | null;
  query?: string | null;
}

export interface LandCoverClass { name: string; group: string; color: string; percent: number; patches: number }
export interface LandCover { classes: LandCoverClass[]; groups: Record<string, number>; method: string }
export interface CoverageStat { pixels: number; valid_pixels: number; percent: number; method: string }

export interface ImageInfo {
  id: string;
  filename: string;
  file_format: string;
  file_size: number;
  is_sample: boolean;
  status: "uploaded" | "processing" | "ready" | "failed";
  stage: string;
  progress: number;
  error: string | null;
  index_status: "none" | "ready" | "unavailable" | "failed";
  index_message: string | null;
  orig_width: number;
  orig_height: number;
  width: number;
  height: number;
  scale: number;
  band_count: number;
  patch_count: number;
  metadata: Record<string, any>;
  geo: Record<string, any> | null;
  coverage: { vegetation: CoverageStat; water: CoverageStat } | null;
  landcover: LandCover | null;
  caption: { text: string; model: string } | null;
  created_at: string;
  preview_url: string;
  thumb_url: string;
}

export interface ToolResult {
  tool: string;
  ok: boolean;
  summary: string;
  image_id: string | null;
  data: Record<string, any>;
  measurements: Measurement[];
  evidence: Evidence[];
  limitations: string[];
  artifacts: Record<string, string>;
  duration_ms: number;
}

export interface TraceEvent {
  type: "intent" | "tool" | "synthesis" | "evidence";
  status?: "running" | "done" | "error" | "skipped" | "fallback";
  name?: string;
  detail?: string;
  index?: number;
  args?: Record<string, unknown>;
  reason?: string;
  duration_ms?: number;
  intent?: string;
  router?: string;
  caveats?: string[];
  evidence_count?: number;
  items?: Evidence[];
}

export interface ChatStructured {
  intent: string | null;
  router: string | null;
  plan: { tool: string; args: Record<string, unknown>; reason: string; optional?: boolean }[];
  caveats: string[];
  tools: { tool: string; ok: boolean; summary: string; duration_ms: number; image_id?: string | null }[];
  measurements: Measurement[];
  evidence: Evidence[];
  limitations: string[];
  artifacts: { tool: string; name: string; url: string; image_id?: string | null }[];
  llm_used: boolean;
  llm_model: string | null;
  llm_note: string | null;
  trace: TraceEvent[];
}

export interface ChatMessage {
  id: number | string;
  role: "user" | "assistant";
  content: string;
  structured?: ChatStructured | null;
}

export interface SessionInfo {
  id: string;
  title: string;
  image_ids: string[];
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface ReportInfo {
  id: string;
  title: string;
  image_ids: string[];
  created_at: string;
  summary_method?: string | null;
  markdown?: string;
}

export interface CompareResult extends ToolResult {
  narrative: string | null;
  narrative_method: string | null;
}

export interface SampleInfo { name: string; size: number; description: string; synthetic: boolean }

export interface DashboardData {
  counts: { images: number; patches: number; sessions: number; messages: number; reports: number; ready_images: number };
  recent_images: { id: string; filename: string; status: string; width: number; height: number; thumb_url: string; created_at: string }[];
  recent_sessions: { id: string; title: string; image_ids: string[]; updated_at: string }[];
  activity: { type: "upload" | "chat" | "report"; title: string; at: string; ref: string }[];
}

export interface SystemInfo {
  backend: { status: string; version: string };
  ollama: {
    reachable: boolean; host: string; installed_models: string[]; llm_model: string; llm_installed: boolean;
    vision_model: string; vision_installed: boolean; router_mode: string;
  };
  embedder: { name: string; loaded: boolean; device: string; dim: number; error: string | null };
  detector: { available: boolean; reason: string | null };
  processing: Record<string, number>;
  system: Record<string, string | number | null>;
}
