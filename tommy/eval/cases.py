"""Eval case schema and loader for evals/cases.yaml.

Each case is one spoken command with the intent and arguments Tommy should
extract. Audio for a case lives at evals/audio/<id>.wav (recorded with
evals/record.py) and is optional: text-only cases still test the router.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from tommy.intents import Intent

REPO_ROOT = Path(__file__).resolve().parents[2]
CASES_PATH = REPO_ROOT / "evals" / "cases.yaml"
AUDIO_DIR = REPO_ROOT / "evals" / "audio"

ArgValue = str | int | bool


class EvalCase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=r"^[a-z]+-\d{3}$")
    text: str = Field(min_length=1)
    intent: Intent
    args: dict[str, ArgValue] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)

    @property
    def audio_path(self) -> Path:
        return AUDIO_DIR / f"{self.id}.wav"

    @property
    def has_audio(self) -> bool:
        return self.audio_path.exists()


class EvalSet(BaseModel):
    cases: list[EvalCase]

    @model_validator(mode="after")
    def _unique_ids(self) -> EvalSet:
        counts = Counter(c.id for c in self.cases)
        dupes = [case_id for case_id, n in counts.items() if n > 1]
        if dupes:
            raise ValueError(f"duplicate case ids: {sorted(dupes)}")
        return self


def load_cases(path: Path = CASES_PATH) -> list[EvalCase]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return TypeAdapter(EvalSet).validate_python(raw).cases
