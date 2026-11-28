"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, ApiError } from "@/lib/api";
import type { ImageInfo } from "@/types";
import { useToast } from "@/components/Toaster";

interface ImagesApi {
  images: ImageInfo[];
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
  primaryId: string | null;
  secondaryId: string | null;
  primary: ImageInfo | null;
  secondary: ImageInfo | null;
  select: (id: string | null) => void;
  selectSecondary: (id: string | null) => void;
  uploadFiles: (files: FileList | File[]) => Promise<ImageInfo[]>;
  uploadSentinel2Safe: (files: FileList | File[]) => Promise<ImageInfo | null>;
  uploadSentinel2Zip: (file: File) => Promise<ImageInfo | null>;
  loadSample: (name: string) => Promise<ImageInfo | null>;
  remove: (id: string) => Promise<void>;
  uploading: boolean;
}

const Ctx = createContext<ImagesApi | null>(null);
export const useImages = () => {
  const c = useContext(Ctx);
  if (!c) throw new Error("useImages outside ImagesProvider");
  return c;
};

const KEY = "satquery.selection";

export function ImagesProvider({ children }: { children: ReactNode }) {
  const toast = useToast();
  const [images, setImages] = useState<ImageInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [primaryId, setPrimary] = useState<string | null>(null);
  const [secondaryId, setSecondary] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const hydrated = useRef(false);

  useEffect(() => {
    try {
      const s = JSON.parse(localStorage.getItem(KEY) || "{}");
      setPrimary(s.primary ?? null);
      setSecondary(s.secondary ?? null);
    } catch { /* ignore */ }
    hydrated.current = true;
  }, []);
  useEffect(() => {
    if (hydrated.current) localStorage.setItem(KEY, JSON.stringify({ primary: primaryId, secondary: secondaryId }));
  }, [primaryId, secondaryId]);

  const refresh = useCallback(async () => {
    try {
      const list = await api.images();
      setImages(list);
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not load images.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { refresh(); }, [refresh]);

  // poll quickly while anything is still processing, slowly otherwise (picks up backend restarts)
  const busy = images.some((i) => i.status === "uploaded" || i.status === "processing");
  useEffect(() => {
    const t = setInterval(refresh, busy ? 1200 : 15000);
    return () => clearInterval(t);
  }, [busy, refresh]);

  // drop selections that no longer exist
  useEffect(() => {
    if (loading || error) return;
    if (primaryId && !images.some((i) => i.id === primaryId)) setPrimary(null);
    if (secondaryId && !images.some((i) => i.id === secondaryId)) setSecondary(null);
  }, [images, loading, error, primaryId, secondaryId]);

  const uploadFiles = useCallback(async (files: FileList | File[]) => {
    setUploading(true);
    const done: ImageInfo[] = [];
    for (const f of Array.from(files)) {
      try {
        const img = await api.upload(f);
        done.push(img);
        toast.success(`Uploaded ${f.name}. Processing started.`);
      } catch (e) {
        toast.error(`${f.name}: ${e instanceof ApiError ? e.message : "upload failed"}`);
      }
    }
    setUploading(false);
    if (done.length) {
      setPrimary(done[0].id);
      await refresh();
    }
    return done;
  }, [refresh, toast]);

  const uploadSentinel2Safe = useCallback(async (files: FileList | File[]) => {
    setUploading(true);
    try {
      const image = await api.uploadSentinel2Safe(files);
      setPrimary(image.id);
      await refresh();
      toast.success("Sentinel-2 SAFE upload accepted. Processing started.");
      return image;
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not upload the Sentinel-2 SAFE product.");
      return null;
    } finally {
      setUploading(false);
    }
  }, [refresh, toast]);

  const uploadSentinel2Zip = useCallback(async (file: File) => {
    setUploading(true);
    try {
      const image = await api.uploadSentinel2Zip(file);
      setPrimary(image.id);
      await refresh();
      toast.success("Sentinel-2 SAFE ZIP accepted. Processing started.");
      return image;
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not upload the Sentinel-2 SAFE ZIP.");
      return null;
    } finally {
      setUploading(false);
    }
  }, [refresh, toast]);

  const loadSample = useCallback(async (name: string) => {
    try {
      const img = await api.loadSample(name);
      setPrimary(img.id);
      await refresh();
      toast.success(`Loaded ${name}.`);
      return img;
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not load the sample.");
      return null;
    }
  }, [refresh, toast]);

  const remove = useCallback(async (id: string) => {
    try {
      await api.deleteImage(id);
      toast.success("Image deleted.");
      await refresh();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not delete the image.");
    }
  }, [refresh, toast]);

  const value = useMemo<ImagesApi>(() => ({
    images, loading, error, refresh, primaryId, secondaryId,
    primary: images.find((i) => i.id === primaryId) ?? null,
    secondary: images.find((i) => i.id === secondaryId) ?? null,
    select: setPrimary, selectSecondary: setSecondary, uploadFiles, uploadSentinel2Safe, uploadSentinel2Zip,
    loadSample, remove, uploading,
  }), [images, loading, error, refresh, primaryId, secondaryId, uploadFiles, uploadSentinel2Safe,
    uploadSentinel2Zip, loadSample, remove, uploading]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
