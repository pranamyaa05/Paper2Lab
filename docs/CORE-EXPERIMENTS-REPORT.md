# Blender generation and core experiments — implementation report

> Historical core-experiment report. Current source retrieval, additional mechanics labs and offline packs are in [SCIENTIFIC-RETRIEVAL-REPORT.md](SCIENTIFIC-RETRIEVAL-REPORT.md). The earlier provider fix is in [GEMINI-400-REPORT.md](GEMINI-400-REPORT.md).

30 November 2026, branch `feature/diagram-to-lab`. No push, merge, paid image recognition or paid mesh generation was performed. This report supersedes the Meshy workflow in `DIAGRAM_PIPELINE.md`.

## 1. Actual files changed

| Files | Changes in this task |
| --- | --- |
| `backend/core_lab/{__init__,catalog,models,api}.py` | Four approved teaching scenes, strict parameters, independent motor/circuit calculations, metadata and numerical API |
| `backend/diagram_lab/blender_worker.py` | Local Blender discovery, single-worker gate, fixed exporter invocation, timeout, export validation and versioned build cache |
| `scripts/blender/build_scene.py` | Approved geometry exporter; named hierarchy, curved tubes/coils, shaped magnets, cutaways, organelles, biological image textures and GLB export |
| `scripts/build_core_assets.py` | Generate/validate all four core assets, publish content-versioned paths, update manifest and browser catalog |
| `backend/diagram_lab/{contracts,providers,registry,service,api,store}.py` | Seven-model matching, core topology checks, structured scene metadata, local Blender generation/fallback, unsupported outcomes, core save validation, disable external mesh generation |
| `backend/main.py` | Register the independent core numerical/metadata endpoints before static hosting |
| `src/core/{types,models,geometry,persistence,voice}.ts` | Core metadata, exact motor stepping, circuit calculations, explicit Three.js fallback, saved bundles and voice-ready tutor interface |
| `src/components/{CoreCard,CoreScene,CoreWorkspace}.tsx` | Four labs, real GLB loading, native selection/hover/focus, stable camera/canvas, controls/readings/graph, organelle visibility/explosion/comparison and saving |
| `src/hooks.ts`, `src/components/Workspace.tsx` | Keep last confirmed backend result visible during recalculation; preserve timeline/play state on normal parameter edits |
| `src/components/{Upload,DiagramWorkspace,GeneratedScene}.tsx`, `src/diagramStore.ts` | Configuration diagnostics/retry, local Blender status, core bundle reopening, known molecular mesh selection and expanded persistence types |
| `src/App.tsx`, `src/components/Scenes.tsx`, `src/components/lab/{SceneLabel,FrameReady}.tsx` | Seven library entries/routes, scene instrumentation, shared sprite labels, post-draw readiness and lazy module loading |
| `src/core-lab.css`, `src/main.tsx` | Existing visual design extended to the new labs and phone layouts |
| `scripts/create_diagram_samples.py`, `public/diagrams/*` | Seven explicitly reviewed original diagram references; no fabricated AI analysis |
| `public/core/catalog.json`, `public/models/core/*.glb`, `public/models/manifest.json` | Generated geometry/metadata; versioned shared asset URLs |
| `backend/tests/test_core_labs.py`, `backend/tests/test_diagram_pipeline.py`, `src/core/models.test.ts`, `tests/e2e/{core-experiments,diagram-pipeline,manipulation}.spec.ts` | Numerical references, real/mocked worker paths, local generation/reuse, unsupported diagrams, persistence, interactions, explicit replay reset and refresh regression |
| `.env.example`, `Dockerfile`, `backend/Dockerfile` | Server-only Gemini configuration, optional Blender path, ship the approved exporter with existing container definitions |
| `README.md`, `scripts/blender/README.md`, reports and screenshots | Current setup, demonstrations, executed checks and limitations |

Earlier diagram-pipeline changes remain in this working tree. No scientific equations in the original pendulum, chemistry or neuron engines were changed.

## 2. Root cause of upload failure and Gemini configuration

The backend had **no `GEMINI_API_KEY`, no `GEMINI_MODEL`, no `BEDROCK_MODEL_ID`**, and `AI_ALLOW_PAID_REQUESTS` was unset (therefore false). The existing adapter was present, but these prerequisites deliberately prevented unknown-image API requests. There was no real-key configuration to repair or verify. Calling a model anyway would have bypassed the requested approval controls.

`backend/main.py` loads the project-root `.env` into the server environment. `backend/diagram_lab/providers.py` prefers Gemini only when both key and explicit model are present, otherwise optionally Bedrock. Gemini uses the backend REST `generateContent` endpoint, an `x-goog-api-key` header, bounded image preview and structured JSON schema. Pydantic validates roles, relationships, counts, endpoints and parameters. Credentials never enter a `VITE_` variable or API response.

The upload dialog now explains setup requirements rather than showing a bare “failed” status. Configuration fetch failures have an explicit **Retry diagram service** action. Unsupported diagrams receive an unsupported result; the UI does not claim a 2.5D or invented anatomical reconstruction.

To configure actual unknown-image recognition, preserve any existing `.env`:

```powershell
cd C:\Users\kasht\NewFolder\Paper2Lab
if (!(Test-Path -LiteralPath '.env')) { Copy-Item .env.example .env }
notepad .env
```

Set these **backend-only** entries, using a model ID available to your own Google AI account:

```dotenv
GEMINI_API_KEY=YOUR_REAL_KEY
GEMINI_MODEL=YOUR_ACCESSIBLE_IMAGE_AND_STRUCTURED_OUTPUT_MODEL_ID
# Explicit opt-in to potentially billable analysis of uncached images:
AI_ALLOW_PAID_REQUESTS=true
BLENDER_EXECUTABLE=C:/Program Files/Blender Foundation/Blender 5.3/blender.exe
```

Restart the current backend/development stack after changing `.env`; loading configuration is not a live access test. Without a key, keep `AI_ALLOW_PAID_REQUESTS=false` and use reviewed references. No key is needed for the seven existing labs, exact reviewed image hits or cached analysis. See [Gemini image input](https://aistudio.google.com/docs/image-understanding) and [structured JSON output](https://aistudio.google.com/docs/structured-output).

## 3. Root cause of parameter-triggered restarting

This was not native form submission. `Workspace.tsx` wrapped the whole lab in `hidden={blocked}`. Every parameter key initially lacked a matching remote response, so `useSimulation` set `blocked=true`, hid the controls/canvas, and then showed them again. Canvas resizing from hidden dimensions also activated camera-fitting effects. Separately, `commit()` called `playback.reset()` and `usePlayback` used the complete parameter JSON as its reset key, restarting the timeline on every edit.

The hook now retains the **last confirmed backend result** during a valid recalculation, labels it as such, and leaves the existing canvas/controls visible. It does not substitute a browser result for a backend error. Errors and incompatible versions still block results; Offline mode remains explicit. Normal edits preserve timeline/play state. Explicit reset, drag release, stimulus and restore actions retain their intentional behavior. Original lab trajectories are recalculated for the new constant parameters at the current cursor; this is not a new model of continuously varying pendulum length or neural parameters.

The regression test stores the original document/canvas identity, rotates the camera, seeks to time 5, delays a real FastAPI response, changes mass and checks visibility, identity, camera position and time. The camera comparison allows the final tiny displacement from OrbitControls damping, not a reset. Explicit Reset now records a fresh initial state and resets the timeline. New motor parameter edits use exact piecewise stepping from the current angular state and preserve both speed and angle.

Native neuron probe targets are published only after the actual GLB shader has initialized. `FrameReady` guarantees one post-draw invalidation even on normal routes without a readiness callback: demand rendering otherwise sometimes stopped after the first draw, leaving probe projections at their pre-load state. Native probe and continuous-activity tests passed three repeated runs after this fix.

## 4. Blender installation and integration

Verified **Blender 5.3.0**, executable `C:\Program Files\Blender Foundation\Blender 5.3\blender.exe`; it is not on PATH. Discovery checks an explicit `BLENDER_EXECUTABLE`, PATH, then that known installation location. An explicitly configured missing path is reported rather than silently ignored.

The backend runs only the repository's predefined exporter:

```text
blender.exe --background --factory-startup --disable-autoexec --python-exit-code 1 --python scripts/blender/build_scene.py -- --input <private approved scene.json> --output <private model.glb>
```

Input comes from approved planners after compatibility/parameter checks. No LLM-generated Python is executed. The worker serializes builds, enforces a 120-second timeout, validates the exported GLB, and reuses a builder/version/content cache. GLB validation checks magic/version/length, renderable meshes, budgets, bounded embedded textures and hierarchy; external resources and unsupported compressed decoders are rejected.

Uploaded compatible models are reused first. Supported molecules are built by local Blender; if Blender is absent/fails, the proper Three.js molecular scene remains available with an explicit warning. A missing core GLB similarly invokes its approved builder or keeps the matching Three.js teaching fallback. Unsupported topics receive no fabricated mesh. Meshy/Tripo are not active providers; the legacy paid-generation route returns HTTP 410 and cannot submit a job. A legacy Meshy utility remains in `generation.py` for historical compatibility tests, not in the application flow.

## 5. Generated models and representation

The four current assets were genuinely exported and validated using `python -m scripts.build_core_assets`:

| GLB under `public/models/core/` | Bytes | Meshes | Embedded textures |
| --- | ---: | ---: | ---: |
| `dc_motor-ad9a5d1abfe64a7e.glb` | 359,436 | 26 | 0 |
| `animal_cell-d6b2a4c3305beb0c.glb` | 2,028,264 | 70 | 20 |
| `plant_cell-c1240b2bf1e55ec3.glb` | 1,271,852 | 60 | 22 |
| `electrical_circuit-8827313f96ce998b.glb` | 237,408 | 30 | 0 |

The original 6,713,004-byte Blender neuron remains unchanged. Pendulum/chemistry remain Three.js apparatus. H2O/CO2 use local Blender on demand with named atoms/bonds, or explicit Three.js fallback. Existing glTF Transform optimization is retained for the neuron; no additional glTF Transform optimization of these four new exports is claimed.

New geometry includes curved copper windings, split-ring commutator, separate brushes, shaped stator magnets, shaft/bearings; cutaway cell surfaces, nucleus/nucleolus/chromatin, cristae, ER folds, Golgi cisternae, ribosomes and grana; a sectioned plant wall and large vacuole; and wired source, switch, resistors and meter. Cell materials contain original isotropic color/normal microtextures. PBR materials, bounded smooth geometry, lights and shadow bias avoid the initially observed shadow striping. These are original teaching approximations, not high-resolution scanned cells or measurements inferred from a single image.

## 6. Image-to-3D and scientific state

`Upload -> validate PNG/JPEG -> exact SHA-256 analysis cache -> operator-enabled Gemini/optional Bedrock for a new image -> strict DiagramSpec -> normalized topic/topology/chemical checks -> compatible seven-model registry -> approved local Blender builder or proper Three.js fallback -> validate/cache GLB -> R3F first visible frame -> save/reopen`.

Returned `scene_specification` includes topic, components, relationships, geometry requirements, suggested experiment, supported solver, confidence and server-side compatibility status. Confidence is not scientific proof. There is no embedding index or arbitrary realistic reconstruction. Reviewed sample hashes have explicit manual provenance. Generated assets are stored once by content hash; model-cache entries retain their render specification and component metadata.

**Fresh image generation was verified with a mocked Gemini HTTP response and the real installed Blender:** an uncached PNG was analyzed through the adapter, validated as H2O, exported to a five-mesh GLB, validated and cached; a second upload skipped analysis and generation. The browser separately uploaded a real reviewed water image and displayed/selectively inspected the resulting Blender GLB. **Live Gemini recognition remains unverified without credentials.**

Scientific models are separate from rendering:

- **DC motor:** `i=(V-kω)/R`, `Jω'=ki-bω-τ_load`, `θ'=ω`, `k=0.12B`, `R=2 Ω`, `J=0.01 kg m²`, `b=0.002 N m s`. Exact exponential stepping with a static non-reversing load clamp. Armature inductance, saturation, heating and commutation ripple are omitted. Animation uses integrated angle, not arbitrary RPM. Start/stop pauses the model clock. SI readings and Plotly speed history follow calculated state. The backend exact step response is independently checked against adaptive SciPy integration. This is a deliberately simplified model, not hardware-calibrated performance; see [University of Michigan motor equations](https://ctms.engin.umich.edu/CTMS/index.php?example=MotorSpeed&section=SystemModeling).
- **Circuit:** `I=V/R_eq` when closed, zero when open. `R_eq=R1+R2` in series; `1/R_eq=1/R1+1/R2` in parallel. Branch currents and source/resistor powers are calculated. The displayed wire groups, resistor-2 placement and switch blade match the selected topology. See [OpenStax series/parallel laws](https://openstax.org/books/university-physics-volume-2/pages/10-2-resistors-in-series-and-parallel).
- **Cells:** component inspection, visibility, explosion and comparison; no fabricated biochemical simulation. Plant and animal cells share additional organelles omitted from the plant cutaway for legibility, as explicitly explained in the comparison.
- **Existing labs:** original nonlinear pendulum, HCl/NaOH charge balance with phenolphthalein, and dimensionless 24-compartment FHN remain unchanged.

New numerical endpoints: `GET /api/core-lab/experiments` and `POST /api/core-lab/simulations/{id}/run`. Core model version is `core-science-1`. New labs label their browser calculations and independently request backend verification; an unavailable/incompatible backend is stated, never presented as verified. Original labs retain schema `2` / `lab-v2` compatibility blocking.

## 7. Experiments, interaction, saving and tutor preparation

All seven labs are accessible in the existing home/library/routes: `#/pendulum`, `#/indicator`, `#/neuron`, `#/dc_motor`, `#/animal_cell`, `#/plant_cell`, `#/electrical_circuit`.

New components have stable named GLB groups and corresponding scene/semantic IDs. Raycast hover/selection, smooth focus, orbit/zoom/pan, explanations and reset camera operate on the loaded mesh. Cell organelles can be independently hidden/shown, exploded and compared. Circuit controls select two resistances/topology/switch; motor controls alter voltage, field and load. Existing direct bob dragging, reagent dosing, probing, graphs and AI lab partner remain intact.

Save Experiment/My Experiments use the existing IndexedDB bundle store and shared CacheStorage GLBs. Saved core bundles contain model references, scene ID/specification, component bindings, solver/model versions, parameters and cell visibility/explosion settings. Uploaded jobs also save validated parameters server-side. Reopening calls no Gemini or Blender generation; tests block all diagram APIs and GLB downloads and successfully reopen a saved cell from device storage. A motor's saved parameters are restored, but transient angular state/history is not persisted; it reopens at rest.

`src/core/voice.ts` defines a provider-independent `VoiceService` plus structured explanation text, selected component ID, focus/highlight actions and language code. The local core guide produces that structure and can focus its selected component. No new ElevenLabs client or paid voice call was integrated. Existing tutor/voice functionality was preserved. Actual multilingual narration/translation is a later integration; the new teaching text is English.

## 8. Verification

- **103 backend tests passed** in the final run, including all existing scientific tests, seven-model reuse, strict circuit topology, save/reopen, missing credentials/approval, invalid images, worker allowlist/timeout, real Blender output, GLB structure and independent DC motor/circuit references.
- **47 frontend unit tests passed**, including existing SciPy/browser parity and new motor continuity/stall, circuit power/branch laws and voice payloads.
- **Production build passed**, with the existing large Plotly chunk warning. Core workspace is lazy-loaded; shared labels no longer pull all original scenes into the initial bundle.
- **All 35 browser tests passed in the final release run**, covering all original tests, seven new core/fallback/refresh workflows, actual Vite proxy calculations, native GLB selection, cell comparison/visibility, save/reopen with downloads blocked, explicit Reset and replay from a nonzero cursor. The two neuron readiness tests additionally passed three repeated runs (six passes). No failing application tests remain.
- Browser verification used installed Chrome and an isolated actual Vite/FastAPI stack at ports 5174/8001 to prevent development watcher worker replacements interrupting verification. Those temporary test servers were stopped afterward; the regular website remains 5173/8000.
- Initial diagnostic browser failures included a Playwright trace-file `ENOENT`, an overly exact camera assertion during normal orbit damping, and upload requests during a development backend restart. Final tests use separate artifacts without tracing and compare camera movement with a small damping tolerance. No assertion was removed for page/canvas identity or scientific behavior.
- Full regression also caught and resolved explicit Reset timing and the neuron's first-draw readiness race; original native interactions remain covered.
- Final visual review found a parallel return branch ending beside a curved conductor. Its endpoint is now a shared curve knot. Four additional geometry-network tests check series/parallel connections with the switch open/closed, including no battery short and a common return for both parallel branches.
- Docker definitions were updated but no Docker build/deployment or live cloud access was verified.

Captured application renders: [DC motor](screenshots/core-dc-motor.png), [animal cell](screenshots/core-animal-cell.png), [plant cell](screenshots/core-plant-cell.png), [circuit](screenshots/core-circuit.png), [Blender water](screenshots/blender-water.png). These are real browser screenshots of the loaded assets; the new motor/cell/circuit captures were visually inspected. Cell views and electrical readouts are teaching representations, not laboratory photographs.

## 9. Start and demonstrate

```powershell
cd C:\Users\kasht\NewFolder\Paper2Lab
npm run lab
```

Open **http://127.0.0.1:5173**. If the existing stack is already running, use that URL instead of starting a second copy. `npm run lab` deliberately rejects occupied ports; it does not silently select another website port or kill another process.

Fresh dependencies, only if needed:

```powershell
npm ci
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
```

Regenerate the four assets with the installed Blender:

```powershell
.\.venv\Scripts\python.exe -m scripts.build_core_assets
```

Demonstration: choose **DC motor**, start, change voltage/field/load and inspect calculated speed; choose **Electrical circuit**, compare series/parallel and open the switch; choose either cell, select an organelle, hide/explode and compare; save and reopen from My Experiments. For upload, choose one of seven **reviewed reference diagrams**, Find my experiment and Open interactive laboratory. Unknown diagrams require the explicitly configured/authorized image provider.

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -q
npm test
npm run build
$env:PLAYWRIGHT_CHROMIUM_EXECUTABLE='C:\Program Files\Google\Chrome\Application\chrome.exe'
npm run test:e2e
```

## 10. Remaining limits

No real Gemini credentials were available, so unknown-image recognition must still be live-tested after operator setup. Blender builds only approved models/structures; complex unsupported diagrams remain unsupported. Cells have schematic proportions/counts and no biological kinetics. Motor/circuit assumptions are explicit teaching approximations. Saved browser data is device-specific and may be evicted; there is no service worker for fully offline website cold start. SQLite/background tasks remain a one-process local MVP, not distributed infrastructure or account synchronization. Builder outputs and previously versioned asset URLs are retained for cache/saved-reference compatibility. Public multi-user hosting and calibrated hardware accuracy were not claimed or tested.
