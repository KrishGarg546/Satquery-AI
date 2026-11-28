"use client";

import { useEffect, useRef, type ReactNode } from "react";
import Link from "next/link";
import { AlertTriangle, CheckCircle2, Loader2, X, XCircle } from "lucide-react";
import type { ImageInfo, MeasurementKind } from "@/types";

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 max-w-2xl text-sm text-mute">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`skeleton ${className}`} aria-hidden />;
}

export function EmptyState({ title, body, children, compact }: { title: string; body?: string; children?: ReactNode; compact?: boolean }) {
  return (
    <div className={`graticule relative flex flex-col items-center justify-center rounded border border-dashed border-line text-center ${compact ? "px-4 py-8" : "px-6 py-16"}`}>
      <svg width="44" height="44" viewBox="0 0 44 44" fill="none" aria-hidden className="mb-3 text-contour">
        <circle cx="22" cy="22" r="13" stroke="currentColor" strokeWidth="1.5" />
        <circle cx="22" cy="22" r="5" stroke="currentColor" strokeWidth="1.5" />
        <path d="M22 2v12M22 30v12M2 22h12M30 22h12" stroke="currentColor" strokeWidth="1.5" />
      </svg>
      <h3 className="text-base font-medium">{title}</h3>
      {body && <p className="mt-1 max-w-md text-sm text-mute">{body}</p>}
      {children && <div className="mt-4 flex flex-wrap justify-center gap-2">{children}</div>}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex items-start gap-3 rounded border border-danger/40 bg-danger/10 px-4 py-3 text-sm">
      <AlertTriangle size={18} className="mt-0.5 shrink-0 text-danger" />
      <div className="flex-1">
        <p>{message}</p>
        {onRetry && <button onClick={onRetry} className="mt-2 text-contour underline-offset-2 hover:underline">Try again</button>}
      </div>
    </div>
  );
}

export function StatusBadge({ image }: { image: Pick<ImageInfo, "status" | "stage" | "progress" | "index_status"> }) {
  if (image.status === "ready") {
    const degraded = image.index_status !== "ready";
    return (
      <span className={`inline-flex items-center gap-1 text-xs ${degraded ? "text-contour" : "text-ok"}`}
            title={degraded ? "Ready, but patch embeddings are unavailable (retrieval and land cover are off)." : "Ready"}>
        <CheckCircle2 size={13} /> {degraded ? "Ready, no embeddings" : "Ready"}
      </span>
    );
  }
  if (image.status === "failed") return <span className="inline-flex items-center gap-1 text-xs text-danger"><XCircle size={13} /> Failed</span>;
  return (
    <span className="inline-flex items-center gap-1 text-xs text-water">
      <Loader2 size={13} className="animate-spin" /> {image.stage} {Math.round(image.progress * 100)}%
    </span>
  );
}

const KIND_STYLE: Record<MeasurementKind, { label: string; cls: string; hint: string }> = {
  computed: { label: "computed", cls: "border-ok/50 text-ok", hint: "Deterministic pixel or metadata arithmetic" },
  model_estimate: { label: "model estimate", cls: "border-contour/50 text-contour", hint: "Produced by a neural model; approximate" },
  metadata: { label: "metadata", cls: "border-water/50 text-water", hint: "Read directly from the file" },
};
export function KindBadge({ kind }: { kind: MeasurementKind }) {
  const k = KIND_STYLE[kind];
  return <span title={k.hint} className={`rounded-full border px-2 py-px text-[11px] ${k.cls}`}>{k.label}</span>;
}

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    ref.current?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-label={title}
           className={`card max-h-[90vh] w-full overflow-auto p-5 ${wide ? "max-w-4xl" : "max-w-lg"}`}>
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold">{title}</h2>
          <button onClick={onClose} aria-label="Close dialog" className="btn-quiet !p-1.5"><X size={16} /></button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function LinkButton({ href, children, primary }: { href: string; children: ReactNode; primary?: boolean }) {
  return <Link href={href} className={primary ? "btn-primary" : "btn-ghost"}>{children}</Link>;
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="px-5 py-4">
      <div className="text-2xl font-semibold tabular-nums">{value}</div>
      <div className="meta-label mt-0.5">{label}</div>
      {hint && <div className="mt-1 text-xs text-mute/80">{hint}</div>}
    </div>
  );
}
