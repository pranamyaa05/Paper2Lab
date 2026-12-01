# Backend audit before Phase 1

## Reusable implementation evidence

| Area | Existing source | Finding |
|---|---|---|
| HTTP API | `backend/main.py` | Real FastAPI routes for health, registry, simulations, validation, image analysis and voice. Preserve existing callers. |
| Scientific computation | `backend/models/{pendulum,chemistry,neuron}.py`, `src/science/models.ts` | Nonlinear pendulum, strong-acid/base charge balance, 24-compartment FHN cable. Real deterministic equations, with explicit reduced-model limitations. |
| Validation | `backend/schemas.py`, `backend/validation.py` | Pydantic v2 forbids extra fields, constrains input ranges; runtime invariants are separate from reference tests. |
| Model registry | `backend/registry.py` | Approved models, units, equations and limitations are reusable for SimulationSpec. |
| Bedrock | `backend/services.py` | Actual Converse calls and strict allowlisted mapping; not live-tested without an accessible configured model. No region/model credentials may be invented. |
| Upload | `backend/main.py`, `backend/services.py::validate_image` | PNG/JPEG, 4 MiB limit, Pillow format verification and 4096px dimensions. No PDF, durable upload/job record or evidence regions. Original Content-Type is not cross-checked. |
| Storage | `backend/services.py::analyze` | Optional private S3 upload after interpretation; no local adapter, retrieval ownership, durable object metadata or compensating cleanup. |
| Tutor/voice | `backend/services.py`, `src/components/Tutor.tsx` | Real optional Bedrock/ElevenLabs requests and labeled curated/browser-speech modes. No structured scene actions, language contract or adaptive learner state. |
| Graphics | `scripts/blender/generate_neuron.py`, `src/components/lab/AnatomicalNeuron.tsx`, `neuronGeometry.ts` | Real authored neuron GLB with image PBR maps; continuous arc-coordinate activity shader and probes. This is curated anatomy, not arbitrary-image reconstruction. |
| Browser state | `src/store.ts`, `src/labState.ts` | Browser-only notebook/actions and indicator presence. No shared student database, identity or learning-progress service. |
| Compatibility | `shared/backend-contract.json`, `src/backend.ts`, `src/hooks.ts` | Schema 2 / model lab-v2; explicit incompatibility and offline selection. Preserve this fix. |
| Deployment | root/backend Dockerfiles, `scripts/dev.mjs`, `.env.example` | Local frontend/API startup, same-origin production build and optional cloud environment. No Compose database, migrations or durable worker. |

## Weaknesses to address

1. All new jobs would disappear on process restart without persisted workflow/leases. Scientific trajectory cache is deliberately process-local, not a job store.
2. A configurable provider flag is not proof that AWS access works. Existing health is configuration information, not database/model/S3 readiness.
3. No database, migrations, upload ownership or authenticated private retrieval exists. Random UUIDs alone are not authorization.
4. No body-wide ingress cap, paid-inference rate strategy or tenant quotas. Multipart spooling and image decoding need bounded handling. Public deployment needs gateway-level request/concurrency/cost controls and real accounts.
5. Image understanding returns names, confidence and a supported experiment but lacks region evidence, relations, explicit inferred components and saved execution outputs. Model confidence is not calibrated scientific certainty.
6. Generic provider errors have safe messages, but there is no durable retry classification, bounded job attempt budget or restart recovery.
7. SceneSpec, SimulationSpec and ExperimentPack contracts are missing. The existing upload-to-library mapping is not a general scene-planning agent.
8. The browser solver is explicitly selectable, but an offline pack installer, service-worker caching, integrity verification, translations and offline audio are not implemented.
9. Tutor responses are plain text; English/Hindi/Kannada spatial tutoring and language-specific TTS capability checks are absent. Browser speech availability depends on installed voices and does not guarantee offline multilingual audio.

## Verification baseline and limits

Before foundation changes: 58 backend tests and 32 frontend tests passed; the three new neuron browser tests and both asset checks passed. A production frontend build succeeded. The full 25-flow browser suite was started but its final result was not available after a tool-runtime replacement; do not count it as passed until rerun. Unit cloud clients use explicit mocks; no live AWS success is established.

Blender 5.3.0 exported the current neuron. `public/models/neuron.glb` is 6,713,004 bytes; asset inspection found 26 named mesh nodes, 107,530 triangles and 12 embedded textures. Graphical fidelity remains an educational illustration, with enlarged myelin/gaps, dimensionless activity and static illustrative synaptic structures.

Docker CLI and AWS CLI v2 are installed. Docker's engine was unavailable during inspection, so no PostgreSQL/Compose deployment success is claimed. SQLAlchemy 2.0.36, Alembic 1.14.0 and pypdfium2 5.13.0 are available in the Python environment; the PostgreSQL driver still needs installation/pinning.

## Phase 1 exclusions

This audit does not recommend replacing the scientific engines, existing lab routes, frontend framework or state management. It does not justify Redis, LangGraph, Kubernetes, a new authentication provider or AWS resource creation. These would add dependencies without resolving the immediate durable-upload/orchestration foundation.
