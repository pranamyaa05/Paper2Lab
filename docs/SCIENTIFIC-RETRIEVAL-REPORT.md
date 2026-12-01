# Scientific retrieval, simulations and offline packs

> The subsequent [automatic biology discovery report](BIOLOGY-DISCOVERY-REPORT.md) documents upload-time NIH discovery/binding, runtime kidney/lung/brain retrieval and labeled diagram fallback. This report describes the earlier retrieval-first upgrade.

Verified 1 December 2026, branch `dev`. Changes are local and uncommitted. No push, merge, deployment, AWS resource creation or new Gemini recognition call was performed in this task.

Paper2Lab now retrieves licensed reference anatomy and database molecular structures before considering generic geometry. Three complete biology / chemistry / physics workflows work in the browser, including portable offline packs. The original seven experiments remain operational, and two new equation-driven mechanics labs are available.

## Architecture audit and resulting behavior

The existing image pipeline is `backend/diagram_lab/providers.py` (google-genai image request and decoder schema), `contracts.py` (strict DiagramSpec), `scene_spec.py` (bounded declarative geometry), `registry.py` (seven compatible lab templates), `service.py` (recognition/cache/matching), `blender_worker.py` (allowlisted subprocess) and `store.py` (SQLite jobs, analysis and models). Gemini's decoder schema remains simpler than local Pydantic validation; recognition never supplies executable Blender Python. Exact image hashes reuse prior recognition. The old generic geometry branch could produce weak anatomical schematics; biology now requires a compatible licensed asset. Experimental generic physics schematics require explicit `ALLOW_UNREVIEWED_SCHEMATICS=true`, off by default.

`backend/scientific_assets/registry.py` adds a provider-independent persistent SQLite catalog, seeded from `public/scientific/catalog.json`. Thirteen bundled records carry topic, subject, source, license permission, source version, mesh IDs, compatible solvers, geometry validation, review status, offline scope and GLB SHA-256 where applicable. Provider discovery / metadata queries are cached for one hour; source assets and molecular records persist. Existing seven-lab compatibility checks still run first. New mechanics binding checks recognized topology, and molecular binding checks atom composition and bond connectivity. Unmapped heart components remain explicitly unmapped.

`ExperimentSpec` in `backend/scientific_assets/contracts.py`, `src/scientific/types.ts` and `shared/experiment-spec.schema.json` contains source identity, component-to-mesh mapping, solver/version, calculated initial state, parameters/ranges/units, interactions, explanations, assumptions and attribution. Save operations update both parameters and calculated initial state. A structural exhibit has no invented solver. Existing Zustand state and IndexedDB persistence are preserved; interactions update existing scene objects without remounting the canvas.

### Empty / non-JSON response fix

`src/api.ts` reads response text before parsing, handles empty and non-JSON bodies, preserves meaningful structured HTTP errors and converts timeouts / lost connections into useful messages. Upload, polling, catalog, saving, tutor, health, simulation and GLB metadata clients use the shared parser. This covers the reported `Unexpected end of JSON input`, including an empty response while Vite's backend restarts. Binary GLBs continue through binary parsing.

`backend/http_errors.py` provides JSON envelopes for HTTP errors, request validation and unexpected crashes. It sanitizes validation details and logs only the exception class in its catchall handler. Domain errors use a consistent `{error:{code,message,retryable}}` envelope. Existing schema 2 / model `lab-v2` compatibility checks and explicitly selected offline mode are preserved. Health additionally reports `scientific-assets-1`, `experiment-spec-1`, environment, actual SQLite backend and asset storage choice. No failed backend calculation silently substitutes a browser result.

## Actual external integrations

### NIH 3D: real downloads, per-entry permissions

NIH's [FAQ](https://3d.nih.gov/faqs) does not document a stable general developer API. `backend/scientific_assets/nih.py` uses observed public entry metadata and the download route used by NIH's own download interface: `/api/download?submissionId=...&fileIds=...`. Direct private S3 links returned 403 and were not used. A bounded download validates a self-contained GLB; unknown or restrictive reuse terms fail closed with a source reference. Dynamic ingestion normalizes interaction identifiers while retaining original geometry and source labels (`glb.py`).

Discovery checks cached assets first, then NIH's public `/discover?q=...&sort=relevant` page. A real live check confirmed the current page loads results using its client code and a deployment-specific Next server action. The adapter does **not** invent or promise a stable search API: when HTML has no model links it returns an explicit external-search reference, rather than a false empty catalog. Known entry metadata and downloads are functional; fully automated arbitrary NIH search remains limited by that website contract. Inspect an entry's terms before retrieval, as required by [NIH's terms](https://3d.nih.gov/terms).

Two files were actually downloaded and validated:

| Published asset | Actual source and permission | Scope |
| --- | --- | --- |
| `public/models/scientific/heart-hra.glb`, **4,071,500 bytes**, 14 meshes / 18 nodes | [NIH 21000 v2](https://3d.nih.gov/entries/21000), Kristen Browne and Heidi Schlehlein (2022), [DOI](https://doi.org/10.48539/HBM373.VSTV.568), **CC BY 4.0** | Human Reference Atlas reference heart with chambers, valves, septum and papillary muscles. Original source geometry retained. Source provenance is documented; clinical review was not independently verified. |
| `public/models/scientific/heart-library-case51.glb`, **1,702,028 bytes**, one mesh | [NIH 7801 v3](https://3d.nih.gov/entries/7801), Case Model #51, 6wk Normal Heart, source credit MenaKA / Jump Simulation, **Public Domain** declared | A model in the [Heart Library collection](https://3d.nih.gov/collections/heart-library?tab=about), which describes peer review. Its single source surface has no chamber segmentation; no chamber-level process is fabricated. |

Attribution, permissions and exact HRA source identifiers are in `public/models/scientific/ATTRIBUTIONS.md`, `public/scientific/catalog.json` and `public/scientific/heart-source.json`. Not every NIH model is licensed identically or clinically reviewed.

The original private human-heart image was uploaded through the actual Vite proxy. Its exact hash reused the prior **real Gemini SDK recognition**, then retrieved the HRA reference instead of the old Blender schematic. Both browser evidence tests passed. Recognition was not mocked or replaced with a reviewed reference; no additional Gemini request was needed. The reference is **not an image-specific or patient-specific reconstruction**. Major vessels absent from this source mesh are left unmapped.

### PubChem: real coordinates and separate molecular properties

`backend/scientific_assets/pubchem.py` uses documented [PUG REST](https://pubchem.ncbi.nlm.nih.gov/docs/pug-rest) name-to-CID, CID 3D-record and property endpoints. Real retrieval returned **water, CID 962**, three atoms (O,H,H), two single bonds and three-dimensional coordinates in angstroms. The 3D record did not contain molar mass or formula; a separate property request returned **H2O and 18.015 g/mol**. These facts and coordinates are cached and bundled. Captured source records are regression fixtures, not mocked live-recognition evidence.

The existing React Three Fiber canvas renders source-positioned ball-and-stick / space-filling atoms and bonds. Atom and bond information is selectable; display changes preserve the canvas. A missing 3D conformer tries the documented 2D record once and labels it **2D**, rather than inventing depth. At most 80 atoms / 300 render nodes are accepted. 3Dmol.js was not added: the current R3F architecture already supports these interactions without a second WebGL canvas.

Moles, concentration and explicitly supplied balanced-equation ratios calculate real values. The water browser test obtains **2.0000 mol/L** from 18.015 g and 500 mL, then saves and reopens that state. Solvent, density, solubility, reaction prediction and molecular dynamics are not modeled. [PubChem3D](https://pubchem.ncbi.nlm.nih.gov/docs/pubchem3d) describes the source data; original contributors may retain rights to contributed content. Only factual structure / property data and computed coordinates are included here.

## Retrieved versus generated assets

The two NIH hearts are downloaded GLBs, not new Blender exports. PubChem molecules use database coordinates in a molecular JSON asset and R3F rendering; no molecular GLB export is claimed. Existing neuron / core GLBs are reused.

Blender **5.3.0** executed the authored physics builders via:

```powershell
.\.venv\Scripts\python.exe -m scripts.build_mechanics_assets
```

The worker invocation is `blender.exe --background --threads 2 --factory-startup --disable-autoexec --python-exit-code 1 --python scripts/blender/build_scene.py -- --input <validated-scene.json> --output <model.glb>`. Export logs and content-addressed intermediate builds are private under `.local/mechanics-build/builds/`. All three exports were parsed successfully by glTF Transform's NodeIO:

| File under `public/models/scientific/` | Bytes | Meshes | Purpose |
| --- | ---: | ---: | --- |
| `spring-mass.glb` | 406,848 | 3 | Named support, deformable coil and mass |
| `atwood-pulley.glb` | 225,604 | 7 | Fixed pulley, rope segments and two independently posed masses |
| `physics-components.glb` | 942,388 | 45 | Reusable pulley, spring, mass, pendulum, motor, battery, switch, resistor, lens, mirror and piston |

These are original teaching apparatus, permitted for distribution with Paper2Lab under the project's permissions. The component kit is selectable geometry, not eleven newly implemented experiment solvers. No unverified external physics model API is used.

## Scientific solvers and supported interactions

| Experiment | Operational model and source | Limits |
| --- | --- | --- |
| Pendulum | Nonlinear pendulum ODE; SciPy RK45 / browser RK4, `backend/models/pendulum.py`, `src/science/models.ts` | Existing assumptions preserved |
| Acid/base titration | Strong-ion charge balance, reagent and volume conservation, trace phenolphthalein appearance; `backend/models/chemistry.py`, `src/science/models.ts` | Ideal strong acid/base at 25 C, not arbitrary reaction chemistry |
| Neuron | Existing 24-compartment FitzHugh-Nagumo cable approximation; `backend/models/neuron.py`, `src/science/models.ts` | Continuous axon colors interpolate calculated activity; not a biophysical Hodgkin-Huxley axon |
| DC motor | Existing calculated quasi-static current/back-EMF and angular response, `backend/core_lab/models.py`, `src/core/models.ts` | Ideal lumped motor assumptions preserved |
| Series/parallel circuit | Ohm/Kirchhoff equations and real switch topology, same core sources | Supported resistive networks only |
| Spring-mass | Exact solution of `m*x'' + c*x' + k*x = 0`, all three damping regimes; `backend/mechanics/models.py`, `src/scientific/mechanics.ts` | Displacement about equilibrium; coil display uses bounded displacement to remain readable. Exact SI readings and graph are independent of display scale. |
| Atwood pulley | `a=g*(m2-m1)/(m1+m2)`, `T=2*m1*m2*g/(m1+m2)`, exact position/velocity | Massless frictionless fixed pulley, inextensible rope, initially at rest, stops at allowed travel; no collision simulation |
| Animal/plant cells | Existing authored anatomy and explanatory interactions | Structural exhibits, no biochemical simulation |
| Retrieved heart | Source anatomy selection, hover highlighting, camera focus, rotation/zoom/pan, hide/show, explode, valve inspection and guided direction arrows | Arrows join source mesh centers and explain sequence; they are not intraluminal trajectories, pressures, flow rates or a cardiovascular solver |
| PubChem molecules | Real coordinates, atom/bond selection, display styles and stoichiometric/concentration calculations | Structure and algebra, no molecular dynamics |

Spring and Atwood controls drive independent exact browser solvers, visibly labeled. Their FastAPI counterparts are available and verified through Vite. SciPy independently checks the spring solution, including critical/overdamped regimes; Newton and energy invariants check the pulley. Rapier was not introduced because these ideal systems have direct equations and no required rigid-body collisions. Existing Plotly graphs, numerical controls, neuron probe and original direct-manipulation interactions still pass browser tests.

## Offline packs: verified without connectivity

`src/scientific/offline.ts` exports `.paper2lab` packs containing redistributable GLBs, SHA-256/size metadata, source license, ExperimentSpec, scientific assumptions, educational text and solver references. Capability tokens and original image references are stripped. Import verifies format/model versions, bounded assets, checksums and self-contained GLB / node budgets before storing in CacheStorage and IndexedDB. Packs reference browser solver code bundled with the installed application; they do not execute downloaded scripts. No audio is packaged.

Production `vite.config.ts` generates a versioned app-shell asset list for `public/service-worker.js`; runtime caching is limited to immutable scientific GLBs. Private originals, job responses and bearer-protected records are not service-worker cached. The app shell requires HTTPS or localhost and an initial online installation. New recognition and remote retrieval still require connectivity.

The production browser test exported heart, water and circuit packs; deleted the app's IndexedDB records and shared GLB cache; set the entire browser context offline; reloaded the service-worker-controlled app; imported all three packs; and reloaded every experiment. Heart visibility, molecular style/calculation and circuit parameters survived. Circuit resistance changed offline from 200 to 100 ohms and calculated current changed from **0.1350 A to 0.1800 A**. No generation job was requested. This verifies actual offline execution, not merely an intercepted API response.

## Validation and failures corrected

| Check | Actual result |
| --- | --- |
| `python -m pytest backend/tests -q` | **146 passed** after final backend fixes |
| `npm test -- --reporter=dot` | **61 passed**, 12 files |
| `npm run build` | Passed TypeScript and production Vite build; Plotly chunk-size warning remains |
| Full normal browser suite, isolated Vite 5175 -> FastAPI 8002 | Initial run: 42 passed, 2 failed, 4 prerequisite-gated skips |
| Focused upload / source / mechanics / real-heart follow-up | **10 passed, 1 skipped**; both full-run failures corrected, original real heart included |
| Final production mechanics + offline packs | **3 passed** on the final production build, including genuine disconnected reload/import/run of all three packs |
| `npm run test:assets` | Passed original optimizer/hierarchy/manifest validation |
| `npm run test:neuron-asset` | Passed: 6,713,004 bytes, 26 meshes, 107,530 triangles, 12 textures, continuous axon UV 0..1 |
| glTF Transform NodeIO scientific files | All five GLBs parsed successfully; sizes/meshes listed above |
| Live external sources | Two actual NIH downloads, actual PubChem name/3D/property retrieval; NIH remote discovery truthfully returns website reference when client-rendered |
| S3 adapter | Explicit opt-in, cache, upload encryption, bounded read/hash and stream-close tests with fake SDK client only; no cloud call |
| Docker | CLI available, engine unavailable; container build/runtime not tested |

The water browser failure clicked the canvas center based on the old generated layout. It now uses the source oxygen atom's projected position and verifies native picking. The Atwood API failure was real: a NumPy-derived boolean could not be serialized by FastAPI. Sampling times now become Python floats before constructing state/check values, and a real API regression covers the response. Missing PubChem properties were fixed with a separate documented property request. A frontend test/build initially hit sandbox filesystem restrictions; both passed with normal filesystem access.

The one remaining live-upload prerequisite skip is the historical lens image: its recorded provider request returned Gemini HTTP 503 and produced no valid recognition. It was not automatically retried, faked or presented as supported live evidence. Across the full suite and successful focused/production runs, 47 distinct browser cases pass and this one lens case is skipped. No unresolved product test failure remains.

## Changed files and evidence

The complete file inventory follows below. Main implementation groups:

- `backend/scientific_assets/`: contracts, SQLite registry, real source adapters, bounded HTTP, mesh identifier normalization, compatibility binding, source API and opt-in S3/local storage.
- `backend/mechanics/`: exact models, authored apparatus/catalog, strict topology binding and numerical API.
- `backend/diagram_lab/{api,service,store,contracts,scene_spec,providers,blender_worker}.py`, `backend/main.py`, `backend/http_errors.py`: retrieval-first processing, versioned metadata, validated saving, bounded jobs and structured errors.
- `src/api.ts`, `src/hooks.ts`, upload/tutor/core/workspace/diagram components, `src/diagramStore.ts`, `src/core/types.ts`, `src/components/lab/Asset.tsx`: consistent API handling, persisted source/model state and asset integrity.
- New source library, attribution panel, molecule calculations, educational heart arrows, mechanics workspace/card/motion and `src/scientific/`: user interactions, independent solver code, pack import/export and validation.
- `scripts/build_mechanics_assets.py`, `scripts/publish_scientific_metadata.py`, `scripts/blender/build_scene.py`, `public/models/scientific/`, `public/scientific/`, shared schemas/reference: actual assets and traceable metadata.
- `src/main.tsx`, `src/App.tsx`, `vite.config.ts`, `public/service-worker.js`: routes, offline installation and production cache generation.
- Backend/unit/browser test files and captured NIH/PubChem fixture records: regression and live-source evidence, kept separate from deliberately mocked failure tests.
- Dockerfiles, `deploy/`, environment example, hosting-config writer, README and reports: deployment preparation without provisioning.

Screenshots captured from rendered browser scenes:

- [Licensed reference heart](screenshots/retrieved-heart.png), [original uploaded heart after retrieval](screenshots/live-heart.png)
- [PubChem water, space-filling view](screenshots/pubchem-water.png)
- [Calculated circuit](screenshots/retrieved-circuit.png), [circuit running offline](screenshots/offline-circuit.png)
- [Spring-mass](screenshots/spring-mass.png), [Atwood pulley](screenshots/atwood-pulley.png)

## Remaining limitations and running

This is source-based educational visualization, not general scientific reconstruction. Normal heart binding is deliberately limited; pathology and unfamiliar species require another validated asset. HRA does not expose all vessel meshes; the Heart Library case has only one selectable source surface. Molecular matching is limited to validated small structures and explicit topology; arbitrary chemistry/reactions are not inferred. The physics component kit does not automatically attach dynamics to every assembly. Existing biological textures are preserved; no new photoreal texture generation was performed.

NIH public website parsing may change and fails closed. General remote search directs to NIH when results are client-rendered. Source versions are pinned; scientific licenses remain per-entry. Browser measurements establish functionality on the test machine, not a cross-device performance benchmark. Large Plotly/R3F chunks remain a download-size limitation. Docker, live S3, public TLS hosting, institutional authentication and distributed workers remain unverified / unfinished. Active persistence is SQLite, not the older unwired PostgreSQL scaffolding.

[DEPLOYMENT.md](DEPLOYMENT.md) gives exact setup, production, Vercel-proxy and reviewed single-host container commands, storage permissions, health checks and cost boundaries. No AWS operation was performed. This work used the [aws-storage skill](C:/Users/kasht/.agents/skills/aws-storage/SKILL.md) and [aws-sdk-python-usage skill](C:/Users/kasht/.agents/skills/aws-sdk-python-usage/SKILL.md) for the optional S3 adapter and deployment preparation.

For an already installed checkout:

```powershell
npm run lab
```

Open **http://127.0.0.1:5173**. To test offline installation, build and serve production on port 8000 as documented. If a launcher already owns those ports, use its running site or stop that launcher with Ctrl+C before starting another one.

### Complete file inventory

Modified and added files in this task (private data, secrets and build output are ignored):

```text
.env.example
.gitignore
Dockerfile
README.md
backend/Dockerfile
backend/diagram_lab/api.py
backend/diagram_lab/blender_worker.py
backend/diagram_lab/contracts.py
backend/diagram_lab/providers.py
backend/diagram_lab/scene_spec.py
backend/diagram_lab/service.py
backend/diagram_lab/store.py
backend/main.py
backend/tests/conftest.py
backend/tests/test_core_labs.py
backend/tests/test_diagram_pipeline.py
docs/CORE-EXPERIMENTS-REPORT.md
docs/GEMINI-400-REPORT.md
docs/screenshots/live-heart.png
scripts/blender/build_scene.py
src/App.tsx
src/components/CoreWorkspace.tsx
src/components/DiagramWorkspace.tsx
src/components/GeneratedScene.tsx
src/components/Tutor.tsx
src/components/Upload.tsx
src/components/Workspace.tsx
src/components/lab/Asset.tsx
src/core/types.ts
src/diagramStore.ts
src/hooks.ts
src/main.tsx
tests/e2e/diagram-pipeline.spec.ts
tests/e2e/gemini-errors.spec.ts
tests/e2e/live-generated.spec.ts
vite.config.ts
backend/http_errors.py
backend/mechanics/__init__.py
backend/mechanics/api.py
backend/mechanics/binding.py
backend/mechanics/catalog.py
backend/mechanics/components.py
backend/mechanics/models.py
backend/scientific_assets/__init__.py
backend/scientific_assets/api.py
backend/scientific_assets/binding.py
backend/scientific_assets/contracts.py
backend/scientific_assets/glb.py
backend/scientific_assets/http.py
backend/scientific_assets/nih.py
backend/scientific_assets/pubchem.py
backend/scientific_assets/registry.py
backend/scientific_assets/storage.py
backend/tests/fixtures/nih-heart-metadata.json
backend/tests/fixtures/pubchem-water-3d.json
backend/tests/test_scientific_retrieval.py
deploy/.env.production.example
deploy/Caddyfile.example
deploy/compose.yaml
deploy/s3-existing-bucket-policy.example.json
docs/DEPLOYMENT.md
docs/SCIENTIFIC-RETRIEVAL-REPORT.md
docs/screenshots/atwood-pulley.png
docs/screenshots/offline-circuit.png
docs/screenshots/pubchem-water.png
docs/screenshots/retrieved-circuit.png
docs/screenshots/retrieved-heart.png
docs/screenshots/spring-mass.png
public/models/scientific/ATTRIBUTIONS.md
public/models/scientific/atwood-pulley.glb
public/models/scientific/heart-hra.glb
public/models/scientific/heart-library-case51.glb
public/models/scientific/physics-components.glb
public/models/scientific/spring-mass.glb
public/scientific/catalog.json
public/scientific/experiment-templates.json
public/scientific/heart-source.json
public/scientific/mechanics.json
public/service-worker.js
scripts/build_mechanics_assets.py
scripts/configure-hosting.mjs
scripts/publish_scientific_metadata.py
shared/experiment-spec.schema.json
shared/mechanics-reference.json
src/api.test.ts
src/api.ts
src/components/MechanicsCard.tsx
src/components/MechanicsWorkspace.tsx
src/components/MolecularCalculations.tsx
src/components/ScientificAssets.tsx
src/components/ScientificSource.tsx
src/components/lab/EducationalFlow.tsx
src/components/lab/MechanicsMotion.tsx
src/scientific/calculations.test.ts
src/scientific/calculations.ts
src/scientific/mechanics.test.ts
src/scientific/mechanics.ts
src/scientific/offline.ts
src/scientific/packValidation.test.ts
src/scientific/packValidation.ts
src/scientific/types.ts
tests/e2e/mechanics.spec.ts
tests/e2e/offline-packs.spec.ts
tests/e2e/scientific-retrieval.spec.ts
```
