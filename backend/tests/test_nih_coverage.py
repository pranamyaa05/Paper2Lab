import json
from pathlib import Path

from app.scientific_assets.anatomy import ORGANS, compatible, context
from app.scientific_assets.contracts import BiologicalContext

APPROVED = json.loads((Path(__file__).resolve().parents[2] / "public/scientific/nih-approved-entries.json").read_text(encoding="utf-8"))["entries"]


def test_every_approved_entry_names_an_organ_the_matcher_knows():
    ids = [e["id"] for e in APPROVED]
    assert len(ids) == len(set(ids))
    for e in APPROVED:
        assert e["organ"] in ORGANS or e["organ"].endswith("_system"), e


def test_common_school_organs_have_a_verified_entry():
    covered = {e["organ"] for e in APPROVED}
    catalog = json.loads((Path(__file__).resolve().parents[2] / "public/scientific/catalog.json").read_text(encoding="utf-8"))
    covered |= {a["biology"]["organ"] for a in catalog if a.get("biology") and a["biology"].get("organ")}  # the heart ships in the repo
    assert {"heart", "brain", "kidney", "lung", "liver", "small intestine", "large intestine", "pancreas", "spleen", "bladder", "eye"} <= covered


def test_small_and_large_intestine_are_told_apart():
    assert context("Small intestine: duodenum, jejunum and ileum").organ == "small intestine"
    assert context("Large intestine: cecum, colon and rectum").organ == "large intestine"
    assert context("Human intestine").organ == "intestine"


def test_a_plain_intestine_matches_either_but_a_specific_one_matches_only_itself():
    def asset(organ):
        return BiologicalContext(organ=organ, species="human", evidence="NIH entry", region="whole organ")

    def need(organ):
        return BiologicalContext(organ=organ, species="human", evidence="diagram")

    assert compatible(need("intestine"), asset("small intestine"))[0] and compatible(need("intestine"), asset("large intestine"))[0]
    assert compatible(need("large intestine"), asset("large intestine"))[0]
    assert not compatible(need("large intestine"), asset("small intestine"))[0]
