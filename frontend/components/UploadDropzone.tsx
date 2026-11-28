"use client";

import { useEffect, useRef, useState } from "react";
import { Loader2, UploadCloud } from "lucide-react";
import { useImages } from "@/hooks/useImages";
import { useToast } from "@/components/Toaster";

const ACCEPT = ".jpg,.jpeg,.png,.tif,.tiff";

export default function UploadDropzone({ compact = false, onUploaded }: { compact?: boolean; onUploaded?: (id: string) => void }) {
  const { uploadFiles, uploadSentinel2Safe, uploadSentinel2Zip, uploading } = useImages();
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const safeFolder = useRef<HTMLInputElement>(null);
  const safeZip = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);

  useEffect(() => { safeFolder.current?.setAttribute("webkitdirectory", ""); }, []);

  const handle = async (files: FileList | null) => {
    if (!files || !files.length) return;
    const bad = Array.from(files).filter((f) => !ACCEPT.split(",").some((e) => f.name.toLowerCase().endsWith(e)));
    if (bad.length) {
      toast.error(`Unsupported file: ${bad[0].name}. Use JPG, PNG, TIFF or GeoTIFF.`);
      return;
    }
    const done = await uploadFiles(files);
    if (done[0] && onUploaded) onUploaded(done[0].id);
  };
  const handleSafeFolder = async (files: FileList | null) => {
    if (!files?.length) return;
    const image = await uploadSentinel2Safe(files);
    if (image && onUploaded) onUploaded(image.id);
  };
  const handleSafeZip = async (file: File | null) => {
    if (!file) return;
    const image = await uploadSentinel2Zip(file);
    if (image && onUploaded) onUploaded(image.id);
  };

  return (
    <div
      onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); handle(e.dataTransfer.files); }}
      className={`rounded border border-dashed text-center transition-colors ${over ? "border-contour bg-contour/10" : "border-line bg-basin/40"} ${compact ? "px-4 py-5" : "px-6 py-10"}`}
    >
      <input ref={input} type="file" accept={ACCEPT} multiple hidden onChange={(e) => { handle(e.target.files); e.target.value = ""; }} />
      <input ref={safeFolder} type="file" accept=".jp2,.xml" multiple hidden onChange={(e) => { handleSafeFolder(e.target.files); e.target.value = ""; }} />
      <input ref={safeZip} type="file" accept=".zip" hidden onChange={(e) => { handleSafeZip(e.target.files?.[0] ?? null); e.target.value = ""; }} />
      {uploading ? <Loader2 className="mx-auto animate-spin text-contour" size={compact ? 20 : 28} /> : <UploadCloud className="mx-auto text-contour" size={compact ? 20 : 28} />}
      <p className="mt-2 text-sm">{uploading ? "Uploading…" : "Drop imagery here"}</p>
      <p className="meta-label mt-0.5">Images or Sentinel-2 SAFE folder/ZIP, up to 200 MB</p>
      <button className="btn-ghost mt-3" onClick={() => input.current?.click()} disabled={uploading}>Choose files</button>
      <div className="mt-2 flex flex-wrap justify-center gap-1.5">
        <button className="btn-ghost !px-2.5 !py-1.5 !text-xs" onClick={() => safeFolder.current?.click()} disabled={uploading}>Choose SAFE folder</button>
        <button className="btn-ghost !px-2.5 !py-1.5 !text-xs" onClick={() => safeZip.current?.click()} disabled={uploading}>Choose SAFE ZIP</button>
      </div>
    </div>
  );
}
