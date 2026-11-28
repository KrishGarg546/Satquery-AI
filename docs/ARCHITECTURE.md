# Architecture

## Layout

```
backend/app
  core/            config (pydantic-settings), errors, logging
  database/        SQLAlchemy engine + models (images, patches, chat sessions/messages, reports)
  image_processing loader (JPG/PNG/TIFF/GeoTIFF), patching, coverage (NDVI/ExG...), geo, diff
  embeddings/      Embedder protocol + CLIP implementation
  rag/             per-image FAISS index (build / load / search)
  models/          Ollama client, land-cover prompts, optional detector
  tools/           the nine agent tools + registry
  agents/          planner (rules + optional LLM), synthesis (prompt/fallback), LangGraph graph
  services/        ingest pipeline, chat, reports, samples, service registry
  api/             FastAPI routers
frontend/          Next.js app router pages, components, hooks, API client
```

## Image processing pipeline (`services/ingest.py`)

Runs in a background task after upload; stage and progress are written to the `images` row, which the UI polls.

1. **Read** (`image_processing/loader.py`, `image_processing/sentinel2.py`). PIL for JPG/PNG; Rasterio for TIFF; Sentinel-2 SAFE folders/ZIPs use a temporary VRT over the aligned R10m B02/B03/B04/B08 JP2s. Large inputs are decimated to `WORKING_MAX_PX` for analysis. The bounded `WorkingRaster` contains uint8 RGB, a validity mask, scale factor, optional reflectance arrays and geospatial metadata.
2. **Band roles**: SAFE metadata names B02/B03/B04/B08 and supplies NoData, BOA quantification and offsets. SAFE RGB is B04/B03/B02 and NDVI uses B08/B04. Other rasters use colour interpretation or descriptions; absent metadata falls back to documented band-order assumptions.
3. **SAFE exports**: SAFE processing also writes native-grid, tiled GeoTIFFs for the three-band B04/B03/B02 composite and float32 B08/B04 NDVI. Processing streams 512 px windows, writes masks/NoData, and preserves the native CRS and affine transform. The Explorer exposes download links.
4. **Masks** (`coverage.py`): NDVI/NDWI when NIR exists, else Excess-Green and a blue-dominance rule. Masks are saved as PNGs, and percentages are stored in `analysis_cache`.
5. **Patches** (`patching.py`): overlapping grid; the effective size grows to respect `MAX_PATCHES`. Patches with less than 50% valid pixels are excluded. Thumbnails are saved; rows go to `patches`.
6. **Embeddings + FAISS** (optional): CLIP batch embedding runs in a persistent local worker, separate from FAISS's native OpenMP runtime; vectors are indexed with `IndexFlatIP`, with a sidecar JSON for the embedder name and dimension.
7. **Land cover**: CLIP text prompts for ten classes, softmax over patch embeddings, labels painted on a 1/4-resolution canvas, percentages stored as approximate patch-label shares.
8. If CLIP is unavailable the image still becomes `ready` with `index_status=unavailable` and a message; coverage, metadata and the preview all work.

## Geospatial rules (`geo.py`)

Real-world area is reported only if a CRS and affine transform exist. Projected CRS: pixel size from the transform times the CRS linear-unit factor. Geographic CRS: pixel size approximated at the scene's centre latitude (flagged as approximate). `area_km2` rescales by the working-resolution scale factor. Without georeferencing the tools say so and report pixel percentages only.

## Agent (`agents/`)

`graph.py` builds a LangGraph `StateGraph`: `interpret -> execute -> synthesize` (a conditional edge skips `execute` if the plan is empty). Nodes get a `ToolContext` and an `emit` callback through the run config. Each step emits an event (`intent`, `tool` running/done/error/skipped, `evidence`, `synthesis`, `token`), which the SSE endpoint forwards and the chat service stores as the trace.

- **Planner** (`planner.py`): regex intent detection across ten intents, then a tool plan per image. Comparison questions fan out per-image tools and finish with `compare_images`. Supporting retrieval steps are `optional`: if embeddings are unavailable they are marked *skipped* instead of failing the answer. Questions with a temporal flavour (deforestation) attach a caveat.
- **LLM planner** (optional): JSON-mode call validated against the registry.
- **Synthesis** (`synthesis.py`): system prompt forbids inventing numbers; tool results are compacted to a small JSON (summaries, measurements with their kind, evidence ids and scores, limitations) to fit Phi-3's 4k context; the last six turns are included for follow-ups. If the LLM is unreachable the answer is assembled from tool summaries and clearly labelled.

## Measurement kinds

Every `Measurement` carries `kind`: `computed` (pixel/metadata arithmetic), `model_estimate` (CLIP, vision LLM, detector), or `metadata`. The UI renders it as a badge next to each value; the report and PDF repeat it.

## Retrieval (`rag/index.py`, `tools/impl.py::retrieve_evidence`)

Query text is prefixed with "a satellite photo of" unless already a phrase, embedded with the CLIP text tower, searched in the image's FAISS index, and joined to `patches` rows for boxes and labels. A mismatched embedder name raises `embedding_mismatch` (HTTP 409) rather than returning nonsense.

## Chat and streaming (`services/chat.py`)

`handle_chat` loads session history, saves the user message, runs the agent, stores the assistant message with its structured payload (tools, measurements, evidence, limitations, artifacts, trace). `stream_chat` runs the same function in a worker thread and yields queued events as Server-Sent Events; errors arrive as an `error` event.

## Reports (`services/reports.py`)

`build_report` runs the tools per image (plus evidence queries and optionally `compare_images`), stores a JSON payload, and writes a summary with the LLM or a deterministic fallback. Markdown is rendered from the payload on demand (URL images in-app, base64 images on export); PDF uses ReportLab.

## Frontend

Next.js app router, client components. `ImagesProvider` holds the image list (adaptive polling while anything processes), the selected primary/secondary image (persisted in localStorage) and upload/sample/delete actions. `lib/api.ts` wraps fetch with typed errors and the SSE reader. The viewer implements zoom/pan with pointer events and keyboard control, overlays, a patch-grid toggle and evidence highlighting.

## Object detection

`models/detector.py` wraps Ultralytics YOLO and activates when `SATQUERY_DETECTOR_WEIGHTS` points to a file and `ultralytics` is installed (`requirements-optional.txt`). Use DOTA-trained oriented-bounding-box weights for aerial imagery. This path is written but has not been run.

## Testing

`backend/tests` (50 tests): patching, coverage vs. synthetic ground truth, NDVI path, GeoTIFF metadata and area scaling, SAFE folder/ZIP ingestion and export, full API pipeline, retrieval ranking, upload validation, embedding failure degradation, planner routing, chat grounding and follow-ups, SSE, comparison, reports/PDF, Ollama error messages. CLIP and Ollama are replaced by doubles in `tests/conftest.py`; product code never falls back to fake models. The user's real SAFE was additionally processed through CPU CLIP and FAISS; semantic classification accuracy is not ground-truth validated.
