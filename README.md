# Paper2Lab

The default workspace at **http://127.0.0.1:5173** supports diagram-to-3D
generation, circuit controls, and reusable component GLBs. Open
**http://127.0.0.1:5173/reference/** for the reference laboratories described below.
`npm run lab` starts Vite and both API applications on the same port.

An interactive science lab with nine experiments: seven equation-driven labs and two educational cell exhibits, directly manipulable 3D apparatus, synchronized Plotly graphs, saved comparisons, prediction questions, and a voice-enabled lab partner. Scientific source models and molecular structures are also available in the model library.

Diagram upload connects Gemini image understanding to a retrieval-first scientific registry. Human-heart uploads reuse licensed NIH reference anatomy; molecular uploads use PubChem conformers; compatible physics diagrams bind authored apparatus and actual equations. These are reference assets, not image-specific or patient-specific reconstructions. Generic anatomical primitives are no longer substituted. See the [current implementation and verification report](docs/SCIENTIFIC-RETRIEVAL-REPORT.md) and [deployment preparation](docs/DEPLOYMENT.md). The earlier [Gemini HTTP 400 report](docs/GEMINI-400-REPORT.md) records the historical provider fix.

Biology uploads now rank compatible persistent assets and invoke NIH discovery/retrieval when needed. Tested runtime downloads include human kidney, lungs and brain. Public NIH search is best effort; approved source-entry hints and an explicit manual discovery/indexing path handle its limits. Missing structures stay unbound, and unsupported diagrams offer a labeled 2.5D original-image approximation. See the [automatic biology report and evidence](docs/BIOLOGY-DISCOVERY-REPORT.md).

The [current NIH import report](docs/NIH-IMPORT-REPORT.md) verifies the student's actual brain, urinary-system and heart uploads. Short query variants and organ-reference matching avoid rejecting useful models over textbook labels. Paste an NIH entry URL or ID, inspect its license/files, then choose **Import and display 3D model** to load it into the current viewer. The flat-image approximation is an optional choice after model selection.

## Run locally

Requires Node.js 22.12+ (tested with 24) and Python 3.11.

```powershell
npm ci
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
npm run lab
```

Open **http://127.0.0.1:5173**. The API runs on port 8000; its interactive schema is at **http://127.0.0.1:8000/docs**. `Ctrl+C` stops both processes. The launcher uses this checkout's `.venv` and working directory, refuses occupied ports, enables Python reload for `backend/`, and starts Vite only after health reports the expected schema/model versions. Its proxy is explicitly bound to its own port-8000 backend.

The integrated launcher watches Python files and restarts only its owned backend worker. This avoids Uvicorn 0.32's Windows reload Ctrl+C event shutting down the shared npm/Vite console. Vite stays running during a backend restart; a request interrupted by that restart produces a visible error with an explicit retry.

Alternatively, run the API and frontend in separate terminals:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.web:app --host 127.0.0.1 --port 8000 --reload --reload-dir backend
```

```powershell
npm run dev
```

`npm run dev` alone supports the original three experiments after selecting **Use Offline mode (browser solver)**, plus the core and mechanics browser solvers. Offline execution is explicitly labeled. In backend mode, the UI waits for a compatible FastAPI result. Missing/wrong versions, HTTP 422/500, network failures and invalid simulation responses block results; they never automatically substitute browser results. Retry after restarting the backend, or deliberately switch to Offline mode. Portable offline packs and an offline app shell require the production build described in [DEPLOYMENT.md](docs/DEPLOYMENT.md). Google Fonts are optional; system fonts are the fallback.

The shared contract in `shared/backend-contract.json` currently requires **schema 2 / model lab-v2**. `/api/health` reports `schemaVersion` and `modelVersion`; the frontend requires both to match exactly. Bump the schema version for incompatible request/response changes and the model version for changed scientific semantics, and restart both servers after editing the shared contract. Python source changes reload automatically in development. Production intentionally runs without reload. Both Dockerfiles copy the shared contract.

## A three-minute demo

1. **Chemistry:** open the titration, predict the color at equivalence, and click **Prepare near endpoint**. Add 1 mL NaOH to reach pH 7: still colorless. Add 0.05 mL: approximately pH 9, pale pink. Switch to HCl and add 0.1 mL: approximately pH 5, colorless again. Scrub through the doses to replay the change. Volume and reagent amounts follow the selected dose.
2. **Neuroscience:** compare **Below threshold** with **Single impulse**. Apply stimulation or scrub the timeline to follow calculated compartment potentials. **Recovery test** gives one spike at spacing 8; spacing 40 gives two. Save a run, toggle the myelin coupling proxy, and compare propagation delays.
3. **Physics:** run the pendulum, switch between Earth and Moon, and inspect angle and energy. Save a run and change mass: the period stays the same while energy changes. Use **Large angle** to reveal deviation from the undamped small-angle reference.
4. Open **The science** to show the equations and assumptions. Export the calculated CSV. Open **Lab partner** for a numerical observation and next-step guidance.

The top-right upload opens the diagram pipeline. For a key-free demonstration choose a reviewed reference, then **Find my experiment**, **Open interactive laboratory**, **Save Experiment**, and **My Experiments**. These references are labeled and make no AI call. Unknown uploads use the explicitly enabled Gemini free-project adapter; active recognition has no Bedrock fallback. The pipeline selects compatible licensed source assets or approved scientific assemblies. Unreviewed schematic generation is disabled by default; unsupported anatomy produces a useful source reference. Structural visualizations never acquire an invented scientific solver.

For live recognition, save `GEMINI_API_KEY` only in the root `.env`, set `GEMINI_MODEL=gemini-3.1-flash-lite`, keep `AI_ALLOW_PAID_REQUESTS=false`, and set `AI_FREE_TIER_ENABLED=true`. Set `AI_FREE_TIER_PROJECT_CONFIRMED=true` only after confirming the key's AI Studio project is Free tier with billing disabled. Restart the backend after changing `.env`. No automatic retry or paid-provider fallback occurs on failure. The SDK cannot independently inspect the project's billing state.

## Four new core experiments

- **DC motor** (`#/dc_motor`): start/stop/reset; voltage, field and load; computed speed/current/torque and Plotly history. Parameter edits continue from the current angular state.
- **Animal cell** (`#/animal_cell`): sectioned membrane, nucleus, mitochondria with cristae, ER, Golgi and ribosomes; select, focus, hide/show and explode.
- **Plant cell** (`#/plant_cell`): sectioned wall/membrane, central vacuole, nucleus, chloroplast grana and mitochondria; compare with the animal cell.
- **Electrical circuit** (`#/electrical_circuit`): voltage, two resistances, series/parallel wiring and a real open/closed switch state; current/power follow Ohm and Kirchhoff laws.

These four scenes load actual locally generated Blender GLBs, with explicit Three.js fallback. Cells are original educational approximations without biochemical dynamics. Save Experiment and My Experiments preserve model references and parameters on this device; reopening needs no Gemini or Blender regeneration. A voice-ready text/component/focus/language interface is prepared; no new ElevenLabs integration was added.

Regenerate the core GLBs with `.\.venv\Scripts\python.exe -m scripts.build_core_assets`. See [the report](docs/CORE-EXPERIMENTS-REPORT.md) for assumptions, asset sizes, test evidence and precise credential setup.

## Scientific models and limitations

| Experiment | Calculation | What the scene represents |
| --- | --- | --- |
| Pendulum | Nonlinear `theta'' = -(g/L) sin(theta) - b theta'`; SciPy RK45 (`rtol=1e-9`, `atol=1e-11`) or browser RK4 (`dt=0.01 s`). | Bob position derives from integrated angle. Energy includes mass, gravity, length and angular speed. Measured period uses the first two downward zero crossings. |
| Phenolphthalein | Exact positive root of strong-ion charge balance with `Kw=1e-14`, at 25 °C. Additive volumes and reagent moles are conserved. | Liquid volume follows the solution volume. Pink fraction is an illustrative apparent-pKa 9.4 equilibrium proxy. pH < 8.2 is rendered colorless. |
| Neuron | 24 coupled FitzHugh–Nagumo compartments: `u'=u-u³/3-v+I+DΔu`, `v'=(u+0.7-0.8v)/12.5`, sealed ends. SciPy RK45 with pulse-boundary splitting or browser RK4 (`dt=0.025`). | Continuous curved-axon colors interpolate compartment activity by normalized arc length. Recovery emerges from the differential equations. |

- The pendulum assumes a point bob, ideal massless rigid suspension, fixed pivot, uniform gravity and linear angular damping. Initial angle is signed and initial angular velocity is specified in rad/s. Slack-string dynamics and collisions are omitted. The undamped small-angle overlay includes both initial conditions; it is not an exact large-angle reference. Complete rotations may have no measured oscillation period.
- Chemistry supports only fully dissociated dilute HCl / NaOH (0.0001–0.01 mol/L), with instantaneous mixing and no activity correction, CO₂ absorption, temperature change or buffer chemistry. Color is not a calibrated optical measurement. Strongly alkaline fading is outside the supported parameter range.
- Neuron voltage, current and time are **dimensionless model units**, not human millivolts, milliseconds or conduction speed. The myelin option changes effective coupling (`D=1.5` versus `0.5`); it does **not** simulate detailed saltatory conduction, ion channels or neurotransmitter release. Anatomy is illustrative.
- Complete calculated trajectories are shown in graphs. The cursor, scene and live readings show the selected instant. Titration lines connect discrete additions as a visual guide, not a simulated mixing process.
- Nine notebook snapshots are stored on this browser, including parameters, a selected numerical state, probe/cursor, model version and up to 40 recorded actions; complete trajectories are recomputed on reload. CSV downloads preserve the current calculated trace. No account or database is required.

References: [OpenStax pendulums](https://openstax.org/books/university-physics-volume-1/pages/15-4-pendulums), [FitzHugh–Nagumo model by FitzHugh and Izhikevich](https://www.scholarpedia.org/article/FitzHugh-Nagumo_model), [NIH phenolphthalein](https://pubchem.ncbi.nlm.nih.gov/compound/Phenolphthalein), [SciPy solve_ivp](https://docs.scipy.org/doc/scipy/reference/generated/scipy.integrate.solve_ivp.html).


## Direct laboratory interactions

- **Pendulum:** drag the 3D metallic bob and release to set a signed starting angle with zero initial angular velocity. The numerical trajectory begins immediately. The precise controls also support nonzero initial angular velocity. The scene includes a calibrated ruler, protractor and stopwatch; Plotly adds angular-velocity and energy views.
- **Chemistry:** select a reagent bottle or use precise controls. Choose dose and concentration, fill the pipette, drag it above the beaker, and dispense. The tip must be above the opening; an off-target or empty pipette cannot add reagent. Volume, equivalents, pH, hydrogen/hydroxide concentrations, indicator color and the digital meter all use calculated state. Keyboard: focus the canvas, Enter to fill, arrows to move, Space to dispense. Buttons provide precise accessible alternatives.
- **Neuron:** select named anatomy and place a probe by clicking the axon or using its slider. Inspect local normalized potential and recovery. Set stimulus strength, duration, three-compartment location and paired-pulse spacing. The myelin proxy remains explicitly phenomenological.
- **Graphs:** Plotly supports hover measurements, zoom, pan, reset and PNG download. Click a data point to seek the same instant in the scene. Full calculated series are shown; the cursor uses interpolated solver snapshots. Chemistry replay remains discrete and never interpolates an unperformed dose. CSV includes all axon potential/recovery columns.
- **Experimentation:** save a baseline, enter what-if mode to change just one input, or compare scenes/graphs side by side. The action journal records parameter changes, dosing, release, stimulus, apparatus and probe actions with numerical state. Restore a step to branch; replay reconstructs the recorded parameter sequence and then plays its calculated final trajectory. Actions are replayed at a readable presentation cadence, not their original wall-clock timing.

Apparatus dragging is kinematic rather than a rigid-body collision simulation. Droplets illustrate dosing; no computational fluid dynamics or spatial mixing model is claimed. Core experiments work without a running API, Bedrock or ElevenLabs.

The chemistry lab now includes a labeled phenolphthalein bottle and explicit trace-indicator controls. Two trace drops are preloaded by default. Use **View without indicator**, then click the bottle or **Add two trace drops** to reveal the calculated pink transition again. Indicator presence changes the displayed color, not the HCl/NaOH charge-balance calculation or solution volume; carrier solvent, indicator consumption and calibrated absorbance are omitted. Removing it is a comparison view rather than a simulated physical separation. Undo, recorded-action replay, saved comparisons and notebook restoration retain this choice.

## Blender and GLB assets

The existing original anatomical neuron was generated with Blender **5.3.0** and optimized with glTF Transform. `public/models/neuron.glb` is **6,713,004 bytes**, with named anatomy, a continuous axon, embedded biological texture maps, and independent numerical activity/probe mapping. The new diagram pipeline reuses this actual asset; it does not regenerate it or require Blender at runtime. Chemistry and pendulum retain their working procedural apparatus.

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.3\blender.exe' --background --python scripts/blender/generate_neuron.py -- --output assets/blender/neuron-raw
npm run assets:neuron
npm run test:neuron-asset
```

The manifest advertises the generated neuron and four original core-experiment GLBs. The generic `scripts/blender/generate_lab.py` is a separate schematic kit exporter, not the anatomical neuron generator. The neuron viewer reports unavailable assets rather than silently displaying the old primitive neuron. Other apparatus retains procedural fallbacks.

## Optional diagram providers and persistence

`.env.example` documents server-only `GEMINI_API_KEY`, an explicit accessible `GEMINI_MODEL`, and `AI_ALLOW_PAID_REQUESTS=false`. Unknown-image understanding requires explicit operator opt-in and a real accessible key/model. No live Gemini recognition has been verified in this session; provider tests use mocked responses. Local Blender generation is integrated and actually executed. `BLENDER_EXECUTABLE` optionally sets its path; this machine's Blender 5.3 installation is discovered automatically. Meshy/Tripo are disabled in the active pipeline. Existing lab-partner behavior is preserved. Exact setup is in [the current report](docs/CORE-EXPERIMENTS-REPORT.md).

Saved diagram bundles use IndexedDB; shared GLBs use CacheStorage. Server jobs/analysis/cache/bundles use stdlib SQLite under `.local/diagram-lab`; originals are private and job-authorized, derived assets use shared content-hash URLs. Set `DIAGRAM_LAB_DATA_DIR` to override storage. Reopening does not regenerate models. Offline scientific solving remains explicitly selected; there is no service worker for a fully offline website cold start. See [the report](docs/CORE-EXPERIMENTS-REPORT.md) for the current `/api/diagram-lab` routes and local-MVP boundaries.

## Optional AWS and ElevenLabs configuration

Copy `.env.example` to `.env` and restart FastAPI. All credentials stay on the backend. Never add credentials to a `VITE_` variable.

- Set `AWS_REGION` and `BEDROCK_MODEL_ID` to a vision-capable model or inference profile accessible to your AWS account in that region. Configure the default AWS credential chain with a local profile or a deployment role. A model ID is deliberately not guessed for your account.
- Diagram input is a real PNG/JPEG, at most 4 MB and 4096 × 4096 pixels. Bedrock Converse output is validated against a Pydantic schema and an experiment allowlist. Confidence below 0.75, unsupported diagrams, invalid values and unknown identifiers never create executable code or invented experiments. Confidence is model-reported, not calibrated.
- With `S3_BUCKET` set, validated images are stored under generated keys using server-side AES256 encryption. Without it, images remain in request memory and are sent to Bedrock only for analysis.
- Set `ELEVENLABS_API_KEY` and `ELEVENLABS_VOICE_ID` for real server-side text-to-speech. The backend recomputes the experiment state; it does not trust client-supplied results. Set `ELEVENLABS_MODEL_ID` if needed.
- A configured Bedrock model also answers lab-partner questions with the model documentation, computed summary and selected snapshot as context. Without it, a clearly labeled curated science guide explains the current result. Without ElevenLabs, written guidance and explicitly labeled browser speech remain available. This is request/response guidance, not a full-duplex ElevenLabs Conversational AI session.
- `/api/health` reports **configured**, not verified access. Real network calls can still fail; errors are surfaced and narration falls back to text.

Integration references: [Bedrock Converse](https://docs.aws.amazon.com/boto3/latest/reference/services/bedrock-runtime/client/converse.html), [ElevenLabs speech endpoint](https://elevenlabs.io/docs/api-reference/text-to-speech/convert).

## API

| Method | Endpoint | Behavior |
| --- | --- | --- |
| GET | `/api/health` | Schema/model compatibility versions and configuration state, without secrets |
| GET | `/api/experiments` | Registry with schemas, ranges, units, defaults, model equations, limitations and reference tests |
| GET | `/api/experiments/{id}` | One registered experiment |
| POST | `/api/simulations/{id}/run` | Validated parameters, snapshots, complete series and computed summary |
| POST | `/api/simulations/{id}/validate` | Parameter validation and runtime scientific invariants, separately listing reference tests |
| POST | `/api/diagrams/analyze` | Multipart `file`, real Bedrock interpretation when configured |
| POST | `/api/voice/explain` | Server-recomputed observation, optional Bedrock answer and optional ElevenLabs audio |

Simulation request body: `{ "parameters": { "length": 1.5, "angle": 35 } }`. Omitted fields use registry defaults. Unknown fields, out-of-range parameters, excessive additions and unknown experiments are rejected. A voice request includes `experiment`, `parameters`, optional `time` and `question`.

## Tests

Current core-upgrade verification: **103 backend tests, 47 frontend unit tests and all 35 browser tests pass**, including scientific references/parity, strict reuse, image/model caches, incompatible models, missing keys, invalid images, mocked providers/timeouts, real Blender export, parameter updates without page/canvas replacement, and save/reopen. The production build and existing asset checks pass. The complete browser regression results, screenshots and evidence are recorded in [the current report](docs/CORE-EXPERIMENTS-REPORT.md). Compatibility coverage includes missing/stale versions, HTTP 422/500 and network failures, explicit Offline mode, recovery, and upgraded request parameters through Vite's `/api` proxy.

Upgrade validation: **55 backend tests, 19 browser-engine tests, 13 distinct end-to-end browser flows**, the asset-optimizer fixture, Blender script syntax, production build and production browser smoke passed. See [the upgrade report](docs/UPGRADE-REPORT.md) for executed checks, measured performance and remaining limitations.


```powershell
npm test
.\.venv\Scripts\python.exe -m pytest backend/tests -q
npm run build
npx playwright install chromium
npm run test:e2e
```

Playwright starts Vite if needed; start FastAPI separately to test the SciPy path. Browser tests cover run/pause, presets, save/compare/export, chemistry equivalence and reversal, dose replay, neuron threshold and recovery, prediction feedback, unavailable integrations, mobile navigation and horizontal overflow. Optional `PLAYWRIGHT_CHROMIUM_EXECUTABLE` selects an existing compatible Chromium. `PLAYWRIGHT_BASE_URL` selects an existing isolated preview, and `PAPER2LAB_API_TARGET` selects its local API target. Browser tests now also exercise native pointer drags, keyboard dosing, spatial probes, Plotly zoom/cursor synchronization, action replay, side-by-side comparison and missing GLB fallbacks.

Scientific tests include an independent elliptic-integral period reference, small-angle limit, zero motion, mass independence, energy conservation/dissipation, pure-water charge balance, dilution, exact equivalence, color reversibility, resting equilibrium, threshold, spatial propagation delay and recovery suppression. Cross-engine fixtures compare the browser numerical engines with SciPy/Python results. Regenerate them with `python -m scripts.reference_fixtures` after deliberately changing a scientific model.

## Build and deploy

For a single-origin deployment, build the frontend and let FastAPI serve `dist/`:

```powershell
npm run build
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Or build the complete, non-root container:

```powershell
docker build -t paper2lab .
docker run --rm -p 8000:8000 -v paper2lab-data:/app/.local --env-file .env paper2lab
```

Without optional integrations, omit `--env-file .env`. Open `http://localhost:8000`. The root Dockerfile bundles frontend + API; `backend/Dockerfile` packages just the API. Containers and production hosting were not deployed or Docker-built in this session.

The container exposes port 8000, uses `/api/health` for readiness, and needs outbound HTTPS for Bedrock, optional S3 and ElevenLabs. Supply secrets through the host's secret environment facility and AWS credentials through a runtime role; do not bake `.env` into an image. Use a TLS reverse proxy. If serving the frontend separately, route `/api` to FastAPI on that origin and set `ALLOWED_ORIGINS` for your actual frontend origin. `npm run preview` alone does not proxy the production API.

This local MVP has SQLite and per-job capability tokens, but no account authentication, distributed worker or multi-tenant ownership system. Public hosting needs those boundaries addressed; it was not deployed during this task.

## Implementation map

- `src/science/`: deterministic browser engines, registry, validation, parity fixtures and tests.
- `src/components/Scenes.tsx` and `src/components/lab/`: state-driven named apparatus, raycast dragging, camera focus, calibrated instruments, reusable materials, cached optional GLBs and procedural fallbacks.
- `src/components/Workspace.tsx`: direct interaction controls, one-variable what-if mode, side-by-side comparison and action restore/replay. Other components provide Plotly scientific graphs, predictions, uploads and the lab partner.
- `src/hooks.ts`: abortable backend requests, local fallback and monotonic playback.
- `src/store.ts`: Zustand notebook with compact parameter persistence.
- `backend/models/`: independent chemistry, neuron and pendulum engines. `backend/simulation_service.py` provides bounded trajectory caching. Existing API imports/endpoints and optional cloud services are preserved.

Implemented technology: React, TypeScript, Vite, custom responsive CSS, Three.js / React Three Fiber / Drei, Motion, Zustand, Plotly.js, FastAPI, Pydantic, NumPy and SciPy. Tailwind/shadcn and GSAP were not added; custom components avoid extra styling and animation dependencies in this new repository. No reference image/video assets were supplied beyond the pasted brief.
