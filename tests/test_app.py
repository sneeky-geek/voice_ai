import pytest

from tommy.app import main


def test_main_runs(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert "Tommy" in capsys.readouterr().out
