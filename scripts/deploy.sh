#!/bin/sh
# Deploy Paper2Lab with Docker Compose and check that it came up.
#   scripts/deploy.sh             build and start the new revision (remembers the previous one)
#   scripts/deploy.sh --rollback  go back to the previous revision
set -e
cd "$(dirname "$0")/.."
mkdir -p .deploy
HEALTH_URL="${P2L_HEALTH_URL:-http://localhost:8080/api/v1/health}"

if [ "$1" = "--rollback" ]; then
  [ -f .deploy/previous_rev ] || { echo "nothing to roll back to"; exit 1; }
  PREV="$(cat .deploy/previous_rev)"
  echo "rolling back to $PREV"
  git checkout --quiet "$PREV"
else
  git rev-parse HEAD > .deploy/current_rev.new
  [ -f .deploy/current_rev ] && cp .deploy/current_rev .deploy/previous_rev
  mv .deploy/current_rev.new .deploy/current_rev
fi

docker compose up -d --build

echo "waiting for $HEALTH_URL"
for i in 1 2 3 4 5 6 7 8 9 10 11 12; do
  if curl -fs "$HEALTH_URL" >/dev/null; then echo "healthy"; exit 0; fi
  sleep 5
done
echo "did not become healthy" >&2
exit 1
