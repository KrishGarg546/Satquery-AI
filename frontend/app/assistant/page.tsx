"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Download, Loader2, MessageSquarePlus, PanelRightClose, PanelRightOpen, Send, Trash2 } from "lucide-react";
import { api, ApiError, assetUrl, fmtDate, streamChat } from "@/lib/api";
import type { ChatMessage, ChatStructured, Evidence, SessionInfo, TraceEvent } from "@/types";
import { useImages } from "@/hooks/useImages";
import { useToast } from "@/components/Toaster";
import { EmptyState, ErrorState, PageHeader } from "@/components/ui";
import ImagePicker from "@/components/ImagePicker";
import Markdown from "@/components/Markdown";
import AgentPanel from "@/components/AgentPanel";
import { EvidenceGrid, useEvidenceModal } from "@/components/Evidence";
import { Limitations, MeasurementList } from "@/components/ToolResultCard";

const EXAMPLES = [
  "What is visible in this satellite image?",
  "Identify buildings, roads, water bodies, and vegetation.",
  "Estimate the percentage of the image covered by vegetation.",
  "Find image regions containing water bodies.",
  "Are there any visible signs of deforestation?",
  "Describe the geographical characteristics of this area.",
  "Generate a detailed analysis report of this image.",
];
const EXAMPLES_TWO = ["Compare vegetation coverage in these two images.", "What are the most significant differences between these images?"];

export default function Assistant() {
  const toast = useToast();
  const { images, primary, secondary, primaryId, secondaryId, select, selectSecondary, loading, error, refresh } = useImages();
  const [sessions, setSessions] = useState<SessionInfo[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [liveAnswer, setLiveAnswer] = useState("");
  const [liveTrace, setLiveTrace] = useState<TraceEvent[]>([]);
  const [liveEvidence, setLiveEvidence] = useState<Evidence[]>([]);
  const [selectedTrace, setSelectedTrace] = useState<TraceEvent[] | null>(null);
  const [showAgent, setShowAgent] = useState(true);
  const bottom = useRef<HTMLDivElement>(null);
  const abort = useRef<AbortController | null>(null);
  const { open: openEvidence, modal } = useEvidenceModal(images);

  const loadSessions = useCallback(() => api.sessions().then(setSessions).catch(() => {}), []);
  useEffect(() => { loadSessions(); }, [loadSessions]);
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [messages, liveAnswer]);

  const newChat = useCallback(() => {
    abort.current?.abort();
    setSessionId(null); setMessages([]); setLiveAnswer(""); setLiveTrace([]); setLiveEvidence([]); setSelectedTrace(null); setBusy(false);
  }, []);

  const openSession = async (s: SessionInfo) => {
    try {
      const d = await api.sessionMessages(s.id);
      setSessionId(s.id); setMessages(d.messages); setLiveTrace([]); setLiveAnswer(""); setLiveEvidence([]);
      const last = [...d.messages].reverse().find((m) => m.structured);
      setSelectedTrace(last?.structured?.trace ?? null);
      if (s.image_ids[0]) select(s.image_ids[0]);
      selectSecondary(s.image_ids[1] ?? null);
    } catch (e) { toast.error(e instanceof ApiError ? e.message : "Could not open the conversation."); }
  };

  const deleteSession = async (id: string) => {
    try { await api.deleteSession(id); if (id === sessionId) newChat(); loadSessions(); } catch (e) { toast.error(e instanceof ApiError ? e.message : "Could not delete."); }
  };

  const changeImage = (fn: () => void) => { if (messages.length && !confirm("Changing the image starts a new conversation. Continue?")) return; newChat(); fn(); };

  const send = async (text: string) => {
    const q = text.trim();
    if (!q || busy) return;
    if (!primary || primary.status !== "ready") { toast.error("Select a processed image first."); return; }
    setInput(""); setBusy(true); setLiveAnswer(""); setLiveTrace([]); setLiveEvidence([]); setSelectedTrace(null);
    setMessages((m) => [...m, { id: `u${Date.now()}`, role: "user", content: q }]);
    abort.current = new AbortController();
    const ids = [primary.id, ...(secondary ? [secondary.id] : [])];
    let finished = false;
    try {
      await streamChat({ message: q, session_id: sessionId, image_ids: sessionId ? undefined : ids }, (ev) => {
        switch (ev.type) {
          case "intent": case "tool": case "synthesis": setLiveTrace((t) => [...t, ev]); break;
          case "evidence": setLiveEvidence((e) => [...e, ...(ev.items ?? [])]); break;
          case "token": setLiveAnswer((a) => a + ev.text); break;
          case "token_reset": setLiveAnswer(""); break;
          case "final": {
            finished = true;
            const { session_id, message_id, answer, ...structured } = ev.result;
            setSessionId(session_id);
            setMessages((m) => [...m, { id: message_id, role: "assistant", content: answer, structured: structured as ChatStructured }]);
            setSelectedTrace((structured as ChatStructured).trace);
            setLiveAnswer(""); setLiveTrace([]); setLiveEvidence([]);
            loadSessions();
            break;
          }
          case "error": finished = true; toast.error(ev.message);
            setMessages((m) => [...m, { id: `e${Date.now()}`, role: "assistant", content: `**Something went wrong:** ${ev.message}` }]);
            setLiveAnswer(""); break;
        }
      }, abort.current.signal);
      if (!finished && !abort.current.signal.aborted) toast.error("The response ended unexpectedly.");
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : "Request failed.";
      toast.error(msg);
      setMessages((m) => [...m, { id: `e${Date.now()}`, role: "assistant", content: `**Something went wrong:** ${msg}` }]);
    } finally { setBusy(false); }
  };

  if (error) return <><PageHeader title="AI assistant" /><ErrorState message={error} onRetry={refresh} /></>;
  const ready = images.filter((i) => i.status === "ready");
  const examples = secondary ? [...EXAMPLES_TWO, ...EXAMPLES.slice(0, 3)] : EXAMPLES;
  const traceShown = busy ? liveTrace : selectedTrace ?? [];

  return (
    <>
      <PageHeader title="AI assistant" description="Ask about the selected image. The agent picks tools, retrieves evidence patches and writes a grounded answer."
        actions={<button className="btn-ghost" onClick={newChat}><MessageSquarePlus size={16} /> New conversation</button>} />
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <ImagePicker label="Image" value={primaryId} images={images} onChange={(id) => changeImage(() => select(id))} />
        <ImagePicker label="Second image (optional, for comparison)" value={secondaryId} images={images} allowNone exclude={primaryId} onChange={(id) => changeImage(() => selectSecondary(id))} />
        <button className="btn-quiet ml-auto hidden xl:inline-flex" onClick={() => setShowAgent((s) => !s)}>{showAgent ? <PanelRightClose size={16} /> : <PanelRightOpen size={16} />} Agent activity</button>
      </div>

      <div className={`grid gap-5 ${showAgent ? "xl:grid-cols-[220px_minmax(0,1fr)_340px]" : "xl:grid-cols-[220px_minmax(0,1fr)]"}`}>
        <aside className="hidden xl:block">
          <h2 className="mb-2 text-sm font-semibold text-mute">Conversations</h2>
          {sessions.length === 0 ? <p className="text-sm text-mute">Your conversations will be saved here.</p> : (
            <ul className="space-y-1.5">
              {sessions.map((s) => (
                <li key={s.id} className={`group flex items-center gap-1 rounded border px-2.5 py-2 ${s.id === sessionId ? "border-contour bg-raised" : "border-transparent hover:bg-raised/60"}`}>
                  <button className="min-w-0 flex-1 text-left" onClick={() => openSession(s)}>
                    <div className="truncate text-sm">{s.title}</div><div className="text-xs text-mute">{fmtDate(s.updated_at)}</div>
                  </button>
                  <button className="btn-quiet !p-1 opacity-0 focus:opacity-100 group-hover:opacity-100" aria-label={`Delete ${s.title}`} onClick={() => deleteSession(s.id)}><Trash2 size={13} /></button>
                </li>
              ))}
            </ul>
          )}
        </aside>

        <section className="card flex h-[calc(100vh-15rem)] min-h-[460px] min-w-0 flex-col">
          <div className="flex-1 space-y-5 overflow-y-auto p-4 sm:p-5" aria-live="polite">
            {!loading && ready.length === 0 ? (
              <EmptyState compact title="Upload an image to start" body="The assistant needs a processed image to talk about."><Link href="/explorer" className="btn-primary">Open image explorer</Link></EmptyState>
            ) : messages.length === 0 && !busy ? (
              <div className="mx-auto max-w-xl py-6 text-center">
                <h2 className="text-lg font-medium">{primary ? `Ask about ${primary.filename}` : "Select an image"}</h2>
                <p className="mt-1 text-sm text-mute">Numbers are labelled as computed measurements or model estimates. Try one of these:</p>
                <div className="mt-4 flex flex-wrap justify-center gap-2">
                  {examples.map((q) => <button key={q} className="btn-ghost !text-left !text-xs" disabled={!primary || primary.status !== "ready"} onClick={() => send(q)}>{q}</button>)}
                </div>
              </div>
            ) : null}

            {messages.map((m) => <Bubble key={m.id} m={m} onEvidence={openEvidence} onShowTrace={() => { setSelectedTrace(m.structured?.trace ?? null); setShowAgent(true); }} />)}

            {busy && (
              <div className="flex gap-3">
                <div className="mt-1 h-7 w-7 shrink-0 rounded bg-raised text-center text-xs leading-7 text-contour">SQ</div>
                <div className="min-w-0 flex-1 space-y-3">
                  {liveAnswer ? <Markdown>{liveAnswer}</Markdown> : (
                    <p className="flex items-center gap-2 text-sm text-mute"><Loader2 size={14} className="animate-spin" />{liveTrace.at(-1)?.name ?? "Working"}…</p>
                  )}
                  {liveEvidence.length > 0 && <EvidenceGrid items={liveEvidence} onSelect={openEvidence} max={6} />}
                </div>
              </div>
            )}
            <div ref={bottom} />
          </div>
          <form className="flex gap-2 border-t border-line p-3" onSubmit={(e) => { e.preventDefault(); send(input); }}>
            <input className="field" value={input} onChange={(e) => setInput(e.target.value)} maxLength={2000} disabled={busy}
                   placeholder={primary ? "Ask about this image…" : "Select an image first"} aria-label="Message" />
            <button className="btn-primary" disabled={busy || !input.trim() || !primary} aria-label="Send message">{busy ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} />}</button>
          </form>
        </section>

        {showAgent && (
          <aside className="card hidden h-[calc(100vh-15rem)] min-h-[460px] overflow-y-auto xl:block">
            <h2 className="border-b border-line px-4 py-3 text-sm font-semibold">Agent activity</h2>
            <AgentPanel events={traceShown} running={busy} />
          </aside>
        )}
      </div>
      {modal}
    </>
  );
}

function Bubble({ m, onEvidence, onShowTrace }: { m: ChatMessage; onEvidence: (e: Evidence) => void; onShowTrace: () => void }) {
  if (m.role === "user") {
    return <div className="flex justify-end"><p className="max-w-[85%] rounded bg-raised px-3.5 py-2.5 text-sm">{m.content}</p></div>;
  }
  const s = m.structured;
  return (
    <div className="flex gap-3">
      <div className="mt-1 h-7 w-7 shrink-0 rounded bg-raised text-center text-xs leading-7 text-contour">SQ</div>
      <div className="min-w-0 flex-1 space-y-3">
        <Markdown>{m.content}</Markdown>
        {s && s.measurements.length > 0 && <div className="rounded border border-line bg-basin/50 p-3"><MeasurementList items={s.measurements.slice(0, 8)} /></div>}
        {s && s.evidence.length > 0 && (
          <div><div className="meta-label mb-1.5">Visual evidence ({s.evidence.length} patches)</div><EvidenceGrid items={s.evidence} onSelect={onEvidence} max={12} /></div>
        )}
        {s && s.artifacts.filter((a) => a.name === "pdf" || a.name === "markdown" || a.name === "report").length > 0 && (
          <div className="flex flex-wrap gap-2">
            {s.artifacts.map((a) => a.name === "report"
              ? <Link key={a.url} href={a.url} className="btn-ghost">Open report</Link>
              : a.name === "pdf" || a.name === "markdown" ? <a key={a.url} href={assetUrl(a.url)} className="btn-ghost"><Download size={14} /> {a.name === "pdf" ? "PDF" : "Markdown"}</a> : null)}
          </div>
        )}
        {s && <Limitations items={[...s.caveats, ...s.limitations]} />}
        {s && (
          <div className="flex flex-wrap items-center gap-3 text-xs text-mute">
            <span>{s.llm_used ? `Answer by ${s.llm_model}` : "Answer compiled from tool outputs (LLM unavailable)"}</span>
            <button className="underline-offset-2 hover:text-ink hover:underline" onClick={onShowTrace}>Show agent steps</button>
          </div>
        )}
      </div>
    </div>
  );
}
