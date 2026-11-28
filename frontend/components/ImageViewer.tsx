"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Grid3x3, Maximize, ZoomIn, ZoomOut } from "lucide-react";
import { api, assetUrl } from "@/lib/api";
import type { Evidence, ImageInfo } from "@/types";

export type Overlay = "none" | "vegetation" | "water" | "landcover";
const OVERLAYS: { id: Overlay; label: string }[] = [
  { id: "none", label: "Image" }, { id: "vegetation", label: "Vegetation" },
  { id: "water", label: "Water" }, { id: "landcover", label: "Land cover" },
];

interface Props {
  image: ImageInfo;
  overlay?: Overlay;
  onOverlayChange?: (o: Overlay) => void;
  highlights?: Evidence[];
  controls?: boolean;
  className?: string;
}

export default function ImageViewer({ image, overlay = "none", onOverlayChange, highlights = [], controls = true, className = "h-[520px]" }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [view, setView] = useState({ s: 1, x: 0, y: 0 });
  const drag = useRef<{ px: number; py: number; x: number; y: number } | null>(null);
  const [grid, setGrid] = useState(false);
  const [patches, setPatches] = useState<{ x: number; y: number; w: number; h: number }[]>([]);
  const [overlayFailed, setOverlayFailed] = useState(false);
  const W = image.width, H = image.height;

  const fit = useCallback(() => {
    const el = box.current;
    if (!el || !W || !H) return;
    const s = Math.min(el.clientWidth / W, el.clientHeight / H) * 0.96;
    setView({ s, x: (el.clientWidth - W * s) / 2, y: (el.clientHeight - H * s) / 2 });
  }, [W, H]);

  useEffect(() => {
    fit();
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    return () => ro.disconnect();
  }, [fit, image.id]);

  const zoomAt = useCallback((factor: number, cx?: number, cy?: number) => {
    setView((v) => {
      const el = box.current;
      const px = cx ?? (el ? el.clientWidth / 2 : 0), py = cy ?? (el ? el.clientHeight / 2 : 0);
      const s = Math.min(16, Math.max(0.05, v.s * factor));
      const k = s / v.s;
      return { s, x: px - (px - v.x) * k, y: py - (py - v.y) * k };
    });
  }, []);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomAt(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left, e.clientY - r.top);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [zoomAt]);

  useEffect(() => {
    if (!grid || patches.length) return;
    api.patches(image.id).then(setPatches).catch(() => setGrid(false));
  }, [grid, image.id, patches.length]);
  useEffect(() => { setPatches([]); setOverlayFailed(false); }, [image.id]);
  useEffect(() => setOverlayFailed(false), [overlay]);

  const onKey = (e: React.KeyboardEvent) => {
    const step = 40;
    if (e.key === "+" || e.key === "=") zoomAt(1.2);
    else if (e.key === "-") zoomAt(1 / 1.2);
    else if (e.key === "0") fit();
    else if (e.key === "ArrowLeft") setView((v) => ({ ...v, x: v.x + step }));
    else if (e.key === "ArrowRight") setView((v) => ({ ...v, x: v.x - step }));
    else if (e.key === "ArrowUp") setView((v) => ({ ...v, y: v.y + step }));
    else if (e.key === "ArrowDown") setView((v) => ({ ...v, y: v.y - step }));
    else return;
    e.preventDefault();
  };

  const showOverlay = overlay !== "none" && !overlayFailed;
  const lc = overlay === "landcover" ? image.landcover?.classes.filter((c) => c.percent > 0.5) : null;

  return (
    <div className="flex flex-col gap-2">
      {controls && (
        <div className="flex flex-wrap items-center gap-2">
          {onOverlayChange && (
            <div className="flex overflow-hidden rounded border border-line" role="group" aria-label="Overlay">
              {OVERLAYS.map((o) => (
                <button key={o.id} onClick={() => onOverlayChange(o.id)} aria-pressed={overlay === o.id}
                        className={`px-3 py-1.5 text-xs transition-colors ${overlay === o.id ? "bg-contour text-basin" : "text-mute hover:bg-raised hover:text-ink"}`}>
                  {o.label}
                </button>
              ))}
            </div>
          )}
          <div className="ml-auto flex items-center gap-1">
            <button className="btn-quiet !p-1.5" onClick={() => setGrid((g) => !g)} aria-pressed={grid} title="Show patch grid"><Grid3x3 size={16} className={grid ? "text-contour" : ""} /></button>
            <button className="btn-quiet !p-1.5" onClick={() => zoomAt(1 / 1.25)} aria-label="Zoom out"><ZoomOut size={16} /></button>
            <span className="w-12 text-center text-xs tabular-nums text-mute">{Math.round(view.s * 100)}%</span>
            <button className="btn-quiet !p-1.5" onClick={() => zoomAt(1.25)} aria-label="Zoom in"><ZoomIn size={16} /></button>
            <button className="btn-quiet !p-1.5" onClick={fit} aria-label="Fit to view"><Maximize size={16} /></button>
          </div>
        </div>
      )}
      <div className="survey-frame">
        <span className="tick-bl" /><span className="tick-br" />
        <div
          ref={box} tabIndex={0} onKeyDown={onKey} aria-label={`${image.filename}. Scroll to zoom, drag to pan, plus and minus keys zoom.`}
          className={`relative cursor-grab touch-none select-none overflow-hidden border border-line bg-basin active:cursor-grabbing ${className}`}
          onPointerDown={(e) => { (e.target as Element).setPointerCapture?.(e.pointerId); drag.current = { px: e.clientX, py: e.clientY, x: view.x, y: view.y }; }}
          onPointerMove={(e) => { const d = drag.current; if (d) setView((v) => ({ ...v, x: d.x + e.clientX - d.px, y: d.y + e.clientY - d.py })); }}
          onPointerUp={() => { drag.current = null; }}
          onDoubleClick={fit}
        >
          <div style={{ width: W, height: H, transform: `translate(${view.x}px, ${view.y}px) scale(${view.s})`, transformOrigin: "0 0", position: "absolute" }}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={assetUrl(image.preview_url)} alt={image.filename} width={W} height={H} draggable={false}
                 style={{ width: W, height: H, imageRendering: view.s > 3 ? "pixelated" : "auto", maxWidth: "none" }} />
            {showOverlay && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={assetUrl(`/api/images/${image.id}/overlay/${overlay}.png`)} alt="" draggable={false} onError={() => setOverlayFailed(true)}
                   style={{ position: "absolute", inset: 0, width: W, height: H, maxWidth: "none", imageRendering: "pixelated", pointerEvents: "none" }} />
            )}
            {(grid || highlights.length > 0) && (
              <svg width={W} height={H} style={{ position: "absolute", inset: 0, pointerEvents: "none" }}>
                {grid && patches.map((p, i) => (
                  <rect key={i} x={p.x} y={p.y} width={p.w} height={p.h} fill="none" stroke="#E0B25E" strokeOpacity={0.35} strokeWidth={1} vectorEffect="non-scaling-stroke" />
                ))}
                {highlights.map((h) => (
                  <g key={h.patch_id}>
                    <rect x={h.bbox.x} y={h.bbox.y} width={h.bbox.w} height={h.bbox.h} fill="#E0B25E" fillOpacity={0.18} stroke="#E0B25E" strokeWidth={2} vectorEffect="non-scaling-stroke" />
                  </g>
                ))}
              </svg>
            )}
          </div>
          {overlayFailed && overlay !== "none" && (
            <div className="absolute left-3 top-3 rounded bg-basin/90 px-2.5 py-1.5 text-xs text-contour">
              This overlay is not available for the image (land cover needs patch embeddings).
            </div>
          )}
          {lc && lc.length > 0 && (
            <ul className="absolute bottom-3 left-3 max-h-40 overflow-auto rounded border border-line bg-basin/90 px-3 py-2 text-xs">
              <li className="mb-1 text-mute">Approx. CLIP patch-label share; not measured area</li>
              {lc.map((c) => (
                <li key={c.name} className="flex items-center gap-2 py-0.5">
                  <span className="h-2.5 w-2.5 rounded-sm" style={{ background: c.color }} />{c.name} <span className="text-mute">{c.percent.toFixed(0)}%</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
