"use client";

import ReactMarkdown from "react-markdown";
import { API_URL } from "@/lib/api";

/** Renders model/report markdown. Backend-relative image links are resolved against the API origin. */
export default function Markdown({ children }: { children: string }) {
  return (
    <div className="prose-sq text-sm">
      <ReactMarkdown
        urlTransform={(u) => (u.startsWith("/api/") ? `${API_URL}${u}` : u.startsWith("data:image/") ? u : u.startsWith("http") ? u : "")}
        components={{ a: (p) => <a {...p} target="_blank" rel="noreferrer" className="text-contour underline" /> }}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
