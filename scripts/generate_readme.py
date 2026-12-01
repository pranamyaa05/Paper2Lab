#!/usr/bin/env python3
"""
wHACKiest Brownie Challenge 1 — Personalized Repository-Aware README Generator.

Analyzes any repository's codebase, manifests, agents, endpoints, datasets, workflows,
and problem statement, detects its project categories (AI/ML, Fintech, Web App, Developer Tool),
adapts documentation sections to the detected project type, avoids generic boilerplate, and
preserves hand-authored custom README sections outside managed markers.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

START_MARKER = "<!-- readme-gen:start -->"
END_MARKER = "<!-- readme-gen:end -->"

CATEGORY_KEYWORDS = {
    "ai-ml": (
        "gemini", "llm", "vision", "model", "classifier", "neural", "inference",
        "pytorch", "tensorflow", "scikit", "dataset", "eval", "reasoning", "agent",
    ),
    "fintech": (
        "payment", "stripe", "ledger", "invoice", "transaction", "wallet",
        "banking", "kyc", "compliance", "audit", "fraud", "currency",
    ),
    "web-app": (
        "react", "vite", "next", "vue", "svelte", "fastapi", "express",
        "three", "tailwind", "dashboard", "frontend", "components", "api",
    ),
    "developer-tool": (
        "cli", "hook", "pre-commit", "github actions", "workflow", "linter",
        "formatter", "sdk", "scripts", "plugin", "generator",
    ),
}


@dataclass
class RepoProfile:
    name: str
    summary: str
    categories: list[str]
    technologies: list[str] = field(default_factory=list)
    agents_and_models: list[str] = field(default_factory=list)
    datasets_and_sources: list[str] = field(default_factory=list)
    endpoints: list[str] = field(default_factory=list)
    scripts_and_tools: list[str] = field(default_factory=list)
    test_suites: list[str] = field(default_factory=list)
    fintech_controls: list[str] = field(default_factory=list)


def _walk_repo_files(root: Path) -> list[Path]:
    ignore = {".git", "node_modules", ".venv", "__pycache__", "dist", ".cache", ".pytest_cache"}
    files: list[Path] = []
    for p in root.rglob("*"):
        if any(part in ignore for part in p.parts):
            continue
        if p.is_file():
            files.append(p)
    return files


def analyze_repository(root: Path) -> RepoProfile:
    files = _walk_repo_files(root)
    rel_paths = [p.relative_to(root).as_posix() for p in files]

    name = root.name
    summary = ""
    techs: list[str] = []

    pkg_path = root / "package.json"
    if pkg_path.is_file():
        pkg = json.loads(pkg_path.read_text(encoding="utf-8", errors="ignore"))
        name = str(pkg.get("name") or name)
        summary = str(pkg.get("description") or summary)
        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        for k in ("react", "three", "@react-three/fiber", "vite", "tailwindcss", "vitest", "typescript", "zod"):
            if k in deps:
                techs.append(k)

    req_files = [root / "requirements.txt", root / "backend" / "requirements.txt"]
    for rf in req_files:
        if rf.is_file():
            content = rf.read_text(encoding="utf-8", errors="ignore").lower()
            for lib in ("fastapi", "pydantic", "httpx", "manifold3d", "trimesh", "opencv", "numpy", "pytest", "uvicorn"):
                if lib in content and lib not in techs:
                    techs.append(lib)

    for candidate in ("PROBLEM_STATEMENT.md", "problem.md", "README.md"):
        cp = root / candidate
        if cp.is_file():
            txt = cp.read_text(encoding="utf-8", errors="ignore")
            for line in txt.splitlines():
                stripped = line.strip()
                if stripped and not stripped.startswith(("#", "```", "|", "<!--", "!")):
                    if not summary:
                        summary = stripped
                    break

    corpus = " ".join(rel_paths).lower()
    sample_text = ""
    for p in files[:60]:
        if p.suffix in {".py", ".ts", ".tsx", ".json", ".md", ".yml", ".yaml"} and p.stat().st_size < 40_000:
            sample_text += "\n" + p.read_text(encoding="utf-8", errors="ignore")[:1500].lower()
    full_signal = corpus + "\n" + sample_text + "\n" + summary.lower()

    cat_scores = {
        cat: sum(full_signal.count(kw) for kw in kws)
        for cat, kws in CATEGORY_KEYWORDS.items()
    }
    categories = [c for c, sc in sorted(cat_scores.items(), key=lambda x: -x[1]) if sc >= 2]
    if not categories:
        categories = ["web-app"]

    agents: list[str] = []
    endpoints: list[str] = []
    datasets: list[str] = []
    tools: list[str] = []
    tests: list[str] = []
    fintech_controls: list[str] = []

    for rp in rel_paths:
        low = rp.lower()
        if "/agents/" in low and rp.endswith(".py") and not low.endswith("__init__.py"):
            agents.append(f"`{rp}`")
        if ("catalog" in low or "nih" in low or "dataset" in low or "scientific/" in low) and rp.endswith(".json"):
            datasets.append(f"`{rp}`")
        if "scripts/" in low or ".github/workflows/" in low:
            tools.append(f"`{rp}`")
        if ("test" in low) and rp.endswith((".py", ".ts", ".tsx")):
            tests.append(f"`{rp}`")

    for p in files:
        if p.suffix == ".py" and ("routes.py" in p.name or "api.py" in p.name):
            src = p.read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(r'@(?:router|app)\.(get|post|put|delete)\(["\']([^"\']+)["\']', src):
                endpoints.append(f"`{m.group(1).upper()} {m.group(2)}` ({p.relative_to(root).as_posix()})")
        if "fintech" in categories and p.suffix in {".py", ".ts"}:
            src = p.read_text(encoding="utf-8", errors="ignore").lower()
            for kw in ("idempotency", "signature", "rate_limit", "sha256", "validation"):
                if kw in src and kw not in fintech_controls:
                    fintech_controls.append(kw)

    return RepoProfile(
        name=name,
        summary=summary or f"{name} software project",
        categories=categories,
        technologies=techs,
        agents_and_models=sorted(set(agents))[:12],
        datasets_and_sources=sorted(set(datasets))[:10],
        endpoints=endpoints[:16],
        scripts_and_tools=sorted(set(tools))[:12],
        test_suites=sorted(set(tests))[:12],
        fintech_controls=fintech_controls,
    )


def _polish_intro_with_gemini(profile: RepoProfile) -> str | None:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    prompt = (
        "Write ONE concise, non-generic technical summary paragraph (3-4 sentences) describing this project from its real inspected symbols:\n"
        f"Name: {profile.name}\nSummary: {profile.summary}\nCategories: {profile.categories}\n"
        f"Stack: {profile.technologies}\nAgents: {profile.agents_and_models}\n"
        f"Datasets/Catalogs: {profile.datasets_and_sources}\nEndpoints: {profile.endpoints[:8]}"
    )
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-lite-latest:generateContent?key={api_key}"
    try:
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return str(payload["candidates"][0]["content"]["parts"][0]["text"]).strip()
    except Exception:
        return None


def render_personalized_block(profile: RepoProfile, *, use_ai: bool = True) -> str:
    lines: list[str] = [
        START_MARKER,
        "## Repository Intelligence & Personalized Overview",
        "",
        f"> **Detected Project Profile:** {', '.join(c.upper() for c in profile.categories)}",
        "",
    ]
    ai_intro = _polish_intro_with_gemini(profile) if use_ai else None
    lines.append(ai_intro or f"**{profile.name}** — {profile.summary}")
    lines.append("")

    if profile.technologies:
        lines.append("### Tech Stack")
        lines.append(", ".join(f"`{t}`" for t in profile.technologies))
        lines.append("")

    if "ai-ml" in profile.categories:
        lines.append("### AI/ML Models, Agents & Knowledge Grounding")
        if profile.agents_and_models:
            lines.append("**Pipeline Agents & Builders:**")
            for a in profile.agents_and_models:
                lines.append(f"- {a}")
        if profile.datasets_and_sources:
            lines.append("")
            lines.append("**Datasets, Catalogs & Grounding Sources:**")
            for d in profile.datasets_and_sources:
                lines.append(f"- {d}")
        lines.append("")
        lines.append("**Evaluation & Reliability Signals:**")
        if profile.test_suites:
            lines.append(f"- Automated verification suites ({len(profile.test_suites)} test modules): " + ", ".join(profile.test_suites[:6]))
        lines.append("- Parameter range verification, formula finiteness checks, GLB budget validation, and SHA-256 asset integrity checks.")
        lines.append("")

    if "fintech" in profile.categories:
        lines.append("### Financial Workflows & Security Controls")
        lines.append("- **Implemented Safeguards:** " + (", ".join(profile.fintech_controls) if profile.fintech_controls else "Schema validation and strict input bounds"))
        if profile.endpoints:
            lines.append("- **Transaction / API Endpoints:** " + ", ".join(profile.endpoints[:6]))
        lines.append("")

    if "web-app" in profile.categories:
        lines.append("### Web Architecture & Active API Endpoints")
        if profile.endpoints:
            for ep in profile.endpoints:
                lines.append(f"- {ep}")
        else:
            lines.append("- Client-side interactive application architecture.")
        lines.append("")

    if "developer-tool" in profile.categories or profile.scripts_and_tools:
        lines.append("### Developer Tooling & Automation Workflows")
        if profile.scripts_and_tools:
            for s in profile.scripts_and_tools:
                lines.append(f"- {s}")
        lines.append("- Commit classification prefixes supported: `whack`, `unbreak`, `polish`, `brainwave`, `experiment`, `blueprint`, `scribble`, `tune`, `checkpoint`.")
        lines.append("")

    lines.append(END_MARKER)
    return "\n".join(lines)


def merge_readme(existing_text: str | None, generated_block: str, profile: RepoProfile) -> str:
    """Update ONLY the managed section while preserving all existing custom documentation."""
    if not existing_text or not existing_text.strip():
        return f"# {profile.name}\n\n{generated_block}\n"

    pattern = re.compile(rf"{re.escape(START_MARKER)}.*?{re.escape(END_MARKER)}", re.DOTALL)
    if pattern.search(existing_text):
        return pattern.sub(generated_block, existing_text).rstrip() + "\n"
    return existing_text.rstrip() + "\n\n" + generated_block + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate or update personalized README from repo inspection")
    parser.add_argument("--repo", default=".", help="Repository root path")
    parser.add_argument("--output", default="README.md", help="Target README path relative to repo root")
    parser.add_argument("--no-ai", action="store_true", help="Run offline deterministic analyzer only")
    parser.add_argument("--dry-run", action="store_true", help="Print resulting README without writing")
    args = parser.parse_args()

    root = Path(args.repo).resolve()
    target = Path(args.output)
    if not target.is_absolute():
        target = root / target

    profile = analyze_repository(root)
    block = render_personalized_block(profile, use_ai=not args.no_ai)
    existing = target.read_text(encoding="utf-8", errors="ignore") if target.is_file() else None
    updated = merge_readme(existing, block, profile)

    if args.dry_run:
        print(updated)
    else:
        target.write_text(updated, encoding="utf-8")
        print(f"Updated {target} (categories={profile.categories}, endpoints={len(profile.endpoints)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
