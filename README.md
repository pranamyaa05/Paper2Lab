# Paper2Lab

**Don't just read science. See it. Interact with it. Experiment with it. Understand it.**

Paper2Lab turns a 2D textbook diagram into an interactive 3D science lab. Upload or photograph any diagram: it is analysed, its parts are found, and it *materializes* into 3D (every coloured region of the drawing rises off the page) before becoming a live simulation driven by real equations, with a multilingual voice tutor and an "Ask your diagram" assistant that changes the simulation to show its answers.

## Problem

<!-- whackiest:generated -->
Rural students in India (classes 1 to 12) learn science from textbook diagrams that are flat, hard to imagine and written in a language they may not think in. Most schools have no real laboratory.

Paper2Lab lets a student photograph a textbook diagram and turns it into an interactive 3D lab with labelled parts, motion and simple experiments. A voice tutor named Bubbles explains it in the student's own language, and the whole site works on cheap phones and slow connections.

## Features

<!-- whackiest:generated -->
- **cadkit**: Geometry toolkit that AI-written build() code runs against (see sandbox.py)
- **orchestrator**: Simulation Orchestrator (layer 5): turns a validated reading of the diagram into the simulation the
- **reasoning**: Scientific Reasoning & Validation Engine (layer 4)
- **reconstruction**: Image understanding, typed construction plan, and CPU-built, named 3D meshes
- **render**: CPU-only preview renderer: GLB bytes -> PNG of a front (textbook) view and a three-quarter view, side by side
- **sandbox**: Run AI-written build() code safely
- **tutor**: Spatial AI Tutor Agent (layer 7)
- **vision**: Multimodal Vision Agent (layer 3): Gemini reads the diagram and reports the concept, the components it

## Models

<!-- whackiest:generated -->
Built with ElevenLabs, Google Gemini, OpenCV.

Models referenced in the code:

- `gemini`
- `geminiclient`
- `gemini_rpm`
- `gemini.json`
- `eleven_v3`
- `gemini.eff`
- `scribe`
- `geminibusy`

## Datasets

<!-- whackiest:generated -->
This project does not ship a training dataset: models are used through hosted APIs and prompted with the user's own input.

## Pipeline

<!-- whackiest:generated -->
The project is built from a React, Tailwind CSS client, a FastAPI, Pydantic API and ElevenLabs, Google Gemini, OpenCV for the intelligence.

API endpoints:

- `GET /health`
- `GET /status`
- `GET /usage`
- `GET /registry`
- `POST /diagram/analyze`
- `POST /tutor/ask`
- `POST /voice/translate`
- `POST /voice/speak`
- `POST /voice/transcribe`

Key modules:

- `backend/app/agents/cadkit.py`: Geometry toolkit that AI-written build() code runs against (see sandbox.py)
- `backend/app/agents/orchestrator.py`: Simulation Orchestrator (layer 5): turns a validated reading of the diagram into the simulation the
- `backend/app/agents/reasoning.py`: Scientific Reasoning & Validation Engine (layer 4)
- `backend/app/agents/reconstruction.py`: Image understanding, typed construction plan, and CPU-built, named 3D meshes
- `backend/app/agents/render.py`: CPU-only preview renderer: GLB bytes -> PNG of a front (textbook) view and a three-quarter view, side by side
- `backend/app/agents/sandbox.py`: Run AI-written build() code safely
- `backend/app/agents/tutor.py`: Spatial AI Tutor Agent (layer 7)
- `backend/app/agents/vision.py`: Multimodal Vision Agent (layer 3): Gemini reads the diagram and reports the concept, the components it

## Evaluation metrics

<!-- whackiest:generated -->
The code measures: map, latency, accuracy, precision, recall, f1, bleu, rouge.

## Tech stack

<!-- whackiest:generated -->
| Area | Technologies |
| --- | --- |
| 3D | drei, React Three Fiber, Manifold3D, three.js, trimesh |
| Backend | FastAPI, Pydantic, Uvicorn, Zod |
| Data | NumPy |
| AI / ML | ElevenLabs, Google Gemini, OpenCV |
| Testing | pytest, Vitest |
| Frontend | React, Tailwind CSS |
| Languages | TypeScript |
| Tooling | Vite |

## Run it

```bash
npm install
python3 -m venv backend/.venv && backend/.venv/bin/pip install -r backend/requirements.txt
npm run dev:all        # FastAPI on :8000 + Vite on :5173 (or `npm run backend` and `npm run dev` separately)
npm test               # frontend: physics, formulas, tutor, segmentation, registry sync
npm run test:backend   # backend: validation engine, tutor grounding, efficiency layer, API
```

API docs: http://localhost:8000/docs. Everything still works with **no backend and no keys**: the frontend falls back to on-device mode.

Copy `.env.example` to `.env` to switch on the AI (keys stay in the backend, never in the browser):

| Key | What it switches on |
| --- | --- |
| `GEMINI_API_KEY` | Diagram reading, AI-designed simulations, open-ended tutor answers, translation |
| `ELEVENLABS_API_KEY` | Natural multilingual voice (otherwise the browser's built-in voice) |
| `GEMINI_RPM` | Requests per minute the backend allows itself (default 8, for the free tier) |

## Usage

<!-- whackiest:generated -->
| Command | What it runs |
| --- | --- |
| `npm run dev` | `vite` |
| `npm run build` | `tsc -b && vite build` |
| `npm run preview` | `vite preview` |
| `npm run test` | `vitest run` |
| `npm run typecheck` | `tsc -b --noEmit` |
| `npm run registry` | `UPDATE_REGISTRY=1 vitest run src/labs/registry.test.ts` |
| `npm run dev:all` | `node scripts/dev-all.mjs` |
| `npm run dev:phone` | `node scripts/dev-all.mjs --phone` |
| `npm run dev:fixed` | `node scripts/dev-all.mjs --ngrok` |
| `npm run backend` | `cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000` |
| `npm run test:backend` | `cd backend && .venv/bin/pytest -q` |

## Configuration

<!-- whackiest:generated -->
Set these in a git-ignored `.env` file:

- `GEMINI_API_KEY`
- `GEMINI_MODEL`
- `GEMINI_RPM`
- `ELEVENLABS_API_KEY`
- `ELEVENLABS_VOICE_ID`
- `ELEVENLABS_MODEL`
- `ELEVENLABS_MODEL_INDIC`
- `ELEVENLABS_VOICE_ID_HI`
- `ELEVENLABS_VOICE_ID_KN`
- `ELEVENLABS_VOICE_ID_TA`
- `ELEVENLABS_VOICE_ID_TE`
- `ELEVENLABS_STT_MODEL`
- `NGROK_DOMAIN`

## Testing

<!-- whackiest:generated -->
```bash
npm test
cd backend && pytest
```

## Project layout

```
backend/app/                  FastAPI: api/v1 gateway, agents/ (vision, reasoning, orchestrator, tutor, voice), core/ (Gemini, efficiency, registry, formulas)
backend/tests/                pytest suite
shared/registry.json          shared component & simulation registry (generated; `npm run registry`)
src/labs/                     LabSpec schema (zod), the six templates, registry export
src/lib/sim/                  equations for each template (+ tests)
src/lib/analyze/              on-device segmentation and the analysis pipeline
src/components/story/         homepage scroll story (from the Lovable prototype)
src/components/lab/           3D models, the pop-up, and the LabCanvas stage
src/components/studio/        upload, analysing card, lab view and panels
src/components/sections/      pipeline, lab picker, header and footer
```

Built with React 19, React Three Fiber, drei, Three.js, Tailwind CSS v4 and Vite. The scroll story, glass design system and the pulley, neuron and indicator models started in the Lovable prototype.

The first backend prototype by pranamyaa05 is kept in `archive/backend-v1/`.

## Architecture

```
 8 Interactive learning experience ─ React Three Fiber · highlights · camera moves · labels · voice
   ▲ actions (highlight · focus · rotate · set slider · demo)        ▲ live state snapshot with each question
 6 Simulation environment (in the browser, 60 fps)
   ├─ Scientific engine   src/lib/sim/*        equations, numerical integration, state
   └─ 3D scene engine     src/components/lab/* models with part ids
        └── shared component & simulation registry: shared/registry.json (generated from src/labs/templates.ts)
                                   ▲
 2 API gateway  FastAPI /api/v1    │  backend/app/api/v1/routes.py
   ├─ POST /diagram/analyze ─► 3 Vision agent ─► 4 Scientific reasoning & validation ─► 5 Simulation orchestrator
   ├─ POST /tutor/ask ───────► 7 Spatial tutor agent: object grounding · action planning · explanation
   ├─ POST /voice/translate, /voice/speak ─► Voice agent (Gemini translation · ElevenLabs speech)
   └─ GET  /status, /usage, /registry, /health
        every Gemini call ─► efficiency layer: cache · coalesce · lite-first routing · cool-down · pacing · metering
```

**One deliberate difference from a "telemetry" design:** sliders don't stream to the backend. The physics
has to update 60 times a second, so it runs in the browser; a server round trip per slider move would add
lag, cost and fragility on school Wi-Fi. The tutor receives a snapshot of the live state with each question
instead, which is all it needs.

| Layer | Where | What it does |
| --- | --- | --- |
| Vision agent | `backend/app/agents/vision.py` | Gemini reads concept, components, outlines and printed values. Prompt built from the shared registry. |
| Reasoning & validation | `backend/app/agents/reasoning.py` | Keeps only known part ids, clamps values to tested ranges, checks every AI formula is safe and finite at every slider position, keeps the scene on stage, flags low confidence. Rejects what it can't repair. |
| Orchestrator | `backend/app/agents/orchestrator.py` | Chooses tested template, validated AI simulation, or the on-device 3D pop-up. |
| Scientific engine | `src/lib/sim/` | Newton's 2nd law with friction · DC motor with back-EMF · neuron threshold & conduction · osmosis (Boyle–van 't Hoff) & respiration · phenolphthalein · Faraday electrolysis. |
| Spatial tutor | `backend/app/agents/tutor.py` + `src/lib/ask.ts` | Grounds questions on part ids and plans actions; confident questions are answered on-device for free. |
| Efficiency layer | `backend/app/core/efficiency.py` | Free-tier Flash models allow ~20 requests/day; this keeps a demo within budget. |

## Project layout

```
backend/app/                  FastAPI: api/v1 gateway, agents/ (vision, reasoning, orchestrator, tutor, voice), core/ (Gemini, efficiency, registry, formulas)
backend/tests/                pytest suite
shared/registry.json          shared component & simulation registry (generated; `npm run registry`)
src/labs/                     LabSpec schema (zod), the six templates, registry export
src/lib/sim/                  equations for each template (+ tests)
src/lib/analyze/              on-device segmentation and the analysis pipeline
src/components/story/         homepage scroll story (from the Lovable prototype)
src/components/lab/           3D models, the pop-up, and the LabCanvas stage
src/components/studio/        upload, analysing card, lab view and panels
src/components/sections/      pipeline, lab picker, header and footer
```

Built with React 19, React Three Fiber, drei, Three.js, Tailwind CSS v4 and Vite. The scroll story, glass design system and the pulley, neuron and indicator models started in the Lovable prototype.

The first backend prototype by pranamyaa05 is kept in `archive/backend-v1/`.

<!-- readme-gen:start -->
## Repository Intelligence & Personalized Overview

> **Detected Project Profile:** AI-ML, WEB-APP, DEVELOPER-TOOL

**paper2lab** — **Don't just read science. See it. Interact with it. Experiment with it. Understand it.**

### Tech Stack
`react`, `three`, `@react-three/fiber`, `vite`, `tailwindcss`, `vitest`, `typescript`, `zod`, `fastapi`, `pydantic`, `httpx`, `manifold3d`, `trimesh`, `opencv`, `numpy`, `pytest`, `uvicorn`

### AI/ML Models, Agents & Knowledge Grounding
**Pipeline Agents & Builders:**
- `backend/app/agents/cadkit.py`
- `backend/app/agents/orchestrator.py`
- `backend/app/agents/reasoning.py`
- `backend/app/agents/reconstruction.py`
- `backend/app/agents/render.py`
- `backend/app/agents/sandbox.py`
- `backend/app/agents/tutor.py`
- `backend/app/agents/vision.py`
- `backend/app/agents/voice.py`

**Datasets, Catalogs & Grounding Sources:**
- `public/scientific/catalog.json`
- `public/scientific/experiment-templates.json`
- `public/scientific/heart-source.json`
- `public/scientific/mechanics.json`
- `public/scientific/nih-approved-entries.json`
- `public/scientific/segmentation-reviews.json`

**Evaluation & Reliability Signals:**
- Automated verification suites (12 test modules): `archive/backend-v1/tests/test_api.py`, `backend/tests/conftest.py`, `backend/tests/test_api.py`, `backend/tests/test_brownie_challenge.py`, `backend/tests/test_efficiency.py`, `backend/tests/test_expr.py`
- Parameter range verification, formula finiteness checks, GLB budget validation, and SHA-256 asset integrity checks.

### Web Architecture & Active API Endpoints
- `GET /health` (backend/app/api/v1/routes.py)
- `GET /status` (backend/app/api/v1/routes.py)
- `POST /blender/generate` (backend/app/api/v1/routes.py)
- `GET /blender/builders` (backend/app/api/v1/routes.py)
- `GET /usage` (backend/app/api/v1/routes.py)
- `GET /registry` (backend/app/api/v1/routes.py)
- `POST /diagram/analyze` (backend/app/api/v1/routes.py)
- `POST /tutor/ask` (backend/app/api/v1/routes.py)
- `POST /voice/translate` (backend/app/api/v1/routes.py)
- `POST /voice/speak` (backend/app/api/v1/routes.py)
- `GET /providers` (backend/app/scientific_assets/api.py)
- `GET /nih/search` (backend/app/scientific_assets/api.py)
- `GET /nih/entries/{id}` (backend/app/scientific_assets/api.py)
- `GET /nih/entry` (backend/app/scientific_assets/api.py)
- `POST /nih/entries/{id}/retrieve` (backend/app/scientific_assets/api.py)
- `GET /molecules` (backend/app/scientific_assets/api.py)

### Developer Tooling & Automation Workflows
- `.github/workflows/readme-generator.yml`
- `scripts/dev-all.mjs`
- `scripts/generate_readme.py`
- `scripts/hooks/classify_commit.py`
- `scripts/hooks/install-hooks.ps1`
- `scripts/hooks/install-hooks.sh`
- `scripts/hooks/prepare-commit-msg`
- Commit classification prefixes supported: `whack`, `unbreak`, `polish`, `brainwave`, `experiment`, `blueprint`, `scribble`, `tune`, `checkpoint`.

<!-- readme-gen:end -->
