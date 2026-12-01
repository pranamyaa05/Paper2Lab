# Diagram-to-interactive-3D implementation report

> Current Gemini fix and real upload evidence: [GEMINI-400-REPORT.md](GEMINI-400-REPORT.md). The provider workflow below is historical.

> Historical first slice. The latest implementation replaces active Meshy generation with local Blender and adds four core experiments; see [the current report](CORE-EXPERIMENTS-REPORT.md). Provider instructions and test counts below describe the earlier version.

Implemented on `feature/diagram-to-lab`, 30 November 2026. No push, merge, paid inference, or live image-to-3D generation was performed.

## 1. Actual baseline and changed files

Inspection found React 19 / TypeScript / Vite, R3F / Drei, Plotly, Zustand, three existing scientific engines, FastAPI, optional Bedrock Converse and ElevenLabs. There was **no Gemini integration**, Meshy/Tripo integration, embedding index, or durable diagram-to-viewer flow. The original neuron GLB already existed and is reused unchanged: `public/models/neuron.glb`, 6,713,004 bytes, registered in `public/models/manifest.json`. Pendulum and chemistry use existing procedural apparatus. Blender is an authoring tool, never a runtime dependency.

`backend/foundation/` and `docs/ARCHITECTURE.md` contain an earlier, unfinished larger backend foundation. Its SQLAlchemy worker/API and PostgreSQL/Alembic roadmap are **not wired into the application**. This urgent implementation uses a small stdlib SQLite store and reuses only its error and ingress/rate-limit helpers. It does not claim that earlier roadmap is complete.

This workspace initially had no project Git repository: Git resolved an unrelated parent repository that tracked none of this project. A local baseline repository/commit (`0341b75`) was created inside Paper2Lab, then the requested feature branch was created. The parent repository was not changed.

| Files | Implemented behavior |
| --- | --- |
| `backend/diagram_lab/contracts.py` | Strict Pydantic component graph, roles, bond types, endpoint/count validation, finite values |
| `backend/diagram_lab/registry.py` | Three versioned scientific models, aliases, topology/chemistry compatibility, stable bindings, canonical cache keys |
| `backend/diagram_lab/providers.py` | Gemini REST + optional Bedrock understanding interface, bounded image preview, strict structured parsing |
| `backend/diagram_lab/generation.py` | H2O/CO2 geometry, Meshy async adapter, bounded self-contained GLB validation |
| `backend/diagram_lab/store.py` | SQLite analyses/jobs/bundles/cache; private originals; content-addressed shared assets |
| `backend/diagram_lab/service.py` | Recognition/reuse/generation orchestration, scientific verification, safe failures, billable-operation gates |
| `backend/diagram_lab/api.py`, `__init__.py` | Upload, status, configuration, registry, approval, save, reopen, original and shared asset routes |
| `backend/main.py`, `backend/foundation/security.py` | Wire new router before static hosting; authorization CORS header; bounded ingress and local quotas |
| `src/components/Upload.tsx` | Existing dialog integrated with actual jobs, reviewed samples, honest provider/approval/status UI |
| `src/components/DiagramWorkspace.tsx` | Existing scientific workspace reuse, render-confirmed status, Save Experiment, My Experiments, reopening |
| `src/components/GeneratedScene.tsx` | Real selectable 3D mesh scene, orbit/zoom, hover, smooth focus, labels and structural guide |
| `src/diagramStore.ts`, `src/diagramStore.test.ts` | IndexedDB bundles, shared CacheStorage assets, local URL allowlist and content-hash checks |
| `src/components/lab/Asset.tsx`, `FrameReady.tsx` | Shared cached GLB loading and visible-frame readiness |
| `src/components/Scenes.tsx`, `lab/AnatomicalNeuron.tsx`, `Workspace.tsx` | Asset/state callbacks, named pendulum bindings, anatomical hover feedback; preserve equations and existing interactions |
| `src/App.tsx`, `src/main.tsx`, `src/diagram-lab.css` | Existing design/routes retained; added diagram and saved-gallery routes/styles |
| `public/diagrams/*`, `scripts/create_diagram_samples.py` | Three original, manually reviewed reference diagrams with exact SHA-256/spec provenance |
| `backend/tests/test_diagram_pipeline.py`, `tests/e2e/diagram-pipeline.spec.ts` | Pipeline/provider/science/persistence/real browser coverage |
| `.env.example`, `Dockerfile`, `backend/Dockerfile`, `.dockerignore`, `vite.config.ts` | Optional provider settings, container data/assets, exclude local credentials from build context, ignore generated data/test traces during Vite watching |
| `README.md`, `docs/ARCHITECTURE.md`, this report | Correct current implementation and startup instructions |

## 2. Actual flow

`PNG/JPEG upload -> signature/size/dimension validation -> private original + capability-protected job -> exact-image analysis cache -> configured understanding provider when necessary -> Pydantic graph validation -> normalized topic + topology compatibility -> shared model cache/library template -> supported molecular construction -> optional approved Meshy job -> R3F -> first visible frame -> save/reopen`.

Identical original bytes use SHA-256 analysis caching, valid for seven days and versioned by `diagram-spec-1`. Reviewed examples are explicitly seeded **manual analyses**, never presented as AI output. Arbitrary images are not recognized by filename or fabricated heuristics. Previews normalize EXIF/alpha, downsize to 1536 pixels and JPEG-compress before AI submission. Raw originals stay local.

No existing embedding service/index was found, so none is claimed. Matching is deterministic normalized topic/alias plus observed role counts, connected topology and solver/chemical compatibility. A double pendulum cannot silently receive the single-pendulum solver. Unsupported/incompatible known topology is rejected. Critical inferred parts cannot establish a match. Confidence alone never establishes compatibility.

Cache keys include the normalized graph, labels, binding IDs, parameter values, registry/model/solver versions and relevant generation settings. Neuron keys include the actual asset SHA. External generation keys additionally include the original image hash. Library and validated procedural paths take priority over external cached geometry.

Endpoints, all behind Vite's existing `/api` proxy:

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/api/diagram-lab/config`, `/models` | Non-secret capabilities, reviewed samples, model metadata |
| POST | `/api/diagram-lab/jobs` | Multipart `file`, return job ID and secret capability token |
| GET | `/api/diagram-lab/jobs/{id}` | Bearer-token status/progress/result |
| POST | `/api/diagram-lab/jobs/{id}/generate` | Operator-enabled **and per-job approved** billable generation |
| POST | `/api/diagram-lab/jobs/{id}/save` | Validate parameters, recompute numerical verification, save bundle |
| GET | `/api/diagram-lab/experiments/{id}` | Token-authorized saved bundle, no recognition/generation |
| GET | `/api/diagram-lab/jobs/{id}/original` | Token-authorized private original |
| GET | `/api/diagram-lab/assets/{sha256}.glb` | Shared immutable derived asset |

Existing health, simulations, legacy diagram API and voice/tutor endpoints are preserved. Frontend compatibility remains schema `2`, scientific model `lab-v2`; saved diagram bundles additionally check their own version `1.0`.

## 3. Reusable scientific models

| Model | Required compatibility | Representation / solver |
| --- | --- | --- |
| `simple_pendulum_v1` | One pivot, string and bob; correct connected topology | Existing apparatus / nonlinear damped pendulum |
| `strong_acid_titration_v1` | Explicit HCl, NaOH, phenolphthalein and beaker | Existing interactive chemistry apparatus / charge balance and indicator fraction |
| `fhn_neuron_v2` | One soma and axon, connected allowed anatomy | Actual original Blender GLB / 24-compartment FitzHugh–Nagumo cable |

The authoritative IDs, node names, aliases, constraints, source and validation scope are in `backend/diagram_lab/registry.py`. Library anatomy is a curated teaching model, not a measured reconstruction of each uploaded specimen. Chemistry recognition deliberately refuses unspecified acids/bases or other indicators.

## 4. Procedural reconstruction

H2O: three atom meshes with two single bonds, 104.5-degree bent geometry. CO2: three atoms, two double bonds, 180-degree linear geometry. Counts, elements, connectivity and bond orders are validated before construction. Components have stable selectable IDs within a grouped 3D object. This is true Three.js geometry with perspective, lighting and depth, not a textured plane or image extrusion.

The scene renderer supports spheres, cylinders, boxes, curved tubes/curves and nested groups. Only the two molecular planners are implemented; generic support for those mesh kinds does not imply arbitrary-scene scientific reconstruction. Molecular images have a clearly labeled structural guide and **no fabricated reaction/molecular dynamics**.

## 5. External providers and billing

Current local `/config` reports no configured understanding provider or Meshy key and both paid-operation flags false. No real Gemini, Bedrock or Meshy request was made or verified in this implementation. Provider tests use injected clients/HTTP mocks.

For unseen images, set server-only `GEMINI_API_KEY`, an explicitly accessible `GEMINI_MODEL`, and `AI_ALLOW_PAID_REQUESTS=true` after authorizing charges. Gemini is preferred when both Gemini values exist; otherwise a configured image-capable `BEDROCK_MODEL_ID` uses the existing AWS credential chain. Missing keys/access, malformed output, HTTP errors, timeouts and incomplete output are visible failures, not substitute science.

Optional Meshy requires `MESHY_API_KEY`, operator `MESHY_ALLOW_PAID_GENERATION=true`, and the dialog's per-job billable approval. The adapter submits a data-URI image, persists its task ID, polls status, downloads only from the documented HTTPS asset host, validates/caches a GLB, and attaches **no scientific solver**. Double-click claims are guarded. A polling timeout retains the task ID; explicit API retry can resume it without resubmission. No automatic paid retry occurs. The approval dialog does not yet provide recovery of an interrupted generation after page closure/restart.

The adapter follows [Meshy's official image-to-3D API](https://docs.meshy.ai/en/api/image-to-3d). Understanding uses [Gemini image input](https://aistudio.google.com/docs/image-understanding), [structured output](https://aistudio.google.com/docs/structured-output) and [Bedrock Converse](https://boto3.amazonaws.com/v1/documentation/api/latest/reference/services/bedrock-runtime/client/converse.html). Configured is distinct from live verified. The new opt-in flags govern the new diagram pipeline; existing explicitly requested lab-partner/legacy endpoints retain their previous provider behavior.

## 6. Scientific interaction

Recognized model parameters are schema-validated and passed into the **existing** Workspace and engines. Parameter changes recalculate numerical trajectories, scene state and Plotly data. Pause/resume/reset, direct bob dragging, spatial chemistry dosing, axon probing, timeline/graph synchronization, comparison and the existing AI lab partner remain available.

No scientific equations changed. Sources are `backend/models/{pendulum,chemistry,neuron}.py` and `src/science/models.ts`:

- Pendulum: `theta'' = -(g/L) sin(theta) - b theta'`, SciPy RK45 or explicit browser RK4.
- Chemistry: strong HCl/NaOH charge balance with water autoionization, additive volumes and illustrative phenolphthalein fraction.
- Neuron: 24 coupled dimensionless FHN compartments; interpolation maps numerical activity along the existing curved continuous axon, not 24 visible cylinders.

`component_bindings` maps diagram IDs to authored scene nodes and existing interaction roles. Generic generated meshes offer whole-surface selection/focus only; semantic segmentation is not invented. Molecular components support raycast selection/hover/focus and explanations, not simulation controls.

## 7. Save/reopen

Save stores a versioned bundle containing original reference/hash, analysis provenance, model/asset reference, scene/simulation specifications, component bindings, parameters, generation method, cache key and solver/model versions. Server save validates/recomputes the current scientific run. IndexedDB stores the same experiment and capability on this browser; My Experiments lists saved items. Shared GLBs are cached once by URL/content hash instead of embedded into every experiment.

Reopening reads IndexedDB and cached GLBs. Browser tests block all diagram API requests and successfully reopen/reload pendulum and the real neuron asset. Scientific trajectories are recomputed by the selected compatible backend or explicitly selected Offline browser solver. Offline mode does not silently replace backend compatibility/server errors. There is no service worker: a completely offline cold start of the website itself is not promised. Browser storage can be cleared/evicted; the local gallery is not cross-device/account sync.

Server data defaults to `.local/diagram-lab/` (SQLite WAL + private originals + shared assets); override with a writable `DIAGRAM_LAB_DATA_DIR`. Back up that directory for server persistence. Root Dockerfile includes referenced assets and a writable data directory; mount `/app/.local` for container persistence. Docker was not built/deployed during this task.

## 8. Executed verification

- Backend: **78 passed**, including existing scientific reference tests, reuse, exact hash caching across restart, incompatible topology/parameters, procedural generation, provider/timeout handling, retained task resumption, permissions, save/reopen, invalid MIME/signature/size, Gemini request shape, mocked Meshy lifecycle and unsafe GLB/reference rejection.
- Frontend: **38 passed**, including browser/Python parity, scientific behavior, compatibility and asset URL validation.
- Production build: **passed**, with the existing large Plotly chunk warning.
- Full browser regression: **28 passed in 4.4 minutes**, using installed Chrome via `PLAYWRIGHT_CHROMIUM_EXECUTABLE`. This includes all 25 existing tests and three new full upload workflows. The initial invocation could not launch because the Playwright-managed browser is missing; all 28 initial failures were executable-not-found launch failures, resolved by selecting installed Chrome. No failing application tests remain in the final run.
- Existing neuron asset contract and glTF Transform optimization fixture: **passed**; 26 meshes, 107,530 triangles, 12 textures, continuous normalized axon UVs. Patch whitespace check passed.
- Three new browser flows exercise actual Vite -> FastAPI -> registry -> scene: pendulum parameter recalculation/save/reopen; real neuron GLB/graph/device-cache reopening; water mesh raycast/reset/save/reopen. No paid-provider mocks are used to fake these actual local model workflows.
- Proxy health reports schema `2`, model `lab-v2`; configuration is retrieved through `http://127.0.0.1:5173/api/diagram-lab/config`.

Screenshots are captured by the browser suite and copied into the repository: [saved pendulum](screenshots/diagram-pendulum.png), [actual neuron GLB](screenshots/diagram-neuron.png), [procedural water](screenshots/diagram-water.png). The neuron and water captures were visually inspected; these are application renders, not concept images.

## 9. Exact local commands

From PowerShell:

```powershell
cd C:\Users\kasht\NewFolder\Paper2Lab
npm run lab
```

Open **http://127.0.0.1:5173**; API is port **8000**. The launcher refuses occupied ports rather than silently moving to another port or attaching to an old backend. The stack may already be running in this session; use that URL instead of launching a second copy.

Fresh installation only:

```powershell
npm ci
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
```

For a reliable key-free demo: Upload a diagram -> **Use Simple pendulum / Myelinated neuron / Water molecule diagram** -> Find my experiment -> Open interactive laboratory -> change parameters/inspect -> Save Experiment -> My Experiments -> Reopen.

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -q
npm test
npm run build
# Either install the managed browser once:
npx playwright install chromium
# Or use the browser already installed on this machine:
$env:PLAYWRIGHT_CHROMIUM_EXECUTABLE='C:\Program Files\Google\Chrome\Application\chrome.exe'
npm run test:e2e
```

## 10. Remaining limitations

Unknown-image recognition and external generation require authorized, accessible paid providers; live access/quality is unverified. Only three curated labs and two molecular structures are supported. No arbitrary anatomy reconstruction, model-generated equations, semantic embeddings, automatic mesh segmentation or generic scientific solver is claimed. Reviewed examples demonstrate exact-image reuse, not arbitrary AI generalization.

Processing uses one application process and in-process background tasks, not a distributed durable worker. Status/data persist, but interrupted work is marked interrupted rather than automatically resumed; retained external tasks require explicit API recovery. A provider submission whose response is lost before its task ID is persisted remains ambiguous and is not automatically retried. Public multi-user deployment needs authenticated ownership, distributed quotas/job leases, retention/storage controls and review of sharing derived assets. Capability tokens protect originals/jobs; derived assets are shared hash URLs, appropriate to this local MVP. No secrets were added to the frontend or committed.
