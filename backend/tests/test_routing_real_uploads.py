"""Routing checked against plans Gemini actually returned for real uploads (tests/fixtures/real_uploads.json)."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.agents.pipeline_router import looks_like_circuit, sanitize_raw

PLANS = json.loads((Path(__file__).parent / "fixtures" / "real_uploads.json").read_text(encoding="utf-8"))

def as_plan(row):
    clean = sanitize_raw({"title": row["title"], "subject": row["subject"], "concept": row["concept"], "circuit": {"x": 1} if row["circuit"] else None,
                          "parts": [{"name": n} for n in row["parts"]]})
    return SimpleNamespace(title=row["title"], subject=clean["subject"], circuit=clean["circuit"], code="def build(): pass" if row["code"] else None,
                           parts=[SimpleNamespace(name=n) for n in row["parts"]])


@pytest.mark.parametrize("row", PLANS, ids=lambda r: f"{r['title'][:30]}|c={r['circuit']}|code={r['code']}")
def test_every_real_plan_routes_to_the_right_engine(row):
    expected = row["subject"] == "physics" and "circuit" in row["title"].lower()  # a physics diagram titled "...circuit..."
    assert looks_like_circuit(as_plan(row)) is expected


def test_chemistry_with_an_invented_circuit_is_not_a_circuit():
    for title in ("Formation of ester", "Electrochemical Cell (Galvanic Cell)"):
        rows = [r for r in PLANS if r["title"] == title and r["circuit"]]
        assert rows, f"fixture for {title} with a circuit field is missing"
        assert not looks_like_circuit(as_plan(rows[0]))


def test_a_circuit_written_as_code_is_still_a_circuit():
    rows = [r for r in PLANS if r["title"].lower() == "rl circuit with ac source" and r["code"] and not r["circuit"]]
    assert rows and looks_like_circuit(as_plan(rows[0]))


def test_physics_label_on_chemistry_apparatus_is_corrected():
    fixed = sanitize_raw({"title": "Preparation of a gas", "subject": "physics", "concept": "", "parts": [{"name": n} for n in ("Delivery tube", "Boiling tube", "Beaker", "Bunsen burner")]})
    assert fixed["subject"] == "chemistry"
    kept = sanitize_raw({"title": "Lens and prism", "subject": "physics", "concept": "", "parts": [{"name": n} for n in ("Prism", "Beaker", "Test tube", "Solution")]})
    assert kept["subject"] == "physics"  # physics-only words win
