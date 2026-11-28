import json

from app.agents.planner import plan_query


def tools(plan):
    return [s.tool for s in plan.steps]


def test_planner_routes_the_spec_examples():
    p = plan_query("Compare vegetation coverage in these two images.", ["a", "b"])
    assert tools(p) == ["estimate_vegetation_coverage", "estimate_vegetation_coverage", "compare_images"]
    assert [s.args["image_id"] for s in p.steps[:2]] == ["a", "b"]
    p = plan_query("Estimate the percentage of the image covered by vegetation.", ["a"])
    assert tools(p)[0] == "estimate_vegetation_coverage"
    p = plan_query("Find image regions containing water bodies.", ["a"])
    assert "retrieve_image_patches" in tools(p) and p.steps[-1].args["query"] == "water bodies"
    p = plan_query("Are there any visible signs of deforestation?", ["a"])
    assert p.intent == "deforestation" and p.caveats and "estimate_vegetation_coverage" in tools(p)
    p = plan_query("Generate a detailed analysis report of this image.", ["a"])
    assert tools(p) == ["generate_analysis_report"]
    p = plan_query("What coordinate system and resolution does this use?", ["a"])
    assert "extract_geospatial_metadata" in tools(p)
    p = plan_query("hmm and what about the north side?", ["a"])
    assert p.intent == "general" and "retrieve_image_patches" in tools(p)


def test_chat_runs_agent_returns_structured_grounded_response(client, services, fake_llm, img_a):
    r = client.post("/api/chat", json={"message": "Estimate the percentage of the image covered by vegetation.",
                                       "image_ids": [img_a["id"]]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["llm_used"] and body["intent"] == "vegetation"
    veg = next(m for m in body["measurements"] if m["label"] == "Vegetation coverage")
    assert veg["kind"] == "computed" and abs(veg["value"] - img_a["coverage"]["vegetation"]["percent"]) < 0.01
    assert body["evidence"] and all({"patch_id", "score", "thumb_url"} <= set(e) for e in body["evidence"])
    names = [t["tool"] for t in body["tools"]]
    assert names[0] == "estimate_vegetation_coverage"
    assert any(e["type"] == "tool" and e["status"] == "done" for e in body["trace"])
    # the LLM prompt contains the *measured* number, not an invented one
    prompt = fake_llm.calls[-1][-1]["content"]
    assert f"{round(veg['value'], 2)}" in prompt and "TOOL_RESULTS" in prompt


def test_follow_up_keeps_session_context(client, fake_llm, img_a):
    first = client.post("/api/chat", json={"message": "What do you see in this image?", "image_ids": [img_a["id"]]}).json()
    sid = first["session_id"]
    second = client.post("/api/chat", json={"message": "And how much of it is water?", "session_id": sid}).json()
    assert second["session_id"] == sid
    msgs = fake_llm.calls[-1]
    contents = " ".join(m["content"] for m in msgs)
    assert "What do you see in this image?" in contents          # earlier turn is in the prompt
    hist = client.get(f"/api/sessions/{sid}/messages").json()
    assert [m["role"] for m in hist["messages"]] == ["user", "assistant", "user", "assistant"]
    assert hist["session"]["title"].startswith("What do you see")


def test_compare_query_runs_per_image_tools_then_compare(client, img_a, img_b):
    s = client.post("/api/sessions", json={"image_ids": [img_a["id"], img_b["id"]]}).json()
    body = client.post("/api/chat", json={"session_id": s["id"], "message": "Compare vegetation coverage in these two images."}).json()
    assert [t["tool"] for t in body["tools"]] == ["estimate_vegetation_coverage", "estimate_vegetation_coverage", "compare_images"]
    assert {t["image_id"] for t in body["tools"][:2]} == {img_a["id"], img_b["id"]}
    assert any("not proof of real-world change" in c for c in body["caveats"])


def test_compare_with_one_image_explains_instead_of_crashing(client, img_a):
    body = client.post("/api/chat", json={"message": "Compare these images", "image_ids": [img_a["id"]]}).json()
    cmp_ = [t for t in body["tools"] if t["tool"] == "compare_images"][0]
    assert cmp_["ok"] is False and "two different images" in cmp_["summary"]


def test_llm_unavailable_falls_back_to_deterministic_answer(client, services, settings, img_a):
    from app.models.ollama_client import OllamaClient
    from app.core.config import Settings
    services.llm = OllamaClient(Settings(ollama_host="http://127.0.0.1:9", data_dir=settings.data_dir))
    body = client.post("/api/chat", json={"message": "How much water is there?", "image_ids": [img_a["id"]]}).json()
    assert body["llm_used"] is False and "not reachable" in body["llm_note"]
    assert "Compiled directly from tool outputs" in body["answer"] and "Water covers" in body["answer"]


def test_sse_stream_emits_tool_events_tokens_and_final(client, img_a):
    events = []
    with client.stream("POST", "/api/chat/stream", json={"message": "Describe this image", "image_ids": [img_a["id"]]}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        for line in r.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    types = [e["type"] for e in events]
    assert types[0] == "intent" and "tool" in types and "token" in types and types[-1] == "final"
    assert "".join(e["text"] for e in events if e["type"] == "token") == events[-1]["result"]["answer"]


def test_stream_reports_errors_as_events(client):
    with client.stream("POST", "/api/chat/stream", json={"message": "hi", "image_ids": ["doesnotexist"]}) as r:
        evs = [json.loads(l[6:]) for l in r.iter_lines() if l.startswith("data: ")]
    assert evs[-1]["type"] == "error" and "not found" in evs[-1]["message"].lower()


def test_chat_validation_errors(client):
    r = client.post("/api/chat", json={"message": "hello"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_input"
    assert client.post("/api/chat", json={"message": ""}).status_code == 422
    assert client.post("/api/chat", json={"message": "x", "session_id": "nope"}).status_code == 404
