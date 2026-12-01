# Gemini HTTP 400 fix and real heart upload verification

> Historical provider-fix report. The current pipeline replaces the primitive heart with licensed NIH reference anatomy; see [SCIENTIFIC-RETRIEVAL-REPORT.md](SCIENTIFIC-RETRIEVAL-REPORT.md). Image-specific anatomical reconstruction remains unsupported.

1 December 2026. Branch: `feature/diagram-to-lab`. No push or merge.

The HTTP 400 integration failure is fixed. Real image recognition, local Blender generation, browser rendering and offline reopening succeeded for the user's original heart upload. **Anatomically credible heart reconstruction remains unsupported.** The generated result is a primitive exploratory schematic, explicitly labeled in the website.

## Exact cause and independent checks

A single diagnostic reproduction captured this actual Gemini response:

```text
HTTP 400 / INVALID_ARGUMENT
The specified schema produces a constraint that has too many states for serving.
Typical causes ... long array length limits (especially when nested) ...
complex value matchers ... minimum/maximum bounds ...
```

The application sent the entire constrained Pydantic `DiagramSpec` schema, including nested SceneSpec arrays and fixed-length numeric tuples, as the decoder schema. Its serialized size was 8,252 bytes. Schema grammar complexity, rather than size alone, caused the rejection. The earlier logger incorrectly read `error.response_json`; google-genai 2.10.0 exposes `message`, `status`, `code` and `details`, so the diagnostic had been discarded.

Independent real Developer API requests used the configured key and `gemini-3.1-flash-lite`, without switching models:

| Check | Actual result |
| --- | --- |
| Text only | Success: `OK.` |
| Original heart image, no schema | Success: human-heart cross-section; aorta, right atrium, left ventricle identified |
| Original heart image, small JSON schema | Success: valid topic/components JSON |
| Original application schema | HTTP 400 with the serving-state diagnostic above |
| Corrected application recognition contract | Success; validated SceneSpec, real new Blender GLB |

The original PNG was read from `.local/diagram-lab/originals/faaf1a2c-6722-4b67-bd3d-b2a29a9de843`, not replaced with a reference image. Its SHA-256 is `c9e2fb524c7544525092dc4a7e75bb811dabbbc7c54eccd23e13ffd976caa8d6`. The validated preview sent to Gemini was a 38,964-byte JPEG, MIME `image/jpeg`, SHA-256 `865bffc835b0e43fc1a6c16f688c172ddd6f2a63699f32d25eab8ac8e4e1b21e`. The successful image requests rule out an invalid model, MIME/encoding mismatch or malformed inline image as the original cause.

Private sanitized diagnostics are in `.local/generic-live/diagnostics/`. No API key, authorization headers or image contents are logged. The manual diagnostic CLI is `scripts/diagnose_gemini.py`; it is never run by automated tests.

## Application fixes and changed files

| File | Change |
| --- | --- |
| `backend/diagram_lab/providers.py` | Compact decoder schema; preserve actual properties named `title`/`description`; convert numeric tuples to homogeneous arrays on the wire; keep strict validation locally; verify image bytes/MIME; sanitized protocol logging |
| `backend/diagram_lab/recognition.py` | One wire component list combines semantics and geometry. Derive DiagramSpec and SceneSpec from the same stable IDs; no duplicate lists to diverge. Ignore the unused path-radius field for non-path primitives; their dimensions remain authoritative. Actual tube/curve radii remain bounded. |
| `backend/diagram_lab/free_tier.py` | Correct SDK error-body access; specific schema/invalid-request/model/quota/temporary-unavailable errors; retain explicit model whitelist, billing confirmation, paid-disabled policy and one-attempt client |
| `backend/diagram_lab/service.py` | Gemini progress phase; meaningful local validation errors without input contents; accurate procedural-versus-asset status; explicit unsupported-heart-reconstruction warning, including cache hits |
| `backend/diagram_lab/blender_worker.py` | Private Blender build logs and cache version `blender-generic-2` |
| `scripts/blender/build_scene.py` | Handle Blender 5.3 polygon tessellation returning indices, while retaining support for older Vector results |
| `src/components/GeneratedScene.tsx` | Stable empty-node reference, hover highlighting, readable interaction instructions; preserve GLB-only success status and existing selection, focus, visibility, explosion and orbit controls |
| `.env.example` | Document exact model, free recognition enablement and project confirmation; paid requests remain false |
| `scripts/diagnose_gemini.py`, `scripts/verify_live_diagram.py` | Explicit manual diagnostics and real upload/proxy verification; no automatic resubmission |
| `backend/tests/test_gemini_generic.py`, `backend/tests/fixtures/heart-recognition.json` | SDK protocol/error/validation/free-policy regressions, captured real-output regression and actual Blender export test |
| `backend/tests/test_diagram_pipeline.py` | Current policy expectation; generic view-state save/reopen/cache regression |
| `tests/e2e/diagram-pipeline.spec.ts` | Allow a cold Blender export more than the default five-second assertion wait |
| `tests/e2e/gemini-errors.spec.ts` | Explicitly mocked UI failure tests; errors stay visible and never claim generation success |
| `tests/e2e/live-generated.spec.ts` | Opt-in real-source/real-GLB browser verification, native orbit/zoom/pan/selection, server save, offline reopen and screenshot |
| `docs/gemini-live-evidence.json`, `docs/screenshots/live-heart.png` | Sanitized real request/asset evidence and actual browser screenshot |
| `README.md`, this report, historical report banners | Current configuration, executed results and limitations |

The active generic builder remains `backend/diagram_lab/scene_spec.py` → `blender_plan` → the repository-controlled Blender script. No Gemini-generated Python executes. Existing scientific equations and the seven reviewed experiments were preserved.

## Real heart pipeline and artifacts

The successful request went through **Vite 5174 → FastAPI 8001 → Gemini SDK → local Blender**, with both analysis and model caches missed. SDK evidence records `FinishReason.STOP`, 1,085 image input tokens and 3,876 total tokens. No mocked recognition was used for this result.

Recognition returned eight parts: right/left atria, right/left ventricles, aorta, pulmonary artery, superior vena cava and inferior vena cava. Local Pydantic geometry/graph validation passed. Registry lookup found no compatible reviewed heart model, and no dynamics solver was attached. The generic builder exported named objects, not an image extrusion.

Blender **5.3.0** executed:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.3\blender.exe' --background --factory-startup --disable-autoexec --python-exit-code 1 --python scripts/blender/build_scene.py -- --input .local/generic-live/data/builds/7408a5d2c4207bb903df8eb882a82091f82e05571ed935a5e3d5a2ba40d61361/scene.json --output .local/generic-live/data/builds/7408a5d2c4207bb903df8eb882a82091f82e05571ed935a5e3d5a2ba40d61361/model.glb
```

The GLB is **239,304 bytes**, **10 meshes**, **6,560 triangles**, **6 textures**. It passed backend GLB validation and glTF Transform inspection. GLB SHA-256: `f82ad84e30e08c850cbf1054a29634688e726dfbd7ba511b0f29727148455dd7`.

Actual files:

- Build: `.local/generic-live/data/builds/7408a5d2c4207bb903df8eb882a82091f82e05571ed935a5e3d5a2ba40d61361/model.glb`
- Verified copy: `.local/generic-live/heart.glb`
- Running website cache: `.local/diagram-lab/assets/f82ad84e30e08c850cbf1054a29634688e726dfbd7ba511b0f29727148455dd7.glb`
- Asset route: `/api/diagram-lab/assets/f82ad84e30e08c850cbf1054a29634688e726dfbd7ba511b0f29727148455dd7.glb`

The actual validated analysis and content-addressed asset were copied into the normal website cache. A subsequent original-image upload through **Vite 5173 → FastAPI 8000** reused both caches, with no Gemini call or Blender generation. Previous failed jobs remain failed; upload the same image again to open the verified cached result.

Browser evidence on the normal website confirmed `data-asset-mode="glb"` and “Blender-generated 3D model rendered.” Native mesh clicks, component focus/highlighting, rotate, zoom, pan, hide/show and explosion work. Selection and visibility do not replace the canvas. Save synced to the server. Reopening and reloading with **all `/api/diagram-lab/**` requests blocked** retained the GLB, component visibility and exploded state from device storage/cache, with zero generation requests.

![Actual generated heart schematic in the browser](screenshots/live-heart.png)

## Scientific and visual limitation

**This is not an anatomical heart reconstruction.** The chambers are ellipsoids and vessels are simple tubes. Several structures are disconnected; chamber walls, septa, valves and pulmonary veins are missing or inaccurate. The recognizable source diagram contains more anatomy than recognition preserved. Procedural biological surface noise is a display texture, not tissue microscopy. Neither geometry validation nor successful GLB rendering establishes anatomical correctness. The website displays this limitation explicitly.

A credible heart needs a reviewed anatomical asset or a substantially more capable anatomy reconstruction/authoring pipeline, with expert review of chambers, valves and vessel connections. This task fixes recognition/integration and verifies an exploratory schematic; it does not claim to solve that harder modeling problem. No heartbeat, hemodynamic equation or quantitative measurement was invented.

The second unfamiliar lens-image check returned real **HTTP 503 / UNAVAILABLE**, stating the model was experiencing high demand. It was not retried. A hydraulic-image check reached recognition but failed local connection-radius validation; no successful model was claimed. Thus **two unfamiliar diagrams have not both completed live end-to-end verification**. Only the heart has complete real recognition-to-browser evidence here.

## Tests actually executed

- **128 backend tests passed** in the final full run. These include scientific references/parity, invalid images/model IDs, compact-schema structure, HTTP 400/404/429/503 handling, redacted diagnostics, no SDK retries, free-policy locks, captured actual heart output, generic save/reopen/reuse, and a real local Blender export of all nine approved operations including hierarchy.
- **47 frontend unit tests passed.**
- **35 existing browser cases passed across the full run and targeted recheck.** The first run had 33 passes, two opt-in skips and two failures: a cold Blender export exceeded the old assertion window; a chemistry test reported a missing Playwright trace file during cleanup. After the timeout correction, both targeted cases passed with separate artifact output.
- **Two new error-UI browser cases passed.** These are explicitly mocked failures, not live recognition evidence.
- **One real heart browser case passed**, including native rotation/zoom/pan, selection and offline reopening. It uses the actual uploaded source and real generated asset. Recognition is intentionally reused from the verified real request during browser repetition.
- Production build, asset optimizer checks and neuron asset checks passed. The existing large Plotly bundle warning remains. No frame-rate benchmark was performed.
- Two opt-in live-source cases are skipped during ordinary automated runs; the lens case has not passed live verification.

Automated tests clear the real Gemini credentials and never call the live API. The captured-response fixture is labeled as recorded output, not a live request. Live diagnostic and upload scripts run only when explicitly invoked.

## Free-project policy

The user confirmed a Free-tier AI Studio project with billing disabled. `AI_ALLOW_PAID_REQUESTS=false` remained unchanged; the exact permitted model is `gemini-3.1-flash-lite`. There were no AWS/Bedrock calls, paid-model fallbacks, paid mesh services or billing changes. SDK attempts are set to one, with app-level caching, request spacing and quota cooldown. Each live recheck followed a concrete code correction; there is no automatic failed-request loop.

Project billing state is operator-confirmed: the SDK cannot independently guarantee billing remains disabled if the project is later changed. The app refuses recognition without that explicit confirmation and refuses paid-enabled configuration.
