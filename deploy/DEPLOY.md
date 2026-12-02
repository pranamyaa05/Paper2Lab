# Deploying Paper2Lab

Everything here was written for a first real deployment. **Not yet run end to end**: Docker was not running when it was written, and no cloud accounts were used. Follow "Verify" after each step.

## Pick a deployment

| Option | Cost | Offline for students | Good for |
|---|---|---|---|
| **A. One server with Docker Compose** (`docker-compose.yml`): web, API and MinIO (S3) | a small VM, or a free-tier VM | PWA + shared labs cached in each phone | The hackathon demo and one school |
| **B. Classroom edge box**: the same compose file on a teacher laptop / Raspberry Pi, over school Wi-Fi | no internet needed after the first build | Whole class works with **zero internet** (PWA + local MinIO) | Rural schools without reliable internet |
| **C. Cloud**: frontend on Cloudflare Pages / Netlify / Vercel, API on Render / Railway / Fly, shared labs in **AWS S3** | free tiers, then pay-as-you-go | Same PWA, shared labs from S3 when online | Many schools sharing one library |

HTTPS is required for installing the PWA and for the service worker (a deployed host or a tunnel gives that; plain `http://192.168...` does not).

## Run it (option A or B)

```bash
cp .env.example .env        # add GEMINI_API_KEY, ELEVENLABS_API_KEY, HF_TOKEN. This file is git-ignored.
docker compose up -d --build
```

Open `http://localhost:8080`. Verify: `curl localhost:8080/api/v1/health` returns `{"status":"ok"}`, and MinIO's console is on `:9001`.

The API image has no Blender, so Blender passes and the TRELLIS route are off there (`BLENDER_POSTPROCESS=0`, `AUTO_TRELLIS=0`). Biology still uses verified NIH models, the shared cache and the CAD builder. To use TRELLIS on a server, install Blender 5.3 on it and set both to `1`.

## S3 (shared labs across users)

Every lab the server generates is saved so the next student with the same or a similar diagram needs **no Gemini call**. Only a hash of the photo is stored, never the photo (set `SHARED_STORE_THUMBNAILS=1` to keep a thumbnail). With no bucket configured it uses a local folder (`.cache/shared_s3_repo`).

**AWS S3:** create a private bucket, an IAM user with only this policy (replace the bucket name), and put the keys in `.env`:

```json
{ "Version": "2012-10-17", "Statement": [
  { "Effect": "Allow", "Action": ["s3:ListBucket"], "Resource": "arn:aws:s3:::paper2lab-shared-labs" },
  { "Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject"], "Resource": "arn:aws:s3:::paper2lab-shared-labs/paper2lab/shared-labs/*" } ] }
```

`.env`: `AWS_S3_BUCKET`, `AWS_REGION` (e.g. `ap-south-1`), `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`. Leave `AWS_S3_ENDPOINT_URL` empty for AWS. Never commit these keys.

**Check it works:** `python3 scripts/check_s3.py` writes, reads, lists and deletes one test object and prints which step failed.

## Offline

* **App shell:** the service worker (`public/sw.js`) caches the app, so it opens with a weak or no connection.
* **Other students' labs:** while online the app quietly fetches the latest shared labs and the ready-made circuit labs. The service worker keeps them, so they open offline later (the last copy is shown if the network drops).
* **Your own attempts:** stay in the browser (IndexedDB, "Saved in this browser") and play back offline.
* **Voice clips and analysed diagrams** are cached on the device after first use.
* **Zero-internet classroom:** run option B. Students join the teacher's Wi-Fi and open the box's address; there is no internet dependency except the AI for brand-new diagrams.
* **Limits:** a new diagram that nobody has uploaded before needs the internet (Gemini). Install and the service worker need HTTPS.

## CI/CD with n8n

`deploy/n8n/paper2lab-ci-cd.json` is an importable workflow:

1. A **GitHub push webhook** triggers it. Only pushes to `main` continue.
2. It **SSHes to the deploy host**, pulls `main` and runs `scripts/ci.sh` (backend tests, typecheck, frontend tests, build).
3. If CI passes, it runs `scripts/deploy.sh` (`docker compose up -d --build`, then waits for `/api/v1/health`).
4. If the new version is not healthy it runs `scripts/deploy.sh --rollback`.
5. It posts the result (deployed, rolled back or CI failed) to a chat webhook.
6. A second branch checks the site every 10 minutes and alerts if it is down.

Set up:

1. Run n8n (`npx n8n` or the `n8nio/n8n` image) and import the JSON file (Workflows, Import from file).
2. In the three SSH nodes, choose an **SSH credential** for the deploy host. The repository must be at `~/paper2lab/Paper2Lab` there (edit the `cwd` if not).
3. Set n8n environment variables `NOTIFY_WEBHOOK_URL` (a Discord or Slack incoming-webhook URL) and optionally `P2L_HEALTH_URL`. If your n8n blocks environment access in expressions, paste the URLs into the nodes instead.
4. In the GitHub repository: Settings, Webhooks, add `https://<your-n8n>/webhook/paper2lab-deploy`, content type `application/json`, "Just the push event". Activate the workflow.

## Verify checklist

- [ ] `docker compose up -d --build` finishes and `/api/v1/health` is ok
- [ ] `python3 scripts/check_s3.py` prints "S3 is ready for shared labs."
- [ ] Upload a diagram, then upload it again: the second run says it was reused (no Gemini call)
- [ ] Open the site over HTTPS, load a few labs, go offline in the browser tools: shared and circuit labs still open
- [ ] Push a commit to `main`: the n8n run goes green and the site updates
