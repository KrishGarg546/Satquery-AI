"""Grounded answer synthesis: prompt construction, result compaction, deterministic fallback."""
from __future__ import annotations

import json
from typing import Any

SYSTEM_PROMPT = """You are SatQuery, an analyst assistant for satellite and aerial imagery.
Rules:
1. Use ONLY the facts in TOOL_RESULTS. Never invent numbers, objects, places or dates.
2. Quote numbers exactly as given and say whether each is a "computed" measurement or a "model estimate".
3. Cite image evidence by patch id (for example 1a2b3c4d:P0012) when it supports a statement.
4. If a tool failed or a capability is unavailable, say so plainly and what would fix it.
5. If CAVEATS are given, state them briefly.
6. Be concise: 3-8 sentences, short bullet points allowed. No preamble."""


def _trim(obj: Any, depth: int = 0) -> Any:
    if isinstance(obj, float):
        return round(obj, 2)
    if isinstance(obj, dict):
        return {k: _trim(v, depth + 1) for k, v in list(obj.items())[:14]
                if k not in ("detections", "regions", "geo", "metadata") or depth == 0 and k == "regions"}
    if isinstance(obj, list):
        return [_trim(v, depth + 1) for v in obj[:8]]
    return obj


def compact_results(results: list[dict]) -> str:
    out = []
    for r in results:
        out.append({
            "tool": r["tool"], "ok": r["ok"], "summary": r["summary"],
            "measurements": [{"label": m["label"], "value": m["value"], "unit": m.get("unit", ""),
                              "type": m["kind"].replace("_", " ")} for m in r.get("measurements", [])][:10],
            "evidence": [{"patch": e["patch_id"], "similarity": e["score"], "land_cover": e.get("label")}
                         for e in r.get("evidence", [])][:5],
            "limitations": r.get("limitations", [])[:3],
        })
    return json.dumps(out, ensure_ascii=False)


def build_messages(question: str, history: list[dict], results: list[dict], caveats: list[str]) -> list[dict]:
    msgs = [{"role": "system", "content": SYSTEM_PROMPT}]
    for h in history[-6:]:
        msgs.append({"role": h["role"], "content": h["content"][:700]})
    caveat_txt = "\n".join(f"- {c}" for c in caveats) or "none"
    msgs.append({"role": "user", "content":
                 f"TOOL_RESULTS:\n{compact_results(results)}\n\nCAVEATS:\n{caveat_txt}\n\nQUESTION: {question}"})
    return msgs


def deterministic_answer(results: list[dict], caveats: list[str], reason: str) -> str:
    lines = [f"*Compiled directly from tool outputs. The local language model was not used ({reason}).*", ""]
    for r in results:
        prefix = "" if r["ok"] else "Unavailable: "
        lines.append(f"- {prefix}{r['summary']}")
    if caveats:
        lines += ["", "**Caveats**"] + [f"- {c}" for c in caveats]
    return "\n".join(lines)
