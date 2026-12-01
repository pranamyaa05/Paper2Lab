#!/usr/bin/env python3
"""
wHACKiest Brownie Challenge 1 — Intelligent Staged Diff Commit Classifier.

Analyzes staged `git diff --cached` changes, scores the 9 wHACKiest commit prefixes,
optionally refines via Gemini when GEMINI_API_KEY is available, handles ambiguous /
multi-category diffs, and lets developers review/edit/approve before committing.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

PREFIXES: dict[str, str] = {
    "whack": "New features",
    "unbreak": "Bug fixes",
    "polish": "UI/UX improvements",
    "brainwave": "AI/ML implementations",
    "experiment": "Experiments and prototypes",
    "blueprint": "Architecture and refactoring",
    "scribble": "Documentation",
    "tune": "Performance improvements",
    "checkpoint": "Testing and validation",
}


@dataclass
class Classification:
    prefix: str
    description: str
    confidence: float
    ambiguous: bool
    alternatives: list[tuple[str, str]]
    source: str

    @property
    def message(self) -> str:
        return f"{self.prefix}: {self.description}"


def _run_git(args: list[str], cwd: Path | None = None) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"git {' '.join(args)} failed")
    return proc.stdout


def _summarize_subject(files: list[str], statuses: list[tuple[str, str]], diff_text: str) -> str:
    if not files:
        return "update staged changes"
    stems = []
    for f in files[:3]:
        name = Path(f).stem.replace("_", " ").replace("-", " ")
        if name and name not in stems:
            stems.append(name)
    added = sum(1 for status, _ in statuses if status.startswith("A"))
    deleted = sum(1 for status, _ in statuses if status.startswith("D"))
    verb = "add" if added == len(statuses) else "remove" if deleted == len(statuses) else "update"
    if "fix" in diff_text.lower() or "bug" in diff_text.lower():
        verb = "resolve"
    target = ", ".join(stems)
    if len(files) > 3:
        target += f" (+{len(files) - 3} files)"
    return f"{verb} {target}"[:72]


def score_diff(statuses: list[tuple[str, str]], diff_text: str) -> tuple[list[tuple[str, float]], str]:
    """Deterministically score staged file paths & diff hunks across all 9 wHACKiest categories."""
    scores: dict[str, float] = {k: 0.0 for k in PREFIXES}
    files = [path for _, path in statuses]
    diff_lower = diff_text.lower()
    added_lines = "\n".join(
        line[1:].lower() for line in diff_text.splitlines() if line.startswith("+") and not line.startswith("+++")
    )

    for status, raw_path in statuses:
        p = raw_path.lower()
        if p.endswith((".md", ".mdx", ".rst", ".txt")) or "/docs/" in p or p.startswith("docs/") or "readme" in p:
            scores["scribble"] += 4.5
        if "test" in p or "spec." in p or "__tests__" in p or p.endswith((".test.ts", ".test.tsx", ".spec.ts")):
            scores["checkpoint"] += 4.5
        if any(k in p for k in ("agents/", "gemini", "vision", "reasoning", "model", "prompt", "ml", "ai", "classify", "llm")):
            scores["brainwave"] += 3.5
        if p.endswith((".css", ".scss", ".tsx", ".jsx", ".svg")) or "components/" in p or "ui/" in p:
            scores["polish"] += 2.6
        if any(k in p for k in ("core/", "shared/", "config", "adapter", "store", "types.ts", ".github/", "scripts/hooks")):
            scores["blueprint"] += 2.8
        if any(k in p for k in ("scratch", "proto", "experiment", "sandbox", "demo", "play")):
            scores["experiment"] += 3.2
        if status.startswith("A") and not any(k in p for k in ("test", ".md", "readme")):
            scores["whack"] += 2.6

    bug_hits = len(re.findall(r"\b(fix|bug|broken|error|fallback|recover|crash|exception|patch|hotfix|retry|prevent|guard|missing)\b", added_lines))
    scores["unbreak"] += min(6.0, bug_hits * 1.1)

    perf_hits = len(re.findall(r"\b(cache|memo|usememo|throttle|debounce|async|parallel|fast|optimi[sz]e|latency|speedup|batch|index)\b", added_lines))
    scores["tune"] += min(6.0, perf_hits * 1.1)

    ai_hits = len(re.findall(r"\b(prompt|gemini|llm|token|embedding|inference|vision|reasoning|schema|classifier)\b", added_lines))
    scores["brainwave"] += min(5.0, ai_hits * 0.9)

    ui_hits = len(re.findall(r"\b(className|tailwind|aria-|hover:|rounded|glass|chart|svg|layout|modal|button)\b", added_lines))
    scores["polish"] += min(4.5, ui_hits * 0.7)

    test_hits = len(re.findall(r"\b(assert|expect|pytest|vitest|describe\(|it\(|monkeypatch|mock)\b", added_lines))
    scores["checkpoint"] += min(5.0, test_hits * 0.9)

    refactor_hits = len(re.findall(r"\b(refactor|extract|helper|interface|protocol|registry|router|decouple|adapter)\b", added_lines))
    scores["blueprint"] += min(4.5, refactor_hits * 0.8)

    if any(s.startswith("A") for s, _ in statuses):
        scores["whack"] += 1.5

    if max(scores.values()) <= 0.5:
        scores["whack"] = 1.0

    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    desc = _summarize_subject(files, statuses, diff_lower)
    return ranked, desc


def _gemini_classify(diff_text: str, statuses: list[tuple[str, str]]) -> Classification | None:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        env_path = Path.cwd() / ".env"
        if env_path.is_file():
            for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.strip().startswith("GEMINI_API_KEY="):
                    api_key = line.split("=", 1)[1].strip().strip('"').strip("'")
                    break
    if not api_key:
        return None

    files_list = "\n".join(f"{st}\t{p}" for st, p in statuses[:30])
    prompt = (
        "Classify these staged Git changes strictly using ONE primary prefix from:\n"
        + "\n".join(f"- {k}: {v}" for k, v in PREFIXES.items())
        + "\nReturn ONLY JSON: "
        '{"prefix":"...","description":"short imperative phrase <= 65 chars","ambiguous":bool,"alternatives":[{"prefix":"...","reason":"..."}]}\n\n'
        f"Staged files:\n{files_list}\n\nDiff excerpt:\n{diff_text[:6000]}"
    )
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
    }).encode("utf-8")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-lite-latest:generateContent?key={api_key}"
    try:
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        text = payload["candidates"][0]["content"]["parts"][0]["text"]
        data = json.loads(text)
        prefix = str(data.get("prefix", "")).strip().lower()
        if prefix not in PREFIXES:
            return None
        desc = re.sub(r"\s+", " ", str(data.get("description", "")).strip()).rstrip(".")
        if not desc:
            return None
        alts = [
            (str(a["prefix"]).lower(), str(a.get("reason", "")))
            for a in (data.get("alternatives") or [])
            if isinstance(a, dict) and str(a.get("prefix", "")).lower() in PREFIXES and str(a.get("prefix", "")).lower() != prefix
        ][:3]
        return Classification(
            prefix=prefix,
            description=desc[:72],
            confidence=0.9,
            ambiguous=bool(data.get("ambiguous", False)),
            alternatives=alts,
            source="gemini",
        )
    except Exception:
        return None


def classify_staged_changes(repo_dir: Path | None = None, *, use_ai: bool = True) -> Classification:
    name_status = _run_git(["diff", "--cached", "--name-status"], cwd=repo_dir)
    statuses: list[tuple[str, str]] = []
    for line in name_status.splitlines():
        parts = line.split("\t", 1)
        if len(parts) == 2:
            statuses.append((parts[0].strip(), parts[1].strip()))
    diff_text = _run_git(["diff", "--cached", "--unified=2"], cwd=repo_dir)

    if use_ai and diff_text.strip():
        ai = _gemini_classify(diff_text, statuses)
        if ai is not None:
            return ai

    ranked, desc = score_diff(statuses, diff_text)
    best_prefix, best_score = ranked[0]
    second_prefix, second_score = ranked[1]
    total = sum(s for _, s in ranked) or 1.0
    conf = round(min(0.98, max(0.35, best_score / total * 1.8)), 2)
    ambiguous = second_score > 0 and (best_score - second_score) <= max(1.2, best_score * 0.22)
    alts = [(p, PREFIXES[p]) for p, s in ranked[1:4] if s > 0]
    if ambiguous:
        desc = f"{desc} (multi-scope: {best_prefix}/{second_prefix})"[:72]

    return Classification(
        prefix=best_prefix,
        description=desc,
        confidence=conf,
        ambiguous=ambiguous,
        alternatives=alts,
        source="heuristic",
    )


def _prompt_interactive(suggestion: Classification) -> str:
    """Allow developers to review, edit, pick alternatives, or approve before committing."""
    tty_path = "CONIN$" if os.name == "nt" else "/dev/tty"
    try:
        tty_in = open(tty_path, "r", encoding="utf-8", errors="replace")
    except OSError:
        return suggestion.message

    with tty_in:
        print("\n[wHACKiest Commit Classifier]", file=sys.stderr)
        print(f"  Suggested ({suggestion.source}, conf={suggestion.confidence}): {suggestion.message}", file=sys.stderr)
        if suggestion.ambiguous or suggestion.alternatives:
            alts_str = ", ".join(f"{i+1}) {p} ({r})" for i, (p, r) in enumerate(suggestion.alternatives))
            print(f"  Alternatives: {alts_str}", file=sys.stderr)
        print("  Press [Enter] to accept, [1-3] switch prefix, [e] edit message, or [q] cancel:", file=sys.stderr)
        sys.stderr.flush()
        choice = tty_in.readline().strip()

        if choice == "" or choice.lower() in {"y", "yes"}:
            return suggestion.message
        if choice.lower() in {"q", "abort", "cancel"}:
            raise SystemExit(1)
        if choice.isdigit() and 1 <= int(choice) <= len(suggestion.alternatives):
            alt_prefix = suggestion.alternatives[int(choice) - 1][0]
            return f"{alt_prefix}: {suggestion.description}"
        if choice.lower() == "e":
            print("  Enter full message (<prefix>: <description>):", file=sys.stderr)
            sys.stderr.flush()
            custom = tty_in.readline().strip()
            return custom or suggestion.message
        return choice if ":" in choice else f"{suggestion.prefix}: {choice}"


def main() -> int:
    parser = argparse.ArgumentParser(description="wHACKiest intelligent staged-commit classifier")
    parser.add_argument("--commit-msg-file", help="Path to git COMMIT_EDITMSG when invoked as prepare-commit-msg")
    parser.add_argument("--source", default="", help="Git prepare-commit-msg source arg")
    parser.add_argument("--interactive", action="store_true", help="Prompt developer to review/edit/approve")
    parser.add_argument("--no-ai", action="store_true", help="Force deterministic heuristic classifier")
    parser.add_argument("--json", action="store_true", help="Emit JSON result")
    args = parser.parse_args()

    if args.commit_msg_file and args.source in {"message", "merge", "squash", "commit"}:
        return 0

    cls = classify_staged_changes(use_ai=not args.no_ai)
    final_msg = _prompt_interactive(cls) if args.interactive else cls.message

    if args.commit_msg_file:
        msg_path = Path(args.commit_msg_file)
        existing = msg_path.read_text(encoding="utf-8", errors="ignore") if msg_path.exists() else ""
        comments = "\n".join(line for line in existing.splitlines() if line.startswith("#"))
        alt_hint = "# wHACKiest Prefixes: " + ", ".join(PREFIXES.keys())
        new_content = f"{final_msg}\n{alt_hint}\n{comments}\n"
        msg_path.write_text(new_content, encoding="utf-8")
        return 0

    if args.json:
        print(json.dumps({
            "prefix": cls.prefix,
            "description": cls.description,
            "message": final_msg,
            "confidence": cls.confidence,
            "ambiguous": cls.ambiguous,
            "alternatives": [{"prefix": p, "reason": r} for p, r in cls.alternatives],
            "source": cls.source,
        }, indent=2))
    else:
        print(final_msg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
