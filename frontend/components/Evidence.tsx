"use client";

import { useState } from "react";
import { assetUrl } from "@/lib/api";
import type { Evidence, ImageInfo } from "@/types";
import { Modal } from "@/components/ui";
import ImageViewer from "@/components/ImageViewer";

export function EvidenceGrid({ items, onSelect, max = 12 }: { items: Evidence[]; onSelect?: (e: Evidence) => void; max?: number }) {
  if (!items.length) return null;
  return (
    <ul className="grid grid-cols-3 gap-2 sm:grid-cols-4 md:grid-cols-6">
      {items.slice(0, max).map((e) => (
        <li key={`${e.patch_id}-${e.query ?? ""}`}>
          <button onClick={() => onSelect?.(e)} className="group block w-full text-left" aria-label={`Open patch ${e.patch_id}, similarity ${e.score.toFixed(3)}`}>
            <div className="survey-frame"><span className="tick-bl" /><span className="tick-br" />
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={assetUrl(e.thumb_url)} alt={`Patch ${e.patch_id}`} loading="lazy" className="aspect-square w-full border border-line object-cover transition-opacity group-hover:opacity-85" />
            </div>
            <div className="mt-1 font-mono text-[10px] leading-tight text-mute">{e.patch_id}</div>
            <div className="text-[11px] tabular-nums">sim {e.score.toFixed(3)}{e.label ? <span className="text-mute"> · {e.label}</span> : null}</div>
          </button>
        </li>
      ))}
    </ul>
  );
}

/** Patch viewer: the full image with the patch region outlined. */
export function EvidenceModal({ evidence, image, onClose }: { evidence: Evidence | null; image: ImageInfo | undefined; onClose: () => void }) {
  return (
    <Modal open={!!evidence} onClose={onClose} title={evidence ? `Patch ${evidence.patch_id}` : "Patch"} wide>
      {evidence && (
        <div className="grid gap-4 md:grid-cols-[1fr_220px]">
          {image ? <ImageViewer image={image} highlights={[evidence]} controls={false} className="h-[420px]" /> : <p className="text-sm text-mute">The source image is no longer available.</p>}
          <dl className="space-y-3 text-sm">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={assetUrl(evidence.thumb_url)} alt="" className="w-full border border-line" />
            <div><dt className="meta-label">Similarity (cosine)</dt><dd className="tabular-nums">{evidence.score.toFixed(4)}</dd></div>
            <div><dt className="meta-label">Region (working pixels)</dt><dd className="tabular-nums">x {evidence.bbox.x}, y {evidence.bbox.y}, {evidence.bbox.w}×{evidence.bbox.h}</dd></div>
            {evidence.label && <div><dt className="meta-label">Land-cover label (model estimate)</dt><dd>{evidence.label}</dd></div>}
            {evidence.query && <div><dt className="meta-label">Retrieved for</dt><dd>{evidence.query}</dd></div>}
            <p className="text-xs text-mute">CLIP similarities are usually 0.15 to 0.35. Compare them relatively; they are not probabilities.</p>
          </dl>
        </div>
      )}
    </Modal>
  );
}

export function useEvidenceModal(images: ImageInfo[]) {
  const [sel, setSel] = useState<Evidence | null>(null);
  const modal = <EvidenceModal evidence={sel} image={images.find((i) => i.id === sel?.image_id)} onClose={() => setSel(null)} />;
  return { open: setSel, modal };
}
