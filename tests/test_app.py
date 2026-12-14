from tommy.app import build_settings, parse_args


def test_cli_overrides_settings() -> None:
    settings = build_settings(parse_args(["--stt", "whisper", "--barge-in", "speech"]))
    assert settings.stt_backend == "whisper"
    assert settings.barge_in == "speech"


def test_defaults_when_no_flags() -> None:
    settings = build_settings(parse_args([]))
    assert settings.stt_backend == "parakeet"
    assert settings.earcon is True
