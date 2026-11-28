"use client";

import type { ImageInfo } from "@/types";

export default function ImagePicker({ label, value, onChange, images, allowNone, exclude }: {
  label: string; value: string | null; onChange: (id: string | null) => void; images: ImageInfo[]; allowNone?: boolean; exclude?: string | null;
}) {
  const options = images.filter((i) => i.status === "ready" && i.id !== exclude);
  return (
    <label className="block min-w-[180px]">
      <span className="meta-label">{label}</span>
      <select className="field mt-1" value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}>
        {allowNone ? <option value="">None</option> : <option value="" disabled>Select an image</option>}
        {options.map((i) => <option key={i.id} value={i.id}>{i.filename}</option>)}
      </select>
    </label>
  );
}
