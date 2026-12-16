"""Builds shortcuts/Tommy Timer.shortcut, which lets Tommy start timers in the Clock app.

    uv run python scripts/make_timer_shortcut.py

Only needed if the shortcut changes. Apple's `shortcuts sign` signs the file so that any
Mac can open it; it holds no personal data, only "start a timer for <input> seconds".
"""

from __future__ import annotations

import plistlib
import subprocess
import tempfile
from pathlib import Path

from tommy.models import REPO_ROOT
from tommy.skills.reminders import TIMER_SHORTCUT

NUMBER = "6C1B7C0E-3B7B-4B5E-9C57-1D7B0A5E0001"  # names the first step's result


def attachment(value: dict[str, str]) -> dict[str, object]:
    return {"Value": value, "WFSerializationType": "WFTextTokenAttachment"}


SECONDS = {
    "Value": {
        "Magnitude": attachment(
            {"Type": "ActionOutput", "OutputUUID": NUMBER, "OutputName": "Numbers"}
        ),
        "Unit": "sec",
    },
    "WFSerializationType": "WFQuantityFieldValue",
}

SHORTCUT = {
    "WFWorkflowActions": [
        {
            "WFWorkflowActionIdentifier": "is.workflow.actions.detect.number",
            "WFWorkflowActionParameters": {
                "UUID": NUMBER,
                "WFInput": attachment({"Type": "ExtensionInput"}),
            },
        },
        {
            "WFWorkflowActionIdentifier": "is.workflow.actions.timer.start",
            "WFWorkflowActionParameters": {
                # macOS 26 reads "duration", older versions "WFDuration".
                "duration": SECONDS,
                "WFDuration": SECONDS,
            },
        },
    ],
    "WFWorkflowClientVersion": "2607.0.2",
    "WFWorkflowMinimumClientVersion": 900,
    "WFWorkflowMinimumClientVersionString": "900",
    "WFWorkflowIcon": {
        "WFWorkflowIconStartColor": 463140863,
        "WFWorkflowIconGlyphNumber": 59771,
    },
    "WFWorkflowImportQuestions": [],
    "WFWorkflowInputContentItemClasses": ["WFNumberContentItem", "WFStringContentItem"],
    "WFWorkflowTypes": [],
}


def main() -> None:
    out = REPO_ROOT / "shortcuts" / f"{TIMER_SHORTCUT}.shortcut"
    out.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / f"{TIMER_SHORTCUT}.shortcut"
        raw.write_bytes(plistlib.dumps(SHORTCUT, fmt=plistlib.FMT_BINARY))
        subprocess.run(
            ["shortcuts", "sign", "--mode", "anyone", "--input", str(raw), "--output", str(out)],
            check=True,
        )
    print(out)


if __name__ == "__main__":
    main()
