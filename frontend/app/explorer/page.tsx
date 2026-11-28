"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { FileText, Loader2, MessagesSquare, RefreshCw, Search, Trash2 } from "lucide-react";
import { api, ApiError, assetUrl, fmtBytes } from "@/lib/api";
import type { ImageInfo, ToolResult } from "@/types";
import { useImages } from "@/hooks/useImages";
import { useToast } from "@/components/Toaster";
import { EmptyState, ErrorState, PageHeader, Skeleton, StatusBadge } from "@/components/ui";
import UploadDropzone from "@/components/UploadDropzone";
import ImageViewer, { type Overlay } from "@/components/ImageViewer";
import ToolResultCard from "@/components/ToolResultCard";
import { useEvidenceModal } from "@/components/Evidence";

const TOOLS: { tool: string; label: string; overlay?: Overlay }[] = [
  { tool: "analyze_image", label: "Describe scene" },
  { tool: "classify_land_cover", label: "Land cover", overlay: "landcover" },
  { tool: "estimate_vegetation_coverage", label: "Vegetation", overlay: "vegetation" },
  { tool: "estimate_water_coverage", label: "Water", overlay: "water" },
  { tool: "detect_objects", label: "Objects" },
  { tool: "extract_geospatial_metadata", label: "Geospatial" },
];

function MetadataPanel({ image }: { image: ImageInfo }) {
  const m = image.metadata;
  const rows: [string, string][] = [
    ["File", `${image.filename} (${image.file_format.toUpperCase()}, ${fmtBytes(image.file_size)})`],
    ["Dimensions", `${image.orig_width} × ${image.orig_height} px (${m.megapixels ?? "?"} MP)`],
    ["Working size", `${image.width} × ${image.height} px${image.scale < 1 ? `, downscaled to ${(image.scale * 100).toFixed(0)}%` : ""}`],
    ["Bands", String(image.band_count)],
    ["Patches", `${image.patch_count} (${m.patch_size_effective ?? "?"} px, overlap ${m.patch_overlap ?? "?"} px)`],
    ["Embedding index", image.index_status === "ready" ? "ready" : `${image.index_status}${image.index_message ? `: ${image.index_message}` : ""}`],
    ["Georeferenced", image.geo ? `yes, ${image.geo.crs}` : "no"],
  ];
  if (m.mean_rgb) rows.push(["Mean RGB", (m.mean_rgb as number[]).join(", ")]);
  const derived = m.derived_rasters as Record<string, string> | undefined;
  return (
    <div className="space-y-3">
      <dl className="space-y-2 text-sm">
        {rows.map(([k, v]) => <div key={k}><dt className="meta-label">{k}</dt><dd className="break-words">{v}</dd></div>)}
      </dl>
      {(m.notes as string[] | undefined)?.map((n) => <p key={n} className="rounded border border-contour/40 bg-contour/10 px-3 py-2 text-xs text-contour">{n}</p>)}
      {derived && (
        <div className="border-t border-line pt-3">
          <p className="meta-label mb-2">Native 10 m georeferenced GeoTIFFs</p>
          <div className="flex flex-wrap gap-2">
            <a className="btn-ghost !text-xs" href={assetUrl(derived.rgb)}>RGB composite (B04/B03/B02)</a>
            <a className="btn-ghost !text-xs" href={assetUrl(derived.ndvi)}>NDVI (B08/B04)</a>
          </div>
          <p className="mt-2 text-xs text-mute">RGB stores source values with scale and offset metadata. NDVI is float32; NoData is -9999.</p>
        </div>
      )}
    </div>
  );
}

export default function Explorer() {
  const router = useRouter();
  const toast = useToast();
  const { images, loading, error, refresh, primary, select, remove } = useImages();
  const [overlay, setOverlay] = useState<Overlay>("none");
  const [results, setResults] = useState<Record<string, ToolResult>>({});
  const [running, setRunning] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [reporting, setReporting] = useState(false);
  const { open: openEvidence, modal } = useEvidenceModal(images);

  useEffect(() => { setResults({}); setOverlay("none"); }, [primary?.id]);

  const run = async (tool: string, body: Record<string, unknown> = {}, overlayTo?: Overlay) => {
    if (!primary) return;
    setRunning(tool);
    try {
      const r = await api.runTool(primary.id, tool, body);
      setResults((prev) => ({ ...prev, [tool]: r }));
      if (r.ok && overlayTo) setOverlay(overlayTo);
      if (!r.ok) toast.error(r.summary);
      if (tool === "analyze_image") refresh();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "The tool failed.");
    } finally { setRunning(null); }
  };

  const makeReport = async () => {
    if (!primary) return;
    setReporting(true);
    try {
      const r = await api.createReport(primary.id);
      toast.success("Report generated.");
      router.push(`/reports?id=${r.id}`);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Report generation failed.");
      setReporting(false);
    }
  };

  if (error) return <><PageHeader title="Image explorer" /><ErrorState message={error} onRetry={refresh} /></>;
  const ready = primary?.status === "ready";

  return (
    <>
      <PageHeader title="Image explorer" description="Inspect an image, switch overlays, and run individual analysis tools. Every result states whether it is computed or a model estimate." />
      <div className="grid gap-6 xl:grid-cols-[260px_minmax(0,1fr)_380px]">
        <aside className="space-y-4">
          <UploadDropzone compact />
          <div>
            <h2 className="mb-2 text-sm font-semibold text-mute">Your images</h2>
            {loading ? <Skeleton className="h-20" /> : images.length === 0 ? <p className="text-sm text-mute">No images yet.</p> : (
              <ul className="space-y-2">
                {images.map((i) => (
                  <li key={i.id} className={`card flex items-center gap-2 p-2 ${i.id === primary?.id ? "!border-contour" : ""}`}>
                    <button onClick={() => select(i.id)} className="flex min-w-0 flex-1 items-center gap-2.5 text-left" aria-pressed={i.id === primary?.id}>
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      {i.status === "ready" ? <img src={assetUrl(i.thumb_url)} alt="" className="h-11 w-11 shrink-0 border border-line object-cover" /> : <div className="skeleton h-11 w-11 shrink-0" />}
                      <span className="min-w-0"><span className="block truncate text-sm">{i.filename}</span><StatusBadge image={i} /></span>
                    </button>
                    <button className="btn-quiet !p-1.5" aria-label={`Delete ${i.filename}`} onClick={() => confirm(`Delete ${i.filename}? This removes its patches, index and masks.`) && remove(i.id)}><Trash2 size={15} /></button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </aside>

        <section className="min-w-0">
          {!primary ? (
            <EmptyState title={images.length ? "Select an image" : "Nothing to explore yet"} body={images.length ? "Pick an image from the list to open it." : "Upload an image or load a sample from the dashboard."} />
          ) : primary.status === "failed" ? (
            <ErrorState message={primary.error || "Processing failed."} onRetry={() => api.reindex(primary.id).then(refresh).catch((e) => toast.error(e.message))} />
          ) : !ready ? (
            <div className="graticule flex h-[520px] flex-col items-center justify-center rounded border border-line">
              <Loader2 className="animate-spin text-contour" />
              <p className="mt-3 text-sm">Processing {primary.filename}: {primary.stage}</p>
              <div className="mt-3 h-1.5 w-56 overflow-hidden rounded bg-raised"><div className="h-full bg-contour transition-all" style={{ width: `${Math.max(5, primary.progress * 100)}%` }} /></div>
            </div>
          ) : (
            <>
              <ImageViewer image={primary} overlay={overlay} onOverlayChange={setOverlay} className="h-[min(62vh,560px)]" />
              {primary.index_status !== "ready" && (
                <p className="mt-3 rounded border border-contour/40 bg-contour/10 px-3 py-2 text-sm text-contour">
                  Patch embeddings are unavailable: {primary.index_message}{" "}
                  <button className="underline" onClick={() => api.reindex(primary.id).then(() => { toast.info("Re-indexing started."); refresh(); }).catch((e) => toast.error(e.message))}>Retry indexing</button>
                </p>
              )}
            </>
          )}
        </section>

        <aside className="space-y-4">
          {primary && ready && (
            <>
              <div className="card p-4">
                <h2 className="mb-3 text-sm font-semibold">Analysis</h2>
                <div className="grid grid-cols-2 gap-2">
                  {TOOLS.map((t) => (
                    <button key={t.tool} className="btn-ghost !justify-start" disabled={!!running} onClick={() => run(t.tool, {}, t.overlay)}>
                      {running === t.tool ? <Loader2 size={14} className="animate-spin" /> : null}{t.label}
                    </button>
                  ))}
                </div>
                <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (query.trim()) run("retrieve_image_patches", { query: query.trim(), k: 6 }); }}>
                  <input className="field" placeholder="Find patches: e.g. water bodies" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Patch search query" />
                  <button className="btn-primary !px-3" disabled={!!running || !query.trim()} aria-label="Search patches">{running === "retrieve_image_patches" ? <Loader2 size={16} className="animate-spin" /> : <Search size={16} />}</button>
                </form>
                <div className="mt-3 flex flex-wrap gap-2 border-t border-line pt-3">
                  <Link href="/assistant" className="btn-ghost"><MessagesSquare size={15} /> Ask about this image</Link>
                  <button className="btn-ghost" onClick={makeReport} disabled={reporting}>{reporting ? <Loader2 size={15} className="animate-spin" /> : <FileText size={15} />} {reporting ? "Generating…" : "Generate report"}</button>
                </div>
              </div>
              {Object.values(results).reverse().map((r) => <ToolResultCard key={r.tool} result={r} onEvidence={openEvidence} />)}
              <div className="card p-4"><h2 className="mb-3 text-sm font-semibold">Metadata</h2><MetadataPanel image={primary} /></div>
              <button className="btn-quiet w-full" onClick={() => api.reindex(primary.id).then(() => { toast.info("Re-processing started."); refresh(); }).catch((e) => toast.error(e.message))}><RefreshCw size={14} /> Re-process image</button>
            </>
          )}
        </aside>
      </div>
      {modal}
    </>
  );
}
