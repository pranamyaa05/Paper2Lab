# Paper2Lab architecture

> Earlier foundation roadmap, not a completion report. Its `/api/v1` worker/database API is not wired into the running app. The implemented urgent diagram-to-interactive-3D flow lives under `/api/diagram-lab`; see [the current implementation report](DIAGRAM_PIPELINE.md).

## Baseline and preservation contract

Paper2Lab already has a React/TypeScript/Vite frontend, React Three Fiber/Drei scenes, Plotly graphs, Zustand apparatus/notebook state, and matching browser/Python scientific engines. `backend/main.py` exposes the existing `/api` contract. `shared/backend-contract.json` protects frontend/backend compatibility. These routes and equations remain working while the new foundation is added under `/api/v1`.

The neuron is an original Blender-generated GLB in `public/models/neuron.glb`. Its mesh/UV contract is separate from the 24-compartment FHN solver. The other labs use curated procedural apparatus. Uploading an arbitrary image does not reconstruct comparable 3D geometry.

## Modular application, durable worker

Use one Python codebase with two process roles: FastAPI accepts/validates requests; a worker processes durable database jobs. PostgreSQL stores the queue and outputs, so a Redis broker and microservices are unnecessary for Phase 1. A process restart must not silently lose a job. Every stage commits its status/output in a short transaction; no database transaction stays open during a cloud call.

An optional SQLite database supports isolated tests and development when Docker is unavailable. PostgreSQL is the Compose deployment database. SQLite results do not establish PostgreSQL concurrency or operational correctness. Migrations, rather than API startup `create_all`, own schema creation.

## Proposed foundation boundaries

| Module | Responsibility |
|---|---|
| `backend/foundation/config.py` | Environment settings; private paths, database, provider capability flags |
| `database.py`, `entities.py`, `backend/migrations/` | Sessions, nine durable entity tables, Alembic migrations |
| `contracts.py` | Strict evidence-linked analysis, SceneSpec, SimulationSpec and future pack/tutor contracts |
| `uploads.py`, `storage.py` | Signature/dimension/page/size checks, previews, local/S3 adapters |
| `providers.py` | Validated Bedrock output; no deterministic stand-in for image recognition |
| `planning.py` | Approved model/asset selection; real engine invariant checks |
| `orchestrator.py`, `worker.py` | Claim, checkpoint, retry, failure/recovery and execution records |
| `api.py`, `security.py` | Versioned routes, job capability authorization, request limits |

## Data flow and evidence

Upload → private original + bounded preview → queued job → understand → validate → plan scene → select/verify simulation → **planned**.

Phase 1 stops at `planned`. Learning generation, packaging, adaptive multilingual tutoring, spatial action execution and arbitrary-diagram 2.5D presentation belong to later milestones. Future workflow states/contracts are design foundations, not proof of an implemented agent.

Image recognition uses a configured image-capable Bedrock model through Converse. Components link to normalized image regions and page numbers; unseen additions must be marked inferred. PDF Phase 1 understanding is explicitly limited to the first-page preview, while the original is retained privately. No model-generated code, equation or URL becomes executable behavior. Scene and simulation plans are constructed from registries after strict parameter validation.

## Trust boundaries

Uploads, filenames, OCR text, model JSON and tutor questions are untrusted. Random object identifiers never use a submitted path. Originals are not static frontend assets. A job capability token is returned once, stored only as a hash, and required to read/retry its job or download its file. This is limited anonymous ownership, not school accounts or teacher roles. Production upload creation additionally needs an operator-controlled key until user authentication is implemented.

Cloud clients use the AWS credential chain, bounded timeouts and SDK retries. No key enters a browser pack, JSON spec or log. Logs record structured stage outputs and safe error codes, not raw credentials, file bytes or authorization headers. Database/cloud failures remain explicit.

## Offline direction

The existing browser engines are reusable offline components, but choosing browser mode is not the same as installing a complete offline application. A future ExperimentPack must bundle versioned scene/simulation specs, approved asset hashes, learning content, translations, questions and optional provider-supported audio. A service worker, pack integrity verifier, quota handling and frontend importer remain separate work. Pack export must exclude originals/capability tokens/server secrets unless a deliberate private-content policy permits source inclusion.

## References

- [SQLAlchemy transaction/session boundaries](https://docs.sqlalchemy.org/en/20/orm/session_basics.html)
- [Alembic documentation](https://alembic.sqlalchemy.org/en/latest/)
- [Bedrock Converse](https://docs.aws.amazon.com/bedrock/latest/userguide/conversation-inference-call.html)
- [PDFium Python API and resource lifecycle](https://pypdfium2.readthedocs.io/en/stable/python_api.html)
