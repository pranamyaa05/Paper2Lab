# Paper2Lab Deployment, AWS S3 Shared Cache & Rural Offline Architecture

## 1. Deployment Options for Online & Zero-Internet Rural Schools

Paper2Lab is designed around a clean **zero-Gemini-token reuse tier** so schools in rural or low-connectivity areas can run rich 3D labs offline without depending on cloud LLMs.

| Deployment Mode | Network Required | Shared S3 Storage | Best Use Case |
|---|---|---|---|
| **A. Rural Offline PWA + `.paper2lab.json` Packs** | **None (0 kbps)** | Local IndexedDB + Cache API | Individual student phones/tablets via pre-loaded PWA or USB/SD-card `.paper2lab.json` packs |
| **B. Classroom Edge Box (`npm run dev:phone` / Pi + MinIO)** | **Local School Wi-Fi Only** | Open-source **MinIO** (`AWS_S3_ENDPOINT_URL`) or `.cache/shared_s3_repo/` | One teacher laptop or Raspberry Pi serving an entire classroom over local Wi-Fi |
| **C. Cloud Production (AWS S3 + ECS/Railway/CloudFront)** | Internet (only on first unseen upload) | **AWS S3 (`AWS_S3_BUCKET`)** | Shared public diagram repository across schools — repeat uploads hit S3 at **0 Gemini tokens** |

---

## 2. AWS S3 / Open-Source S3 Configuration

Set these optional environment variables in `.env`:

```env
# Option 1: Amazon S3
AWS_S3_BUCKET=paper2lab-shared-labs
AWS_REGION=ap-south-1
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
AWS_S3_PREFIX=paper2lab/shared-labs

# Option 2: Self-hosted Open-Source MinIO / Cloudflare R2 (for school edge servers)
AWS_S3_ENDPOINT_URL=http://127.0.0.1:9000
```

When `AWS_S3_BUCKET` is not set (or unreachable offline), `SharedLabStore` (`backend/app/scientific_assets/shared_store.py`) automatically persists to `.cache/shared_s3_repo/` (disk S3 mirror) alongside IndexedDB in the browser.

### How Cross-User Zero-Token Lookup Works
1. **Exact / Near-Duplicate Diagram Hit (`/api/v1/diagram/analyze`)**: Before calling Gemini, the backend computes SHA-256 and a 64-bit grayscale `dHash` of the uploaded diagram and checks the S3 index (`shared_store.lookup_image`). Identical or re-compressed textbook diagrams return immediately from S3 with **0 Gemini tokens**.
2. **Conceptual Reuse (`lookup_concept`)**: If another student photographed a different angle of the same labeled experiment (`title` + `concept` + `parts` keyword overlap ≥ 72%), Paper2Lab reuses the verified S3 simulation instead of running multi-turn Gemini CAD reconstruction + self-review.
3. **Auto-Persistence (`POST /api/v1/shared-labs`)**: Every successful upload automatically saves to **"Saved in this browser"** (matching the Demo Lab card format) and syncs to the shared S3 repository.

---

## 3. Chemistry & Physics 3D CAD Pipeline (`reconstruction.py` + `cadkit.py` + Blender 5.3)

```mermaid
flowchart LR
    A["1. Upload Image\n(<=1280px JPEG)"] --> B{"2. S3 Cache Hit?\n(SHA-256 / dHash)"}
    B -- Yes (0 tokens) --> H["8. Interactive R3F WebGL\n+ Live Sliders + Bubbles Tutor"]
    B -- No --> C["3. Gemini ConstructionPlan\n(inventory, parts, params, equations, build())"]
    C --> D["4. AST Sandbox + 40s Subprocess\n(cadkit.py + Manifold3D)"]
    D --> E["5. Mesh + Layout + Motion Check\n(check_layout & prepare_motion)"]
    E --> F["6. CPU Render Self-Review\n(render.py front + 3/4 view)"]
    F --> G["7. Blender 5.3 Postprocess\n(glass PBR, teardrop animated flame, .blend)"]
    G --> S["Publish to S3 + Browser Saved Cards"]
    G --> H
```

1. **Image Preparation**: Uploaded diagram is normalized to `<= 1280 px` JPEG and checked against AWS S3 / local shared repository.
2. **Structured Plan**: Gemini outputs `ConstructionPlan` JSON (`inventory`, `parts` with `bbox` and `motion`, equation-driven `params`/`readouts`, and Python `build()`).
3. **Toolkit (`cadkit.py`)**: Hollow one-end-open cylinders (`vessel(r, h, axis='x'|'-y'|...)`), `liquid()`, sculpted `flame()`, `tube()`, `curve()`, `lathe()`, `loft()`, and booleans.
4. **AST Sandbox (`sandbox.py`)**: Validates allowed names only (no imports or file I/O) and executes with CPU/memory caps and 40s timeout.
5. **Mesh Validation & Motion**: Exports multi-part `.glb`, rejects stacked solids (`check_layout`), and compiles parameter-reactive motion (`prepare_motion`).
6. **Visual Self-Review (`render.py`)**: Renders front & 3/4 views for Gemini critique + repair (up to 3 attempts), keeping any passable build.
7. **Blender 5.3 Enhancement (`postprocess_glb.py`)**: Applies translucent glassware shaders, photon streams, and sculpted multi-keyframe teardrop burner flames seated directly on the burner nozzle.
8. **60 FPS Display & Offline Bundles**: WebGL loads named meshes with live formula readouts, guided tours, speech, and one-click `.paper2lab.json` offline export for rural classrooms.
