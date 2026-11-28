"""The nine agent tools. Every number returned is computed by code or labelled as a model estimate."""
from __future__ import annotations

import io
import logging

import cv2
import numpy as np
from PIL import Image

from app.core.errors import AppError, LLMUnavailableError, ModelUnavailableError, NotFoundError
from app.database.models import ImageRecord, PatchRecord
from app.image_processing import diff as diffmod
from app.image_processing.geo import area_km2
from app.models import landcover as lc
from app.rag import index as rag_index
from app.schemas import BBox, Evidence, Measurement, ToolResult
from app.services import ingest
from app.tools.base import ToolContext, get_ready_image, tool

log = logging.getLogger(__name__)

CAPTION_PROMPT = ("Describe this satellite or aerial image in 2-3 factual sentences. Mention visible land cover "
                  "such as vegetation, water, buildings, roads and fields. Do not guess place names.")


# ------------------------------------------------------------------ helpers
def thumb_url(image_id: str, idx: int) -> str:
    return f"/api/images/{image_id}/patches/{idx}/thumb"


def overlay_url(image_id: str, kind: str) -> str:
    return f"/api/images/{image_id}/overlay/{kind}.png"


def _save_cache(ctx: ToolContext, rec: ImageRecord, key: str, value) -> None:
    rec.analysis_cache = {**(rec.analysis_cache or {}), key: value}
    ctx.db.commit()


def _evidence(rec: ImageRecord, rows: list[tuple[PatchRecord, float]], query: str | None) -> list[Evidence]:
    return [Evidence(image_id=rec.id, patch_id=p.patch_id, idx=p.idx, score=round(sc, 4), rank=i + 1,
                     bbox=BBox(x=p.x, y=p.y, w=p.w, h=p.h), thumb_url=thumb_url(rec.id, p.idx),
                     label=p.label, query=query) for i, (p, sc) in enumerate(rows)]


def retrieve_evidence(ctx: ToolContext, rec: ImageRecord, query: str, k: int | None = None) -> list[Evidence]:
    """Text -> CLIP text embedding -> FAISS search over this image's patch embeddings."""
    if rec.index_status != "ready":
        raise ModelUnavailableError("clip", rec.index_message or "Patch embeddings are not available for this image.")
    s, emb = ctx.services.settings, ctx.services.embedder
    text = query if query.lower().startswith(("a ", "an ", "the ")) else f"a satellite photo of {query}"
    qv = emb.embed_texts([text])[0]
    hits = rag_index.search(s, rec.id, qv, k or s.top_k, emb.name)
    rows = {p.idx: p for p in ctx.db.query(PatchRecord).filter(
        PatchRecord.image_id == rec.id, PatchRecord.idx.in_([i for i, _ in hits]))}
    return _evidence(rec, [(rows[i], sc) for i, sc in hits if i in rows], query)


def _load_preview(ctx: ToolContext, rec: ImageRecord) -> np.ndarray:
    p = ingest.preview_path(ctx.services.settings, rec.id)
    if not p.exists():
        raise NotFoundError("Preview image is missing; re-process the image.")
    return np.asarray(Image.open(p).convert("RGB"))


def _geo_area(rec: ImageRecord, pixels: int) -> float | None:
    geo = rec.geo_json
    return area_km2(pixels, geo.get("pixel_area_m2"), rec.scale) if geo else None


# ------------------------------------------------------------------ 1. analyze_image
@tool("analyze_image", "Caption the image with the local vision-language model and summarise its scene composition.",
      {"image_id": "optional image id"})
def analyze_image(ctx: ToolContext, image_id: str | None = None) -> ToolResult:
    rec = get_ready_image(ctx, image_id)
    s = ctx.services.settings
    limitations: list[str] = []
    cap = (rec.analysis_cache or {}).get("caption")
    if not cap:
        try:
            im = Image.open(ingest.preview_path(s, rec.id)).convert("RGB")
            im.thumbnail((640, 640))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=88)
            text = ctx.services.llm.describe_image(buf.getvalue(), CAPTION_PROMPT)
            cap = {"text": text, "model": s.vision_model}
            _save_cache(ctx, rec, "caption", cap)
        except LLMUnavailableError as e:
            limitations.append(f"Captioning unavailable: {e.message}")
    landcover = (rec.analysis_cache or {}).get("landcover")
    composition = landcover["groups"] if landcover else None
    parts = []
    if cap:
        parts.append(f"Vision model ({cap['model']}) caption: {cap['text']}")
    if composition:
        top = sorted(composition.items(), key=lambda kv: kv[1], reverse=True)[:3]
        parts.append("Approximate CLIP patch-label mix (model estimate; not measured area): "
                     + ", ".join(f"{k} {v:.0f}%" for k, v in top) + ".")
    else:
        limitations.append("Scene composition unavailable (patch embeddings were not generated).")
    if not parts:
        parts.append("No model output was available for this image.")
    return ToolResult(tool="analyze_image", ok=bool(cap or composition), image_id=rec.id, summary=" ".join(parts),
                      data={"caption": cap, "scene_composition": composition,
                            "dimensions": [rec.orig_width, rec.orig_height]},
                      measurements=[Measurement(label=f"{g} (approx. CLIP patch-label share)", value=round(v, 1), unit="%",
                                                kind="model_estimate", method="CLIP zero-shot patches",
                                                image_id=rec.id)
                                    for g, v in sorted((composition or {}).items(), key=lambda kv: -kv[1])[:4]],
                      limitations=limitations + (["Scene composition percentages are approximate CLIP patch-label shares, not measured area."]
                                                  if composition else []))


# ------------------------------------------------------------------ 2. detect_objects
OBJECT_QUERIES = ["buildings and houses", "roads", "bridges", "ships or boats", "aircraft or runways",
                  "storage tanks", "sports fields"]


@tool("detect_objects", "Detect objects (needs optional YOLO weights) or fall back to CLIP patch ranking for man-made structures.",
      {"image_id": "optional image id", "queries": "optional list of object phrases"})
def detect_objects(ctx: ToolContext, image_id: str | None = None, queries: list[str] | None = None) -> ToolResult:
    rec = get_ready_image(ctx, image_id)
    det = ctx.services.detector
    reason = det.unavailable_reason()
    if reason is None:
        out = det.detect(_load_preview(ctx, rec))
        counts = out["counts"]
        return ToolResult(
            tool="detect_objects", ok=True, image_id=rec.id,
            summary=(f"Detector found {out['total']} objects: " + ", ".join(f"{v} {k}" for k, v in counts.items()))
            if counts else "Detector found no objects above the confidence threshold.",
            data=out, measurements=[Measurement(label=f"{k} (count)", value=v, kind="model_estimate",
                                                method="YOLO detector", image_id=rec.id) for k, v in counts.items()])
    # --- honest fallback: no bounding boxes, no counts ---
    qs = queries or OBJECT_QUERIES[:3]
    evidence: list[Evidence] = []
    for q in qs:
        evidence.extend(retrieve_evidence(ctx, rec, q, k=2))
    landcover = (rec.analysis_cache or {}).get("landcover") or {}
    built = landcover.get("groups", {}).get("built-up")
    summary = ("No object detector is configured, so there are no bounding boxes or object counts. "
               "Showing the image patches that best match: " + ", ".join(qs) + ".")
    if built is not None:
        summary += f" About {built:.0f}% of mapped patches were labeled built-up (model estimate; not measured area)."
    return ToolResult(
        tool="detect_objects", ok=True, image_id=rec.id, summary=summary, evidence=evidence,
        data={"method": "clip_patch_ranking", "queries": qs},
        measurements=([Measurement(label="Built-up patch-label share", value=round(built, 1), unit="%",
                                   kind="model_estimate", method="CLIP zero-shot patches", image_id=rec.id)]
                      if built is not None else []),
        limitations=[reason, "Scores are relative CLIP similarities, not detection confidences.",
                     "The built-up percentage is a patch-label estimate, not measured area."])


# ------------------------------------------------------------------ 3. classify_land_cover
@tool("classify_land_cover", "Zero-shot patch-level land-cover classification with CLIP.",
      {"image_id": "optional image id"})
def classify_land_cover(ctx: ToolContext, image_id: str | None = None) -> ToolResult:
    rec = get_ready_image(ctx, image_id)
    summary = (rec.analysis_cache or {}).get("landcover")
    if not summary:
        raise ModelUnavailableError("clip", rec.index_message or "Land-cover classification needs CLIP patch embeddings.")
    top = [c for c in summary["classes"] if c["percent"] >= 1.0][:5]
    evidence: list[Evidence] = []
    for c in top[:2]:
        rows = (ctx.db.query(PatchRecord).filter(PatchRecord.image_id == rec.id, PatchRecord.label == c["name"])
                .order_by(PatchRecord.label_prob.desc()).limit(2).all())
        evidence.extend(_evidence(rec, [(p, p.label_prob or 0.0) for p in rows], f"land cover: {c['name']}"))
    return ToolResult(
        tool="classify_land_cover", ok=True, image_id=rec.id,
        summary="Approximate CLIP patch-label mix (model estimate; not measured area): "
                + ", ".join(f"{c['name']} {c['percent']:.0f}%" for c in top) + ".",
        data=summary, evidence=evidence, artifacts={"landcover_overlay": overlay_url(rec.id, "landcover")},
        measurements=[Measurement(label=f"{c['name']} patch-label share", value=round(c["percent"], 1), unit="%",
                                  kind="model_estimate", method="CLIP zero-shot patches", image_id=rec.id) for c in top],
        limitations=["Percentages are approximate mapped shares derived from overlapping patch labels, not measured land-cover area or calibrated probabilities.",
                     "Patch-level classification (256 px tiles), not per-pixel segmentation.",
                     "Scores come from a general-purpose model; verify against ground truth for decisions."])


# ------------------------------------------------------------------ 4. retrieve_image_patches
@tool("retrieve_image_patches", "Find image patches matching a text query via CLIP embeddings + FAISS.",
      {"query": "text to search for", "k": "number of patches", "image_id": "optional image id"})
def retrieve_image_patches(ctx: ToolContext, query: str, k: int | None = None, image_id: str | None = None) -> ToolResult:
    rec = get_ready_image(ctx, image_id)
    ev = retrieve_evidence(ctx, rec, query, k)
    top = ", ".join(f"{e.patch_id} ({e.score:.3f})" for e in ev[:3])
    return ToolResult(tool="retrieve_image_patches", ok=True, image_id=rec.id, evidence=ev,
                      summary=f"Retrieved {len(ev)} patches for '{query}'. Best matches: {top}.",
                      data={"query": query, "k": len(ev)},
                      limitations=["CLIP cosine similarities are typically 0.15-0.35; compare scores relatively, not as probabilities."])


# ------------------------------------------------------------------ 5/6. coverage
def _coverage_tool(ctx: ToolContext, image_id: str | None, key: str, noun: str, tool_name: str) -> ToolResult:
    rec = get_ready_image(ctx, image_id)
    stats = (rec.analysis_cache or {}).get("coverage", {}).get(key)
    if not stats:
        raise NotFoundError("Coverage has not been computed for this image; re-process it.")
    meas = [Measurement(label=f"{noun} coverage", value=round(stats["percent"], 2), unit="% of valid pixels",
                        kind="computed", method=stats["method"], image_id=rec.id)]
    limits = ["Pixel percentage from a colour-index rule; thresholds are heuristic, not ground truth."]
    km2 = _geo_area(rec, stats["pixels"])
    summary = f"{noun} covers {stats['percent']:.1f}% of valid pixels (computed with {stats['method']})."
    if km2 is not None:
        meas.append(Measurement(label=f"{noun} area", value=round(km2, 3), unit="km²", kind="computed",
                                method="pixel count x pixel area from CRS/transform", image_id=rec.id))
        summary += f" Approximate real-world area: {km2:.2f} km²."
        if rec.geo_json and rec.geo_json.get("area_note"):
            limits.append(rec.geo_json["area_note"])
    else:
        limits.append("No usable georeferencing: only pixel percentages are available, not real-world area.")
    if "RGB" in stats["method"]:
        limits.append("RGB-only analysis: a NIR band (NDVI/NDWI) would be more reliable.")
    return ToolResult(tool=tool_name, ok=True, image_id=rec.id, summary=summary, data=stats, measurements=meas,
                      limitations=limits, artifacts={"overlay": overlay_url(rec.id, key)})


@tool("estimate_vegetation_coverage", "Compute vegetation coverage from pixels (NDVI if NIR exists, else Excess-Green).",
      {"image_id": "optional image id"})
def estimate_vegetation_coverage(ctx: ToolContext, image_id: str | None = None) -> ToolResult:
    return _coverage_tool(ctx, image_id, "vegetation", "Vegetation", "estimate_vegetation_coverage")


@tool("estimate_water_coverage", "Compute water coverage from pixels (NDWI if NIR exists, else blue-dominance heuristic).",
      {"image_id": "optional image id"})
def estimate_water_coverage(ctx: ToolContext, image_id: str | None = None) -> ToolResult:
    return _coverage_tool(ctx, image_id, "water", "Water", "estimate_water_coverage")


# ------------------------------------------------------------------ 7. compare_images
@tool("compare_images", "Compare two images: metadata, coverage, land cover and a visual-difference heatmap.",
      {"image_id": "first image", "image_id_b": "second image", "focus": "optional: vegetation|water"})
def compare_images(ctx: ToolContext, image_id: str | None = None, image_id_b: str | None = None,
                   focus: str | None = None) -> ToolResult:
    ids = ctx.image_ids
    a_id = image_id or (ids[0] if ids else None)
    b_id = image_id_b or (ids[1] if len(ids) > 1 else None)
    if not a_id or not b_id or a_id == b_id:
        raise AppError("Comparison needs two different images. Select a second image first.", code="need_two_images")
    a, b = get_ready_image(ctx, a_id), get_ready_image(ctx, b_id)
    s = ctx.services.settings

    d = diffmod.visual_difference(_load_preview(ctx, a), _load_preview(ctx, b))
    out = s.path("compare") / f"{a.id}_{b.id}.png"
    Image.fromarray(d.heatmap_rgb).save(out)

    ca, cb = (a.analysis_cache or {}).get("coverage", {}), (b.analysis_cache or {}).get("coverage", {})
    meas: list[Measurement] = []
    lines: list[str] = []
    limits = ["This is visual difference between two images, not verified temporal change detection. "
              "Lighting, season, sensor, viewing angle and co-registration can all produce differences."]

    for key, noun in (("vegetation", "Vegetation"), ("water", "Water")):
        if key in ca and key in cb:
            pa, pb = ca[key]["percent"], cb[key]["percent"]
            meas += [Measurement(label=f"{noun} coverage (A)", value=round(pa, 2), unit="%", kind="computed",
                                 method=ca[key]["method"], image_id=a.id),
                     Measurement(label=f"{noun} coverage (B)", value=round(pb, 2), unit="%", kind="computed",
                                 method=cb[key]["method"], image_id=b.id),
                     Measurement(label=f"{noun} coverage difference (B - A)", value=round(pb - pa, 2),
                                 unit="percentage points", kind="computed", method="difference of the two values")]
            line = f"{noun}: A {pa:.1f}% vs B {pb:.1f}% ({pb - pa:+.1f} percentage points)."
            lines.insert(0, line) if focus == key else lines.append(line)
            if ca[key]["method"] != cb[key]["method"]:
                limits.append(f"{noun} was measured with different methods in A and B; not directly comparable.")

    lca, lcb = (a.analysis_cache or {}).get("landcover"), (b.analysis_cache or {}).get("landcover")
    group_delta = None
    if lca and lcb:
        group_delta = {g: lcb["groups"].get(g, 0.0) - lca["groups"].get(g, 0.0)
                       for g in set(lca["groups"]) | set(lcb["groups"])}
        big = sorted(group_delta.items(), key=lambda kv: -abs(kv[1]))[:2]
        lines.append("Approximate CLIP patch-label share changes (B minus A; not measured area): "
                     + ", ".join(f"{g} {v:+.0f} percentage points" for g, v in big) + ".")
        limits.append("Land-cover differences are approximate CLIP patch-label shares, not measured area changes.")
    else:
        limits.append("Land-cover comparison unavailable (CLIP embeddings missing for one or both images).")

    top = d.regions[0]
    lines.append(f"Visual difference: {d.changed_percent:.1f}% of pixels differ strongly "
                 f"(largest in the {top['name']} area, {top['changed_percent']:.0f}% of that cell).")
    meas.append(Measurement(label="Strongly differing pixels", value=round(d.changed_percent, 2), unit="% of pixels",
                            kind="computed", method=f"blurred abs-diff > {d.threshold:.0f} after per-channel mean/std matching"))
    if d.resized_b:
        limits.append("Image B had a different size and was resized to A for pixel comparison.")

    # geographic overlap (only when both are georeferenced)
    overlap = None
    ga, gb = a.geo_json, b.geo_json
    if ga and gb and ga.get("bounds_wgs84") and gb.get("bounds_wgs84"):
        A, B = ga["bounds_wgs84"], gb["bounds_wgs84"]
        iw = max(0.0, min(A["right"], B["right"]) - max(A["left"], B["left"]))
        ih = max(0.0, min(A["top"], B["top"]) - max(A["bottom"], B["bottom"]))
        ua = (A["right"] - A["left"]) * (A["top"] - A["bottom"])
        ub = (B["right"] - B["left"]) * (B["top"] - B["bottom"])
        inter = iw * ih
        overlap = 100.0 * inter / (ua + ub - inter) if (ua + ub - inter) > 0 else 0.0
        meas.append(Measurement(label="Geographic overlap (IoU)", value=round(overlap, 1), unit="%", kind="computed",
                                method="WGS84 bounding-box intersection over union"))
        if overlap < 10:
            limits.append("The two images cover largely different geographic areas; pixel differences mean little.")
    elif not (ga and gb):
        limits.append("At least one image is not georeferenced, so alignment between them is unverified.")

    meta_diff = {
        "dimensions": [[a.orig_width, a.orig_height], [b.orig_width, b.orig_height]],
        "bands": [a.band_count, b.band_count], "format": [a.file_format, b.file_format],
        "megapixels": [a.metadata_json.get("megapixels"), b.metadata_json.get("megapixels")],
        "georeferenced": [bool(ga), bool(gb)],
    }
    return ToolResult(
        tool="compare_images", ok=True, image_id=a.id, summary=" ".join(lines),
        data={"image_a": a.id, "image_b": b.id, "metadata": meta_diff, "visual_difference": {
            "changed_percent": d.changed_percent, "mean_abs_diff": d.mean_abs_diff, "threshold": d.threshold,
            "regions": d.regions, "normalized": d.normalized, "resized_b": d.resized_b},
            "coverage": {"a": ca, "b": cb}, "landcover_group_delta": group_delta, "geographic_overlap_percent": overlap},
        measurements=meas, limitations=limits,
        artifacts={"difference_overlay": f"/api/compare/diff.png?a={a.id}&b={b.id}"})


# ------------------------------------------------------------------ 8. extract_geospatial_metadata
@tool("extract_geospatial_metadata", "Report CRS, bounds, resolution, bands and (if derivable) real-world extent.",
      {"image_id": "optional image id"})
def extract_geospatial_metadata(ctx: ToolContext, image_id: str | None = None) -> ToolResult:
    rec = get_ready_image(ctx, image_id)
    geo = rec.geo_json
    base = {"dimensions": [rec.orig_width, rec.orig_height], "bands": rec.band_count,
            "format": rec.file_format, **{k: rec.metadata_json.get(k) for k in ("dtype", "megapixels", "notes")}}
    if not geo:
        return ToolResult(tool="extract_geospatial_metadata", ok=True, image_id=rec.id, data={"georeferenced": False, **base},
                          summary=(f"'{rec.filename}' has no georeferencing (no CRS/transform). Raster size is "
                                   f"{rec.orig_width}x{rec.orig_height} px, {rec.band_count} band(s). Coordinates, "
                                   "resolution and real-world area cannot be derived."),
                          limitations=["Only GeoTIFFs with a CRS and affine transform carry geographic metadata."])
    meas = [Measurement(label="Coordinate reference system", value=geo["crs"], kind="metadata", image_id=rec.id),
            Measurement(label="Native resolution", value=f"{geo['resolution'][0]:.6g} x {geo['resolution'][1]:.6g}",
                        unit="CRS units/pixel", kind="metadata", image_id=rec.id)]
    summary = f"CRS {geo['crs']}; {geo['width']}x{geo['height']} px; {geo['count']} band(s)."
    if geo.get("bounds_wgs84"):
        b = geo["bounds_wgs84"]
        summary += (f" Bounds (WGS84): lon {b['left']:.5f} to {b['right']:.5f}, lat {b['bottom']:.5f} to {b['top']:.5f}.")
        meas.append(Measurement(label="Bounds (WGS84)", kind="metadata", image_id=rec.id,
                                value=f"{b['left']:.5f}, {b['bottom']:.5f}, {b['right']:.5f}, {b['top']:.5f}"))
    limits = [geo.get("area_note", "")]
    if geo.get("pixel_size_m"):
        px, py = geo["pixel_size_m"]
        extent = geo["pixel_area_m2"] * geo["width"] * geo["height"] / 1e6
        meas.append(Measurement(label="Ground sample distance", value=f"{px:.3g} x {py:.3g}", unit="m/pixel",
                                kind="computed", method="CRS + affine transform", image_id=rec.id))
        meas.append(Measurement(label="Scene extent", value=round(extent, 3), unit="km²", kind="computed",
                                method="pixel area x pixel count", image_id=rec.id))
        summary += f" Pixel size about {px:.3g} x {py:.3g} m; scene covers about {extent:.2f} km²."
    return ToolResult(tool="extract_geospatial_metadata", ok=True, image_id=rec.id, summary=summary,
                      data={"georeferenced": True, "geo": geo, **base}, measurements=meas,
                      limitations=[l for l in limits if l])


# ------------------------------------------------------------------ 9. generate_analysis_report
@tool("generate_analysis_report", "Generate a structured analysis report (markdown/PDF export) for the selected image(s).",
      {"image_id": "optional image id"})
def generate_analysis_report(ctx: ToolContext, image_id: str | None = None) -> ToolResult:
    from app.services import reports  # local import: reports uses the other tools

    rec = get_ready_image(ctx, image_id)
    report = reports.build_report(ctx, rec.id, ctx.image_ids[1] if len(ctx.image_ids) > 1 else None)
    return ToolResult(tool="generate_analysis_report", ok=True, image_id=rec.id,
                      summary=f"Report '{report.title}' generated. Export it as Markdown or PDF from the Reports page.",
                      data={"report_id": report.id, "title": report.title},
                      artifacts={"report": f"/reports?id={report.id}",
                                 "markdown": f"/api/reports/{report.id}/export?format=md",
                                 "pdf": f"/api/reports/{report.id}/export?format=pdf"})
