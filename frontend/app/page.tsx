"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowDownRight, ArrowUpRight, Compass, FileText, ImagePlus, Layers3,
  Leaf, MessagesSquare, Settings, SplitSquareHorizontal, Upload,
  type LucideIcon,
} from "lucide-react";
import { api, ApiError, assetUrl, fmtDate } from "@/lib/api";
import type { DashboardData, SampleInfo } from "@/types";
import { useImages } from "@/hooks/useImages";
import { EmptyState, ErrorState, Skeleton, Stat, StatusBadge } from "@/components/ui";

const WORKSPACE_LINKS: {
  href: string;
  label: string;
  title: string;
  description: string;
  detail: string;
  icon: LucideIcon;
}[] = [
  {
    href: "/explorer", label: "01 / INSPECT", title: "Image Explorer",
    description: "Inspect scenes, overlays, geospatial metadata and evidence patches.",
    detail: "RGB · NDVI · MAP CONTEXT", icon: ImagePlus,
  },
  {
    href: "/assistant", label: "02 / ASK", title: "AI Assistant",
    description: "Ask questions and follow the image tools and patches behind an answer.",
    detail: "QUESTIONS · RETRIEVAL", icon: MessagesSquare,
  },
  {
    href: "/compare", label: "03 / COMPARE", title: "Compare scenes",
    description: "Review visual differences and computed coverage side by side.",
    detail: "TWO SCENES · DIFFERENCE", icon: SplitSquareHorizontal,
  },
  {
    href: "/reports", label: "04 / SHARE", title: "Reports",
    description: "Gather measurements, evidence and caveats into an exportable report.",
    detail: "PDF · MARKDOWN", icon: FileText,
  },
  {
    href: "/settings", label: "05 / CONFIGURE", title: "Settings",
    description: "Check service status and see which analysis models are available.",
    detail: "CONNECTIONS · MODELS", icon: Settings,
  },
];

function SceneIllustration() {
  return (
    <div className="relative mx-auto w-full max-w-[590px]">
      <div className="absolute -inset-5 rounded-full bg-contour/10 blur-3xl" />
      <div className="relative overflow-hidden rounded-lg border border-line bg-basin p-2 shadow-2xl shadow-black/30">
        <div className="mb-2 flex items-center justify-between px-2 py-1.5">
          <div className="flex items-center gap-2 text-[10px] font-medium uppercase tracking-[0.18em] text-mute">
            <span className="h-1.5 w-1.5 rounded-full bg-ok" /> Scene workspace
          </div>
          <span className="rounded border border-line px-2 py-1 text-[9px] tracking-[0.12em] text-mute">ILLUSTRATIVE</span>
        </div>
        <div className="survey-frame relative overflow-hidden rounded-sm border border-line bg-[#1A302B]">
          <svg viewBox="0 0 600 390" className="block aspect-[1.52/1] w-full" role="img" aria-label="Illustrative satellite-inspired map of fields, waterways and terrain">
            <defs>
              <linearGradient id="terrain" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0" stopColor="#73845D" />
                <stop offset="0.52" stopColor="#3E6655" />
                <stop offset="1" stopColor="#203C3B" />
              </linearGradient>
              <pattern id="mapGrid" width="52" height="52" patternUnits="userSpaceOnUse">
                <path d="M 52 0 L 0 0 0 52" fill="none" stroke="#D7E4C8" strokeOpacity=".09" strokeWidth="1" />
              </pattern>
              <linearGradient id="water" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0" stopColor="#8AAE9F" />
                <stop offset="1" stopColor="#426F70" />
              </linearGradient>
            </defs>
            <rect width="600" height="390" fill="url(#terrain)" />
            <path d="M0 64 114 0h135l-42 102-125 29L0 116Z" fill="#89936A" opacity=".82" />
            <path d="m270 0 124 0-43 87-105 45-39-30Z" fill="#B38C58" opacity=".76" />
            <path d="m404 0 196 0v102l-110 30-115-45Z" fill="#668469" opacity=".92" />
            <path d="m0 171 99-31 118 25-25 108-136 24L0 248Z" fill="#456F55" />
            <path d="m235 140 127-43 111 48-27 96-124 34-111-45Z" fill="#A47D4C" opacity=".78" />
            <path d="m493 145 107-27v145l-75 50-96-32 17-86Z" fill="#537B5A" />
            <path d="m49 310 129-25 116 38-16 67H0v-53Z" fill="#8C8B61" />
            <path d="m327 283 119-37 105 42 49-25v127H286Z" fill="#55775B" />
            <path d="M-20 190c97-48 158-9 230 16s116 9 173-17 126-35 238 3" fill="none" stroke="url(#water)" strokeWidth="33" opacity=".9" />
            <path d="M-20 190c97-48 158-9 230 16s116 9 173-17 126-35 238 3" fill="none" stroke="#B4C7A4" strokeOpacity=".4" strokeWidth="2" />
            <path d="M67 42 39 125l67 8 22-73Zm85 61-12 53 77 16 28-65Zm107-75-38 72 76 20 35-63Zm99 29-31 67 83 28 37-64Zm127 4-20 57 82 27 27-66ZM26 211l80-27 45 67-54 63-88-19Zm183-30 91-25 34 50-56 69-84-29Zm215 6 61 4 22 62-76 25-49-39Z" fill="none" stroke="#E1D1A0" strokeOpacity=".42" strokeWidth="1.5" />
            <path d="M0 0h600v390H0z" fill="url(#mapGrid)" />
            <g fill="none" stroke="#D2D9BD" strokeOpacity=".22" strokeWidth="1">
              <path d="M-30 82c82 28 112-37 194-11s103 66 182 42 119-83 282-33" />
              <path d="M-32 96c81 29 112-37 193-10s103 66 182 41 120-82 283-32" />
              <path d="M-35 110c81 30 112-36 193-9s103 66 182 40 120-81 283-31" />
              <path d="M-28 304c107-34 161 49 249 26s126-58 220-29 120 24 191-6" />
              <path d="M-26 319c107-34 161 49 249 26s126-58 220-29 120 24 191-6" />
              <path d="M-24 334c107-34 161 49 249 26s126-58 220-29 120 24 191-6" />
            </g>
            <circle cx="345" cy="184" r="8" fill="#E0B25E" />
            <circle cx="345" cy="184" r="17" fill="none" stroke="#E0B25E" strokeOpacity=".72" />
          </svg>
          <div className="absolute left-3 top-3 rounded border border-white/15 bg-[#0E1B26]/85 px-2.5 py-2 backdrop-blur">
            <div className="text-[9px] uppercase tracking-[0.15em] text-mute">Natural colour</div>
            <div className="mt-0.5 text-xs font-medium text-ink">B04 / B03 / B02</div>
          </div>
          <div className="absolute bottom-3 right-3 flex items-center gap-2 rounded border border-white/15 bg-[#0E1B26]/85 px-2.5 py-2 backdrop-blur">
            <Leaf size={14} className="text-[#A7C888]" />
            <div><div className="text-[9px] uppercase tracking-[0.15em] text-mute">Vegetation index</div><div className="text-xs font-medium text-ink">NDVI · B08 / B04</div></div>
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 px-2 pb-1 pt-3 text-[10px] uppercase tracking-[0.12em] text-mute">
          <span>Geospatial context preserved</span><span>Sentinel-2 · 10 m bands</span>
        </div>
      </div>
      <div className="absolute -bottom-4 -left-4 hidden items-center gap-2 rounded border border-line bg-panel px-3 py-2 text-xs shadow-xl sm:flex">
        <Layers3 size={15} className="text-contour" /><span>From pixels to evidence</span>
      </div>
    </div>
  );
}

export default function Dashboard() {
  const router = useRouter();
  const { images, uploadFiles, uploadSentinel2Safe, uploadSentinel2Zip, loadSample, select, error: imagesError, refresh, uploading } = useImages();
  const [data, setData] = useState<DashboardData | null>(null);
  const [samples, setSamples] = useState<SampleInfo[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const safeFolder = useRef<HTMLInputElement>(null);
  const safeZip = useRef<HTMLInputElement>(null);

  const load = () => api.dashboard().then((d) => { setData(d); setErr(null); }).catch((e) => setErr(e instanceof ApiError ? e.message : "Could not load the dashboard."));
  useEffect(() => { load(); api.samples().then(setSamples).catch(() => {}); }, [images.length]);
  useEffect(() => { safeFolder.current?.setAttribute("webkitdirectory", ""); }, []);

  const startUpload = async (files: FileList | null) => {
    if (!files?.length) return;
    const done = await uploadFiles(files);
    if (done[0]) router.push("/explorer");
  };
  const startSafeUpload = async (files: FileList | null) => {
    if (!files?.length) return;
    const image = await uploadSentinel2Safe(files);
    if (image) router.push("/explorer");
  };
  const startSafeZipUpload = async (file: File | null) => {
    if (!file) return;
    const image = await uploadSentinel2Zip(file);
    if (image) router.push("/explorer");
  };
  const useSample = async (name: string) => { const img = await loadSample(name); if (img) router.push("/explorer"); };

  const connectionError = err || imagesError;
  const empty = data && data.counts.images === 0;
  return (
    <div className="mx-auto max-w-[1500px]">
      <section aria-labelledby="landing-title" className="relative isolate overflow-hidden rounded-lg border border-line bg-panel px-5 py-7 sm:px-8 sm:py-9 xl:px-11 xl:py-11">
        <div className="pointer-events-none absolute inset-0 -z-10 bg-[radial-gradient(ellipse_at_18%_4%,rgba(224,178,94,0.12),transparent_42%),linear-gradient(135deg,rgba(26,48,64,0.6),transparent_62%)]" />
        <div className="pointer-events-none absolute inset-0 -z-10 opacity-[0.13] [background-image:linear-gradient(rgba(141,163,177,0.3)_1px,transparent_1px),linear-gradient(90deg,rgba(141,163,177,0.3)_1px,transparent_1px)] [background-size:44px_44px] [mask-image:linear-gradient(90deg,black,transparent_72%)]" />
        <div className="grid items-center gap-9 lg:grid-cols-[1.03fr_0.97fr] xl:gap-12">
          <div className="max-w-2xl">
            <div className="mb-5 inline-flex items-center gap-2 rounded-full border border-contour/30 bg-contour/10 px-3 py-1.5 text-[10px] font-medium uppercase tracking-[0.17em] text-contour">
              <Compass size={13} /> Satellite image intelligence
            </div>
            <h1 id="landing-title" className="max-w-[680px] text-4xl font-semibold leading-[1.08] tracking-[-0.04em] text-ink sm:text-5xl xl:text-[3.65rem]">
              Look closer.<br />Ask better questions <span className="text-contour">about Earth.</span>
            </h1>
            <p className="mt-5 max-w-xl text-sm leading-6 text-mute sm:text-base sm:leading-7">
              SatQuery turns satellite and aerial imagery into an explorable workspace. Inspect a scene, trace the evidence behind an answer, and carry geospatial context through your analysis.
            </p>
            <div className="mt-7 flex flex-wrap gap-2.5">
              <input ref={safeFolder} type="file" hidden multiple accept=".jp2,.xml" onChange={(e) => { const files = e.target.files; void startSafeUpload(files); e.currentTarget.value = ""; }} />
              <input ref={safeZip} type="file" hidden accept=".zip" onChange={(e) => { const picked = e.target.files?.[0] ?? null; void startSafeZipUpload(picked); e.currentTarget.value = ""; }} />
              <input ref={file} type="file" hidden multiple accept=".jpg,.jpeg,.png,.tif,.tiff" onChange={(e) => { const picked = e.target.files; void startUpload(picked); e.currentTarget.value = ""; }} />
              <button className="btn-primary !px-4 !py-2.5" disabled={uploading} onClick={() => safeFolder.current?.click()}>
                <Upload size={16} /> Upload SAFE folder <ArrowUpRight size={15} />
              </button>
              <button className="btn-ghost !px-4 !py-2.5" disabled={uploading} onClick={() => safeZip.current?.click()}>
                Upload SAFE ZIP
              </button>
              <button className="btn-quiet !px-3 !py-2.5" disabled={uploading} onClick={() => file.current?.click()}>
                Add an image
              </button>
            </div>
            <p className="mt-3 text-xs text-mute">Sentinel-2 L2A · B02/B03/B04/B08 at 10 m · 200 MiB upload limit</p>
            <div className="mt-7 flex flex-wrap gap-x-5 gap-y-2 border-t border-line/80 pt-4 text-xs text-mute">
              <span className="inline-flex items-center gap-2"><span className="h-1.5 w-1.5 rounded-full bg-ok" /> Geospatial metadata</span>
              <span className="inline-flex items-center gap-2"><span className="h-1.5 w-1.5 rounded-full bg-contour" /> Evidence-linked answers</span>
              <span className="inline-flex items-center gap-2"><span className="h-1.5 w-1.5 rounded-full bg-[#A7C888]" /> NDVI and coverage tools</span>
            </div>
          </div>
          <SceneIllustration />
        </div>
      </section>

      <section aria-label="Analysis workflow" className="mt-5 grid gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-3">
        {[
          { n: "01", title: "Bring in a scene", body: "Upload common rasters or a Sentinel-2 SAFE product." },
          { n: "02", title: "Inspect the evidence", body: "Explore image patches, masks, metadata and derived layers." },
          { n: "03", title: "Ask, compare, share", body: "Query scenes, compare imagery and export a report." },
        ].map((step) => (
          <div key={step.n} className="bg-panel px-5 py-4 sm:px-6">
            <div className="text-[10px] font-medium tracking-[0.18em] text-contour">{step.n} / WORKFLOW</div>
            <h2 className="mt-2 text-sm font-semibold text-ink">{step.title}</h2>
            <p className="mt-1 text-xs leading-5 text-mute">{step.body}</p>
          </div>
        ))}
      </section>

      <section aria-labelledby="workspace-title" className="mt-10">
        <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
          <div><p className="meta-label uppercase tracking-[0.16em]">Navigate the workspace</p><h2 id="workspace-title" className="mt-1 text-xl font-semibold tracking-tight text-ink">One scene, several ways to understand it.</h2></div>
          <Link href="/explorer" className="inline-flex items-center gap-1.5 text-xs text-contour hover:text-[#ECC272]">Open Image Explorer <ArrowUpRight size={14} /></Link>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
          {WORKSPACE_LINKS.map(({ href, label, title, description, detail, icon: Icon }) => (
            <Link key={href} href={href} className="group card flex min-h-[190px] flex-col p-4 transition-colors hover:border-contour/60 hover:bg-raised/40">
              <div className="flex items-center justify-between"><span className="text-[9px] font-medium tracking-[0.14em] text-contour">{label}</span><ArrowUpRight size={15} className="text-mute transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-contour" /></div>
              <Icon size={20} className="mt-5 text-ink" />
              <h3 className="mt-3 text-sm font-semibold text-ink">{title}</h3>
              <p className="mt-1 flex-1 text-xs leading-5 text-mute">{description}</p>
              <div className="mt-4 border-t border-line pt-3 text-[9px] tracking-[0.12em] text-mute">{detail}</div>
            </Link>
          ))}
        </div>
      </section>

      <section aria-label="Workspace overview" className="mt-10">
        <div className="mb-3 flex items-center justify-between gap-3">
          <div><p className="meta-label uppercase tracking-[0.16em]">Your workspace</p><h2 className="mt-1 text-lg font-semibold text-ink">Analysis at a glance</h2></div>
          <span className="hidden items-center gap-1.5 text-[10px] uppercase tracking-[0.14em] text-mute sm:inline-flex"><Layers3 size={13} /> Live project activity</span>
        </div>
        {connectionError ? (
          <ErrorState message={connectionError} onRetry={() => { load(); refresh(); }} />
        ) : !data ? (
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4"><Skeleton className="h-24" /><Skeleton className="h-24" /><Skeleton className="h-24" /><Skeleton className="h-24" /></div>
        ) : (
          <div className="card grid grid-cols-2 divide-line sm:grid-cols-4 sm:divide-x">
            <Stat label="Images uploaded" value={data.counts.images} hint={`${data.counts.ready_images} ready`} />
            <Stat label="Patches indexed" value={data.counts.patches.toLocaleString()} />
            <Stat label="Conversations" value={data.counts.sessions} hint={`${data.counts.messages} messages`} />
            <Stat label="Reports" value={data.counts.reports} />
          </div>
        )}
      </section>

      {empty && (
        <div className="mt-5">
          <EmptyState title="Your image workspace is ready" body="Start with a Sentinel-2 product, an individual raster, or a sample scene. Your uploads will appear here as they are processed.">
            <button className="btn-primary" disabled={uploading} onClick={() => safeFolder.current?.click()}><Upload size={16} /> Choose SAFE folder</button>
            {samples.slice(0, 1).map((sample) => <button key={sample.name} className="btn-ghost" onClick={() => useSample(sample.name)}>Load sample scene</button>)}
          </EmptyState>
        </div>
      )}

      <div className="mt-10 grid gap-8 xl:grid-cols-[1.6fr_1fr]">
        <section aria-labelledby="recent-images-title">
          <div className="mb-3 flex items-end justify-between gap-3"><div><p className="meta-label uppercase tracking-[0.16em]">Continue exploring</p><h2 id="recent-images-title" className="mt-1 text-lg font-semibold text-ink">Recent images</h2></div><Link href="/explorer" className="text-xs text-contour hover:text-[#ECC272]">View explorer →</Link></div>
          {!data ? <Skeleton className="h-40" /> : data.recent_images.length === 0 ? (
            <p className="card px-4 py-5 text-sm text-mute">Images you upload will appear here.</p>
          ) : (
            <ul className="grid grid-cols-2 gap-4 md:grid-cols-3">
              {data.recent_images.map((image) => {
                const full = images.find((item) => item.id === image.id);
                return (
                  <li key={image.id}>
                    <Link href="/explorer" onClick={() => select(image.id)} className="block">
                      <div className="survey-frame"><span className="tick-bl" /><span className="tick-br" />
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        {image.status === "ready" ? <img src={assetUrl(image.thumb_url)} alt={image.filename} className="aspect-[4/3] w-full border border-line bg-basin object-cover" onError={(e) => ((e.target as HTMLImageElement).style.visibility = "hidden")} /> : <div className="skeleton aspect-[4/3] w-full border border-line bg-basin" />}
                      </div>
                      <div className="mt-2 truncate text-sm">{image.filename}</div>
                      <div className="flex items-center justify-between text-xs text-mute">
                        <span>{image.width && image.height ? `${image.width}×${image.height}` : "…"}</span>
                        {full ? <StatusBadge image={full} /> : <span>{image.status}</span>}
                      </div>
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
          {samples.length > 0 && (
            <div className="mt-6">
              <h3 className="mb-2 text-sm font-semibold text-mute">Sample imagery</h3>
              <ul className="space-y-2">
                {samples.map((sample) => (
                  <li key={sample.name} className="card flex items-center justify-between gap-3 px-4 py-3">
                    <div className="min-w-0"><div className="truncate text-sm font-medium">{sample.name}</div><p className="text-xs text-mute">{sample.description}</p></div>
                    <button className="btn-ghost shrink-0" onClick={() => useSample(sample.name)}>Load</button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>

        <section aria-labelledby="activity-title">
          <div className="mb-3"><p className="meta-label uppercase tracking-[0.16em]">Your work, in sequence</p><h2 id="activity-title" className="mt-1 text-lg font-semibold text-ink">Recent activity</h2></div>
          {!data ? <Skeleton className="h-40" /> : data.activity.length === 0 ? (
            <p className="card px-4 py-5 text-sm text-mute">Uploads, conversations and reports will be listed here.</p>
          ) : (
            <ul className="card divide-y divide-line">
              {data.activity.map((activity, index) => (
                <li key={`${activity.type}-${activity.ref}-${index}`}>
                  <Link href={activity.type === "chat" ? "/assistant" : activity.type === "report" ? `/reports?id=${activity.ref}` : "/explorer"} className="flex items-start justify-between gap-3 px-4 py-3 text-sm hover:bg-raised/50">
                    <span className="line-clamp-2">{activity.title}</span>
                    <span className="shrink-0 text-xs text-mute">{fmtDate(activity.at)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
          <Link href="/reports" className="mt-4 flex items-center justify-between rounded border border-line px-4 py-3 text-xs text-mute transition-colors hover:border-contour/50 hover:text-ink">
            <span className="inline-flex items-center gap-2"><FileText size={15} className="text-contour" />Turn a scene analysis into a report</span><ArrowDownRight size={15} />
          </Link>
        </section>
      </div>

      <footer className="mt-12 flex flex-wrap items-center justify-between gap-3 border-t border-line py-5 text-[10px] text-mute">
        <span>SatQuery AI · Satellite imagery, with the evidence in view.</span>
        <span>Model labels are estimates; measured outputs remain identified in context.</span>
      </footer>
    </div>
  );
}
