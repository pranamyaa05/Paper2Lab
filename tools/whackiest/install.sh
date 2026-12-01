#!/bin/sh
# Install the wHACKiest hooks into a git repository.
#   tools/whackiest/install.sh            install into the current repo
#   tools/whackiest/install.sh --remove   remove them again
set -e
ROOT="$(git rev-parse --show-toplevel)"
HOOKS="$(git rev-parse --git-path hooks)"
HERE="$(cd "$(dirname "$0")" && pwd)"
case "$HERE" in
  "$ROOT"/*) SCRIPT='"$(git rev-parse --show-toplevel)/'"${HERE#"$ROOT"/}"'/hooks.py"' ;;  # tool lives inside the repo
  *) SCRIPT="\"$HERE/hooks.py\"" ;;                                                   # tool lives elsewhere
esac
mkdir -p "$HOOKS"

for stage in pre-commit prepare-commit-msg commit-msg; do
  target="$HOOKS/$stage"
  if [ "$1" = "--remove" ]; then
    if grep -q "wHACKiest" "$target" 2>/dev/null; then rm "$target" && echo "removed $stage"; fi
    continue
  fi
  if [ -f "$target" ] && ! grep -q "wHACKiest" "$target"; then
    echo "skipped $stage: another hook is already there ($target)"
    continue
  fi
  cat > "$target" <<EOF
#!/bin/sh
# wHACKiest commit hook ($stage)
exec python3 $SCRIPT $stage "\$@"
EOF
  chmod +x "$target"
  echo "installed $stage"
done
[ "$1" = "--remove" ] || echo "Done. Try: git add <files> && git commit"
