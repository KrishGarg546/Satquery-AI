import io
from pathlib import Path

import numpy as np
from PIL import Image

from app.core.config import get_settings


def test_health_and_system(client):
    assert client.get("/api/health").json()["status"] == "ok"
    s = client.get("/api/system").json()
    assert s["ollama"]["reachable"] and s["embedder"]["name"] == "test:color-fractions"
    assert "memory_total_gb" in s["system"]


def test_sample_pipeline_produces_patches_index_and_coverage(client, img_a):
    assert img_a["index_status"] == "ready" and img_a["patch_count"] > 20
    assert img_a["coverage"]["vegetation"]["percent"] > 30
    assert img_a["landcover"]["classes"]
    assert abs(sum(c["percent"] for c in img_a["landcover"]["classes"]) - 100) < 0.5
    landcover = client.post(f"/api/images/{img_a['id']}/tools/classify_land_cover", json={}).json()
    assert "not measured area" in landcover["summary"]
    assert any("not measured land-cover area" in limit for limit in landcover["limitations"])
    patches = client.get(f"/api/images/{img_a['id']}/patches").json()
    assert len(patches) == img_a["patch_count"] and patches[0]["patch_id"].startswith(img_a["id"][:8])
    for url in (img_a["preview_url"], img_a["thumb_url"], f"/api/images/{img_a['id']}/patches/0/thumb"):
        r = client.get(url)
        assert r.status_code == 200 and r.headers["content-type"].startswith("image/")
    for kind in ("vegetation", "water", "landcover"):
        r = client.get(f"/api/images/{img_a['id']}/overlay/{kind}.png")
        assert r.status_code == 200
        im = Image.open(io.BytesIO(r.content))
        assert im.mode == "RGBA" and im.size == (img_a["width"], img_a["height"])


def test_retrieval_returns_relevant_patches_with_scores(client, img_a):
    r = client.post(f"/api/images/{img_a['id']}/tools/retrieve_image_patches", json={"query": "water bodies", "k": 5})
    body = r.json()
    assert body["ok"] and len(body["evidence"]) == 5
    scores = [e["score"] for e in body["evidence"]]
    assert scores == sorted(scores, reverse=True)
    # top hit must really be a blue patch
    top = body["evidence"][0]
    prev = np.asarray(Image.open(io.BytesIO(client.get(img_a["preview_url"]).content)).convert("RGB"))
    b = top["bbox"]
    crop = prev[b["y"]:b["y"] + b["h"], b["x"]:b["x"] + b["w"]].reshape(-1, 3).astype(float)
    blue_frac = ((crop[:, 2] > crop[:, 0] * 1.08) & (crop[:, 2] >= crop[:, 1] * 0.95)).mean()
    assert blue_frac > 0.25, f"top 'water' patch is only {blue_frac:.0%} blue"


def test_invalid_uploads_are_rejected_with_clear_errors(client):
    r = client.post("/api/images", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_input"
    r = client.post("/api/images", files={"file": ("empty.png", b"", "image/png")})
    assert r.status_code == 422
    r = client.post("/api/images", files={"file": ("fake.png", b"not really a png", "image/png")})
    assert r.status_code == 201
    img = client.get(f"/api/images/{r.json()['id']}").json()
    assert img["status"] == "failed" and "could not be read" in img["error"]


def test_upload_png_end_to_end_and_delete_cleans_files(client):
    buf = io.BytesIO()
    Image.fromarray(np.random.default_rng(0).integers(0, 255, (300, 500, 3), dtype=np.uint8)).save(buf, "PNG")
    r = client.post("/api/images", files={"file": ("rand.png", buf.getvalue(), "image/png")})
    iid = r.json()["id"]
    img = client.get(f"/api/images/{iid}").json()
    assert img["status"] == "ready" and (img["orig_width"], img["orig_height"]) == (500, 300)
    s = get_settings()
    assert list(s.path("patches").joinpath(iid).glob("*.jpg"))
    assert client.delete(f"/api/images/{iid}").status_code == 204
    assert client.get(f"/api/images/{iid}").status_code == 404
    assert not s.path("patches").joinpath(iid).exists()
    assert not list(s.path("uploads").glob(f"{iid}*"))


def test_mostly_invalid_patches_are_not_indexed(client):
    rgba = np.zeros((256, 600, 4), dtype=np.uint8)
    rgba[:, :, :3] = (30, 150, 40)
    rgba[:, :400, 3] = 255
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG")

    response = client.post("/api/images", files={"file": ("partial.png", buf.getvalue(), "image/png")})
    image = client.get(f"/api/images/{response.json()['id']}").json()
    patches = client.get(f"/api/images/{image['id']}/patches").json()

    assert image["status"] == "ready" and image["index_status"] == "ready"
    assert image["patch_count"] == len(patches) == 2
    assert [patch["patch_id"][-5:] for patch in patches] == ["P0000", "P0001"]


def test_all_invalid_image_completes_without_empty_embedding_failure(client):
    rgba = np.zeros((80, 100, 4), dtype=np.uint8)
    rgba[:, :, 0] = 220
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG")

    response = client.post("/api/images", files={"file": ("transparent.png", buf.getvalue(), "image/png")})
    image = client.get(f"/api/images/{response.json()['id']}").json()

    assert image["status"] == "ready"
    assert image["patch_count"] == 0
    assert image["index_status"] == "unavailable"
    assert "50% valid" in image["index_message"]


def test_embedding_failure_degrades_gracefully(client, services):
    from tests.conftest import BrokenEmbedder
    services.embedder = BrokenEmbedder()
    r = client.post("/api/samples/synthetic_scene_a.png/load")
    # sample may already exist from other tests; force a fresh upload instead
    with open(get_settings().path("samples") / "synthetic_scene_a.png", "rb") as fh:
        r = client.post("/api/images", files={"file": ("a2.png", fh.read(), "image/png")})
    img = client.get(f"/api/images/{r.json()['id']}").json()
    assert img["status"] == "ready" and img["index_status"] == "unavailable"
    assert img["coverage"]["vegetation"]["percent"] > 30          # non-neural tools still work
    res = client.post(f"/api/images/{img['id']}/tools/retrieve_image_patches", json={"query": "water"}).json()
    assert res["ok"] is False and "CLIP unavailable" in res["summary"]


def test_dashboard_counts(client, img_a):
    d = client.get("/api/dashboard").json()
    assert d["counts"]["images"] >= 1 and d["recent_images"]
