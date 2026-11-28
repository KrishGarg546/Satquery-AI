"use client";

import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Copy, Loader2, RefreshCw, XCircle } from "lucide-react";
import { api, ApiError, API_URL } from "@/lib/api";
import type { SystemInfo } from "@/types";
import { useToast } from "@/components/Toaster";
import { ErrorState, PageHeader, Skeleton } from "@/components/ui";

function Row({ label, value, ok }: { label: string; value: React.ReactNode; ok?: boolean }) {
  return (
    <div className="flex items-start justify-between gap-4 py-2 text-sm">
      <dt className="text-mute">{label}</dt>
      <dd className="flex items-center gap-1.5 text-right">{ok === true && <CheckCircle2 size={14} className="text-ok" />}{ok === false && <XCircle size={14} className="text-danger" />}{value}</dd>
    </div>
  );
}
const Section = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <section className="card p-5"><h2 className="mb-2 text-sm font-semibold">{title}</h2><dl className="divide-y divide-line">{children}</dl></section>
);

export default function Settings() {
  const toast = useToast();
  const [info, setInfo] = useState<SystemInfo | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);

  const load = useCallback(() => api.system().then((s) => { setInfo(s); setErr(null); }).catch((e) => { setInfo(null); setErr(e instanceof ApiError ? e.message : "Could not load system information."); }), []);
  useEffect(() => { load(); }, [load]);

  const checkEmbedder = async () => {
    setChecking(true);
    toast.info("Loading CLIP. The first run downloads about 600 MB.");
    try {
      const r = await api.checkEmbedder();
      r.ok ? toast.success("CLIP is loaded and working.") : toast.error(r.message ?? "CLIP could not be loaded.");
      load();
    } catch (e) { toast.error(e instanceof ApiError ? e.message : "Check failed."); }
    finally { setChecking(false); }
  };
  const copy = (t: string) => navigator.clipboard.writeText(t).then(() => toast.success("Copied."), () => toast.error("Copy failed."));

  if (err) return <><PageHeader title="Settings" /><ErrorState message={err} onRetry={load} /></>;
  if (!info) return <><PageHeader title="Settings" /><div className="grid gap-4 md:grid-cols-2"><Skeleton className="h-48" /><Skeleton className="h-48" /></div></>;
  const o = info.ollama;
  const sys = info.system;
  const cmds = [`ollama pull ${o.llm_model}`, `ollama pull ${o.vision_model}`];

  return (
    <>
      <PageHeader title="Settings" description="Connection status and model availability. Values come from backend/.env (variables prefixed SATQUERY_); restart the backend after editing."
        actions={<button className="btn-ghost" onClick={load}><RefreshCw size={15} /> Refresh</button>} />
      <div className="grid gap-5 lg:grid-cols-2">
        <Section title="Backend">
          <Row label="Status" value="Connected" ok />
          <Row label="API address" value={<code className="font-mono text-xs">{API_URL}</code>} />
          <Row label="Version" value={info.backend.version} />
          <Row label="Agent planner" value={o.router_mode === "llm" ? "LLM chooses tools (falls back to rules)" : "Rules (deterministic)"} />
        </Section>

        <Section title="Language models (Ollama)">
          <Row label="Ollama server" value={o.reachable ? "Reachable" : `Not reachable at ${o.host}`} ok={o.reachable} />
          <Row label="Reasoning model" value={<span className="font-mono text-xs">{o.llm_model}</span>} ok={o.reachable ? o.llm_installed : false} />
          <Row label="Vision model (captions)" value={<span className="font-mono text-xs">{o.vision_model}</span>} ok={o.reachable ? o.vision_installed : false} />
          <Row label="Installed" value={o.installed_models.length ? o.installed_models.join(", ") : "none"} />
          {(!o.reachable || !o.llm_installed || !o.vision_installed) && (
            <div className="space-y-2 py-3 text-sm">
              <p className="text-mute">{o.reachable ? "Pull the missing models:" : "Start Ollama, then pull the models:"}</p>
              {[...(o.reachable ? [] : ["ollama serve"]), ...cmds].map((c) => (
                <div key={c} className="flex items-center justify-between rounded border border-line bg-basin px-3 py-1.5"><code className="font-mono text-xs">{c}</code><button className="btn-quiet !p-1" aria-label={`Copy ${c}`} onClick={() => copy(c)}><Copy size={13} /></button></div>
              ))}
              <p className="text-xs text-mute">Without them, chat still runs the tools and returns an answer compiled from their outputs; captions are unavailable.</p>
            </div>
          )}
        </Section>

        <Section title="Embeddings and retrieval">
          <Row label="Embedder" value={<span className="font-mono text-xs">{info.embedder.name}</span>} />
          <Row label="State" value={info.embedder.loaded ? `Loaded on ${info.embedder.device}` : "Not loaded yet (loads on first use)"} ok={info.embedder.loaded ? true : info.embedder.error ? false : undefined} />
          {info.embedder.error && <Row label="Last error" value={<span className="text-danger">{info.embedder.error}</span>} />}
          <div className="py-3"><button className="btn-ghost" onClick={checkEmbedder} disabled={checking}>{checking && <Loader2 size={14} className="animate-spin" />} Load and test the embedding model</button></div>
          <Row label="Object detector" value={info.detector.available ? "Configured" : "Not configured"} ok={info.detector.available} />
          {!info.detector.available && <p className="py-2 text-xs text-mute">{info.detector.reason} Object queries fall back to patch ranking without bounding boxes.</p>}
        </Section>

        <Section title="System">
          <Row label="Platform" value={String(sys.platform)} />
          <Row label="Python" value={String(sys.python)} />
          <Row label="CPU cores" value={String(sys.cpu_count)} />
          <Row label="Memory" value={`${sys.memory_available_gb} GB free of ${sys.memory_total_gb} GB`} />
          <Row label="Backend process" value={`${sys.backend_rss_mb} MB`} />
          <Row label="Disk free" value={`${sys.disk_free_gb} GB`} />
          <Row label="Working image size" value={`${info.processing.working_max_px} px longest side`} />
          <Row label="Patches" value={`${info.processing.patch_size} px, overlap ${info.processing.patch_overlap}, max ${info.processing.max_patches}`} />
        </Section>
      </div>
    </>
  );
}
