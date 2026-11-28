import io

from PIL import Image


def test_compare_endpoint_numbers_and_diff_image(client, img_a, img_b):
    r = client.post("/api/compare", json={"image_a": img_a["id"], "image_b": img_b["id"]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] and body["narrative_method"] == "phi3" or body["narrative"]
    va, vb = img_a["coverage"]["vegetation"]["percent"], img_b["coverage"]["vegetation"]["percent"]
    delta = next(m for m in body["measurements"] if m["label"] == "Vegetation coverage difference (B - A)")
    assert abs(delta["value"] - (vb - va)) < 0.01 and delta["value"] < -3      # B has less vegetation by construction
    vd = body["data"]["visual_difference"]
    assert vd["changed_percent"] > 1 and vd["regions"][0]["changed_percent"] >= vd["regions"][-1]["changed_percent"]
    assert any("not verified temporal change detection" in l for l in body["limitations"])
    img = client.get(body["artifacts"]["difference_overlay"])
    assert img.status_code == 200 and Image.open(io.BytesIO(img.content)).size == (img_a["width"], img_a["height"])


def test_compare_same_image_is_rejected(client, img_a):
    r = client.post("/api/compare", json={"image_a": img_a["id"], "image_b": img_a["id"]}).json()
    assert r["ok"] is False and "two different images" in r["summary"]


def test_report_generation_and_exports(client, img_a, img_b):
    r = client.post("/api/reports", json={"image_id": img_a["id"], "image_id_b": img_b["id"]})
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    full = client.get(f"/api/reports/{rid}").json()
    md = full["markdown"]
    for heading in ("### Overview", "### Scene description", "### Detected objects", "### Land-cover observations",
                    "### Vegetation and water", "### Retrieved image evidence", "## Comparison", "## Limitations", "## Summary"):
        assert heading in md, heading
    assert "computed" in md and "model estimate" in md
    exp = client.get(f"/api/reports/{rid}/export?format=md")
    assert exp.status_code == 200 and "data:image/jpeg;base64," in exp.text      # self-contained export
    pdf = client.get(f"/api/reports/{rid}/export?format=pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF" and len(pdf.content) > 10_000
    assert client.get(f"/api/reports/{rid}/export?format=docx").status_code == 422
    assert any(x["id"] == rid for x in client.get("/api/reports").json())
    assert client.delete(f"/api/reports/{rid}").status_code == 204


def test_report_via_agent_tool(client, img_a):
    body = client.post("/api/chat", json={"message": "Generate a detailed analysis report of this image.", "image_ids": [img_a["id"]]}).json()
    assert body["tools"][0]["tool"] == "generate_analysis_report" and body["tools"][0]["ok"]
    assert any(a["name"] == "pdf" for a in body["artifacts"])
