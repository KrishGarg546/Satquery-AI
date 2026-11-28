"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Download, FileText, Loader2, Plus, Trash2 } from "lucide-react";
import { api, ApiError, fmtDate } from "@/lib/api";
import type { ReportInfo } from "@/types";
import { useImages } from "@/hooks/useImages";
import { useToast } from "@/components/Toaster";
import { EmptyState, ErrorState, Modal, PageHeader, Skeleton } from "@/components/ui";
import ImagePicker from "@/components/ImagePicker";
import Markdown from "@/components/Markdown";

function Reports() {
  const toast = useToast();
  const router = useRouter();
  const params = useSearchParams();
  const selectedId = params.get("id");
  const { images, primaryId, secondaryId, select, selectSecondary } = useImages();
  const [list, setList] = useState<ReportInfo[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [current, setCurrent] = useState<ReportInfo | null>(null);
  const [loadingDoc, setLoadingDoc] = useState(false);
  const [dialog, setDialog] = useState(false);
  const [creating, setCreating] = useState(false);

  const load = useCallback(() => api.reports().then((r) => { setList(r); setError(null); }).catch((e) => setError(e instanceof ApiError ? e.message : "Could not load reports.")), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!selectedId) { setCurrent(null); return; }
    setLoadingDoc(true);
    api.report(selectedId).then(setCurrent).catch((e) => { toast.error(e instanceof ApiError ? e.message : "Could not open the report."); setCurrent(null); }).finally(() => setLoadingDoc(false));
  }, [selectedId, toast]);

  const create = async () => {
    if (!primaryId) return;
    setCreating(true);
    try {
      const r = await api.createReport(primaryId, secondaryId ?? undefined);
      toast.success("Report generated.");
      setDialog(false); await load(); router.push(`/reports?id=${r.id}`);
    } catch (e) { toast.error(e instanceof ApiError ? e.message : "Report generation failed."); }
    finally { setCreating(false); }
  };
  const remove = async (id: string) => {
    if (!confirm("Delete this report?")) return;
    try { await api.deleteReport(id); if (id === selectedId) router.push("/reports"); load(); } catch (e) { toast.error(e instanceof ApiError ? e.message : "Could not delete."); }
  };

  if (error) return <><PageHeader title="Reports" /><ErrorState message={error} onRetry={load} /></>;
  const ready = images.filter((i) => i.status === "ready");

  return (
    <>
      <PageHeader title="Reports" description="Structured analysis reports: overview, scene, objects, land cover, vegetation and water, evidence patches and limitations."
        actions={<button className="btn-primary" onClick={() => setDialog(true)} disabled={ready.length === 0}><Plus size={16} /> New report</button>} />
      <div className="grid gap-6 lg:grid-cols-[280px_minmax(0,1fr)]">
        <aside>
          {!list ? <Skeleton className="h-24" /> : list.length === 0 ? <p className="text-sm text-mute">No reports yet.{ready.length === 0 ? " Upload an image first." : ""}</p> : (
            <ul className="space-y-2">
              {list.map((r) => (
                <li key={r.id} className={`card flex items-start gap-1 p-2.5 ${r.id === selectedId ? "!border-contour" : ""}`}>
                  <button className="min-w-0 flex-1 text-left" onClick={() => router.push(`/reports?id=${r.id}`)}>
                    <div className="line-clamp-2 text-sm">{r.title}</div><div className="mt-0.5 text-xs text-mute">{fmtDate(r.created_at)}</div>
                  </button>
                  <button className="btn-quiet !p-1.5" aria-label="Delete report" onClick={() => remove(r.id)}><Trash2 size={14} /></button>
                </li>
              ))}
            </ul>
          )}
        </aside>
        <section className="min-w-0">
          {loadingDoc ? <Skeleton className="h-96" /> : current ? (
            <article className="card p-5 sm:p-7">
              <div className="mb-4 flex flex-wrap gap-2 border-b border-line pb-4">
                <a className="btn-ghost" href={api.reportExportUrl(current.id, "pdf")}><Download size={15} /> PDF</a>
                <a className="btn-ghost" href={api.reportExportUrl(current.id, "md")}><Download size={15} /> Markdown</a>
                <span className="ml-auto self-center text-xs text-mute">Summary by {current.summary_method}</span>
              </div>
              <Markdown>{current.markdown ?? ""}</Markdown>
            </article>
          ) : (
            <EmptyState title="Select or create a report" body="Reports run the full toolset on an image (or a pair of images) and export as PDF or Markdown."><FileText size={0} /></EmptyState>
          )}
        </section>
      </div>
      <Modal open={dialog} onClose={() => !creating && setDialog(false)} title="New report">
        <div className="space-y-4">
          <ImagePicker label="Image" value={primaryId} images={images} onChange={select} />
          <ImagePicker label="Second image (adds a comparison section)" value={secondaryId} images={images} allowNone exclude={primaryId} onChange={selectSecondary} />
          <p className="text-xs text-mute">Generating a report captions the image with the local vision model and runs several retrievals. Expect up to a minute on a laptop.</p>
          <div className="flex justify-end gap-2">
            <button className="btn-quiet" onClick={() => setDialog(false)} disabled={creating}>Cancel</button>
            <button className="btn-primary" onClick={create} disabled={!primaryId || creating}>{creating && <Loader2 size={15} className="animate-spin" />} {creating ? "Generating…" : "Generate report"}</button>
          </div>
        </div>
      </Modal>
    </>
  );
}

export default function ReportsPage() {
  return <Suspense fallback={<Skeleton className="h-64" />}><Reports /></Suspense>;
}
