"""Triage: a saved real turn becomes an eval case with its audio."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import numpy as np
import soundfile as sf

from tommy.eval.cases import CASES_PATH, load_cases
from tommy.pipeline import TurnRecord
from tommy.telemetry.trace import TurnTrace
from tommy.telemetry.turn_log import TurnLogger


def triage() -> ModuleType:
    path = Path(__file__).parents[1] / "evals" / "triage.py"
    spec = importlib.util.spec_from_file_location("triage", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_logger_saves_turn_audio_only_when_asked(tmp_path: Path) -> None:
    audio = np.full(1600, 1000, np.int16)
    rec = TurnRecord(trace=TurnTrace(), transcript="open crown", audio=audio)

    TurnLogger(tmp_path / "off.jsonl", [])(rec)
    assert "audio" not in json.loads((tmp_path / "off.jsonl").read_text())

    TurnLogger(tmp_path / "on.jsonl", [], audio_dir=tmp_path / "wav")(rec)
    entry = json.loads((tmp_path / "on.jsonl").read_text())
    saved, rate = sf.read(entry["audio"], dtype="int16")
    assert rate == 16_000 and np.array_equal(saved, audio)


def test_add_case_appends_yaml_and_copies_audio(tmp_path: Path) -> None:
    t = triage()
    cases = tmp_path / "cases.yaml"
    cases.write_text(CASES_PATH.read_text())
    wav = tmp_path / "turn.wav"
    sf.write(wav, np.zeros(1600, np.int16), 16_000)
    turn = {"turn_id": "abc", "audio": str(wav)}

    kw = dict(cases_path=cases, audio_dir=tmp_path / "audio")
    first = t.add_case(turn, text='play "blinding lights"', intent="media.play",
                       args={"query": "blinding lights"}, tags=["fast-path"], **kw)  # fmt: skip
    second = t.add_case(turn, text="open chrome", intent="system.open_app",
                        args={"app": "Google Chrome"}, tags=[], **kw)  # fmt: skip

    assert (first.id, second.id) == ("real-001", "real-002")
    loaded = {c.id: c for c in load_cases(cases)}
    assert loaded["real-001"].text == 'play "blinding lights"'
    assert loaded["real-001"].tags == ["real", "fast-path"]
    assert len(loaded) == len(load_cases()) + 2
    assert (tmp_path / "audio" / "real-002.wav").exists()
