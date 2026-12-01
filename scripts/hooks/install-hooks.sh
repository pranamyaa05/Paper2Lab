#!/usr/bin/env sh
set -e
REPO_ROOT="$(git rev-parse --show-toplevel)"
cp "$REPO_ROOT/scripts/hooks/prepare-commit-msg" "$REPO_ROOT/.git/hooks/prepare-commit-msg"
chmod +x "$REPO_ROOT/.git/hooks/prepare-commit-msg" "$REPO_ROOT/scripts/hooks/classify_commit.py"
echo "Installed wHACKiest prepare-commit-msg hook -> $REPO_ROOT/.git/hooks/prepare-commit-msg"
