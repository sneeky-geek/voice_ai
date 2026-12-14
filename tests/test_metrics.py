from tommy.eval.metrics import normalize, percentile, wer, word_errors


def test_normalize_handles_punctuation_numbers_and_percent() -> None:
    assert normalize("Set volume to 30%.") == ["set", "volume", "to", "30", "percent"]
    assert normalize("set volume to thirty percent") == ["set", "volume", "to", "30", "percent"]
    assert normalize("15 per cent of 2,400") == ["15", "percent", "of", "2400"]


def test_word_errors_counts_sub_ins_del() -> None:
    assert word_errors("play shape of you", "play shape of you") == (0, 4)
    assert word_errors("play shape of you", "play shape of blue") == (1, 4)  # substitution
    assert word_errors("play coldplay", "play cold play") == (2, 2)  # sub + insertion
    assert word_errors("pause the music", "pause music") == (1, 3)  # deletion


def test_corpus_wer() -> None:
    assert wer([("a b c d", "a b c d"), ("a b c d", "a x c d")]) == 1 / 8


def test_percentile() -> None:
    assert percentile([100, 200, 300, 400, 500], 50) == 300
