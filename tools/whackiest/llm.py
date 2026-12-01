"""Optional AI refinement. Used only when GEMINI_API_KEY is set; the staged diff is then sent to Gemini.

Without a key (or on any error) the hook falls back to the built-in classifier, so it never blocks a commit.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from classify import PREFIXES, Analysis, diff_excerpt

MODEL = os.environ.get("WHACK_MODEL", "gemini-2.5-flash-lite")

PROMPT = """You write git commit messages in the wHACKiest convention: "<prefix>: <description>".
Prefixes: {prefixes}.
Pick the ONE prefix that best fits the staged change, and write a short lowercase description (max 60 chars, imperative, no full stop) of what actually changed.
A rule-based guess is {guess!r} but you may disagree. If the change clearly spans several categories, set "split" to a list of the categories.
Reply as JSON: {{"prefix": "...", "message": "...", "split": []}}

Files: {files}

Diff:
{diff}
"""


def enabled() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY")) and os.environ.get("WHACK_NO_AI") != "1"


def refine(a: Analysis, cwd: str | None = None, timeout: float = 12.0) -> tuple[str, str] | None:
    """Return (prefix, description) from Gemini, or None when unavailable."""
    if not enabled():
        return None
    body = {
        "contents": [
            {
                "parts": [
                    {
                        "text": PROMPT.format(
                            prefixes=", ".join(f"{p} ({d})" for p, d in PREFIXES.items()),
                            guess=f"{a.category}: {a.message}",
                            files=", ".join(c.path for c in a.changes[:25]),
                            diff=diff_excerpt(cwd),
                        )
                    }
                ]
            }
        ],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    req = urllib.request.Request(url, json.dumps(body).encode(), {"content-type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
        out = json.loads(data["candidates"][0]["content"]["parts"][0]["text"])
        prefix, message = str(out["prefix"]).strip().lower(), str(out["message"]).strip().rstrip(".")
        if prefix not in PREFIXES or not message:
            return None
        if message.lower().startswith(prefix + ":"):
            message = message[len(prefix) + 1 :].strip()
        return prefix, message[:72]
    except (urllib.error.URLError, OSError, KeyError, IndexError, ValueError, json.JSONDecodeError):
        return None
