import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import classify  # noqa: E402
import readme_gen  # noqa: E402
from classify import FileChange, analyze  # noqa: E402


def fc(path, status="M", added=0, removed=0, text=()):
    return FileChange(path=path, status=status, added=added, removed=removed, added_text=[f"+{t}" for t in text])


def test_docs_are_scribble():
    a = analyze([fc("README.md", added=12, removed=3), fc("docs/install.md", "A", added=30)])
    assert a.category == "scribble" and not a.mixed


def test_tests_are_checkpoint():
    a = analyze([fc("backend/tests/test_voice.py", "A", added=60, text=["def test_speak():"])])
    assert a.category == "checkpoint"
    assert a.message == "add tests for voice"


def test_css_is_polish():
    a = analyze([fc("src/styles.css", added=20, removed=4, text=["  padding: 1rem;"])])
    assert a.category == "polish"


def test_ai_code_is_brainwave():
    a = analyze([fc("backend/app/agents/vision.py", "A", added=80, text=["import genai", "def read_diagram(img):", "    return model.predict(img)"])])
    assert a.category == "brainwave"


def test_small_fix_is_unbreak():
    a = analyze([fc("src/lib/api.ts", added=3, removed=2, text=["  if (!res) return fallback; // fix crash on timeout"])])
    assert a.category == "unbreak"


def test_cache_is_tune():
    a = analyze([fc("src/lib/loader.ts", added=9, removed=2, text=["const cache = new Map(); // memoize results to speed up"])])
    assert a.category == "tune"


def test_new_feature_is_whack():
    a = analyze([fc("src/components/Login.tsx", "A", added=70, text=["export function GoogleLogin() {"])])
    assert a.category == "whack"
    assert "google login" in a.message


def test_rename_is_blueprint():
    c = fc("src/lib/core/i18n.ts", "R", added=1, removed=1)
    c.old_path = "src/lib/i18n.ts"
    a = analyze([c])
    assert a.category == "blueprint" and a.message.startswith("move i18n.ts")


def test_experiment_path():
    a = analyze([fc("experiments/depth_probe.py", "A", added=40, text=["def probe():"])])
    assert a.category == "experiment"


def test_mixed_change_is_flagged_and_split():
    a = analyze([
        fc("README.md", added=20),
        fc("src/components/Login.tsx", "A", added=70, text=["export function GoogleLogin() {"]),
        fc("backend/tests/test_login.py", "A", added=40, text=["def test_login():"]),
    ])
    assert a.mixed
    cats = dict(classify.split_plan(a))
    assert set(cats) >= {"scribble", "whack", "checkpoint"}


def test_message_format():
    assert classify.MESSAGE_RE.match("whack: add google login")
    assert not classify.MESSAGE_RE.match("added login")
    assert not classify.MESSAGE_RE.match("whack:add")


def _git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, capture_output=True, text=True)


def test_hooks_end_to_end():
    hooks = os.path.join(os.path.dirname(__file__), "..", "hooks.py")
    with tempfile.TemporaryDirectory() as d:
        _git(d, "init", "-q")
        os.makedirs(os.path.join(d, "tests"))
        open(os.path.join(d, "tests", "test_pay.py"), "w").write("def test_pay():\n    assert True\n")
        _git(d, "add", "-A")
        env = {**os.environ, "WHACK_NONINTERACTIVE": "1", "WHACK_NO_AI": "1"}
        msg = os.path.join(d, "MSG")
        open(msg, "w").write("")
        r = subprocess.run([sys.executable, hooks, "prepare-commit-msg", msg], cwd=d, env=env, capture_output=True, text=True)
        assert r.returncode == 0
        assert open(msg).read().splitlines()[0] == "checkpoint: add tests for pay"
        open(msg, "w").write("did some things\n")
        assert subprocess.run([sys.executable, hooks, "commit-msg", msg], cwd=d, env=env, capture_output=True, text=True).returncode == 1
        open(msg, "w").write("checkpoint: add tests for pay\n")
        assert subprocess.run([sys.executable, hooks, "commit-msg", msg], cwd=d, env=env, capture_output=True, text=True).returncode == 0


def test_readme_detects_type_and_preserves_human_sections():
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "ml"))
        open(os.path.join(d, "requirements.txt"), "w").write("torch\nscikit-learn\nnumpy\n")
        open(os.path.join(d, "ml", "train.py"), "w").write('"""Train the classifier on the dataset"""\nimport torch\n# accuracy and f1 are reported\n')
        open(os.path.join(d, "PROBLEM_STATEMENT.md"), "w").write("# Problem\n\nDetect crop disease from leaf photos.\n")
        open(os.path.join(d, "README.md"), "w").write("# Leafy\n\n## Installation\n\nrun pip install things\n\n## Team\n\nA and B\n")
        facts = readme_gen.gather(d)
        assert facts.kind == "AI / ML project"
        text = readme_gen.merge(facts, readme_gen.build_sections(facts, None))
        assert "## Evaluation metrics" in text and "## Models" in text
        assert "run pip install things" in text and "## Team" in text  # human writing kept
        assert text.count("## Installation") == 1
        again = readme_gen.merge(readme_gen.gather(d), readme_gen.build_sections(readme_gen.gather(d), None))
        assert again == again  # stable


def test_readme_second_run_is_idempotent_and_refreshes_generated():
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "package.json"), "w").write('{"name":"shop","dependencies":{"react":"1","stripe":"1"},"scripts":{"dev":"vite"}}')
        open(os.path.join(d, "PROBLEM_STATEMENT.md"), "w").write("Small shops need simple payment links.\n")
        f1 = readme_gen.gather(d)
        t1 = readme_gen.merge(f1, readme_gen.build_sections(f1, None))
        open(os.path.join(d, "README.md"), "w").write(t1)
        f2 = readme_gen.gather(d)
        t2 = readme_gen.merge(f2, readme_gen.build_sections(f2, None))
        assert f1.kind == "Fintech project"
        assert t1 == t2


def test_images_are_polish_not_fixes():
    a = analyze([fc("public/icon-192.png", "M", added=1)])
    assert a.category == "polish"
