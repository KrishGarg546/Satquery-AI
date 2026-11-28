"""Analysis report: build payload (via the tools), render Markdown and PDF."""
from __future__ import annotations

import base64
import io
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image

from app.core.errors import LLMUnavailableError, ModelUnavailableError
from app.database.models import ImageRecord, Report
from app.services import ingest
from app.tools.base import ToolContext, run_tool

log = logging.getLogger(__name__)

EVIDENCE_QUERIES = ["buildings and urban development", "roads", "water bodies",
                    "vegetation and forest", "agricultural fields"]
GLOBAL_LIMITS = [
    "Pixel-based coverage figures are computed exactly from masks, but the vegetation/water rules are heuristics.",
    "Land-cover percentages are approximate CLIP patch-label shares, not measured area or ground truth.",
]


def _tr(ctx: ToolContext, name: str, **kw) -> dict:
    return run_tool(name, ctx, **kw).model_dump()


def _image_section(ctx: ToolContext, rec: ImageRecord) -> dict:
    kw = {"image_id": rec.id}
    evidence = []
    seen: set[str] = set()
    for q in EVIDENCE_QUERIES:
        r = run_tool("retrieve_image_patches", ctx, query=q, k=3, **kw)
        if not r.ok:
            evidence.append({"query": q, "error": r.summary, "items": []})
            break  # embeddings unavailable: do not repeat the failure five times
        items = [e.model_dump() for e in r.evidence if e.patch_id not in seen]
        seen.update(i["patch_id"] for i in items)
        evidence.append({"query": q, "items": items})
    return {
        "image": {"id": rec.id, "filename": rec.filename, "format": rec.file_format,
                  "width": rec.orig_width, "height": rec.orig_height, "bands": rec.band_count,
                  "megapixels": rec.metadata_json.get("megapixels"), "file_size": rec.file_size,
                  "patches": rec.patch_count, "index_status": rec.index_status},
        "scene": _tr(ctx, "analyze_image", **kw),
        "objects": _tr(ctx, "detect_objects", **kw) if rec.index_status == "ready" or ctx.services.detector.unavailable_reason() is None
        else {"ok": False, "summary": "Object analysis unavailable (no detector and no CLIP embeddings).", "limitations": [], "evidence": [], "measurements": []},
        "landcover": _tr(ctx, "classify_land_cover", **kw),
        "vegetation": _tr(ctx, "estimate_vegetation_coverage", **kw),
        "water": _tr(ctx, "estimate_water_coverage", **kw),
        "geo": _tr(ctx, "extract_geospatial_metadata", **kw),
        "evidence": evidence,
    }


def _deterministic_summary(sections: list[dict]) -> str:
    out = []
    for sec in sections:
        name = sec["image"]["filename"]
        bits = []
        cap = (sec["scene"].get("data") or {}).get("caption")
        if cap:
            bits.append(cap["text"].strip())
        if sec["vegetation"].get("ok"):
            bits.append(sec["vegetation"]["summary"])
        if sec["water"].get("ok"):
            bits.append(sec["water"]["summary"])
        if sec["landcover"].get("ok"):
            bits.append(sec["landcover"]["summary"])
        out.append(f"{name}: " + " ".join(bits))
    return "\n\n".join(out)


def _llm_summary(ctx: ToolContext, payload: dict) -> tuple[str, str]:
    det = _deterministic_summary(payload["images"])
    facts = det + ("\n\nComparison: " + payload["comparison"]["summary"] if payload.get("comparison") else "")
    msgs = [{"role": "system", "content": "You write the final summary of a remote-sensing analysis report. "
             "Use ONLY the facts provided. Do not add numbers. State which figures are model estimates. "
             "Write 4-6 sentences."},
            {"role": "user", "content": f"FACTS:\n{facts[:3500]}\n\nWrite the summary."}]
    try:
        return ctx.services.llm.chat(msgs, num_predict=350), ctx.services.settings.llm_model
    except LLMUnavailableError:
        return det, "deterministic"


def build_report(ctx: ToolContext, image_id: str, image_id_b: str | None = None) -> Report:
    ids = [image_id] + ([image_id_b] if image_id_b else [])
    recs = [ctx.db.get(ImageRecord, i) for i in ids]
    payload: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "images": [_image_section(ctx, r) for r in recs if r],
        "comparison": None,
    }
    if len(ids) == 2:
        payload["comparison"] = run_tool("compare_images", ToolContext(ctx.db, ctx.services, ids), image_id=ids[0], image_id_b=ids[1]).model_dump()
    lims: list[str] = list(GLOBAL_LIMITS)
    for sec in payload["images"]:
        for k in ("scene", "objects", "landcover", "vegetation", "water", "geo"):
            lims += sec[k].get("limitations", [])
    if payload["comparison"]:
        lims += payload["comparison"].get("limitations", [])
    payload["limitations"] = list(dict.fromkeys(l for l in lims if l))
    payload["summary"], payload["summary_method"] = _llm_summary(ctx, payload)
    names = " vs ".join(s["image"]["filename"] for s in payload["images"])
    payload["title"] = f"SatQuery analysis: {names}"
    rep = Report(title=payload["title"][:255], image_ids=ids, payload=payload)
    ctx.db.add(rep)
    ctx.db.commit()
    return rep


# --------------------------------------------------------------------------- markdown
def _b64_jpeg(path: Path, max_px: int) -> str:
    im = Image.open(path).convert("RGB")
    im.thumbnail((max_px, max_px))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _md_table(rows: list[list[str]], header: list[str]) -> str:
    esc = lambda x: str(x).replace("|", "\\|").replace("\n", " ")
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(esc(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def _meas_rows(res: dict) -> list[list[str]]:
    return [[m["label"], f"{m['value']} {m.get('unit', '')}".strip(), m["kind"].replace("_", " "), m.get("method", "")]
            for m in res.get("measurements", [])]


def render_markdown(payload: dict, settings, image_mode: str = "url") -> str:
    def img_ref(image_id: str, kind: str, idx: int | None = None) -> str:
        if image_mode == "data":
            p = (ingest.preview_path(settings, image_id) if kind == "preview"
                 else ingest.patch_thumb_path(settings, image_id, idx or 0))
            return _b64_jpeg(p, 800 if kind == "preview" else 192) if p.exists() else ""
        return f"/api/images/{image_id}/preview" if kind == "preview" else f"/api/images/{image_id}/patches/{idx}/thumb"

    L = [f"# {payload['title']}", "", f"*Generated {payload['generated_at']} by SatQuery AI. "
         "Figures are labelled **computed** (deterministic pixel/metadata arithmetic), **model estimate** "
         "(CLIP / vision-language model) or **metadata**.*", ""]
    for sec in payload["images"]:
        im = sec["image"]
        L += [f"## Image: {im['filename']}", "", "### Overview", "",
              _md_table([["Dimensions", f"{im['width']} x {im['height']} px"], ["Bands", im["bands"]],
                         ["Format", im["format"]], ["Megapixels", im["megapixels"]], ["Patches indexed", im["patches"]],
                         ["Embedding index", im["index_status"]]], ["Property", "Value"]), ""]
        ref = img_ref(im["id"], "preview")
        if ref:
            L += [f"![{im['filename']}]({ref})", ""]
        L += ["### Scene description", "", sec["scene"]["summary"], ""]
        L += ["### Detected objects", "", sec["objects"]["summary"], ""]
        lc = sec["landcover"]
        L += ["### Land-cover observations", "", lc["summary"], ""]
        if lc.get("ok"):
            L += [_md_table([[c["name"], f"{c['percent']:.1f}%", c["patches"]] for c in lc["data"]["classes"] if c["percent"] > 0],
                            ["Class", "Approx. mapped share (CLIP patch estimate)", "Patches"]), ""]
        L += ["### Vegetation and water", ""]
        rows = _meas_rows(sec["vegetation"]) + _meas_rows(sec["water"])
        L += [_md_table(rows, ["Measure", "Value", "Type", "Method"]) if rows else "Not available.", ""]
        L += ["### Geospatial", "", sec["geo"]["summary"], ""]
        L += ["### Retrieved image evidence", ""]
        for block in sec["evidence"]:
            if not block["items"]:
                L += [f"**{block['query']}**: " + (block.get("error") or "no patches"), ""]
                continue
            L += [f"**{block['query']}**", "",
                  _md_table([[e["patch_id"], f"{e['score']:.3f}", f"x={e['bbox']['x']}, y={e['bbox']['y']}, {e['bbox']['w']}x{e['bbox']['h']}",
                              e.get("label") or ""] for e in block["items"]], ["Patch", "Similarity", "Region (working px)", "Land cover"]), ""]
            thumbs = [f"![{e['patch_id']}]({img_ref(e['image_id'], 'patch', e['idx'])})" for e in block["items"]]
            L += [" ".join(t for t in thumbs if "()" not in t), ""]
    if payload.get("comparison"):
        cmp_ = payload["comparison"]
        L += ["## Comparison", "", cmp_["summary"], "", _md_table(_meas_rows(cmp_), ["Measure", "Value", "Type", "Method"]), ""]
    L += ["## Limitations", ""] + [f"- {l}" for l in payload["limitations"]] + [""]
    L += ["## Summary", "", payload["summary"], "",
          f"*Summary written by: {payload['summary_method']}.*", ""]
    return "\n".join(L)


# --------------------------------------------------------------------------- pdf
def _safe(text: str) -> str:
    text = re.sub(r"[*_`#]", "", str(text))
    return escape(text.encode("latin-1", "replace").decode("latin-1"))


def render_pdf(payload: dict, settings) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Image as RLImage
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9.5, leading=13)
    small = ParagraphStyle("s", parent=body, fontSize=8, leading=10, textColor=colors.HexColor("#555555"))
    h1, h2, h3 = ss["Title"], ss["Heading2"], ss["Heading3"]
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=16 * mm, title=_safe(payload["title"]), author="SatQuery AI")
    W = A4[0] - 36 * mm

    def table(rows, header, widths=None):
        data = [[Paragraph(f"<b>{_safe(h)}</b>", small) for h in header]] + [[Paragraph(_safe(c), small) for c in r] for r in rows]
        t = Table(data, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#BBBBBB")),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF2")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        return t

    def picture(path: Path, max_w: float, max_h: float):
        if not path.exists():
            return None
        w, h = Image.open(path).size
        k = min(max_w / w, max_h / h)
        return RLImage(str(path), width=w * k, height=h * k)

    S: list = [Paragraph(_safe(payload["title"]), h1),
               Paragraph(_safe(f"Generated {payload['generated_at']} by SatQuery AI. Figures are labelled computed, "
                               "model estimate or metadata."), small), Spacer(1, 6)]
    for sec in payload["images"]:
        im = sec["image"]
        S += [Paragraph(_safe(f"Image: {im['filename']}"), h2), Paragraph("Overview", h3),
              table([["Dimensions", f"{im['width']} x {im['height']} px"], ["Bands", im["bands"]], ["Format", im["format"]],
                     ["Patches indexed", im["patches"]], ["Embedding index", im["index_status"]]], ["Property", "Value"],
                    [45 * mm, W - 45 * mm])]
        pic = picture(ingest.preview_path(settings, im["id"]), W, 85 * mm)
        if pic:
            S += [Spacer(1, 4), pic]
        S += [Paragraph("Scene description", h3), Paragraph(_safe(sec["scene"]["summary"]), body),
              Paragraph("Detected objects", h3), Paragraph(_safe(sec["objects"]["summary"]), body),
              Paragraph("Land-cover observations", h3), Paragraph(_safe(sec["landcover"]["summary"]), body)]
        lc = sec["landcover"]
        if lc.get("ok"):
            S += [Spacer(1, 3), table([[c["name"], f"{c['percent']:.1f}%", c["patches"]] for c in lc["data"]["classes"] if c["percent"] > 0],
                                      ["Class", "CLIP mapped share (approx.)", "Patches"], [60 * mm, 50 * mm, 30 * mm])]
        rows = _meas_rows(sec["vegetation"]) + _meas_rows(sec["water"])
        S += [Paragraph("Vegetation and water", h3)]
        S += [table(rows, ["Measure", "Value", "Type", "Method"], [38 * mm, 32 * mm, 24 * mm, W - 94 * mm])] if rows else [Paragraph("Not available.", body)]
        S += [Paragraph("Geospatial", h3), Paragraph(_safe(sec["geo"]["summary"]), body), Paragraph("Retrieved image evidence", h3)]
        for block in sec["evidence"]:
            if not block["items"]:
                S.append(Paragraph(_safe(f"{block['query']}: {block.get('error') or 'no patches'}"), small))
                continue
            S.append(Paragraph(f"<b>{_safe(block['query'])}</b>", small))
            cells, labels = [], []
            for e in block["items"]:
                p = picture(ingest.patch_thumb_path(settings, e["image_id"], e["idx"]), 38 * mm, 38 * mm)
                cells.append(p or "")
                labels.append(Paragraph(_safe(f"{e['patch_id']}  sim {e['score']:.3f}"), small))
            t = Table([cells, labels])
            S += [t, Spacer(1, 4)]
    if payload.get("comparison"):
        c = payload["comparison"]
        S += [Paragraph("Comparison", h2), Paragraph(_safe(c["summary"]), body), Spacer(1, 3),
              table(_meas_rows(c), ["Measure", "Value", "Type", "Method"], [38 * mm, 32 * mm, 24 * mm, W - 94 * mm])]
    S += [Paragraph("Limitations", h2)] + [Paragraph(_safe("- " + l), body) for l in payload["limitations"]]
    S += [Paragraph("Summary", h2), Paragraph(_safe(payload["summary"]).replace("\n", "<br/>"), body),
          Paragraph(_safe(f"Summary written by: {payload['summary_method']}"), small)]
    doc.build(S)
    return buf.getvalue()
