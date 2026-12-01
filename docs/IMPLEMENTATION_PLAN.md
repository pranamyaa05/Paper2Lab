# Implementation plan

## Phase 1: backend foundation (current authorized milestone)

1. Preserve existing `/api` routes and all scientific equations. Add isolated `/api/v1` modules with strict contracts; no frontend changes are required.
2. Add SQLAlchemy 2.x entities and Alembic initial migration for uploads, jobs, analyses, scenes, simulations, future packs, tutor sessions, learning progress and execution logs. PostgreSQL is the Compose target; SQLite provides isolated tests/optional local development. Do not claim PostgreSQL tested while Docker is unavailable.
3. Implement private local/S3 object adapters, secure keys, cleanup on failed creation, PNG/JPEG/PDF content verification, byte/pixel/page limits and bounded first-page PDF previews.
4. Create queued jobs with capability authorization and explicit status/error/retry APIs. Add ingress/rate limits suitable for the local single-process milestone; document production gateway/authentication work.
5. Introduce an understanding-provider interface with an actual Bedrock implementation. No model ID is guessed; absent model/capability configuration produces `needs_configuration`. Tests inject an explicitly mocked provider.
6. Implement a durable worker and Python orchestrator: understand → validate approved model/parameters → construct approved SceneSpec → construct SimulationSpec → run the real model and invariants → `planned`. Persist stage outputs and classify provider/validation failures, bounded retries and expired leases.
7. Supply Docker Compose (PostgreSQL, API, worker), Windows local setup, environment examples and API usage. Readiness must distinguish migrated database availability from mere process liveness.
8. Test upload limits/signatures/dimensions/PDF handling, ownership, schemas/evidence, supported/unsupported model selection, real scientific checks, scene and simulation plans, provider failures/retries, durable recovery, migrations and an end-to-end sample diagram with mocked cloud interpretation. Rerun existing regressions.

Acceptance: a real image/PDF is privately stored, survives process restarts, receives a tracked job, and produces validated persisted plans using a real numerical model when a provider is configured or injected in a test. Failure/unconfigured states are observable. This is not full offline-pack or multilingual-tutor completion.

## Phase 2: verified AI and student interaction

- User chooses a region and image-capable Bedrock model/profile. Verify access with a deliberate live sample; document latency/cost and model limitations. Do not request secret keys in chat.
- Add grounded multilingual tutor output for en/hi/kn with validated scene actions and allowed parameter suggestions. Implement provider capability checks for ElevenLabs/optional Polly. Add language-specific evaluation rather than fake translated templates.
- Introduce school/student identity, ownership, retention/deletion, educator review and distributed/gateway quotas before public paid inference.
- Frontend adapters consume v1 SceneSpec/SimulationSpec while preserving the curated lab renderer and scientific controls.

## Phase 3: offline packs and arbitrary diagrams

- Generate and verify versioned packs with hashes, size budgets, approved assets, content, translations, questions and optional verified-language audio. Add schema/integrity tests and never package credentials or capability tokens.
- Add browser pack download/import, service worker, offline engine compatibility, storage quota handling and learning-progress sync.
- Implement a bounded segmentation/depth-based 2.5D fallback for unsupported images. Label it as diagram visualization, not realistic anatomical reconstruction.

## Phase 4: adaptive learning and evaluation

Persist evidence-based learning progress; implement adaptive questions, accessibility and low-bandwidth measurements; evaluate scientific correctness and tutor actions on representative diagrams. Introduce orchestration infrastructure only if measured branching/review/scale needs justify it.

## Decisions requiring the user

- Start Docker Desktop (or supply an existing local PostgreSQL URL) for PostgreSQL integration checks.
- Select an accessible Bedrock region and image-capable model/profile before live calls. Choose S3 bucket only before testing cloud storage; local storage does not need AWS.
- Confirm production identity, retention and learner privacy requirements before public deployment. No production resources are created by Phase 1.
