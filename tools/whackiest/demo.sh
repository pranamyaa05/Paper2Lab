#!/bin/sh
# One-command demo for the judges. Builds a throwaway repo and stages the change for each scene.
#   tools/whackiest/demo.sh setup     fresh demo repo with the hooks installed (then: cd /tmp/whack-demo)
#   tools/whackiest/demo.sh single    stage one clean change      -> then run: git commit
#   tools/whackiest/demo.sh mixed     stage a README + feature + test together -> then run: git commit
#   tools/whackiest/demo.sh bad       stage a tweak               -> then run: git commit -m "did stuff"
#   tools/whackiest/demo.sh readme    print a project-specific README for the demo repo
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
D="${WHACK_DEMO_DIR:-/tmp/whack-demo}"
GIT="git -c user.name=Demo -c user.email=demo@example.com"

setup() {
  rm -rf "$D" && mkdir -p "$D/src" "$D/tests" && cd "$D" && git init -q
  printf '# Crop Doctor\n\nDiagnose crop disease from a leaf photo.\n' > README.md
  printf '# Problem\n\nSmall farmers cannot tell which disease is hurting their crop. Crop Doctor classifies a leaf photo and suggests treatment.\n' > PROBLEM_STATEMENT.md
  printf 'torch\nscikit-learn\nnumpy\nfastapi\n' > requirements.txt
  printf '"""Train the leaf disease classifier"""\nimport torch\n\ndef train(epochs=3):\n    return epochs\n' > src/train.py
  $GIT add -A && $GIT commit -q --no-verify -m "whack: start crop doctor"
  sh "$HERE/install.sh" >/dev/null
  echo "Demo repo ready. Now:  cd $D"
}

single() {
  cd "$D"
  printf 'from src.train import train\n\ndef test_train_runs():\n    assert train() == 3\n' > tests/test_train.py
  git add -A && echo "Staged a new test. Now run: git commit"
}

mixed() {
  cd "$D"
  printf '\n## How it works\n\nUpload a leaf photo and get a diagnosis.\n' >> README.md
  printf 'export function GoogleLogin() {\n  return null;\n}\n' > src/Login.tsx
  printf 'def test_login():\n    assert True\n' > tests/test_login.py
  git add -A && echo "Staged a README edit, a new feature and a test. Now run: git commit"
}

bad() {
  cd "$D"
  printf 'def predict(img):\n    if img is None:\n        return "unknown"  # fix crash on empty photo\n    return "blight"\n' >> src/train.py
  git add -A && echo 'Staged a small fix. Now run: git commit -m "did stuff"'
}

readme() { python3 "$HERE/readme_gen.py" --root "$D" --dry-run 2>&1; }

case "$1" in
  setup) setup ;;
  single) single ;;
  mixed) mixed ;;
  bad) bad ;;
  readme) readme ;;
  *) sed -n 2,8p "$0" ;;
esac
