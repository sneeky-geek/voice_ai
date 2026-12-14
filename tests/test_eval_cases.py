from pathlib import Path

import pytest
from pydantic import ValidationError

from tommy.eval.cases import load_cases
from tommy.intents import Intent, Tier, tier_of


def test_seed_set_loads_and_is_large_enough() -> None:
    cases = load_cases()
    assert len(cases) >= 100


def test_every_intent_has_at_least_one_case() -> None:
    covered = {c.intent for c in load_cases()}
    assert covered == set(Intent)


def test_tier2_tag_matches_intent_tier() -> None:
    for case in load_cases():
        is_tier2 = tier_of(case.intent) is Tier.IRREVERSIBLE
        assert ("tier2" in case.tags) == is_tier2, case.id


def test_duplicate_ids_rejected(tmp_path: Path) -> None:
    path = tmp_path / "cases.yaml"
    path.write_text(
        "cases:\n"
        "  - {id: sys-001, text: open chrome, intent: system.open_app}\n"
        "  - {id: sys-001, text: open safari, intent: system.open_app}\n"
    )
    with pytest.raises(ValidationError, match="duplicate"):
        load_cases(path)


def test_unknown_intent_rejected(tmp_path: Path) -> None:
    path = tmp_path / "cases.yaml"
    path.write_text("cases:\n  - {id: sys-001, text: fly me, intent: rocket.launch}\n")
    with pytest.raises(ValidationError):
        load_cases(path)
