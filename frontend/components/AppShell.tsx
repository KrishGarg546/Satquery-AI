"use client";

import { useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { FileText, LayoutDashboard, Map, Menu, MessagesSquare, Settings, SplitSquareHorizontal, X } from "lucide-react";
import { api } from "@/lib/api";

const NAV = [
  { href: "/", label: "Home", icon: LayoutDashboard },
  { href: "/explorer", label: "Image explorer", icon: Map },
  { href: "/assistant", label: "AI assistant", icon: MessagesSquare },
  { href: "/compare", label: "Compare", icon: SplitSquareHorizontal },
  { href: "/reports", label: "Reports", icon: FileText },
  { href: "/settings", label: "Settings", icon: Settings },
];

function Logo() {
  return (
    <Link href="/" aria-label="SatQuery AI home" className="flex items-center gap-2.5 rounded-sm">
      <svg width="26" height="26" viewBox="0 0 26 26" fill="none" aria-hidden>
        <rect x="1" y="1" width="24" height="24" stroke="#E0B25E" strokeWidth="1.5" />
        <path d="M1 9h24M1 17h24M9 1v24M17 1v24" stroke="#27404F" strokeWidth="1" />
        <circle cx="13" cy="13" r="4" stroke="#E0B25E" strokeWidth="1.5" />
      </svg>
      <span className="text-[17px] font-semibold tracking-tight">SatQuery<span className="ml-1 font-normal text-mute">AI</span></span>
    </Link>
  );
}

function useBackendStatus() {
  const [ok, setOk] = useState<boolean | null>(null);
  useEffect(() => {
    let alive = true;
    const ping = () => api.health().then(() => alive && setOk(true)).catch(() => alive && setOk(false));
    ping();
    const t = setInterval(ping, 8000);
    return () => { alive = false; clearInterval(t); };
  }, []);
  return ok;
}

export default function AppShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [open, setOpen] = useState(false);
  const ok = useBackendStatus();
  useEffect(() => setOpen(false), [path]);

  const nav = (
    <nav className="flex flex-1 flex-col gap-0.5 px-3" aria-label="Main">
      {NAV.map(({ href, label, icon: Icon }) => {
        const active = href === "/" ? path === "/" : path.startsWith(href);
        return (
          <Link key={href} href={href} aria-current={active ? "page" : undefined}
                className={`flex items-center gap-3 rounded px-3 py-2 text-sm transition-colors ${active ? "bg-raised text-ink" : "text-mute hover:bg-raised/60 hover:text-ink"}`}>
            <Icon size={17} className={active ? "text-contour" : ""} />
            {label}
          </Link>
        );
      })}
    </nav>
  );
  const status = (
    <div className="mx-3 mb-4 rounded border border-line px-3 py-2.5 text-xs">
      <div className="flex items-center gap-2">
        <span className={`h-2 w-2 rounded-full ${ok === null ? "bg-mute" : ok ? "bg-ok" : "bg-danger"}`} />
        <span>{ok === null ? "Checking backend" : ok ? "Backend connected" : "Backend offline"}</span>
      </div>
      {ok === false && <p className="mt-1.5 text-mute">Run scripts/run_backend.sh, then refresh.</p>}
    </div>
  );

  return (
    <div className="min-h-screen lg:flex">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-line bg-panel py-5 lg:flex">
        <div className="mb-6 px-6"><Logo /></div>
        {nav}
        {status}
      </aside>
      <div className="flex items-center justify-between border-b border-line bg-panel px-4 py-3 lg:hidden">
        <Logo />
        <button className="btn-quiet !p-2" onClick={() => setOpen(true)} aria-label="Open navigation"><Menu size={20} /></button>
      </div>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/60" onClick={() => setOpen(false)} />
          <aside className="absolute left-0 top-0 flex h-full w-64 flex-col bg-panel py-5">
            <div className="mb-6 flex items-center justify-between px-5"><Logo />
              <button className="btn-quiet !p-1.5" onClick={() => setOpen(false)} aria-label="Close navigation"><X size={18} /></button>
            </div>
            {nav}
            {status}
          </aside>
        </div>
      )}
      <main className="min-w-0 flex-1 px-4 py-6 sm:px-8 lg:py-8">{children}</main>
    </div>
  );
}
