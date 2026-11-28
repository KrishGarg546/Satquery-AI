"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { FileText, ImagePlus, MessagesSquare, SplitSquareHorizontal, Upload } from "lucide-react";
import { api, ApiError, assetUrl, fmtDate } from "@/lib/api";
import type { DashboardData, SampleInfo } from "@/types";
import { useImages } from "@/hooks/useImages";
import { EmptyState, ErrorState, PageHeader, Skeleton, Stat, StatusBadge } from "@/components/ui";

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

  if (err || imagesError) return <><PageHeader title="Dashboard" /><ErrorState message={err || imagesError!} onRetry={() => { load(); refresh(); }} /></>;

  const empty = data && data.counts.images === 0;
  return (
    <>
      <PageHeader
        title="Satellite imagery, in plain language"
        description="Upload imagery or a Sentinel-2 SAFE folder/ZIP, ask questions, and inspect the measurements and image patches behind each answer."
        actions={<>
          <input ref={file} type="file" hidden multiple accept=".jpg,.jpeg,.png,.tif,.tiff" onChange={(e) => startUpload(e.target.files)} />
          <input ref={safeFolder} type="file" hidden multiple accept=".jp2,.xml" onChange={(e) => { startSafeUpload(e.target.files); e.target.value = ""; }} />
          <input ref={safeZip} type="file" hidden accept=".zip" onChange={(e) => { startSafeZipUpload(e.target.files?.[0] ?? null); e.target.value = ""; }} />
          <button className="btn-ghost" disabled={uploading} onClick={() => safeFolder.current?.click()}><Upload size={16} /> Upload SAFE folder</button>
          <button className="btn-ghost" disabled={uploading} onClick={() => safeZip.current?.click()}><Upload size={16} /> Upload SAFE ZIP</button>
          <button className="btn-primary" onClick={() => file.current?.click()}><Upload size={16} /> Upload image</button>
        </>}
      />

      {!data ? (
        <div className="grid gap-4 md:grid-cols-4"><Skeleton className="h-24" /><Skeleton className="h-24" /><Skeleton className="h-24" /><Skeleton className="h-24" /></div>
      ) : (
        <div className="card grid grid-cols-2 divide-line sm:grid-cols-4 sm:divide-x">
          <Stat label="Images uploaded" value={data.counts.images} hint={`${data.counts.ready_images} ready`} />
          <Stat label="Patches indexed" value={data.counts.patches.toLocaleString()} />
          <Stat label="Conversations" value={data.counts.sessions} hint={`${data.counts.messages} messages`} />
          <Stat label="Reports" value={data.counts.reports} />
        </div>
      )}

      {empty && (
        <div className="mt-6">
          <EmptyState title="No imagery yet" body="Upload a satellite or aerial image, or load a sample scene to see the full workflow: processing, patch retrieval, agent steps and a report.">
            <button className="btn-primary" onClick={() => file.current?.click()}><Upload size={16} /> Upload image</button>
            {samples.slice(0, 1).map((s) => <button key={s.name} className="btn-ghost" onClick={() => useSample(s.name)}><ImagePlus size={16} /> Load sample scene</button>)}
          </EmptyState>
        </div>
      )}

      <section className="mt-8">
        <h2 className="mb-3 text-sm font-semibold text-mute">Quick start</h2>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {[
            { href: "/explorer", icon: ImagePlus, title: "Explore an image", body: "Zoom, overlay vegetation or water, run analysis tools." },
            { href: "/assistant", icon: MessagesSquare, title: "Ask a question", body: "Chat with an image and inspect the agent's steps." },
            { href: "/compare", icon: SplitSquareHorizontal, title: "Compare two images", body: "Difference heatmap and coverage side by side." },
            { href: "/reports", icon: FileText, title: "Generate a report", body: "Export a structured analysis as PDF or Markdown." },
          ].map(({ href, icon: I, title, body }) => (
            <Link key={href} href={href} className="card group flex gap-3 p-4 transition-colors hover:border-contour/60">
              <I size={20} className="mt-0.5 shrink-0 text-contour" />
              <div><div className="font-medium">{title}</div><p className="mt-0.5 text-sm text-mute">{body}</p></div>
            </Link>
          ))}
        </div>
      </section>

      <div className="mt-8 grid gap-8 xl:grid-cols-[1.6fr_1fr]">
        <section>
          <h2 className="mb-3 text-sm font-semibold text-mute">Recent images</h2>
          {!data ? <Skeleton className="h-40" /> : data.recent_images.length === 0 ? (
            <p className="text-sm text-mute">Images you upload will appear here.</p>
          ) : (
            <ul className="grid grid-cols-2 gap-4 md:grid-cols-3">
              {data.recent_images.map((i) => {
                const full = images.find((x) => x.id === i.id);
                return (
                  <li key={i.id}>
                    <Link href="/explorer" onClick={() => select(i.id)} className="block">
                      <div className="survey-frame"><span className="tick-bl" /><span className="tick-br" />
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        {i.status === "ready" ? <img src={assetUrl(i.thumb_url)} alt={i.filename} className="aspect-[4/3] w-full border border-line bg-basin object-cover" onError={(e) => ((e.target as HTMLImageElement).style.visibility = "hidden")} /> : <div className="skeleton aspect-[4/3] w-full border border-line bg-basin" />}
                      </div>
                      <div className="mt-2 truncate text-sm">{i.filename}</div>
                      <div className="flex items-center justify-between text-xs text-mute">
                        <span>{i.width && i.height ? `${i.width}×${i.height}` : "…"}</span>
                        {full ? <StatusBadge image={full} /> : <span>{i.status}</span>}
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
                {samples.map((s) => (
                  <li key={s.name} className="card flex items-center justify-between gap-3 px-4 py-3">
                    <div className="min-w-0"><div className="truncate text-sm font-medium">{s.name}</div><p className="text-xs text-mute">{s.description}</p></div>
                    <button className="btn-ghost shrink-0" onClick={() => useSample(s.name)}>Load</button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>

        <section>
          <h2 className="mb-3 text-sm font-semibold text-mute">Recent activity</h2>
          {!data ? <Skeleton className="h-40" /> : data.activity.length === 0 ? (
            <p className="text-sm text-mute">Uploads, conversations and reports will be listed here.</p>
          ) : (
            <ul className="card divide-y divide-line">
              {data.activity.map((a, i) => (
                <li key={i}>
                  <Link href={a.type === "chat" ? "/assistant" : a.type === "report" ? `/reports?id=${a.ref}` : "/explorer"} className="flex items-start justify-between gap-3 px-4 py-3 text-sm hover:bg-raised/50">
                    <span className="line-clamp-2">{a.title}</span>
                    <span className="shrink-0 text-xs text-mute">{fmtDate(a.at)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </>
  );
}
