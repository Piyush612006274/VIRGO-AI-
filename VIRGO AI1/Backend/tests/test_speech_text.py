from virgo.capabilities.voice.speech_text import reading_segments, speech_segments


def test_long_answers_fit_tts_without_losing_words():
    text = ("This is a spoken sentence. " * 70).strip()
    segments = speech_segments(text)
    assert all(0 < len(part) <= 420 for part in segments)
    assert " ".join(segments) == text


def test_hindi_sentences_and_unbroken_text_fit_tts():
    text = "नमस्ते। मैं आपकी मदद कर सकती हूँ। " * 40
    segments = speech_segments(text)
    assert all(len(part) <= 420 for part in segments)
    assert " ".join(segments) == " ".join(text.split())
    assert "".join(speech_segments("अ" * 1500)) == "अ" * 1500


def test_long_scripture_reading_splits_on_paragraphs_and_preserves_words():
    text = "बालकाण्ड आरम्भ।\n\nसुंदरकांड पाठ॥\nअगला दोहा। " * 80
    chunks = reading_segments(text)
    assert len(chunks) > 1
    assert all(0 < len(chunk) <= 360 for chunk in chunks)
    assert " ".join(chunks) == " ".join(text.split())
