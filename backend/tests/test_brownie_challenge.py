"""Tests for Brownie Challenge 1: Intelligent Commit Classifier & Personalized README Generator."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load(rel_path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_commit_classifier_all_categories_and_ambiguity():
    mod = _load("scripts/hooks/classify_commit.py", "classify_commit")

    # Documentation
    ranked_doc, _ = mod.score_diff([("M", "README.md")], "+Updated install guide")
    assert ranked_doc[0][0] == "scribble"

    # Tests
    ranked_test, _ = mod.score_diff([("A", "backend/tests/test_new.py")], "+assert ok\n+pytest.raises")
    assert ranked_test[0][0] == "checkpoint"

    # AI / ML
    ranked_ai, _ = mod.score_diff([("M", "backend/app/agents/vision.py")], "+prompt\n+gemini\n+schema")
    assert ranked_ai[0][0] == "brainwave"

    # Performance vs Bugfix ambiguity handling
    ranked_mix, desc = mod.score_diff(
        [("M", "backend/app/core/efficiency.py")],
        "+fix retry crash\n+cache fast batch latency",
    )
    assert ranked_mix[0][0] in {"unbreak", "tune"}
    assert desc


def test_readme_generator_personalizes_and_preserves_custom_sections(tmp_path: Path):
    gen = _load("scripts/generate_readme.py", "generate_readme")

    # Test Fintech repo detection & adaptation
    fintech_repo = tmp_path / "payflow"
    (fintech_repo / "src").mkdir(parents=True)
    (fintech_repo / "PROBLEM_STATEMENT.md").write_text("Instant settlement wallet and invoice ledger API.\n", encoding="utf-8")
    (fintech_repo / "src" / "api.py").write_text(
        "@router.post('/payments/settle')\ndef settle():\n    # idempotency and signature validation\n    pass\n",
        encoding="utf-8",
    )
    prof = gen.analyze_repository(fintech_repo)
    assert "fintech" in prof.categories
    block = gen.render_personalized_block(prof, use_ai=False)
    assert "Financial Workflows & Security Controls" in block
    assert "idempotency" in block

    # Custom user documentation outside markers is preserved across updates
    existing = "# PayFlow\n\nCustom Security Notes that must survive.\n"
    merged = gen.merge_readme(existing, block, prof)
    assert "Custom Security Notes that must survive." in merged
    assert "<!-- readme-gen:start -->" in merged
    merged2 = gen.merge_readme(merged, gen.render_personalized_block(prof, use_ai=False), prof)
    assert merged2.count("<!-- readme-gen:start -->") == 1
    assert "Custom Security Notes that must survive." in merged2
