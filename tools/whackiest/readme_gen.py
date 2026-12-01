#!/usr/bin/env python3
"""Generate or update a project-specific README.

  python readme_gen.py [--root .] [--out README.md] [--dry-run] [--problem PROBLEM_STATEMENT.md]

1. Reads the repository (manifests, folders, docstrings, routes, env vars) and the problem statement.
2. Decides the project type (AI/ML, fintech, web app, developer tool, ...) and picks the sections that fit it.
3. Writes only facts it found. With GEMINI_API_KEY set, Gemini also writes the overview and feature list from those facts.
4. Never clobbers human writing: sections it generated carry a marker and are refreshed next time; sections a person wrote
   (no marker) are kept exactly as they are.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field

MARK = "<!-- whackiest:generated -->"
SKIP_DIRS = {".git", "node_modules", "dist", "build", ".venv", "venv", "__pycache__", ".next", ".idea", ".vscode", "coverage", ".pytest_cache", "archive", "artifacts", "export", ".cache"}
PROBLEM_FILES = ["PROBLEM_STATEMENT.md", "problem_statement.md", "PROBLEM.md", "docs/problem_statement.md", "docs/PROBLEM_STATEMENT.md", ".github/PROBLEM_STATEMENT.md"]

TECH = {  # dependency name -> (label, kind)
    "react": ("React", "frontend"), "vue": ("Vue", "frontend"), "svelte": ("Svelte", "frontend"), "next": ("Next.js", "frontend"),
    "vite": ("Vite", "tooling"), "tailwindcss": ("Tailwind CSS", "frontend"), "typescript": ("TypeScript", "language"),
    "three": ("three.js", "3d"), "@react-three/fiber": ("React Three Fiber", "3d"), "@react-three/drei": ("drei", "3d"),
    "express": ("Express", "backend"), "fastapi": ("FastAPI", "backend"), "flask": ("Flask", "backend"), "django": ("Django", "backend"),
    "uvicorn": ("Uvicorn", "backend"), "pydantic": ("Pydantic", "backend"), "zod": ("Zod", "backend"),
    "torch": ("PyTorch", "ml"), "tensorflow": ("TensorFlow", "ml"), "scikit-learn": ("scikit-learn", "ml"), "sklearn": ("scikit-learn", "ml"),
    "transformers": ("Hugging Face Transformers", "ml"), "google-genai": ("Google Gemini", "ml"), "google-generativeai": ("Google Gemini", "ml"),
    "openai": ("OpenAI API", "ml"), "anthropic": ("Anthropic API", "ml"), "opencv-python": ("OpenCV", "ml"), "opencv-python-headless": ("OpenCV", "ml"),
    "numpy": ("NumPy", "data"), "pandas": ("pandas", "data"), "trimesh": ("trimesh", "3d"), "manifold3d": ("Manifold3D", "3d"),
    "elevenlabs": ("ElevenLabs", "ml"), "vitest": ("Vitest", "testing"), "pytest": ("pytest", "testing"), "jest": ("Jest", "testing"),
    "stripe": ("Stripe", "payments"), "razorpay": ("Razorpay", "payments"), "plaid": ("Plaid", "payments"), "web3": ("web3", "blockchain"),
    "click": ("Click", "cli"), "typer": ("Typer", "cli"), "commander": ("Commander", "cli"), "yargs": ("yargs", "cli"),
    "react-native": ("React Native", "mobile"), "expo": ("Expo", "mobile"), "flutter": ("Flutter", "mobile"),
    "sqlalchemy": ("SQLAlchemy", "database"), "prisma": ("Prisma", "database"), "mongoose": ("MongoDB", "database"), "psycopg2": ("PostgreSQL", "database"),
}

TYPE_HINTS = {
    "AI / ML project": ["torch", "tensorflow", "scikit", "sklearn", "transformers", "gemini", "genai", "openai", "anthropic", "embedding", "inference", "neural", "classifier", "dataset", "train", "model", "llm", "prompt", "vision"],
    "Fintech project": ["payment", "transaction", "ledger", "wallet", "upi", "invoice", "loan", "bank", "stripe", "razorpay", "plaid", "kyc", "fraud", "portfolio", "credit", "emi", "budget"],
    "Developer tool": ["cli", "argparse", "click", "typer", "commander", "yargs", "plugin", "hook", "github action", "lint", "formatter", "sdk", "bin", "command"],
    "Web application": ["react", "vue", "svelte", "next", "express", "fastapi", "flask", "django", "frontend", "route", "endpoint", "html", "css", "component", "page"],
    "Mobile app": ["react-native", "expo", "flutter", "android", "ios", "swiftui", "kotlin"],
}

SYNONYMS = {
    "installation": "setup", "install": "setup", "getting started": "setup", "quick start": "setup", "quickstart": "setup", "setup": "setup",
    "features": "features", "key features": "features", "usage": "usage", "how to use": "usage", "architecture": "architecture",
    "tech stack": "tech", "technologies": "tech", "built with": "tech", "project structure": "structure", "folder structure": "structure",
    "configuration": "config", "environment variables": "config", "testing": "testing", "tests": "testing", "license": "license",
    "run it": "setup", "run locally": "setup", "project layout": "structure", "layout": "structure",
    "overview": "overview", "about": "overview", "problem": "problem", "problem statement": "problem",
}


@dataclass
class Facts:
    name: str
    root: str
    problem: str = ""
    existing: str = ""
    tech: dict[str, list[str]] = field(default_factory=dict)
    deps: set[str] = field(default_factory=set)
    scripts: dict[str, str] = field(default_factory=dict)
    py_reqs: list[str] = field(default_factory=list)
    env_vars: list[str] = field(default_factory=list)
    tree: list[tuple[str, str]] = field(default_factory=list)
    modules: list[tuple[str, str]] = field(default_factory=list)
    routes: list[str] = field(default_factory=list)
    test_cmds: list[str] = field(default_factory=list)
    data_dirs: list[str] = field(default_factory=list)
    models: list[str] = field(default_factory=list)
    metrics: list[str] = field(default_factory=list)
    security: list[str] = field(default_factory=list)
    entrypoints: list[str] = field(default_factory=list)
    kind: str = "Software project"
    corpus: str = ""


def _read(path: str, limit: int = 200_000) -> str:
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            return fh.read(limit)
    except OSError:
        return ""


def _walk(root: str, max_files: int = 4000):
    n = 0
    for dp, dn, fn in os.walk(root):
        dn[:] = sorted(d for d in dn if d not in SKIP_DIRS and not d.startswith(".") or d == ".github")
        for f in sorted(fn):
            n += 1
            if n > max_files:
                return
            yield os.path.join(dp, f)


def _first_line_doc(path: str) -> str:
    src = _read(path, 4000)
    m = re.match(r'\s*(?:#!.*\n)?\s*(?:"""|\'\'\')\s*(.+?)(?:\n|""")', src) or re.match(r"\s*(?://|/\*+)\s*([A-Za-z].+?)(?:\*/|\n)", src)
    return m.group(1).strip().rstrip(".") if m else ""


def gather(root: str, problem_file: str | None = None) -> Facts:
    name = os.path.basename(os.path.abspath(root))
    f = Facts(name=name, root=root)
    f.existing = _read(os.path.join(root, "README.md"))
    for cand in ([problem_file] if problem_file else []) + [os.path.join(root, p) for p in PROBLEM_FILES]:
        if cand and os.path.exists(cand):
            f.problem = _read(cand).strip()
            break
    f.problem = f.problem or os.environ.get("WHACK_PROBLEM", "").strip()

    pkg = {}
    try:
        pkg = json.loads(_read(os.path.join(root, "package.json")) or "{}")
    except json.JSONDecodeError:
        pass
    if pkg:
        f.name = pkg.get("name") or f.name
        f.deps |= set(pkg.get("dependencies", {})) | set(pkg.get("devDependencies", {}))
        f.scripts = pkg.get("scripts", {})
        if pkg.get("bin"):
            f.entrypoints += list(pkg["bin"]) if isinstance(pkg["bin"], dict) else [f.name]
    for req in ("requirements.txt", "backend/requirements.txt"):
        for line in _read(os.path.join(root, req)).splitlines():
            m = re.match(r"\s*([A-Za-z0-9_.\-]+)", line)
            if m and not line.strip().startswith("#"):
                f.py_reqs.append(m.group(1).lower())
    pyproj = _read(os.path.join(root, "pyproject.toml"))
    for m in re.finditer(r'^\s*"?([A-Za-z0-9_.\-]+)"?\s*[=>~<]', pyproj, re.M):
        f.py_reqs.append(m.group(1).lower())
    for m in re.finditer(r'^\s*([\w\-]+)\s*=\s*"[\w.:]+:[\w]+"', pyproj, re.M):
        f.entrypoints.append(m.group(1))
    f.deps |= set(f.py_reqs)

    for dep in sorted(f.deps):
        if dep in TECH:
            label, kind = TECH[dep]
            f.tech.setdefault(kind, [])
            if label not in f.tech[kind]:
                f.tech[kind].append(label)

    for line in _read(os.path.join(root, ".env.example")).splitlines():
        m = re.match(r"\s*#?\s*([A-Z][A-Z0-9_]{2,})\s*=", line)
        if m and m.group(1) not in f.env_vars:
            f.env_vars.append(m.group(1))

    for var, (label, kind) in {"GEMINI_API_KEY": ("Google Gemini", "ml"), "OPENAI_API_KEY": ("OpenAI API", "ml"), "ANTHROPIC_API_KEY": ("Anthropic API", "ml"), "ELEVENLABS_API_KEY": ("ElevenLabs", "ml"), "STRIPE_SECRET_KEY": ("Stripe", "payments")}.items():
        if var in f.env_vars:
            f.tech.setdefault(kind, [])
            if label not in f.tech[kind]:
                f.tech[kind].insert(0, label)

    meaning = {
        "src": "application source", "backend": "API server", "frontend": "web client", "app": "application code", "api": "API layer",
        "tests": "automated tests", "test": "automated tests", "docs": "documentation", "public": "static assets", "scripts": "helper scripts",
        "tools": "developer tools", "shared": "data shared between client and server", "data": "datasets", "datasets": "datasets",
        "notebooks": "experiments and notebooks", "models": "model definitions", ".github": "CI workflows", "assets": "images and media",
        "components": "UI components", "lib": "shared libraries", "hooks": "reusable hooks", "labs": "lab definitions",
    }
    for entry in sorted(os.listdir(root)):
        if entry in SKIP_DIRS or (entry.startswith(".") and entry != ".github"):
            continue
        full = os.path.join(root, entry)
        if os.path.isdir(full):
            f.tree.append((entry + "/", meaning.get(entry.lower(), "")))
        elif entry.lower() in {"dockerfile", "docker-compose.yml", "makefile", "package.json", "requirements.txt", "pyproject.toml", "index.html", "vite.config.ts", "action.yml"}:
            f.tree.append((entry, ""))

    corpus_parts: list[str] = [f.problem, " ".join(sorted(f.deps)), f.existing]
    route_re = re.compile(r'@\w+\.(get|post|put|delete|patch)\(\s*["\']([^"\']+)["\']')
    mod_seen: dict[str, str] = {}
    model_re = re.compile(r"\b(gemini[\w.\-]*|gpt-[\w.\-]+|claude-[\w.\-]+|eleven_[\w]+|whisper[\w.\-]*|resnet\d*|yolo[\w]*|bert[\w\-]*|llama[\w.\-]*|scribe[\w_]*)\b", re.I)
    metric_re = re.compile(r"\b(accuracy|precision|recall|f1[- ]score|f1|bleu|rouge|iou|mAP|rmse|mae|perplexity|latency|word error rate|wer)\b", re.I)
    for path in _walk(root):
        rel = os.path.relpath(path, root)
        ext = os.path.splitext(path)[1].lower()
        low = rel.lower()
        if re.search(r"(^|/)(data|datasets?)/", low) or ext in {".csv", ".parquet", ".jsonl"}:
            top = rel.split(os.sep)[0]
            if top not in f.data_dirs and not rel.startswith("node_modules"):
                f.data_dirs.append(top)
        if ext not in {".py", ".ts", ".tsx", ".js", ".jsx", ".md", ".json", ".yml", ".yaml", ".toml", ".ipynb"}:
            continue
        src = _read(path, 60_000)
        if ext in {".py", ".ts", ".tsx", ".js", ".jsx"}:
            corpus_parts.append(src[:6000])
            for m in route_re.finditer(src):
                r = f"{m.group(1).upper()} {m.group(2)}"
                if r not in f.routes:
                    f.routes.append(r)
            for m in model_re.finditer(src):
                v = m.group(1).lower().rstrip(".")
                if v not in f.models and len(v) > 4:
                    f.models.append(v)
            for m in metric_re.finditer(src):
                v = m.group(1).lower()
                if v not in f.metrics:
                    f.metrics.append(v)
            if re.search(r"(^|/)(src|backend|app|lib)/", low) and not re.search(r"test|spec|__init__", low):
                doc = _first_line_doc(path)
                if doc and rel not in mod_seen and len(doc) > 18:
                    mod_seen[rel] = doc
            if re.search(r"jwt|oauth|bcrypt|hashlib|hmac|csrf|cors|rate.?limit|encrypt|helmet|verify_signature", src, re.I):
                for kw, label in (("jwt", "JWT tokens"), ("oauth", "OAuth"), ("bcrypt", "password hashing (bcrypt)"), ("hmac", "HMAC signatures"), ("csrf", "CSRF protection"), ("cors", "CORS rules"), ("rate", "rate limiting"), ("encrypt", "encryption"), ("helmet", "secure HTTP headers")):
                    if re.search(kw, src, re.I) and label not in f.security:
                        f.security.append(label)
    f.modules = list(mod_seen.items())[:10]
    f.corpus = " ".join(corpus_parts).lower()

    if os.path.isdir(os.path.join(root, "tests")) or os.path.isdir(os.path.join(root, "backend", "tests")):
        if os.path.isdir(os.path.join(root, "backend", "tests")) or "pytest" in f.deps:
            f.test_cmds.append("cd backend && pytest" if os.path.isdir(os.path.join(root, "backend", "tests")) else "pytest")
    if "test" in f.scripts:
        f.test_cmds.insert(0, "npm test")

    f.kind = detect_kind(f)
    return f


def detect_kind(f: Facts) -> str:
    scores = {}
    for kind, words in TYPE_HINTS.items():
        s = 0.0
        for w in words:
            c = f.corpus.count(w)
            if c:
                s += min(3.0, 1 + c ** 0.5 * 0.3) * (2 if w in f.deps else 1)
        if kind == "Developer tool":
            s += 3 * len(f.entrypoints) + (4 if os.path.exists(os.path.join(f.root, "action.yml")) else 0)
        if kind == "Web application" and any(k in f.tech for k in ("frontend", "backend")):
            s += 4
        if kind == "AI / ML project" and "ml" in f.tech:
            s += 5 + 4 * len(f.tech["ml"])  # every AI service or library the project is built on counts
        if kind == "Fintech project" and "payments" in f.tech:
            s += 8
        scores[kind] = s
    kind, best = max(scores.items(), key=lambda kv: kv[1])
    return kind if best >= 6 else "Software project"


# ---------------------------------------------------------------- AI polish (optional)
def ai_overview(f: Facts) -> dict | None:
    key = os.environ.get("GEMINI_API_KEY")
    if not key or os.environ.get("WHACK_NO_AI") == "1":
        return None
    facts = {
        "name": f.name, "detected_type": f.kind, "problem_statement": f.problem[:2500], "existing_intro": f.existing[:1500],
        "tech": f.tech, "routes": f.routes[:12], "modules": f.modules, "folders": f.tree,
    }
    prompt = (
        "You write READMEs that explain what a project truly is. Using ONLY these facts, return JSON "
        '{"overview": "2-3 plain sentences on what the project does and who it is for", '
        '"features": ["5-8 concrete user-facing capabilities, each one short sentence"], '
        '"category": "one of: AI / ML project, Fintech project, Web application, Developer tool, Mobile app, Software project"}. '
        "Do not invent features that the facts do not support.\n\n" + json.dumps(facts)
    )
    body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3}}
    model = os.environ.get("WHACK_MODEL", "gemini-2.5-flash-lite")
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", json.dumps(body).encode(), {"content-type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            out = json.loads(json.load(r)["candidates"][0]["content"]["parts"][0]["text"])
        if isinstance(out.get("overview"), str) and isinstance(out.get("features"), list):
            return out
    except (urllib.error.URLError, OSError, KeyError, IndexError, ValueError):
        pass
    return None


# ---------------------------------------------------------------- section builders
def _bullets(items) -> str:
    return "\n".join(f"- {i}" for i in items)


def sec_overview(f: Facts, ai: dict | None) -> str:
    if ai:
        return ai["overview"].strip()
    if f.problem:
        paras = [p.strip() for p in re.split(r"\n\s*\n", re.sub(r"^#.*$", "", f.problem, flags=re.M)) if p.strip()]
        return paras[0] if paras else f.problem[:400]
    intro = [p for p in re.split(r"\n\s*\n", f.existing) if p.strip() and not p.lstrip().startswith(("#", "<", "!", "[", "|", "```"))]
    return intro[0].strip() if intro else f"{f.name} is a {f.kind.lower()}."


def sec_problem(f: Facts) -> str | None:
    if not f.problem:
        return None
    body = re.sub(r"^#.*\n?", "", f.problem, flags=re.M).strip()
    return body[:1800]


def sec_features(f: Facts, ai: dict | None) -> str | None:
    if ai and ai.get("features"):
        return _bullets(str(x).strip() for x in ai["features"][:8])
    if f.modules:
        return _bullets(f"**{os.path.splitext(os.path.basename(p))[0].replace('_', ' ').replace('-', ' ')}**: {d}" for p, d in f.modules[:8])
    return None


def sec_tech(f: Facts) -> str | None:
    if not f.tech:
        return None
    names = {"frontend": "Frontend", "backend": "Backend", "ml": "AI / ML", "3d": "3D", "data": "Data", "language": "Languages", "tooling": "Tooling", "testing": "Testing", "payments": "Payments", "database": "Database", "cli": "CLI", "mobile": "Mobile", "blockchain": "Blockchain"}
    rows = [f"| {names.get(k, k.title())} | {', '.join(v)} |" for k, v in f.tech.items()]
    return "| Area | Technologies |\n| --- | --- |\n" + "\n".join(rows)


def sec_architecture(f: Facts) -> str | None:
    lines = []
    parts = []
    if "frontend" in f.tech:
        parts.append(f"a {', '.join(f.tech['frontend'][:2])} client")
    if "backend" in f.tech:
        parts.append(f"a {', '.join(f.tech['backend'][:2])} API")
    if "ml" in f.tech:
        parts.append(f"{', '.join(f.tech['ml'][:3])} for the intelligence")
    if parts:
        lines.append("The project is built from " + ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1] + ".")
    if f.routes:
        lines.append("\nAPI endpoints:\n\n" + _bullets(f"`{r}`" for r in f.routes[:10]) + (f"\n- … and {len(f.routes) - 10} more" if len(f.routes) > 10 else ""))
    if f.modules:
        lines.append("\nKey modules:\n\n" + _bullets(f"`{p}`: {d}" for p, d in f.modules[:8]))
    return "\n".join(lines) or None


def sec_structure(f: Facts) -> str | None:
    if not f.tree:
        return None
    width = max(len(n) for n, _ in f.tree)
    body = "\n".join(f"{n.ljust(width)}  {d}".rstrip() for n, d in f.tree)
    return f"```\n{body}\n```"


def sec_setup(f: Facts) -> str | None:
    steps = []
    has_py = os.path.isdir(os.path.join(f.root, "backend")) or bool(f.py_reqs)
    if f.scripts or "package.json" in {n for n, _ in f.tree}:
        steps.append("```bash\nnpm install\n```")
    if has_py:
        req = "backend/requirements.txt" if os.path.exists(os.path.join(f.root, "backend/requirements.txt")) else "requirements.txt"
        venv = "backend/.venv" if req.startswith("backend") else ".venv"
        steps.append(f"```bash\npython3 -m venv {venv}\n{venv}/bin/pip install -r {req}\n```")
    if f.env_vars:
        steps.append("Copy `.env.example` to `.env` and fill in the values listed under Configuration.")
    for key in ("dev:all", "dev", "start"):
        if key in f.scripts:
            steps.append(f"Run it:\n\n```bash\nnpm run {key}\n```")
            break
    return "\n\n".join(steps) or None


def sec_scripts(f: Facts) -> str | None:
    if not f.scripts:
        return None
    return "| Command | What it runs |\n| --- | --- |\n" + "\n".join(f"| `npm run {k}` | `{v}` |" for k, v in list(f.scripts.items())[:12])


def sec_config(f: Facts) -> str | None:
    if not f.env_vars:
        return None
    return "Set these in a git-ignored `.env` file:\n\n" + _bullets(f"`{v}`" for v in f.env_vars[:15])


def sec_testing(f: Facts) -> str | None:
    if not f.test_cmds:
        return None
    return "```bash\n" + "\n".join(f.test_cmds) + "\n```"


def sec_models(f: Facts) -> str | None:
    names = [m for m in f.models if not m.endswith("-")][:8]
    ml = f.tech.get("ml", [])
    if not names and not ml:
        return None
    out = []
    if ml:
        out.append("Built with " + ", ".join(ml) + ".")
    if names:
        out.append("Models referenced in the code:\n\n" + _bullets(f"`{n}`" for n in names))
    return "\n\n".join(out)


def sec_datasets(f: Facts) -> str | None:
    if f.data_dirs:
        return "Data lives in: " + ", ".join(f"`{d}`" for d in f.data_dirs[:6]) + "."
    return "This project does not ship a training dataset: models are used through hosted APIs and prompted with the user's own input."


def sec_metrics(f: Facts) -> str | None:
    if f.metrics:
        return "The code measures: " + ", ".join(f.metrics[:8]) + "."
    if f.test_cmds:
        return "Quality is checked with the automated tests (see Testing)."
    return None


def sec_pipeline(f: Facts) -> str | None:
    return sec_architecture(f)


def sec_fin_use(f: Facts, ai: dict | None) -> str | None:
    return sec_overview(f, ai)


def sec_txn(f: Facts) -> str | None:
    txn = [r for r in f.routes if re.search(r"pay|transact|transfer|order|invoice|wallet|ledger|refund", r, re.I)]
    if not txn:
        return None
    return "Transaction-related endpoints:\n\n" + _bullets(f"`{r}`" for r in txn[:10])


def sec_security(f: Facts) -> str | None:
    items = list(f.security)
    if f.env_vars:
        items.append("secrets are read from environment variables, never committed")
    return ("Security measures found in the code:\n\n" + _bullets(items)) if items else None


def sec_commands(f: Facts) -> str | None:
    cmds = [f"`{e}`" for e in f.entrypoints]
    out = []
    if cmds:
        out.append("Installed commands: " + ", ".join(cmds))
    sc = sec_scripts(f)
    if sc:
        out.append(sc)
    return "\n\n".join(out) or None


def sec_integrations(f: Facts) -> str | None:
    found = []
    if os.path.isdir(os.path.join(f.root, ".github", "workflows")):
        found.append("GitHub Actions workflows (`.github/workflows`)")
    if os.path.exists(os.path.join(f.root, ".pre-commit-hooks.yaml")) or os.path.exists(os.path.join(f.root, "tools", "whackiest", "hooks.py")):
        found.append("Git hooks (pre-commit, prepare-commit-msg, commit-msg)")
    if os.path.exists(os.path.join(f.root, "action.yml")):
        found.append("A reusable GitHub Action (`action.yml`)")
    return _bullets(found) if found else None


PLANS = {  # section title -> builder key; order matters
    "Web application": [("Overview", "overview"), ("Features", "features"), ("Architecture", "architecture"), ("Tech stack", "tech"), ("Installation", "setup"), ("Usage", "scripts"), ("Configuration", "config"), ("Testing", "testing"), ("Project structure", "structure")],
    "AI / ML project": [("Overview", "overview"), ("Problem", "problem"), ("Features", "features"), ("Models", "models"), ("Datasets", "datasets"), ("Pipeline", "pipeline"), ("Evaluation metrics", "metrics"), ("Tech stack", "tech"), ("Installation", "setup"), ("Usage", "scripts"), ("Configuration", "config"), ("Testing", "testing"), ("Project structure", "structure")],
    "Fintech project": [("Overview", "overview"), ("Financial use case", "fin_use"), ("Transaction workflow", "txn"), ("Security considerations", "security"), ("Architecture", "architecture"), ("Tech stack", "tech"), ("Installation", "setup"), ("Configuration", "config"), ("Testing", "testing")],
    "Developer tool": [("Overview", "overview"), ("Installation", "setup"), ("Commands", "commands"), ("Integrations", "integrations"), ("Configuration", "config"), ("Tech stack", "tech"), ("Testing", "testing"), ("Project structure", "structure")],
    "Mobile app": [("Overview", "overview"), ("Features", "features"), ("Tech stack", "tech"), ("Installation", "setup"), ("Project structure", "structure")],
    "Software project": [("Overview", "overview"), ("Features", "features"), ("Tech stack", "tech"), ("Installation", "setup"), ("Usage", "scripts"), ("Project structure", "structure")],
}


def build_sections(f: Facts, ai: dict | None) -> list[tuple[str, str]]:
    kind = (ai or {}).get("category") if (ai or {}).get("category") in PLANS else f.kind
    builders = {
        "overview": lambda: sec_overview(f, ai), "problem": lambda: sec_problem(f), "features": lambda: sec_features(f, ai), "tech": lambda: sec_tech(f),
        "architecture": lambda: sec_architecture(f), "structure": lambda: sec_structure(f), "setup": lambda: sec_setup(f), "scripts": lambda: sec_scripts(f),
        "config": lambda: sec_config(f), "testing": lambda: sec_testing(f), "models": lambda: sec_models(f), "datasets": lambda: sec_datasets(f),
        "metrics": lambda: sec_metrics(f), "pipeline": lambda: sec_pipeline(f), "fin_use": lambda: sec_fin_use(f, ai), "txn": lambda: sec_txn(f),
        "security": lambda: sec_security(f), "commands": lambda: sec_commands(f), "integrations": lambda: sec_integrations(f),
    }
    out = []
    for title, key in PLANS[kind]:
        body = builders[key]()
        if body:
            out.append((title, body))
    f.kind = kind
    return out


# ---------------------------------------------------------------- merging with the existing README
def norm(title: str) -> str:
    t = re.sub(r"[^a-z0-9 ]", "", title.lower()).strip()
    return SYNONYMS.get(t, t)


def split_readme(text: str) -> tuple[str, str, list[tuple[str, str]]]:
    """-> (title line, preamble, [(heading, body)]) split on level-2 headings, ignoring code fences."""
    lines = text.splitlines()
    title, pre, secs, cur = "", [], [], None
    fence = False
    for ln in lines:
        if ln.startswith("```"):
            fence = not fence
        if not fence and ln.startswith("# ") and not title and cur is None:
            title = ln
        elif not fence and ln.startswith("## "):
            cur = [ln[3:].strip(), []]
            secs.append(cur)
        elif cur is None:
            pre.append(ln)
        else:
            cur[1].append(ln)
    return title, "\n".join(pre).strip(), [(h, "\n".join(b).strip()) for h, b in secs]


def merge(f: Facts, generated: list[tuple[str, str]]) -> str:
    title, pre, old = split_readme(f.existing)
    human = {norm(h): (h, b) for h, b in old if MARK not in b and b.strip()}
    gen_keys = {norm(t) for t, _ in generated}
    out = [title or f"# {f.name}", ""]
    if pre and MARK not in pre:
        out += [pre, ""]  # badges, logos, hand-written tagline stay on top
    used = set()
    for t, body in generated:
        key = norm(t)
        if key in human and key != "overview":
            h, b = human[key]  # a person wrote this section: keep their words
            out += [f"## {h}", "", b, ""]
            used.add(key)
        elif key == "overview" and (key in human or (pre and MARK not in pre and len(pre) > 80)):
            if key in human:
                out += [f"## {human[key][0]}", "", human[key][1], ""]
                used.add(key)
        else:
            out += [f"## {t}", "", MARK, body, ""]
    for h, b in old:
        k = norm(h)
        if k in used or k in gen_keys or MARK in b or not b.strip():
            continue
        out += [f"## {h}", "", b, ""]  # sections we would never write (license, team, demo links...) are preserved
    text = "\n".join(out).rstrip() + "\n"
    return re.sub(r"\n{3,}", "\n\n", text)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=".")
    ap.add_argument("--out", default="README.md")
    ap.add_argument("--problem", default=None, help="path to the hackathon problem statement")
    ap.add_argument("--dry-run", action="store_true", help="print the README instead of writing it")
    args = ap.parse_args(argv)
    root = os.path.abspath(args.root)
    facts = gather(root, args.problem)
    ai = ai_overview(facts)
    sections = build_sections(facts, ai)
    text = merge(facts, sections)
    sys.stderr.write(f"detected: {facts.kind}; sections: {', '.join(t for t, _ in sections)}{' (AI-written overview)' if ai else ''}\n")
    if args.dry_run:
        sys.stdout.write(text)
        return 0
    out = os.path.join(root, args.out)
    if _read(out) == text:
        print("README already up to date")
        return 0
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
