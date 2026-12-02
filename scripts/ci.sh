#!/bin/sh
# CI for Paper2Lab: backend tests, typecheck, frontend tests and a production build. Exits non-zero on the first failure.
# Run from anywhere: it moves to the repository root. The n8n pipeline calls this over SSH.
set -e
cd "$(dirname "$0")/.."

echo "== backend tests"
if [ -x backend/.venv/bin/pytest ]; then PYTEST=backend/.venv/bin/pytest; else PYTEST="python3 -m pytest"; fi
$PYTEST -q backend

echo "== frontend typecheck, tests, build"
npm ci --no-audit --no-fund
npx tsc --noEmit -p .
npx vitest run
npx vite build

echo "CI passed"
