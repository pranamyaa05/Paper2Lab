"""Classify staged git changes into the wHACKiest commit convention and suggest a message.

Pure standard library, so the hook works in any repository without installing anything.
"""
from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field

PREFIXES = {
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
MESSAGE_RE = re.compile(r"^(" + "|".join(PREFIXES) + r"): \S.*")

DOC_EXT = {".md", ".rst", ".txt", ".adoc"}
STYLE_EXT = {".css", ".scss", ".sass", ".less", ".html", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".woff", ".woff2", ".ttf"}
UI_EXT = {".tsx", ".jsx", ".vue", ".svelte", ".xml", ".storyboard"}
LOCK_FILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Pipfile.lock", "uv.lock"}

TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec|e2e)(/|$)|(^|/)test_[^/]+$|[._]test\.[a-z]+$|[._]spec\.[a-z]+$|_test\.(py|go)$", re.I)
EXPERIMENT_PATH = re.compile(r"(^|/)(experiments?|prototypes?|proto|poc|playground|sandbox|scratch|notebooks?|spikes?)(/|$)|\.ipynb$", re.I)
AI_PATH = re.compile(r"(^|/)(ml|ai|models?|agents?|llm|nlp|vision|training|inference|embeddings?|prompts?)(/|\.|$)|(gemini|openai|anthropic|claude|llm|torch|tensorflow|sklearn|transformers|elevenlabs)", re.I)
AI_CODE = re.compile(r"\b(import torch|from torch|tensorflow|sklearn|transformers|openai|anthropic|genai|gemini|embedding|llm|prompt|inference|fine[- ]?tun|neural|classifier|predict(ion)?|model\.(fit|predict)|speech[- ]to[- ]text|text[- ]to[- ]speech)\b", re.I)
PERF_CODE = re.compile(r"\b(cache|cached|memoi[sz]e|lazy|debounce|throttle|optimi[sz]e|performance|speed up|faster|latency|batch|prefetch|preload|concurren|parallel|index(ed)?|perf)\b", re.I)
FIX_CODE = re.compile(r"\b(fix(es|ed)?|bug|crash|error|exception|null|undefined|none check|timeout|retry|fallback|handle|guard|regression|broken|workaround|off[- ]by[- ]one)\b", re.I)
UI_CODE = re.compile(r"\b(className|style|color|colour|padding|margin|layout|responsive|animation|hover|theme|font|icon|tailwind|flex|grid|aria-|a11y|accessib)\b", re.I)
NEW_SYMBOL = re.compile(r"^\+\s*(?:export\s+)?(?:async\s+)?(?:def|function|class|const|interface|type|fn|func)\s+([A-Za-z_]\w+)")
ROUTE = re.compile(r"^\+\s*@(?:app|router)\.(?:get|post|put|delete)\(|^\+\s*(?:app|router)\.(?:get|post|put|delete)\(")
GENERIC_STEMS = {"index", "main", "app", "utils", "util", "helpers", "common", "__init__", "mod", "lib", "init", "style", "styles", "config", "types"}


@dataclass
class FileChange:
    path: str
    status: str = "M"  # A, M, D, R
    old_path: str = ""
    added: int = 0
    removed: int = 0
    added_text: list[str] = field(default_factory=list)
    removed_text: list[str] = field(default_factory=list)

    @property
    def ext(self) -> str:
        return os.path.splitext(self.path)[1].lower()

    @property
    def stem(self) -> str:
        return os.path.splitext(os.path.basename(self.path))[0]

    @property
    def size(self) -> int:
        return self.added + self.removed


@dataclass
class Analysis:
    ranked: list[tuple[str, float]]  # category -> share of the change (sums to 1)
    changes: list[FileChange]
    groups: dict[str, list[str]]  # category -> files that mainly belong to it
    category: str
    ambiguous: bool
    mixed: bool
    message: str

    @property
    def top(self) -> list[str]:
        return [c for c, s in self.ranked if s >= 0.15][:3]


def _git(*args: str, cwd: str | None = None) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, cwd=cwd).stdout


def staged_changes(cwd: str | None = None) -> list[FileChange]:
    """Read the staged diff: one FileChange per file, with the added and removed lines."""
    status = _git("diff", "--cached", "--name-status", "-M", "--no-color", cwd=cwd)
    changes: dict[str, FileChange] = {}
    for line in status.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        code = parts[0][0]
        if code == "R" and len(parts) >= 3:
            changes[parts[2]] = FileChange(path=parts[2], status="R", old_path=parts[1])
        else:
            changes[parts[1]] = FileChange(path=parts[1], status=code if code in "ADM" else "M")
    diff = _git("diff", "--cached", "-U0", "-M", "--no-color", "--no-ext-diff", cwd=cwd)
    current: FileChange | None = None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            current = None
        elif line.startswith("+++ b/"):
            current = changes.get(line[6:])
        elif current is None or line.startswith(("+++", "---")):
            continue
        elif line.startswith("+"):
            current.added += 1
            if len(current.added_text) < 400:
                current.added_text.append(line)
        elif line.startswith("-"):
            current.removed += 1
            if len(current.removed_text) < 400:
                current.removed_text.append(line)
    # binary or empty files: count them as a single-line change so they still vote
    for fc in changes.values():
        if fc.size == 0:
            fc.added = 1
    return [fc for fc in changes.values() if os.path.basename(fc.path) not in LOCK_FILES]


def score_file(fc: FileChange) -> dict[str, float]:
    """How strongly one file's change points at each category (not yet normalised)."""
    s = {p: 0.0 for p in PREFIXES}
    path, ext = fc.path, fc.ext
    text_add = "\n".join(fc.added_text)
    only_comments = bool(fc.added_text) and all(re.match(r"^\+\s*(#|//|/\*|\*|\"\"\"|''')", t) or not t[1:].strip() for t in fc.added_text)

    if ext in DOC_EXT or re.search(r"(^|/)docs?/", path, re.I) or only_comments:
        s["scribble"] += 6
    if TEST_PATH.search(path):
        s["checkpoint"] += 7
    if EXPERIMENT_PATH.search(path):
        s["experiment"] += 7
    if fc.status == "R" and fc.size <= 4:
        s["blueprint"] += 6  # pure move or rename
    if fc.status == "D":
        s["blueprint"] += 2
    if re.search(r"(^|/)(Dockerfile|docker-compose|\.github/|\.gitlab-ci|Makefile|tsconfig|vite\.config|webpack|pyproject|setup\.py|requirements)", path, re.I):
        s["blueprint"] += 2

    if ext in STYLE_EXT:
        s["polish"] += 5
    elif ext in UI_EXT:
        s["polish"] += 1.5 + (3 if UI_CODE.search(text_add) and not NEW_SYMBOL.search(text_add) else 0)
    elif UI_CODE.search(text_add) and ext in {".js", ".ts"}:
        s["polish"] += 1

    if ext in {".py", ".ipynb", ".js", ".ts", ".tsx"} and (AI_PATH.search(path) or AI_CODE.search(text_add)):
        s["brainwave"] += 3 + (3 if AI_CODE.search(text_add) else 0) + (2 if fc.status == "A" and AI_CODE.search(text_add) else 0)
    if PERF_CODE.search(text_add) and not only_comments:
        s["tune"] += 3 + min(3, len(PERF_CODE.findall(text_add)) * 0.5)
    if FIX_CODE.search(text_add) and fc.status == "M" and not only_comments:
        s["unbreak"] += 2 + min(3, len(FIX_CODE.findall(text_add)) * 0.7)
    if fc.status == "M" and fc.added and fc.removed and fc.size <= 14 and not s["scribble"]:
        s["unbreak"] += 1.5  # small edit of existing code usually repairs something

    new_symbols = sum(1 for t in fc.added_text if NEW_SYMBOL.match(t) or ROUTE.match(t))
    if fc.status == "A" and ext not in DOC_EXT and not s["checkpoint"] and not s["experiment"]:
        s["whack"] += 4
    if new_symbols:
        s["whack"] += min(5, 1 + new_symbols)
    if fc.status == "M" and fc.added > 2 * max(fc.removed, 1) and fc.added > 10 and not only_comments:
        s["whack"] += 2

    if not any(s.values()):
        s["whack" if fc.status == "A" else "unbreak"] += 1
    return s


def classify(changes: list[FileChange]) -> tuple[list[tuple[str, float]], dict[str, list[str]]]:
    total = {p: 0.0 for p in PREFIXES}
    groups: dict[str, list[str]] = {}
    for fc in changes:
        scores = score_file(fc)
        top = sum(scores.values()) or 1.0
        weight = max(1.0, min(fc.size, 300)) ** 0.5  # big files speak louder, but not drowning the rest
        for p, v in scores.items():
            total[p] += weight * v / top
        groups.setdefault(max(scores, key=scores.get), []).append(fc.path)
    whole = sum(total.values()) or 1.0
    ranked = sorted(((p, v / whole) for p, v in total.items() if v > 0), key=lambda kv: -kv[1])
    return ranked, groups


def _subjects(changes: list[FileChange], category: str, groups: dict[str, list[str]]) -> str:
    """A short noun phrase for what changed, taken from the file names that voted for the category."""
    own = set(groups.get(category, [])) or {c.path for c in changes}
    chosen = sorted((c for c in changes if c.path in own), key=lambda c: -c.size)
    names: list[str] = []
    for fc in chosen:
        stem = fc.stem
        if category == "checkpoint":
            stem = re.sub(r"^test_|[._-]?(test|spec)$", "", stem)
        if stem.lower() in GENERIC_STEMS or not stem:
            parent = os.path.basename(os.path.dirname(fc.path))
            stem = parent or stem
        words = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", stem).replace("_", " ").replace("-", " ").strip().lower()
        if words and words not in names:
            names.append(words)
        if len(names) == 2:
            break
    extra = len(chosen) - len(names)
    phrase = " and ".join(names) if names else "project files"
    if len(names) == 2 and extra > 0:
        phrase = f"{names[0]}, {names[1]} and {extra} more" if extra > 1 else f"{names[0]}, {names[1]} and 1 more"
    return phrase


def suggest_message(changes: list[FileChange], category: str, groups: dict[str, list[str]]) -> str:
    subject = _subjects(changes, category, groups)
    added_symbols = [m.group(1) for fc in changes for t in fc.added_text if (m := NEW_SYMBOL.match(t))]
    verbs = {
        "whack": "add",
        "unbreak": "fix",
        "polish": "improve",
        "brainwave": "implement",
        "experiment": "try out",
        "blueprint": "restructure",
        "scribble": "update docs for" if len(changes) > 1 else "update",
        "tune": "speed up",
        "checkpoint": "add tests for",
    }
    if category == "whack" and added_symbols and len(changes) <= 2:
        subject = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", added_symbols[0]).replace("_", " ").lower()
    if category == "blueprint" and any(c.status == "R" for c in changes):
        moved = [c for c in changes if c.status == "R"][0]
        verbs["blueprint"] = "move"
        subject = os.path.basename(moved.old_path) + " to " + os.path.dirname(moved.path) if os.path.dirname(moved.path) else subject
    msg = f"{verbs[category]} {subject}".strip()
    return msg[:68]


def analyze(changes: list[FileChange]) -> Analysis | None:
    if not changes:
        return None
    ranked, groups = classify(changes)
    category = ranked[0][0]
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    ambiguous = len(ranked) > 1 and second >= 0.7 * ranked[0][1]
    mixed = len([1 for _, v in ranked if v >= 0.2]) >= 2 and len(changes) > 1
    return Analysis(ranked, changes, groups, category, ambiguous, mixed, suggest_message(changes, category, groups))


def split_plan(a: Analysis) -> list[tuple[str, list[str]]]:
    """If the change mixes categories, one commit per category keeps history meaningful."""
    return sorted(a.groups.items(), key=lambda kv: -len(kv[1]))


def diff_excerpt(cwd: str | None = None, limit: int = 12000) -> str:
    out = _git("diff", "--cached", "-U1", "--no-color", "--no-ext-diff", cwd=cwd)
    return out[:limit]
