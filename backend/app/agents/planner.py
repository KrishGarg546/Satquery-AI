"""Intent detection + tool planning.

`plan_query` is a deterministic keyword planner (default, instant, fully inspectable).
`llm_plan` optionally lets the local LLM choose tools (SATQUERY_ROUTER_MODE=llm); its output is
validated against the tool registry and falls back to the rules planner on any problem.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import asdict, dataclass, field

from app.tools.base import REGISTRY

log = logging.getLogger(__name__)


@dataclass
class Step:
    tool: str
    args: dict
    reason: str
    optional: bool = False  # supplementary evidence step: failure is "skipped", not an error


@dataclass
class Plan:
    intent: str
    steps: list[Step] = field(default_factory=list)
    caveats: list[str] = field(default_factory=list)
    router: str = "rules"

    def to_dict(self) -> dict:
        return {"intent": self.intent, "router": self.router, "caveats": self.caveats,
                "steps": [asdict(s) for s in self.steps]}


def _p(pat: str) -> re.Pattern:
    return re.compile(pat, re.I)


PATTERNS = {
    "compare": _p(r"\b(compar\w*|differences?|differ\w*|versus|vs\.?|what changed|between (the|these) (two )?images)\b"),
    "report": _p(r"\b(report|full analysis|detailed analysis|comprehensive analysis)\b"),
    "deforestation": _p(r"\b(deforest\w*|clear[- ]?cut\w*|logging|tree loss|forest loss)\b"),
    "vegetation": _p(r"\b(vegetat\w*|green(ery|ness)?|trees?|forest\w*|canopy|plants?|ndvi|woodland)\b"),
    "water": _p(r"\b(water\w*|rivers?|lakes?|sea|ocean|ponds?|coast\w*|flood\w*|reservoirs?|ndwi)\b"),
    "landcover": _p(r"\b(land[- ]?cover|land[- ]?use|classif\w*|agricultur\w*|farm\w*|crops?|croplands?|fields?|urban|built[- ]?up|"
                    r"settlement\w*|residential|industrial|dense|development)\b"),
    "objects": _p(r"\b(objects?|detect\w*|buildings?|roads?|highways?|vehicles?|cars?|ships?|boats?|planes?|aircraft|airports?|"
                  r"bridges?|storage tanks?|structures?)\b"),
    "geo": _p(r"\b(coordinates?|crs|projection|bounds?|bounding box|geospatial|geographic\w*|resolution|square (km|kilomet\w+|met\w+)|"
              r"km2|km²|hectares?|extent|georeferenc\w*|latitude|longitude|area (of|in)|how (big|large))\b"),
    "retrieve": _p(r"\b(find|locate|where|show me|highlight|which (regions?|patches?|areas?|tiles?)|regions? (containing|with)|patches?)\b"),
    "describe": _p(r"\b(what (is|do you see|can you see)|describe|visible|overview|scene|summari[sz]e|tell me about|characteristics|look like)\b"),
}
BOTH = _p(r"\b(both|each|these (two )?images|two images|second image|other image)\b")
PRIORITY = ["compare", "report", "deforestation", "vegetation", "water", "landcover", "objects", "geo", "retrieve", "describe"]

OBJECT_MAP = [
    (_p(r"buildings?|houses?|structures?"), "buildings and houses"),
    (_p(r"roads?|highways?"), "roads"),
    (_p(r"bridges?"), "bridges"),
    (_p(r"ships?|boats?"), "ships or boats"),
    (_p(r"planes?|aircraft|airports?|runways?"), "aircraft or runways"),
    (_p(r"storage tanks?|tanks?"), "storage tanks"),
    (_p(r"cars?|vehicles?"), "parked cars and vehicles"),
]
SUPPORT_QUERY = {
    "vegetation": "vegetation, trees and green fields",
    "deforestation": "bare cleared land where forest was removed",
    "water": "water bodies, river or lake",
    "landcover": "the dominant land cover",
}


def extract_query(q: str) -> str:
    m = re.search(r"(?:containing|contain|contains|with|showing|of|for|where (?:is|are))\s+(.+?)[?.!]*$", q, re.I)
    s = (m.group(1) if m else q).strip()
    return re.sub(r"^(the|any|all)\s+", "", s, flags=re.I)[:200]


def plan_query(question: str, image_ids: list[str]) -> Plan:
    n = len(image_ids)
    a = image_ids[0] if image_ids else None
    b = image_ids[1] if n > 1 else None
    hit = {k for k, p in PATTERNS.items() if p.search(question)}
    intent = next((k for k in PRIORITY if k in hit), "general")
    plan = Plan(intent=intent)
    both = n >= 2 and ("compare" in hit or bool(BOTH.search(question)))
    targets = [i for i in ([a, b] if both else [a]) if i]

    def add(tool: str, reason: str, optional: bool = False, targets_: list[str] | None = None, **kw):
        for t in (targets_ if targets_ is not None else targets):
            plan.steps.append(Step(tool, {"image_id": t, **kw}, reason, optional))

    if "report" in hit:
        plan.steps.append(Step("generate_analysis_report", {"image_id": a}, "User asked for a report"))
        return plan

    if "compare" in hit:
        veg, wat = "vegetation" in hit, "water" in hit
        focus = "vegetation" if veg and not wat else "water" if wat and not veg else None
        if focus is None or focus == "vegetation":
            add("estimate_vegetation_coverage", "Measure vegetation in each image", targets_=[i for i in (a, b) if i])
        if focus is None or focus == "water":
            add("estimate_water_coverage", "Measure water in each image", targets_=[i for i in (a, b) if i])
        if focus is None and "landcover" in hit:
            add("classify_land_cover", "Compare land-cover mix", targets_=[i for i in (a, b) if i])
        plan.steps.append(Step("compare_images", {"image_id": a, "image_id_b": b, "focus": focus},
                               "Compute visual difference and combine per-image results"))
        plan.caveats.append("A visual difference between two images is not proof of real-world change.")
        return plan

    if "deforestation" in hit:
        add("estimate_vegetation_coverage", "Measure current vegetation cover")
        if n < 2:
            add("classify_land_cover", "Look for cleared / bare land classes")
        add("retrieve_image_patches", "Show patches resembling cleared forest", optional=True,
            query=SUPPORT_QUERY["deforestation"])
        plan.caveats.append("Deforestation is a change over time. A single image cannot establish it; "
                            "compare with an earlier image of the same area.")
        return plan

    if "describe" in hit:
        add("analyze_image", "Describe the scene")
    if "vegetation" in hit:
        add("estimate_vegetation_coverage", "Measure vegetation cover")
    if "water" in hit:
        add("estimate_water_coverage", "Measure water cover")
    if "landcover" in hit:
        add("classify_land_cover", "Classify land cover")
    if "objects" in hit:
        qs = [label for pat, label in OBJECT_MAP if pat.search(question)]
        add("detect_objects", "Look for man-made objects", **({"queries": qs} if qs else {}))
    if "geo" in hit:
        add("extract_geospatial_metadata", "Read geospatial metadata")
    if "retrieve" in hit and not any(s.tool == "retrieve_image_patches" for s in plan.steps):
        add("retrieve_image_patches", "Find matching patches", query=extract_query(question))

    if not plan.steps:  # follow-ups / unclear questions: ground the answer in retrieval + scene summary
        plan.intent = "general"
        add("retrieve_image_patches", "Ground the answer in the most relevant patches", query=extract_query(question))
        add("analyze_image", "Provide scene context")
        return plan

    support = next((k for k in ("vegetation", "water", "landcover") if k in hit), None)
    if support and not any(s.tool == "retrieve_image_patches" for s in plan.steps):
        add("retrieve_image_patches", "Attach visual evidence", optional=True, query=SUPPORT_QUERY[support])
    return plan


# ---------------------------------------------------------------- optional LLM planner
def llm_plan(llm, question: str, image_ids: list[str]) -> Plan | None:
    tools = "\n".join(f"- {s.name}: {s.description} args={json.dumps(s.args)}" for s in REGISTRY.values())
    sys_msg = ("You plan tool calls for a satellite-image assistant. Choose the minimum tools needed. "
               "Reply with JSON only: {\"intent\": str, \"steps\": [{\"tool\": str, \"args\": object, \"reason\": str}]}. "
               f"Available image ids: {image_ids}. Tools:\n{tools}")
    try:
        raw = llm.chat([{"role": "system", "content": sys_msg}, {"role": "user", "content": question}],
                       json_mode=True, num_predict=400)
        data = json.loads(raw)
        steps = []
        for st in data.get("steps", [])[:6]:
            name = st.get("tool")
            if name not in REGISTRY:
                return None
            args = {k: v for k, v in (st.get("args") or {}).items() if k in REGISTRY[name].args}
            if "image_id" in REGISTRY[name].args and args.get("image_id") not in image_ids:
                args["image_id"] = image_ids[0]
            steps.append(Step(name, args, str(st.get("reason", ""))[:200]))
        if not steps:
            return None
        return Plan(intent=str(data.get("intent", "llm"))[:40], steps=steps, router="llm")
    except Exception as e:  # noqa: BLE001 - any parse/transport problem -> rules fallback
        log.info("LLM planner failed (%s); using rules", e)
        return None
