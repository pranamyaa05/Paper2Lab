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
- `GET /snapshot`
- … and 3 more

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

The live observability dashboard measures request traffic, failed requests, error rate,
average/P95 server response time and active devices from actual activity. It also
shows real browser action events. See the Brownie Challenge walkthrough above.
The project does not currently report a benchmark suite for model accuracy,
precision/recall, F1, BLEU, ROUGE or mAP.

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

API docs: http://localhost:8000/docs. Sample labs and on-device analysis work with
**no backend and no keys**. Live monitoring requires the backend, and provider
features require their corresponding keys.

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
| `npm run backend` | `node scripts/backend.mjs` |
| `npm run test:backend` | `node scripts/backend.mjs test` |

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

## Brownie Challenge 3: live observability

Start the app from the repository root:

```powershell
npm run dev:all
```

Open the application at **http://localhost:5173** and the dashboard at
**http://localhost:5173/observability** in a second tab. The application's **Monitor**
navigation link also opens the dashboard. Both frontend and backend must stay running.
If port 5173 is occupied, use Vite's printed URL with `/observability` appended.
On another device on the same Wi-Fi, use the network URL printed by the startup script.
For an external judge, the existing `npm run dev:phone` HTTPS tunnel can expose both
the application and `/observability` through the same origin; it requires internet
access and the tunnel process to stay running. No deployment or push is required.

The launcher supports Windows, macOS and Linux. It uses `backend/.venv` if available,
otherwise `python` on Windows or `python3` elsewhere. To select an interpreter in
PowerShell, set `$env:PAPER2LAB_PYTHON = 'C:\path\to\python.exe'` before starting.
If dependencies are missing, install `backend/requirements.txt` into that interpreter
and run `npm install` in the repository root. This keeps upstream Gemini/ElevenLabs
configuration; Qwen/Ollama code is not used. Sample labs work without provider keys.

### Judge walkthrough: five real actions

Keep the dashboard visible beside the application. In the Lab library, use the
**DC electric motor** card. Perform these within a minute, or use the timestamped
action history to inspect earlier steps. The dashboard refreshes every two seconds.

| Action in Paper2Lab | Expected monitoring evidence |
| --- | --- |
| Open the DC electric motor lab | `sample open` action and a completed activity request |
| Change the Battery voltage slider | `parameter change` action, more requests, updated latency |
| Click Reverse the battery | `simulation action` entry |
| Open Parts and select the Coil | `part select` entry |
| Open Ask and send “What if I increase the voltage?” | `tutor question` entry; an AI HTTP request also appears if that answer needs the configured provider |

Browser-only actions send real `POST /api/v1/observability/activity` requests.
They are counted as HTTP traffic and shown separately as named actions. A slider
drag can cause multiple real changes and corresponding requests; counts need not
increase by exactly one per gesture. Local tutor answers and cached results may
avoid AI requests but still produce an action event. Nothing generates random
metrics or background demo activity.

### Verify errors, devices and idle behavior

To inspect a real validation failure without calling a paid provider, open browser
DevTools on the application tab and run:

```javascript
await fetch('/api/v1/tutor/ask', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ question: '', lab: {} })
});
```

The backend rejects the empty question with **422**. Within the next update, find
the red 422 row in Request stream, an increased Failed requests count and a nonzero
Error rate. This is an actual rejected application request, measured by middleware.
Do not expect an error merely from a successful sample-lab action.

Open Paper2Lab on a second device, another browser, or an incognito window and
interact. Active devices should increase. Two normal tabs in one browser share
the same anonymous device ID and count once. Stop interacting for over 60 seconds:
the rolling request count and active-device count expire, while totals since startup
remain. Dashboard polling alone must not keep either count increasing. The dashboard
itself does not count as an active application device.

To check an outage, stop the backend while keeping Vite running (use `npm run backend`
and `npm run dev` in separate terminals for this check). The dashboard shows a
Backend unreachable alert and labels its last values stale. Restarting the backend
restores updates and resets the process-local metrics. Pause/resume affects display
updates only; collection continues on the server.

### Metric definitions and scope

- Traffic, failed requests, error rate, average latency, P95 and action counts use
  a rolling **60-second** window. Failed means HTTP status **400 or higher**.
- P95 uses the nearest-rank percentile of measured completed-request durations.
  Latency covers server response processing through the response body; it does not
  represent browser rendering, simulation duration, or full network round-trip time.
  Empty latency windows display a dash.
- The chart shows clock-minute buckets over 15 minutes; the current bucket is partial.
  It can differ from the rolling traffic card around a minute boundary.
- All `/api/` HTTP requests are instrumented except the dashboard snapshot endpoint.
  Static frontend assets are served by Vite and are outside these backend metrics.
- Active devices are anonymous browser installations active in the last minute,
  not authenticated people. Requests without a device header affect traffic but
  cannot establish a device identity. IDs are hashed on the backend; request bodies,
  uploaded images, questions, query strings and IP addresses are not retained here.
- Data lives in one backend process: up to 100,000 request records and 10,000 action
  records for 15 minutes, with the most recent 50 of each exposed in the snapshot.
  Use **one worker** for evaluation. Restart/reload resets collection. This dashboard
  has the same access as the application and does not add login or persistent storage.

### Verification completed locally

- `npm run build`: passed (existing large bundle warning).
- `npm test`: **85 passed**.
- `npm run test:backend -- tests/test_observability.py`: **3 passed**, covering
  request/error counts, unhandled 500s, polling exclusion, latency/P95, device expiry,
  five action requests and validation.
- Real Chromium browser walkthrough: all five actions recorded, real 422 displayed,
  two browser identities counted, desktop/mobile layout checked, no page exceptions.
- Full backend suite: **48 passed, 4 failed**. The four failures are upstream
  reconstruction tests: the restored sandbox assumes Unix `resource` limits and
  a Unix subprocess environment. AI-written full 3D construction is not verified
  on Windows. The sample-lab flow and observability work independently of that path.

## Architecture

Paper2Lab runs its interactive lab in the browser. FastAPI handles diagram analysis,
3D construction, AI tutor requests, translation, speech and live monitoring. The
simulation does not wait for a server response to advance physics or render a frame.

### System overview

```mermaid
flowchart TB
    Student["Student: upload, choose a sample, experiment, ask"]

    subgraph Browser["Browser · React 19 + TypeScript + Vite"]
        Studio["Studio: image preparation and lab selection"]
        Runtime["Interactive lab: Three.js + React Three Fiber<br/>local equations, controls, missions and part selection"]
        TutorUI["Bubbles: local tutor rules + voice controls"]
        Local["Browser storage<br/>analysis, audio, translations, progress and app shell"]
        Dashboard["Observability dashboard<br/>/observability"]
    end

    subgraph Server["Backend · FastAPI + Uvicorn · /api/v1"]
        Gateway["API routes + Pydantic request validation"]
        Agents["Vision / reasoning / orchestration<br/>Reconstruction / spatial tutor / voice"]
        Efficiency["Gemini efficiency layer<br/>cache, coalescing, routing, pacing and cooldown"]
        Telemetry["Observability middleware + activity endpoint"]
        Metrics["Process-local metrics store<br/>request timings, errors, device activity and action events"]
    end

    Registry["Shared simulation registry<br/>src/labs/templates.ts → shared/registry.json"]
    Gemini["Google Gemini<br/>vision, construction plans, tutor and translation"]
    ElevenLabs["ElevenLabs<br/>speech synthesis + transcription"]

    Student --> Studio
    Studio -->|"sample or on-device analysis"| Runtime
    Studio -->|"uncached AI analysis request"| Gateway
    Runtime <--> TutorUI
    Studio <--> Local
    TutorUI <--> Local
    Registry -.-> Runtime
    Registry -.-> Agents
    Gateway --> Agents
    Agents -->|"validated lab specification / model / tutor actions"| Runtime
    Agents --> Efficiency
    Efficiency <--> Gemini
    Agents <--> ElevenLabs
    Studio -->|"real interaction events"| Telemetry
    Runtime -->|"real interaction events"| Telemetry
    TutorUI -->|"real interaction events"| Telemetry
    Gateway -.->|"HTTP status and measured duration"| Telemetry
    Telemetry --> Metrics
    Dashboard -->|"snapshot read every 2 seconds"| Metrics

    classDef browser fill:#e6f1ff,stroke:#3c75ad,color:#14243b
    classDef server fill:#eee9fa,stroke:#8060ac,color:#302246
    classDef service fill:#fff0df,stroke:#b37936,color:#553512
    classDef monitor fill:#e3f4eb,stroke:#38835c,color:#164c32
    class Studio,Runtime,TutorUI,Local browser
    class Gateway,Agents,Efficiency server
    class Registry,Gemini,ElevenLabs service
    class Dashboard,Telemetry,Metrics monitor
```

The arrows show logical data flow. In development and preview, Vite proxies `/api/`
to FastAPI on port 8000, so the app and dashboard use the same origin. Snapshot reads
go through `GET /api/v1/observability/snapshot`; they do not access memory directly.
All provider credentials stay in the backend.

### Diagram-to-lab processing

The browser first segments the image. Built-in samples load their known template
locally. Without AI availability, the browser uses a filename-matched template or
a pop-up made from segmented image regions. With Gemini enabled, previously cached
analysis can be reused; otherwise `/diagram/analyze` selects a backend pipeline:

```mermaid
flowchart LR
    Request["POST /diagram/analyze"] --> Mode{"build_3d?"}
    Mode -->|"false"| Vision["Vision agent<br/>Gemini reads diagram"]
    Vision --> Validate["Scientific reasoning<br/>validate parts, ranges, formulas and scene"]
    Validate --> Plan["Orchestrator<br/>template / generic / rejected result"]
    Mode -->|"true"| Construct["Reconstruction agent<br/>typed construction plan + CAD code"]
    Construct --> Build["AST validation + isolated subprocess<br/>CADKit / Manifold3D + Trimesh"]
    Build --> Review["OpenCV render + Gemini review<br/>bounded correction attempts"]
    Review --> Model["Named GLB parts<br/>validated motion and readout formulas"]
    Plan --> Schema["Browser Zod validation"]
    Model --> Schema
    Schema --> Lab["Interactive browser lab"]
```

The frontend sets `build_3d` from the backend's reported reconstruction capability;
the choice happens before the AI call. A rejected vision result can provide no
usable spec. With AI enabled, exhausted retries or an unusable result produce an
error in the current frontend rather than silently substituting a sample. A usable
cached plan can open without another backend analysis request.

Generated geometry is downloaded as a model; its motion, controls and readouts run
in the browser. Reconstruction can request corrections after build failures or a
render review. If correction fails after a successful build, it may retain that
last usable build. The existing CAD subprocess assumes Unix resource limits and a
Unix environment; full generated-code reconstruction currently has four failing
tests on Windows. This path is separate from the working sample-lab and monitoring
flows.

### Tutor, voice and storage

The local tutor handles questions it can answer confidently. Other questions can
reach `/tutor/ask` with a snapshot of the lab's parts, current parameter values,
readouts and recent conversation. Returned actions are checked against the lab's
real part IDs and allowed parameter ranges before changing highlights, the camera,
sliders or demonstrations.

The voice agent uses Gemini for translation and ElevenLabs for speech synthesis and
transcription. The frontend also supports browser speech capabilities, and caches
audio and translations. Browser Cache Storage holds reusable analysis/audio and
the production service worker's app shell; localStorage holds progress, preferences,
translations and the anonymous monitoring device ID. Backend caches reduce repeated
provider work. There is no application database or user-account service in this
architecture.

### Monitoring flow and evaluation

1. The frontend records real lab interactions using
   `POST /api/v1/observability/activity`, including actions completed entirely on-device.
2. ASGI middleware measures completed `/api/` requests through their response body,
   including validation failures and unhandled server exceptions. Activity requests
   count as real HTTP traffic; dashboard snapshot reads are excluded.
3. A bounded in-memory store computes rolling request counts, 4xx/5xx errors, error
   rate, average/P95 latency, active browser/device identities and action counts.
4. `/observability` polls a non-cacheable snapshot every two seconds and displays
   metrics, minute buckets, endpoint performance and recent requests/actions.

Physics stays local while interaction telemetry is sent asynchronously. The events
do not stream every animation frame or send the full simulation state. A failed
telemetry request does not block a slider or experiment. Browser rendering time is
outside the server latency metric; API latency includes the activity endpoint.

The dashboard opens in a separate tab from **Monitor**, allowing a judge to watch
metrics while interacting with the original lab. It also works by navigating to
`/observability` in the same tab, which leaves the mounted lab page. Returning via
the Paper2Lab link reloads the application; the current in-memory experiment is
not restored. Use separate tabs or side-by-side windows for evaluation.

Metrics are process-local, reset on backend restart/reload, and require one worker
for consistent evaluation. Active devices means anonymous browser installations
seen in the last 60 seconds, not authenticated students. Dashboard polling does
not count as device activity. See the Brownie Challenge walkthrough above for the
five-action demo and exact metric definitions.

### Implementation map

| Responsibility | Source |
| --- | --- |
| App entry and dashboard route | `src/main.tsx` |
| Upload, sample selection and lab lifecycle | `src/components/studio/Studio.tsx` |
| Image segmentation, analysis cache and API selection | `src/lib/analyze/` |
| Lab controls, tutor actions and experiment state | `src/components/studio/LabView.tsx` |
| 3D models and scientific equations | `src/components/lab/`, `src/lib/sim/` |
| Lab specification and shared templates | `src/labs/types.ts`, `src/labs/templates.ts`, `shared/registry.json` |
| Local tutor and action validation | `src/lib/ask.ts` |
| Voice, listening and translation UI | `src/hooks/use-voice.ts`, `src/hooks/use-listen.ts`, `src/lib/i18n.ts` |
| Browser cache and offline app shell | `src/lib/persist.ts`, `src/lib/offline.ts`, `public/sw.js` |
| API startup, middleware and agent lifecycle | `backend/app/main.py` |
| Application API routes | `backend/app/api/v1/routes.py` |
| Vision, validation and orchestration | `backend/app/agents/vision.py`, `reasoning.py`, `orchestrator.py` |
| Model construction, CAD execution and review | `backend/app/agents/reconstruction.py`, `cadkit.py`, `sandbox.py`, `render.py` |
| Spatial tutor and voice agents | `backend/app/agents/tutor.py`, `voice.py` |
| Gemini requests and efficiency controls | `backend/app/core/gemini.py`, `efficiency.py` |
| Request middleware, activity API and metric aggregation | `backend/app/core/observability.py` |
| Anonymous device headers and browser action capture | `src/lib/observability.ts` |
| Live dashboard and styling | `src/components/Observability.tsx`, `src/components/observability.css` |
| Observability integration and window tests | `backend/tests/test_observability.py` |
