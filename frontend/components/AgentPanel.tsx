"use client";

import { AlertTriangle, CheckCircle2, CircleDashed, Loader2, MinusCircle, Route, Sparkles } from "lucide-react";
import type { TraceEvent } from "@/types";
import { TOOL_LABELS } from "@/components/ToolResultCard";

function Icon({ status }: { status?: string }) {
  switch (status) {
    case "running": return <Loader2 size={15} className="animate-spin text-water" />;
    case "done": return <CheckCircle2 size={15} className="text-ok" />;
    case "error": return <AlertTriangle size={15} className="text-danger" />;
    case "skipped": return <MinusCircle size={15} className="text-mute" />;
    case "fallback": return <AlertTriangle size={15} className="text-contour" />;
    default: return <CircleDashed size={15} className="text-mute" />;
  }
}

/** Collapse the raw event stream into one row per step (latest status wins). */
function fold(events: TraceEvent[]) {
  let intent: TraceEvent | undefined;
  const tools = new Map<number, TraceEvent>();
  let synthesis: TraceEvent | undefined;
  for (const e of events) {
    if (e.type === "intent") intent = e;
    else if (e.type === "tool" && e.index !== undefined) tools.set(e.index, { ...tools.get(e.index), ...e });
    else if (e.type === "synthesis") synthesis = e;
  }
  return { intent, tools: [...tools.entries()].sort((a, b) => a[0] - b[0]).map(([, v]) => v), synthesis };
}

const argText = (a?: Record<string, unknown>) =>
  a ? Object.entries(a).filter(([k, v]) => k !== "image_id" && v != null).map(([k, v]) => `${k}=${Array.isArray(v) ? v.join("|") : String(v)}`).join(", ") : "";

export default function AgentPanel({ events, running }: { events: TraceEvent[]; running: boolean }) {
  const { intent, tools, synthesis } = fold(events);
  if (!events.length) {
    return (
      <div className="px-4 py-8 text-center text-sm text-mute">
        <Route className="mx-auto mb-2 text-contour" size={22} />
        Ask a question to watch the agent choose tools, run them and write the answer.
      </div>
    );
  }
  return (
    <ol className="space-y-3 p-4 text-sm" aria-live="polite" aria-busy={running}>
      <li className="flex gap-2.5">
        <Icon status={intent?.status} />
        <div>
          <div className="font-medium">Interpreted intent</div>
          <div className="text-xs text-mute">{intent?.intent ? <><span className="text-contour">{intent.intent}</span> (planner: {intent.router})</> : "Reading the question"}</div>
          {intent?.caveats?.map((c) => <p key={c} className="mt-1 text-xs text-contour">{c}</p>)}
        </div>
      </li>
      {tools.map((t) => (
        <li key={t.index} className="flex gap-2.5">
          <Icon status={t.status} />
          <div className="min-w-0 flex-1">
            <div className="flex items-baseline justify-between gap-2">
              <span className="font-medium">{TOOL_LABELS[t.name ?? ""] ?? t.name}</span>
              {t.duration_ms !== undefined && <span className="text-xs tabular-nums text-mute">{(t.duration_ms / 1000).toFixed(1)} s</span>}
            </div>
            <div className="font-mono text-[11px] text-mute">{t.name}({argText(t.args)})</div>
            {t.reason && <div className="text-xs text-mute">{t.reason}{t.status === "skipped" ? ". Skipped: optional evidence unavailable" : ""}</div>}
            {t.status !== "running" && t.detail && <div className="mt-1 line-clamp-3 text-xs">{t.detail}</div>}
            {!!t.evidence_count && <div className="mt-0.5 text-xs text-ok">{t.evidence_count} evidence patches</div>}
          </div>
        </li>
      ))}
      {synthesis && (
        <li className="flex gap-2.5">
          <Icon status={synthesis.status} />
          <div>
            <div className="flex items-center gap-1.5 font-medium"><Sparkles size={13} className="text-contour" /> Final response</div>
            <div className="text-xs text-mute">{synthesis.status === "running" ? synthesis.name : synthesis.detail}</div>
          </div>
        </li>
      )}
    </ol>
  );
}
