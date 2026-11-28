"use client";

import { AlertTriangle, CheckCircle2, ChevronDown } from "lucide-react";
import type { Evidence, ToolResult } from "@/types";
import { KindBadge } from "@/components/ui";
import { LandCoverChart } from "@/components/Charts";
import { EvidenceGrid } from "@/components/Evidence";

export const TOOL_LABELS: Record<string, string> = {
  analyze_image: "Scene description",
  detect_objects: "Objects",
  classify_land_cover: "Land cover",
  retrieve_image_patches: "Patch retrieval",
  estimate_vegetation_coverage: "Vegetation coverage",
  estimate_water_coverage: "Water coverage",
  compare_images: "Image comparison",
  extract_geospatial_metadata: "Geospatial metadata",
  generate_analysis_report: "Report",
};

export function MeasurementList({ items }: { items: ToolResult["measurements"] }) {
  if (!items.length) return null;
  return (
    <ul className="space-y-1.5">
      {items.map((m, i) => (
        <li key={`${m.label}-${i}`} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5 text-sm" title={m.method}>
          <span className="text-mute">{m.label}</span>
          <span className="flex items-center gap-2">
            <span className="font-medium tabular-nums">{typeof m.value === "number" ? m.value.toLocaleString(undefined, { maximumFractionDigits: 2 }) : m.value} {m.unit}</span>
            <KindBadge kind={m.kind} />
          </span>
        </li>
      ))}
    </ul>
  );
}

export function Limitations({ items }: { items: string[] }) {
  if (!items.length) return null;
  return (
    <details className="group text-xs text-mute">
      <summary className="flex cursor-pointer list-none items-center gap-1 hover:text-ink">
        <ChevronDown size={13} className="transition-transform group-open:rotate-180" /> Limitations ({items.length})
      </summary>
      <ul className="mt-1.5 list-disc space-y-1 pl-5">{items.map((l, i) => <li key={i}>{l}</li>)}</ul>
    </details>
  );
}

export default function ToolResultCard({ result, onEvidence, action }: { result: ToolResult; onEvidence?: (e: Evidence) => void; action?: React.ReactNode }) {
  return (
    <section className="card space-y-3 p-4">
      <div className="flex items-start justify-between gap-3">
        <h3 className="flex items-center gap-2 text-sm font-semibold">
          {result.ok ? <CheckCircle2 size={15} className="text-ok" /> : <AlertTriangle size={15} className="text-danger" />}
          {TOOL_LABELS[result.tool] ?? result.tool}
        </h3>
        <span className="text-xs tabular-nums text-mute">{(result.duration_ms / 1000).toFixed(1)} s</span>
      </div>
      <p className="text-sm leading-relaxed">{result.summary}</p>
      {result.tool === "classify_land_cover" && result.data.classes && <LandCoverChart classes={result.data.classes} />}
      <MeasurementList items={result.measurements} />
      {result.evidence.length > 0 && <EvidenceGrid items={result.evidence} onSelect={onEvidence} />}
      <Limitations items={result.limitations} />
      {action}
    </section>
  );
}
