#!/usr/bin/env python3
"""wHACKiest git hooks.

  pre-commit          look at the staged changes, show how they were classified, warn if they mix categories
  prepare-commit-msg  suggest "<prefix>: <description>"; the developer accepts, edits or switches the type
  commit-msg          make sure the final message follows the convention

Everything is advisory except commit-msg, and `git commit --no-verify` skips all of it.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import llm  # noqa: E402
from classify import MESSAGE_RE, PREFIXES, Analysis, analyze, split_plan, staged_changes  # noqa: E402

BOLD, DIM, RESET = "\033[1m", "\033[2m", "\033[0m"


def _tty():
    if os.environ.get("WHACK_NONINTERACTIVE") == "1":
        return None
    try:
        return open("/dev/tty", "r+")
    except OSError:
        return None


def _say(tty, text: str = "") -> None:
    print(text, file=tty or sys.stderr)


def _ask(tty, prompt: str) -> str:
    tty.write(prompt)
    tty.flush()
    return tty.readline().strip()


def _bars(a: Analysis) -> str:
    return "  ".join(f"{p} {round(s * 100)}%" for p, s in a.ranked[:4])


def build(cwd: str | None = None) -> Analysis | None:
    a = analyze(staged_changes(cwd))
    if a is None:
        return None
    better = llm.refine(a, cwd)
    if better:
        prefix, message = better
        a.message = message
        if prefix != a.category:
            # the AI disagreed with the rules: respect it, but keep the rules' pick as an alternative
            a.ranked = [(prefix, max(a.ranked[0][1], 0.5))] + [r for r in a.ranked if r[0] != prefix]
            a.category = prefix
    return a


def show(a: Analysis, tty=None) -> None:
    _say(tty, f"{BOLD}wHACKiest{RESET}  {len(a.changes)} file(s) staged  →  {BOLD}{a.category}{RESET} ({PREFIXES[a.category]})")
    _say(tty, f"{DIM}  {_bars(a)}{RESET}")
    if a.mixed:
        _say(tty, f"{DIM}  This change touches several categories. Splitting keeps history clear:{RESET}")
        for cat, files in split_plan(a):
            shown = ", ".join(files[:3]) + (f" +{len(files) - 3} more" if len(files) > 3 else "")
            _say(tty, f"{DIM}    {cat:<10} {shown}{RESET}")


def pre_commit() -> int:
    a = build()
    if a is None:
        return 0
    show(a)
    return 0


def _choose_type(tty, a: Analysis) -> str:
    _say(tty, "  Pick a type:")
    names = list(PREFIXES)
    for i, p in enumerate(names, 1):
        _say(tty, f"    {i}. {p:<10} {PREFIXES[p]}")
    pick = _ask(tty, "  number or name: ")
    if pick.isdigit() and 1 <= int(pick) <= len(names):
        return names[int(pick) - 1]
    return pick if pick in PREFIXES else a.category


def prepare_commit_msg(path: str, source: str = "") -> int:
    if source in {"merge", "squash", "commit", "message"}:
        return 0  # amend, merge, or the developer already wrote -m: commit-msg will validate it
    try:
        existing = [ln for ln in open(path).read().splitlines() if ln.strip() and not ln.startswith("#")]
    except OSError:
        existing = []
    if existing:
        return 0
    a = build()
    if a is None:
        return 0
    tty = _tty()
    prefix, desc = a.category, a.message
    if tty:
        _say(tty)
        show(a, tty)
        alts = [p for p in a.top if p != prefix]
        if a.ambiguous and alts:
            _say(tty, f"  {BOLD}This could also be:{RESET} " + ", ".join(alts))
        while True:
            _say(tty, f"\n  suggested:  {BOLD}{prefix}: {desc}{RESET}")
            ans = _ask(tty, "  [Enter] use it   [e] edit text   [t] change type   [a] skip suggestion > ").lower()
            if ans == "":
                break
            if ans == "e":
                new = _ask(tty, "  description: ")
                desc = new or desc
            elif ans == "t":
                prefix = _choose_type(tty, a)
            elif ans == "a":
                return 0
        tty.close()
    note = ["", "# wHACKiest suggestion. Edit the first line freely; it must look like '<prefix>: <description>'."]
    note.append("# Types: " + ", ".join(PREFIXES))
    if a.mixed:
        note.append("# This commit mixes categories (" + ", ".join(f"{c}: {len(f)}" for c, f in split_plan(a)) + "). Consider splitting it.")
    with open(path, "w") as fh:
        fh.write(f"{prefix}: {desc}\n" + "\n".join(note) + "\n")
    return 0


def commit_msg(path: str) -> int:
    lines = [ln for ln in open(path).read().splitlines() if ln.strip() and not ln.startswith("#")]
    first = lines[0] if lines else ""
    if first.startswith(("Merge ", "Revert ", "fixup!", "squash!")) or MESSAGE_RE.match(first):
        return 0
    a = analyze(staged_changes())
    guess = f"{a.category}: {first}" if a and first else "<prefix>: <description>"
    print(f"\n{BOLD}wHACKiest:{RESET} commit message must look like '<prefix>: <description>'.", file=sys.stderr)
    print(f"  prefixes: {', '.join(PREFIXES)}", file=sys.stderr)
    print(f"  maybe:    {guess}", file=sys.stderr)
    tty = _tty()
    if tty and a and first:
        ans = _ask(tty, f"  use '{guess}'? [Y/n] ").lower()
        tty.close()
        if ans in ("", "y", "yes"):
            rest = open(path).read().split("\n", 1)
            with open(path, "w") as fh:
                fh.write(guess + "\n" + (rest[1] if len(rest) > 1 else ""))
            return 0
    print("  (use `git commit --no-verify` to skip this check)", file=sys.stderr)
    return 1


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    stage = argv[1]
    if stage == "pre-commit":
        return pre_commit()
    if stage == "prepare-commit-msg" and len(argv) >= 3:
        return prepare_commit_msg(argv[2], argv[3] if len(argv) > 3 else "")
    if stage == "commit-msg" and len(argv) >= 3:
        return commit_msg(argv[2])
    if stage == "suggest":  # `python hooks.py suggest` prints the suggestion for whatever is staged
        a = build()
        if a:
            show(a)
            print(f"{a.category}: {a.message}")
        else:
            print("nothing staged")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
