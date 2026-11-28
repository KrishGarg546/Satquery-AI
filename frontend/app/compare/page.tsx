"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Loader2, SplitSquareHorizontal } from "lucide-react";
import { api, ApiError, assetUrl } from "@/lib/api";
import type { CompareResult, ImageInfo } from "@/types";
import { useImages } from "@/hooks/useImages";
import { useToast } from "@/components/Toaster";
import { EmptyState, ErrorState, PageHeader } from "@/components/ui";
import ImagePicker from "@/components/ImagePicker";
import { CompareChart } from "@/components/Charts";
import { Limitations, MeasurementList } from "@/components/ToolResultCard";

type Tab = "side" | "swipe" | "diff";

function Frame({ src, alt, label }: { src: string; alt: string; label: string }) {
  return (
    <figure>
      <div className="survey-frame"><span className="tick-bl" /><span className="tick-br" />
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={assetUrl(src)} alt={alt} className="max-h-[480px] w-full border border-line bg-basin object-contain" />
      </div>
      <figcaption className="mt-1.5 text-xs text-mute">{label}</figcaption>
    </figure>
  );
}

function Swipe({ a, b }: { a: ImageInfo; b: ImageInfo }) {
  const [pos, setPos] = useState(50);
  const box = useRef<HTMLDivElement>(null);
  const move = (clientX: number) => { const r = box.current!.getBoundingClientRect(); setPos(Math.min(100, Math.max(0, ((clientX - r.left) / r.width) * 100))); };
  return (
    <div>
      <div className="survey-frame"><span className="tick-bl" /><span className="tick-br" />
        <div ref={box} className="relative mx-auto aspect-[4/3] max-h-[520px] w-full touch-none select-none overflow-hidden border border-line bg-basin"
             onPointerMove={(e) => e.buttons === 1 && move(e.clientX)} onPointerDown={(e) => move(e.clientX)}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={assetUrl(b.preview_url)} alt={`Image B: ${b.filename}`} className="absolute inset-0 h-full w-full object-contain" draggable={false} />
          <div className="absolute inset-0 overflow-hidden" style={{ clipPath: `inset(0 ${100 - pos}% 0 0)` }}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={assetUrl(a.preview_url)} alt={`Image A: ${a.filename}`} className="absolute inset-0 h-full w-full object-contain" draggable={false} />
          </div>
          <div className="pointer-events-none absolute inset-y-0 w-0.5 bg-contour" style={{ left: `${pos}%` }} />
        </div>
      </div>
      <label className="mt-3 block text-xs text-mute">Reveal: A on the left, B on the right
        <input type="range" min={0} max={100} value={pos} onChange={(e) => setPos(Number(e.target.value))} className="mt-1 w-full accent-[#E0B25E]" aria-label="Swipe position" />
      </label>
    </div>
  );
}

export default function Compare() {
  const toast = useToast();
  const { images, loading, error, refresh, primaryId, secondaryId, select, selectSecondary } = useImages();
  const [result, setResult] = useState<CompareResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<Tab>("side");
  const a = images.find((i) => i.id === primaryId && i.status === "ready");
  const b = images.find((i) => i.id === secondaryId && i.status === "ready");
  useEffect(() => setResult(null), [primaryId, secondaryId]);

  const run = async () => {
    if (!a || !b) return;
    setBusy(true);
    try { setResult(await api.compare(a.id, b.id)); }
    catch (e) { toast.error(e instanceof ApiError ? e.message : "Comparison failed."); }
    finally { setBusy(false); }
  };

  if (error) return <><PageHeader title="Compare" /><ErrorState message={error} onRetry={refresh} /></>;
  const ready = images.filter((i) => i.status === "ready");
  const vd = result?.data?.visual_difference;
  const cov = result?.data?.coverage;
  const chartRows = cov?.a?.vegetation && cov?.b?.vegetation ? [
    { name: "Vegetation", A: +cov.a.vegetation.percent.toFixed(1), B: +cov.b.vegetation.percent.toFixed(1) },
    { name: "Water", A: +cov.a.water.percent.toFixed(1), B: +cov.b.water.percent.toFixed(1) },
  ] : [];
  const meta = result?.data?.metadata;

  return (
    <>
      <PageHeader title="Compare workspace" description="Compare two images by measured coverage and visual difference. This shows how the images differ; it does not prove that anything changed on the ground." />
      {!loading && ready.length < 2 ? (
        <EmptyState title="You need two processed images" body="Upload a second image, or load both sample scenes from the dashboard. Sample B differs from A by design.">
          <Link href="/" className="btn-primary">Go to dashboard</Link>
        </EmptyState>
      ) : (
        <>
          <div className="mb-5 flex flex-wrap items-end gap-3">
            <ImagePicker label="Image A" value={primaryId} images={images} onChange={select} exclude={secondaryId} />
            <ImagePicker label="Image B" value={secondaryId} images={images} onChange={selectSecondary} exclude={primaryId} />
            <button className="btn-primary" onClick={run} disabled={!a || !b || busy}>{busy ? <Loader2 size={16} className="animate-spin" /> : <SplitSquareHorizontal size={16} />} Run comparison</button>
          </div>

          {a && b ? (
            <div className="grid gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
              <section>
                <div className="mb-3 flex gap-1 rounded border border-line p-0.5 text-sm" role="tablist">
                  {([["side", "Side by side"], ["swipe", "Swipe"], ["diff", "Difference"]] as [Tab, string][]).map(([id, label]) => (
                    <button key={id} role="tab" aria-selected={tab === id} disabled={id === "diff" && !result?.ok} onClick={() => setTab(id)}
                            className={`flex-1 rounded px-3 py-1.5 transition-colors disabled:opacity-40 ${tab === id ? "bg-contour text-basin" : "text-mute hover:bg-raised hover:text-ink"}`}>{label}</button>
                  ))}
                </div>
                {tab === "side" && <div className="grid gap-4 sm:grid-cols-2"><Frame src={a.preview_url} alt={a.filename} label={`A: ${a.filename}`} /><Frame src={b.preview_url} alt={b.filename} label={`B: ${b.filename}`} /></div>}
                {tab === "swipe" && <Swipe a={a} b={b} />}
                {tab === "diff" && result?.artifacts.difference_overlay && <Frame src={`${result.artifacts.difference_overlay}&t=${result.duration_ms}`} alt="Visual difference heatmap" label="Differences above the threshold are tinted, brighter means a larger difference" />}
                {!result && <p className="mt-4 text-sm text-mute">Run the comparison to see the difference heatmap, coverage chart and summary.</p>}
              </section>

              <section className="space-y-4">
                {busy && <div className="card space-y-2 p-4"><div className="skeleton h-4 w-2/3" /><div className="skeleton h-4 w-full" /><div className="skeleton h-4 w-5/6" /></div>}
                {result && !result.ok && <ErrorState message={result.summary} />}
                {result?.ok && (
                  <>
                    <div className="card space-y-2 p-4">
                      <h2 className="text-sm font-semibold">Summary</h2>
                      {result.narrative ? <p className="text-sm leading-relaxed">{result.narrative}</p> : null}
                      <p className={`text-sm leading-relaxed ${result.narrative ? "text-mute" : ""}`}>{result.summary}</p>
                      <p className="text-xs text-mute">{result.narrative ? `Narrative by ${result.narrative_method}. Numbers below are computed from the images.` : `Narrative unavailable (${result.narrative_method ?? "LLM off"}); showing the computed summary.`}</p>
                    </div>
                    {chartRows.length > 0 && <div className="card p-4"><h2 className="mb-2 text-sm font-semibold">Coverage, % of valid pixels</h2><CompareChart rows={chartRows} /></div>}
                    <div className="card p-4"><h2 className="mb-3 text-sm font-semibold">Measurements</h2><MeasurementList items={result.measurements} /></div>
                    {vd && (
                      <div className="card p-4"><h2 className="mb-2 text-sm font-semibold">Where the images differ most</h2>
                        <ul className="space-y-1 text-sm">{vd.regions.slice(0, 4).map((r: { name: string; changed_percent: number }) => (
                          <li key={r.name} className="flex justify-between"><span className="text-mute">{r.name}</span><span className="tabular-nums">{r.changed_percent.toFixed(0)}% of cell</span></li>))}</ul>
                      </div>
                    )}
                    {meta && (
                      <div className="card p-4"><h2 className="mb-2 text-sm font-semibold">Metadata</h2>
                        <table className="w-full text-sm"><thead className="text-left text-xs text-mute"><tr><th></th><th>A</th><th>B</th></tr></thead><tbody>
                          <tr><td className="text-mute">Dimensions</td><td>{meta.dimensions[0].join("×")}</td><td>{meta.dimensions[1].join("×")}</td></tr>
                          <tr><td className="text-mute">Bands</td><td>{meta.bands[0]}</td><td>{meta.bands[1]}</td></tr>
                          <tr><td className="text-mute">Format</td><td>{meta.format[0]}</td><td>{meta.format[1]}</td></tr>
                          <tr><td className="text-mute">Georeferenced</td><td>{meta.georeferenced[0] ? "yes" : "no"}</td><td>{meta.georeferenced[1] ? "yes" : "no"}</td></tr>
                        </tbody></table>
                      </div>
                    )}
                    <Limitations items={result.limitations} />
                  </>
                )}
              </section>
            </div>
          ) : <EmptyState compact title="Choose two images" body="Select image A and image B above." />}
        </>
      )}
    </>
  );
}
