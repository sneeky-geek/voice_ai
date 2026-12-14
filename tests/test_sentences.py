from tommy.tts.sentences import SentenceBuffer


def test_emits_sentences_as_they_complete() -> None:
    buf = SentenceBuffer()
    assert buf.push("Playing Coldplay") == []
    assert buf.push(" now. Enjoy") == ["Playing Coldplay now."]
    assert buf.push("! Anything") == ["Enjoy!"]
    assert buf.flush() == ["Anything"]


def test_first_chunk_splits_at_clause_for_fast_first_audio() -> None:
    buf = SentenceBuffer()
    assert buf.push("You said: open chrome. Done, bye.") == ["You said:", "open chrome."]
    assert buf.flush() == ["Done, bye."]  # only the first chunk splits at a clause


def test_single_word_clause_is_not_split() -> None:
    buf = SentenceBuffer()
    assert buf.push("Okay, playing it now. ") == ["Okay, playing it now."]


def test_decimal_and_thousands_do_not_split() -> None:
    buf = SentenceBuffer()
    assert buf.push("It costs 3.5 thousand rupees. ") == ["It costs 3.5 thousand rupees."]
    buf = SentenceBuffer()
    assert buf.push("About 1,000 flights. ") == ["About 1,000 flights."]


def test_question_with_quote() -> None:
    buf = SentenceBuffer()
    assert buf.push('Did you say "pause?" Okay.') == ['Did you say "pause?"']
    assert buf.flush() == ["Okay."]


def test_flush_empty() -> None:
    assert SentenceBuffer().flush() == []
