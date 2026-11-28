# Project status

Last verified: 2026-11-28.

## Working core

| Area | Verified state |
|---|---|
| Backend | FastAPI upload/processing, tools, chat, reports and graceful degradation are covered by tests. |
| Frontend | Dashboard, Image Explorer, assistant, compare, reports and settings compile in a production build. Explorer supports ordinary image files plus Sentinel-2 SAFE folder and ZIP inputs. |
| Sentinel-2 | Actual L2A SAFE product processed with B02/B03/B04/B08; CRS, native affine transform, NoData, BOA scaling, RGB/NDVI and native 10 m GeoTIFF exports were checked. |
| Retrieval | Actual CPU CLIP embeddings, 512-D FAISS index, text query retrieval and patch thumbnails were exercised on the SAFE. Fifteen valid patches were indexed; 106 mostly invalid patches were excluded. |
| Tests | 50 backend tests pass. CLIP/Ollama doubles are used in the automated suite. Frontend type check and production build pass. |

## Presentation workflow

1. Run `./scripts/setup.sh` once, then `./scripts/run_backend.sh` and `./scripts/run_frontend.sh` in separate terminals.
2. Open the dashboard or Image Explorer. Upload a regular JPG/PNG/TIFF/GeoTIFF, a `.SAFE` folder, or a ZIP containing one SAFE product.
3. Wait for `ready`. Inspect the RGB preview, vegetation/water overlays, patch grid and metadata. SAFE metadata includes native-grid RGB and NDVI GeoTIFF download links.
4. Use Image Explorer's patch search or the assistant to retrieve evidence patches. CLIP similarity scores are relative similarities, not probabilities.

## Known limitations

- Automated integration tests use a deterministic test embedder. Real CPU CLIP was exercised on the actual SAFE and returned results; semantic accuracy was not compared to ground truth.
- Ollama captions/answers and the optional YOLO detector were not validated on this scene.
- SAFE SCL cloud, shadow and snow classes are not applied. The index masks NoData and non-positive reflectance; coverage rules remain heuristics.
- SAFE folder/ZIP selection was exercised through backend endpoints and service code, but the browser file-picker interaction was not visually tested.
- The normal single-file endpoint still accepts JPG/PNG/TIFF/GeoTIFF; use the separate SAFE folder/ZIP controls for Sentinel-2 JP2 products.

## Commands

```bash
./scripts/setup.sh
./scripts/run_backend.sh
./scripts/run_frontend.sh
cd backend && pytest -q
cd frontend && npm run typecheck && npm run build
```
