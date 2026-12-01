# Paper2Lab deployment preparation

Prepared configuration only: no AWS resources, paid provider calls, deployment, push or merge was performed. The verified runtime is local Windows / Python 3.11 / Node 24. Docker CLI 29.7.2 is installed, but its Docker Desktop Linux engine pipe is absent. The container files have not been built or run here.

## Run the verified local setup

```powershell
npm ci
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
npm run lab
```

Open **http://127.0.0.1:5173**. The launcher owns Vite 5173 and FastAPI 8000, checks health versions and refuses occupied ports. Stop an existing launcher in its own terminal with Ctrl+C before starting another one. Do not terminate an unidentified port owner. Secrets stay in the root `.env`; copy `.env.example` only when setting up a new environment.

The scientific library is at `/#/sources`; spring and pulley labs are at `/#/spring_mass` and `/#/atwood_pulley`. Source assets and reviewed samples require no AI key. New recognition requires an explicitly enabled free-project Gemini configuration. Its billing status is an operator confirmation, not something the SDK verifies. No automatic AI retry or paid fallback is enabled.

For the complete offline app shell, use a production build:

```powershell
npm run build
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Then open **http://127.0.0.1:8000**, open an experiment and download its offline pack while online. Import the `.paper2lab` file in My Experiments. Production uses a service worker; Vite development does not install the production cache. Packs contain assets, attribution, ExperimentSpec and solver references; browser solver code is bundled in the app shell. No optional audio is included. A fresh device must first install the app shell online.

## Single host preparation

The root `Dockerfile` builds the frontend and serves it with FastAPI. `backend/Dockerfile` is API-only. Both run as an unprivileged user, include source metadata and scientific assets, expose health and run one worker. `deploy/compose.yaml` limits CPU, memory and process count, drops capabilities, binds the API to localhost and persists `/app/.local` in a named volume. Configuration is read from a private `deploy/.env.production`, copied from the secret-free example.

The default image does **not** include Blender. Bundled source anatomy, molecular retrieval and existing apparatus work without runtime Blender. Additional approved exports require a separately prepared compatible host / worker image. The current worker is a bounded subprocess, not a distributed queue: at most one local Blender process, two threads by default (maximum four), 120-second timeout, and six queued diagram jobs by default. No model-generated Python is executed.

After separate deployment approval and host review, the prepared commands are:

```sh
cp deploy/.env.production.example deploy/.env.production
# Edit privately: allowed HTTPS frontend origins, persistent paths and optional providers.
docker compose -f deploy/compose.yaml config --quiet
docker compose -f deploy/compose.yaml up --build -d
```

Put a TLS reverse proxy in front of localhost:8000; `deploy/Caddyfile.example` is a domain placeholder. Review its domain, upload limit and timeouts first. Allow only the intended HTTPS frontend in `ALLOWED_ORIGINS` (comma-separated); avoid wildcards. `/api/health` reports schema, model, registry and ExperimentSpec versions plus the actual database/storage backend. API errors are JSON; credentials and uploaded image bytes are not logged.

**Persistence:** active experiment and registry databases are SQLite WAL files below `DIAGRAM_LAB_DATA_DIR`, with private originals and content-addressed assets. Existing `backend/foundation` PostgreSQL scaffolding is not wired to these routes; setting a PostgreSQL URL does not migrate them. This preparation supports a single API process on one persistent host. Snapshot / back up the entire persistent data directory using consistent SQLite backups, test restore and preserve access tokens privately. Do not run multiple replicas sharing local SQLite files or claim horizontal scaling.

## Static frontend and HTTPS API

The frontend uses relative `/api` URLs. For Vercel plus a separately hosted API, generate reviewable rewrites:

```sh
node scripts/configure-hosting.mjs https://YOUR-API-DOMAIN
```

This only writes `vercel.json`; it does not publish. The build command is `npm run build`, output `dist`. Forward `/api/*` to the HTTPS backend and serve `/models/*` and `/scientific/*` from the static build. The service worker must have `Cache-Control: no-cache`. Source GLBs are verified against source hashes; generated GLBs use immutable content-hash URLs. Never expose `.env`, `.local`, original uploads or private database files as static files.

## Optional S3-compatible asset storage

Default storage is local. The adapter makes no S3 calls unless both `ASSET_STORAGE=s3` and `AWS_ASSET_STORAGE_ENABLED=true` are set and an **existing** bucket is configured. It does not create buckets, set public ACLs or provision resources. Use an instance role with the prefix-scoped GetObject/PutObject policy example in `deploy/s3-existing-bucket-policy.example.json`; replace the bucket placeholder. Do not embed access keys in images or frontend variables.

Set `ASSET_S3_BUCKET`, `ASSET_S3_PREFIX` and `AWS_REGION`; `ASSET_S3_ENDPOINT` is optional for an S3-compatible HTTPS service (HTTP only for localhost testing). Uploads use server-side AES256 encryption and managed transfer with one worker. Reads have bounded size and timeout, close streaming bodies, check SHA-256 and reuse local cache. Public downloads remain proxied by the application. Originals and databases remain on the persistent volume: S3 is **asset blob storage**, not a database or full backup system. Failed S3 operations fail visibly rather than silently creating a substitute model. Only fake-client unit tests were run; live S3 interoperability remains unverified.

Keep the bucket private with Block Public Access and least-privilege roles. Use TLS, encrypted host volumes and backups. Review retention and access policies for uploaded images. Plan request/latency/error logs, disk/queue monitoring and alerts; CloudWatch / CloudTrail setup is not included. See [S3 security practices](https://docs.aws.amazon.com/AmazonS3/latest/userguide/security-best-practices.html) and [monitoring options](https://docs.aws.amazon.com/AmazonS3/latest/userguide/monitoring-overview.html).

EC2/Lightsail, S3 storage, requests, network egress, TLS hosting choices and monitoring can incur charges. Promotional credits do not guarantee coverage; review [S3 pricing](https://aws.amazon.com/s3/pricing/) and the selected compute plan before approval. No cost estimates or free-hosting guarantee is made.

Before public multi-user use, add production identity/authorization, persistent cross-instance rate limits, a managed task queue and a migrated production database. Current capability tokens protect experiment records and there are local ingress/rate limits, but this is not a completed institutional SaaS security/deployment setup.
