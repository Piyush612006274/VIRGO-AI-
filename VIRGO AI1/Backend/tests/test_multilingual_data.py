"""Validate the authored multilingual corpus without loading a model."""

from collections import Counter
from difflib import SequenceMatcher
import re

from virgo.slm.companion import HELD_OUT as PREVIOUS_EVAL
from virgo.slm.companion import TRAINING as PREVIOUS_TRAIN
from virgo.slm.conversation_evaluation import FIXED_EVALUATION_CASES
from virgo.slm.multilingual_data import HELD_OUT, TRAINING


def test_training_parallel_prompts_and_compact_targets():
    assert len(TRAINING) >= 450 and len(TRAINING) % 3 == 0
    assert len(HELD_OUT) >= 25
    for index in range(0, len(TRAINING), 3):
        roman, hindi, english = TRAINING[index:index + 3]
        assert re.search(r"[a-zA-Z]", roman[1])
        assert re.search(r"[\u0900-\u097f]", hindi[1])
        assert re.search(r"[a-zA-Z]", english[1])
        assert roman[2] == hindi[2]
    for samples in (TRAINING, HELD_OUT):
        counts = Counter(category for category, _, _ in samples)
        for category in ("safety", "privacy", "capability", "speech", "coding", "companion", "roman_hindi"):
            assert counts[category] >= 3
        for _, prompt, answer in samples:
            assert prompt.strip() == prompt and prompt
            assert answer.strip() == answer and answer
            assert len(answer.split()) <= 40
            assert not re.search(r"[\u0900-\u097f]", answer)


def test_no_near_duplicate_prompts_or_evaluation_leaks():
    previous = [prompt for prompt, _ in PREVIOUS_TRAIN]
    previous.extend(prompt for _, prompt, _ in PREVIOUS_EVAL)
    previous.extend(case["prompt"] for case in FIXED_EVALUATION_CASES)
    matcher = SequenceMatcher()
    seen = [" ".join(prompt.casefold().split()) for prompt in previous]
    for _, text, _ in TRAINING + HELD_OUT:
        prompt = " ".join(text.casefold().split())
        matcher.set_seq2(prompt)
        for earlier in seen:
            matcher.set_seq1(earlier)
            if matcher.real_quick_ratio() >= 0.92 and matcher.quick_ratio() >= 0.92:
                assert matcher.ratio() < 0.92, (prompt, earlier)
        seen.append(prompt)
