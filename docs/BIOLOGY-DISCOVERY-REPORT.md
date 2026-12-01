# Automatic biological asset discovery and binding

> Superseded matching/import experience: [NIH-IMPORT-REPORT.md](NIH-IMPORT-REPORT.md) documents short search variants, removal of the exact-label coverage gate, immediate in-app import, optional fallback, and verification with the student's actual uploads.

1 December 2026, branch `dev`. Implemented locally; no paid AI calls, AWS operations, n8n integration, push, merge or deployment.

Biology uploads now execute registry matching and runtime NIH discovery/retrieval. They no longer select a fixed heart asset ID. This produces a matching scientific **reference model**, not a patient-specific reconstruction or an arbitrary image-to-3D anatomical generator. Unsupported diagrams have an explicit discovery step and a labeled flat-image approximation.

## Actual execution path

1. `src/components/Upload.tsx`: upload PNG/JPEG, optionally specify species, POST `/api/diagram-lab/jobs`, poll its status. Known exact-image analyses remain cached; no automatic AI retry was added.
2. `backend/diagram_lab/api.py:create()`: validate file/MIME/size, retain the private original and optional user-specified species, schedule `Pipeline.process()`.
3. `backend/diagram_lab/service.py:Pipeline.analyze()`: reuse an exact recognition cache or use the existing free-project Gemini adapter. `RecognitionOutput` now accepts separate `organ`, `species` and `anatomical_region` strings. Local Pydantic validation still governs the result. Unknown species is not silently assumed human.
4. `backend/scientific_assets/binding.py:retrieval()` detects biology and invokes `biology.py:retrieve_biology()`. That searches every persistent biology asset and ranks verified identity plus recognized-component coverage. No heart-specific asset ID is used here.
5. If no candidate has at least 50% recognized-component coverage, call the configured `ScientificAssetProvider`. The implemented provider is `nih_provider.py:NIHScientificAssetProvider`, wrapping the existing `NIHProvider`.
6. Inspect source metadata/license, then retrieve and validate an eligible GLB. Compare actual source node **and mesh** names. Keep only unambiguous bindings; missing structures have `node: null`. Re-rank verified geometry before automatic selection.
7. Store the source record in `scientific-assets.sqlite3` and GLB bytes under content-hash storage. `Pipeline.process()` checks registered mesh IDs against the actual GLB, verifies its hash and returns a source bundle without a physiology solver.
8. `GeneratedScene.tsx` / `lab/Asset.tsx` load the actual GLB through GLTFLoader. Source parts and recognized labels support selection, highlighting, smooth focus, hide/show, exploded views and explanations. Unavailable labels are disabled and identified as missing. Existing heart direction arrows remain explicitly educational.

## Scientific compatibility

`backend/scientific_assets/anatomy.py` normalizes organ/species terminology, laterality, sex, condition and region. Matching rejects wrong/unknown source identity, a known species mismatch, incompatible requested side/sex/condition/region, prohibited redistribution, zero verified component coverage and ambiguous part names. Familiar body-region terms are checked against organ location; unsupported detailed-region claims require manual discovery. Required species must come from image evidence or the student's explicit selection.

Named-part aliases cover the existing heart and conservative anatomical synonyms; Allen/VH source prefixes and explicit L/R suffixes are normalized. Bilateral parts do not collapse into an invented single selectable structure. For example, unqualified “thalamus” is ambiguous if both sides exist; “Left thalamus” can bind to its actual source part.

A source assembly group can represent the complete reference organ. Newly ingested files gain a named grouping node around existing geometry; no anatomical mesh is created. The bundled heart's existing `VH_M_heart` group is also indexed. GLBs remain bounded to 32 MiB, 300 meshes, 500 nodes and three million accessor elements. The brain's 283 real meshes fit these limits; geometry was not decimated or replaced by primitive anatomy.

## NIH public-interface limits

Investigated the current [NIH FAQ](https://3d.nih.gov/faqs) and public entry/search pages. No stable documented general developer search API was established. The adapter uses the website's observed `/discover?q=...&sort=relevant`, `/entries/{id}` and `/api/download?submissionId=...&fileIds=...` mechanisms, **not an invented documented API**. The website adapter is best effort and fails closed. Next Flight length-prefixed description references are resolved for metadata evidence; source taxonomy verifies species.

When search HTML is client-rendered, the provider returns an external-reference search result. Operator-approved entry hints in `public/scientific/nih-approved-entries.json` supply additional **candidate IDs**, not bundled model files or guaranteed matches. Their current metadata, reuse permission and actual GLB anatomy must still pass validation. This is a curated discovery seed plus runtime retrieval, not unlimited automatic NIH search. It currently includes kidney 21002, lung 20974 and brain 20960. Adding approved IDs extends that seed. Alternatively, retrieve an entry through the UI/API to index it persistently; later uploads search it automatically. Existing indexed records lacking anatomy context are upgraded from verified entry metadata without downloading their GLB again.

The provider protocol is `backend/scientific_assets/providers.py:ScientificAssetProvider` (`discover_assets`, `describe`, `retrieve_asset`), allowing additional scientific repositories to be added without changing rendering or numerical models.

## What actually worked

The initial runtime test used a fresh asset registry containing no kidney, lung or brain. `Pipeline.process()` invoked NIH discovery and downloaded source files; it was not handed preloaded public GLBs for those organs. The reference files are cached privately under `.local/biology-discovery/runtime-data`, not added to the application's static asset bundle.

| Topic | Actual outcome | Source / dynamically indexed asset |
| --- | --- | --- |
| Existing human heart | Automatically matched the registered reference by identity and coverage; original private upload also passed using its historical real Gemini cache | Existing NIH 21000 reference; no fresh heart download required |
| Human right kidney | Runtime discovery/download succeeded; 75% fixture-component coverage; 24 source mesh parts plus whole-organ assembly | [NIH 21002 v2](https://3d.nih.gov/entries/21002), `nih-21002-2111035-v2`; normalized GLB **1,542,604 bytes**, CC BY 4.0 |
| Human lungs, compatible named bronchial parts | Runtime discovery/download succeeded; 75% fixture-component coverage; 56 source mesh parts plus whole-organ assembly | [NIH 20974 v2](https://3d.nih.gov/entries/20974), `nih-20974-2107383-v2`; **21,307,800 bytes**, CC BY 4.0 |
| Human brain, compatible named regions | Runtime discovery/download succeeded; 75% fixture-component coverage; 283 source mesh parts plus whole-organ assembly | [NIH 20960 v2](https://3d.nih.gov/entries/20960), `nih-20960-2104502-v2`; **11,972,252 bytes**, CC BY 4.0 |
| Unsupported biology | `discovery_required`; external NIH link and saveable labeled 2.5D view | No unrelated organ or fabricated 3D anatomy |

The second run for each new organ returned `origin: persistent_registry`, reused recognition and asset records, and recorded `discovery_called: false`. The first-run evidence records discovery invocation, source/version/license, coverage, mesh bindings and cache reuse in [evidence/biology-runtime.json](evidence/biology-runtime.json). Models retain source attribution; normalized interaction identifiers and grouping are disclosed, with source geometry unchanged.

**Recognition evidence boundary:** the new kidney/lung/brain/unsupported integration diagrams and analyses were explicit deterministic fixtures. Their NIH discovery, downloads, GLB validation, binding and browser rendering were real. No fresh Gemini request was made, so these tests do not establish live recognition accuracy on arbitrary unseen textbook images. The original human-heart browser case reused the previously recorded real Gemini analysis of that exact private image. None of the fixture analyses is labeled as a live Gemini response.

**A rejected source:** NIH 21008 declares a male lung but its available file and meshes carried `VH_F` markers. The adapter rejects this source identity conflict. The tested lung came from the consistent female entry 20974. Source descriptions and data still require scientific review; the app does not claim independent clinical validation.

## Manual discovery and 2.5D behavior

If no adequate model can be verified, `Pipeline.process()` returns a terminal `discovery_required` status with required context, candidate metadata/rejection reasons, search URL and explanation. This status survives restart and can be saved. The student can inspect an NIH entry ID, select a listed GLB, review its license and approve indexing using the existing retrieval endpoint. “Retry asset matching” uses `/api/diagram-lab/jobs/{id}/match` and exact-image recognition cache; it does not require another AI call. Indexing an unrelated organ does **not** make it match.

`BiologyDiscovery.tsx` renders this selection path. `DiagramApproximation.tsx` displays the original image with viewing tilt/zoom and selectable recognized labels. It explicitly states that depth, hidden structures, label pixel locations and physiology were not reconstructed. The browser stores the preview privately in IndexedDB for saved reopening. It does not claim a GLB exists, and does not localize labels to invented image hotspots. Approximation packs are not advertised as licensed source-model packs.

General biology, unknown species, detailed structures absent from the reference, incompatible side/condition and failed source downloads can still require manual discovery. The automatic examples above do not imply every kidney/lung/brain diagram has sufficient component coverage. For example, a nephron, missing vessel network or microscopic tissue drawing must not acquire a gross-organ model merely because it mentions that organ.

## Changed implementation files in this continuation

- `backend/scientific_assets/{anatomy,biology,providers,nih_provider}.py`: new matching, provider boundary, candidate ranking and upload-time retrieval.
- `backend/scientific_assets/{contracts,binding,nih,glb,api}.py`: biological identity/provenance, source-name retention, public metadata parsing and shared manual ingestion.
- `backend/diagram_lab/{contracts,recognition,providers,service,store,api,generation,scene_spec}.py`: recognition context, upload/rematch integration, terminal discovery state, actual-node validation and bounded scene support.
- `public/scientific/{catalog,nih-approved-entries}.json`: registered source identity and approved candidate-entry hints.
- `src/components/{Upload,DiagramWorkspace,GeneratedScene,BiologyDiscovery,DiagramApproximation}.tsx`, `src/diagramStore.ts`: automatic model/approximation routing, selection path, retained original and verified part interactions.
- `src/scientific/{offline,packValidation}.ts`: matching bounded geometry limits for real brain assets.
- `backend/tests/{conftest,test_biology_discovery,test_scientific_retrieval}.py`, `tests/e2e/biology-discovery.spec.ts`: source isolation, matching/retrieval/cache/license tests and browser proof.
- `scripts/verify_biology_retrieval.py`, this report, sanitized evidence and browser screenshots: reproducible explicit live-source verification.

## Tests and reproduction

- Final backend suite: **165 passed**. Tests cover identity rejection, region/condition constraints, missing/ambiguous components, actual GLB-name preservation, malformed source references/scenes, source license/sex conflicts, provider invocation, cache reuse, manual-index context migration, terminal state persistence, saving and cache-only rematching. Unit tests cannot make uncontrolled source or AI requests.
- Frontend unit suite: **61 passed**.
- Source/browser workflow suite: **8 passed**: kidney/lung/brain GLBs, approximation, source heart, water, circuit and original private heart cache.
- Biology plus original-lab browser regression: **17 passed**, including manual indexing and rejection of an unrelated indexed organ, native/source selection, hide/show/explode, stable canvas, save/reopen and all seven original labs. Together with the source workflow run, **21 distinct browser scenarios passed**. The four biology cases were also rerun against the final reloaded API.
- Production TypeScript/Vite build: passed. Existing Plotly chunk-size warning remains.
- An initial assertion expecting 14 heart component records was updated to include the existing whole-heart assembly group; the GLB still has the same 14 anatomical meshes. No unresolved numerical regression was found.

Run locally with `npm run lab`, open **http://127.0.0.1:5173**. Specify species if it cannot be established from the image. New recognition uses the existing explicitly enabled free-project Gemini policy; this continuation made no new AI request.

To reproduce source retrieval without AI:

```powershell
.\.venv\Scripts\python.exe scripts/verify_biology_retrieval.py --live
```

This explicitly enables only public NIH source requests and writes clearly labeled diagram/recognition fixtures, private access receipts and evidence under `.local/biology-discovery`. It never calls Gemini or AWS. Serve that data directory with an isolated API and Vite proxy before running the gated browser suite; set `PAPER2LAB_BIOLOGY_LIVE=true`, `PLAYWRIGHT_BASE_URL` to that Vite server, and use an installed Playwright browser (or `PLAYWRIGHT_CHROMIUM_EXECUTABLE`). Never seed fixture recognition into a student's normal data directory.

Screenshots: [kidney](screenshots/dynamic-kidney.png), [lungs](screenshots/dynamic-lung.png), [brain](screenshots/dynamic-brain.png). These show the actual retrieved meshes, not generated substitute primitives.
