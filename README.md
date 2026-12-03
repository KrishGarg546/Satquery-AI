# SatQuery AI

An interactive vision-language assistant for satellite and aerial imagery. Upload an image, ask questions in plain language, and see the patches, measurements and agent steps behind every answer. Everything runs locally: no paid APIs, no cloud, no GPU.

> **Status:** The core pipeline is implemented. A real Sentinel-2 SAFE product was processed through CPU CLIP, FAISS indexing, retrieval and result-asset endpoints. Browser-based folder selection, Ollama output and model accuracy against ground truth remain unverified; see [Verification status](#verification-status).

## Features

- **Upload and processing**: JPG, PNG, TIFF and GeoTIFF; Sentinel-2 SAFE folders or ZIPs with R10m B02/B03/B04/B08 JP2s; live processing status and georeferenced native-grid RGB/NDVI GeoTIFF exports.
- **Real analysis pipeline**: scene captions (local vision model), zero-shot land cover (CLIP), pixel-based vegetation and water coverage (NDVI/NDWI when a NIR band exists, colour indices otherwise), overlays.
- **Multimodal RAG**: patches embedded with CLIP, stored in FAISS; text queries embedded in the *same* CLIP space; evidence patches shown with ids and similarity scores.
- **Agent (LangGraph)**: one orchestrator and nine tools. The Agent Activity panel shows intent, chosen tools, status, evidence and the final answer.
- **Honest numbers**: every figure is tagged *computed* (deterministic pixel or metadata arithmetic), *model estimate* (neural output) or *metadata*. Real-world areas appear only when a GeoTIFF has a usable CRS.
- **Compare**: side-by-side, swipe, difference heatmap, coverage and land-cover deltas, with an explicit "visual difference is not proof of change" caveat.
- **Reports**: structured analysis exported as Markdown (self-contained) or PDF.
- **Graceful degradation**: no Ollama or no CLIP? Measurement tools still work, and answers are compiled from tool outputs and labelled as such.

## Architecture

```mermaid
flowchart LR
  UI[Next.js UI] -- REST + SSE --> API[FastAPI]
  API --> ING[Ingest pipeline]
  ING --> RAS[(Working raster, masks, patches)]
  ING --> CLIP[CLIP embedder]
  CLIP --> FAISS[(FAISS index per image)]
  API --> AG[LangGraph agent]
  AG -->|interpret| PL[Planner: rules or LLM]
  AG -->|execute| TL[9 tools]
  TL --> FAISS
  TL --> RAS
  TL --> OLL[Ollama: moondream, phi3]
  AG -->|synthesize| OLL
  API --> DB[(SQLite)]
```

Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Technology

Backend: Python, FastAPI, Pydantic v2, SQLAlchemy/SQLite, LangGraph, FAISS, OpenCV, Pillow, Rasterio, ReportLab, PyTorch + Transformers (CLIP). Local LLMs: Ollama (Phi-3 for reasoning, moondream for captions). Frontend: Next.js 14, React, TypeScript, Tailwind, Recharts, Lucide.

LangChain is not used directly: LangGraph alone covers the orchestration, and extra abstraction layers would only add memory and indirection.

## Agent workflow

```
question -> interpret (intent + tool plan) -> execute tools (in order, each traced) -> synthesize answer (LLM, streamed)
```

| Tool | What it does | Result type |
|---|---|---|
| `analyze_image` | Caption with moondream + scene composition | model estimate |
| `detect_objects` | YOLO if weights configured; otherwise CLIP patch ranking (no boxes, no counts) | model estimate |
| `classify_land_cover` | CLIP zero-shot per patch, area by painted label map | model estimate |
| `retrieve_image_patches` | Text -> CLIP -> FAISS top-k | evidence |
| `estimate_vegetation_coverage` | NDVI or Excess-Green mask | computed |
| `estimate_water_coverage` | NDWI or blue-dominance mask | computed |
| `compare_images` | Metadata, coverage deltas, visual-difference heatmap | computed |
| `extract_geospatial_metadata` | CRS, bounds, resolution, extent | metadata / computed |
| `generate_analysis_report` | Runs the tools above and stores a report | n/a |

Example: *"Compare vegetation coverage in these two images."* -> intent `compare` -> vegetation tool on A, vegetation tool on B, `compare_images` -> answer with both percentages, the difference and the caveat.

The default planner is a keyword/rule planner (instant, deterministic, inspectable). Set `SATQUERY_ROUTER_MODE=llm` to let Phi-3 choose tools; its plan is validated against the tool registry and falls back to rules on any problem.

## Multimodal RAG workflow

1. Upload -> image is read at a bounded working size (default 2048 px longest side).
2. Overlapping 256 px patches (64 px overlap; the patch size grows automatically above 400 patches).
3. Each patch is embedded with CLIP ViT-B/32 and L2-normalised.
4. Vectors go into a per-image FAISS `IndexFlatIP` (cosine). The index records which embedder built it and refuses to search with a different one.
5. A question's retrieval phrase is embedded with the CLIP *text* encoder (same space), top-k patches are returned with ids and scores.
6. Tool results and evidence ids are given to Phi-3, which is instructed to use only those facts.
7. The UI shows the retrieved patches; clicking one highlights its region on the full image.

CLIP similarities are typically 0.15 to 0.35. Compare them relatively; they are not probabilities.

## Installation

Requirements: macOS/Linux, Python 3.10+ (3.11 or 3.12 recommended), Node 18+, [Ollama](https://ollama.com/download).

```bash
./scripts/setup.sh             # venv, backend deps, frontend deps, .env files
./scripts/pull_models.sh       # ollama pull phi3 and moondream
python scripts/download_models.py   # optional: pre-download CLIP (~600 MB)
```

### Memory notes (8 GB Mac)

- Only one Ollama model is kept loaded (`OLLAMA_MAX_LOADED_MODELS=1` is set by `run_backend.sh`); the vision model is unloaded immediately after captioning.
- `SATQUERY_OLLAMA_KEEP_ALIVE=60s` frees RAM between questions.
- CLIP runs on CPU by default (`SATQUERY_DEVICE=cpu`); try `mps` if you want to experiment.
- Lower `SATQUERY_WORKING_MAX_PX` (for example 1536) for very large images.

## Run

```bash
./scripts/run_backend.sh       # http://127.0.0.1:8000  (interactive docs at /docs)
./scripts/run_frontend.sh      # http://localhost:3000
```

Open the app, click **Load sample scene** on the dashboard, and ask a question in the assistant. Check **Settings** for model availability.

Tests: `cd backend && pytest`. Frontend checks: `cd frontend && npm run typecheck && npm run build`.

## Sample data

Two procedurally generated **synthetic** scenes (farmland, forest, river, lake, built-up block; B has more built-up area and a cleared forest patch) are created in `data/samples` at startup. They are not real satellite imagery. Their known ground truth lets the tests verify the coverage maths. For Sentinel-2, choose a `.SAFE` folder or a ZIP containing one SAFE product from the Dashboard or Image Explorer. The app reads R10m B02/B03/B04/B08 JP2s through a lightweight VRT, applies product BOA offsets and NoData, and keeps analysis arrays bounded to the configured working size. It also writes native-grid, georeferenced 10 m GeoTIFF downloads: B04/B03/B02 RGB with per-band scale/offset metadata, and float32 B08/B04 NDVI. Also supported: Sentinel-2 RGB(+NIR) GeoTIFFs, NAIP, USGS Earth Explorer, and EuroSAT crops. Any file placed in `data/samples` appears in the sample list.

## API (summary)

Interactive documentation: `http://127.0.0.1:8000/docs`.

| Method and path | Purpose |
|---|---|
| `GET /api/health`, `GET /api/system` | Status, models, memory |
| `POST /api/images`, `GET /api/images`, `GET/DELETE /api/images/{id}` | Upload, list, inspect, delete |
| `POST /api/images/sentinel2-safe` | Upload a SAFE folder as a multi-band image |
| `POST /api/images/sentinel2-safe/zip` | Upload a ZIP containing one SAFE product |
| `GET /api/images/{id}/preview \| thumb \| patches \| patches/{n}/thumb \| overlay/{kind}.png` | Assets |
| `GET /api/images/{id}/derived/{rgb\|ndvi}.tif` | Native 10 m SAFE RGB or NDVI GeoTIFF |
| `POST /api/images/{id}/tools/{tool}` | Run one tool directly |
| `POST /api/images/{id}/reindex` | Rebuild patches and embeddings |
| `GET /api/samples`, `POST /api/samples/{name}/load` | Sample workflow |
| `POST /api/sessions`, `GET /api/sessions`, `GET /api/sessions/{id}/messages` | Chat history |
| `POST /api/chat`, `POST /api/chat/stream` | Ask (blocking, or SSE with agent events and tokens) |
| `POST /api/compare`, `GET /api/compare/diff.png` | Two-image comparison |
| `POST /api/reports`, `GET /api/reports/{id}`, `GET /api/reports/{id}/export?format=md\|pdf` | Reports |

Errors always look like `{"error": {"code": "...", "message": "..."}}`.

## Example queries

- What is visible in this satellite image?
- Identify buildings, roads, water bodies, and vegetation.
- Estimate the percentage of the image covered by vegetation.
- Find image regions containing water bodies.
- Are there any visible signs of deforestation? (the answer will say one image cannot establish change)
- What coordinate system and resolution does this file use?
- Compare vegetation coverage in these two images.
- Generate a detailed analysis report of this image.

## Known limitations

- **Vegetation and water** from RGB are colour-index heuristics. They were checked against synthetic ground truth only; real imagery (shadows, muddy water, snow, haze) will be less accurate. Sentinel-2 SAFE BOA offsets and quantification are applied to NDVI/NDWI inputs. The SAFE SCL cloud, shadow and snow classes are not currently masked. Generic rasters without band labels may still use the documented band-order assumption.
- **Land cover** is zero-shot, patch-level and approximate. It is not a segmentation model.
- **Object detection**: no detector is bundled. COCO-trained YOLO performs poorly on overhead imagery, so without DOTA-style OBB weights the tool returns a patch ranking with no boxes or counts, and says so.
- **Comparison** reports visual differences only. It does not do co-registration, so it is not temporal change detection.
- **Large images** are analysed at a reduced working size; real-world areas are scaled back correctly.
- Single user, no authentication, SQLite only.
- Phi-3 is small: answers are grounded by prompt rules but it can still misphrase. Numbers always come from the tool panels.

## Verification status

| Verified in the build sandbox | Not verified (please check on your Mac) |
|---|---|
| Backend tests (50 passed; CLIP and Ollama replaced by test doubles) | CLIP classification/retrieval accuracy against ground truth |
| Actual SAFE upload service + CPU CLIP: 15 valid patches indexed, FAISS retrieval returned evidence, preview/patch/overlay endpoints worked, and native 10 m RGB/NDVI GeoTIFFs preserved CRS/transform/NoData | Browser-based SAFE folder selection; real Ollama captions and answers |
| Real server run: upload, measure, chat, report, PDF with CLIP and Ollama absent | Real Phi-3 and moondream output; latency and RAM on 8 GB |
| Frontend type-check and production build | Browser UI and SAFE folder picker on the presentation Mac |
| Synthetic folder/ZIP tests and the actual SAFE R10m bands, NoData masks, BOA scaling, B04/B03/B02 RGB and B08/B04 NDVI | SAFE SCL cloud/shadow/snow masking; optional YOLO detector |

## Project evaluation

See [the evaluation notebook](notebooks/project_evaluation.ipynb) for the evidence-based score matrix, weighted implementation-readiness index, category scores, and unscored limitations. Its ratings describe engineering verification and demo readiness; they are not scientific accuracy scores. The latest landing-page change is explicitly marked as not build-verified.

## Screenshots

None are included, because the UI could not be rendered where this was built. After your first run, add images to `docs/screenshots/` and link them here.

## Future improvements

DOTA-trained OBB detector; RemoteCLIP or a remote-sensing-specific embedder behind the existing `Embedder` protocol; per-pixel segmentation (SAM/DeepLab); co-registration for true change detection; Playwright end-to-end tests; multi-user support.
