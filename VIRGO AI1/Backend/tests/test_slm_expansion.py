"""Standalone integrity checks for the additional authored data pack."""
import re
from collections import Counter
from datetime import datetime, timedelta
from math import ceil

from virgo.slm.expansion import training_examples


def test_expansion_is_reproducible_and_multilingual():
    rows = list(training_examples())
    assert len(rows) >= 800
    assert rows == list(training_examples())
    counts = Counter(kind for kind, _, _ in rows)
    assert set(counts) >= {
        "science", "coding", "safety", "conversation", "speech",
        "translation", "household", "planning",
    }
    assert min(counts.values()) >= 30
    prompts = set()
    script_counts = Counter()
    for category, prompt, reply in rows:
        assert prompt == prompt.strip() and 0 < len(prompt) <= 160
        assert reply == reply.strip() and 0 < len(reply.split()) <= 32
        key = tuple(re.findall(r"[\u0900-\u0963]+|\w+|[+*/-]", prompt.casefold()))
        assert key and key not in prompts
        prompts.add(key)
        if re.search(r"[\u0900-\u097f]", prompt):
            script_counts[category] += 1
        assert not re.search(r"[\u0900-\u097f]", reply)
    assert all(script_counts[category] >= 10 for category in counts)
    assert len({reply for _, _, reply in rows}) >= 300


def test_parallel_scenarios_and_bidirectional_translations():
    by_prompt = {q: a for _, q, a in training_examples()}
    assert by_prompt["Set it for six."].endswith("morning or evening?")
    assert by_prompt["इसे छह बजे के लिए रखो।"] == by_prompt[
        "Isko chhe baje ke liye rakhna."
    ]
    assert by_prompt["Translate into Hindi: This seat is empty."] == "Ye seat khaali hai."
    assert by_prompt["Translate to English: Ye seat khaali hai."] == "This seat is empty."
    assert by_prompt["अंग्रेज़ी में कैसे कहेंगे: यह सीट खाली है।"] == "This seat is empty."
    assert by_prompt["Evaluate sorted([14, -3, 6]) in Python."] == "[-3, 6, 14]"
    assert by_prompt["Python mein print('coffee'.count('e')) ka output batao."] == "2"


def test_planning_answers_respect_clock_and_rounding():
    classes = seating = 0
    for kind, question, reply in training_examples():
        if kind != "planning":
            continue
        if question.startswith("A class starts"):
            start, duration = re.findall(r"\d+:\d+|\d+", question)
            expected = datetime.strptime(start, "%H:%M") + timedelta(minutes=int(duration))
            assert expected.strftime("%H:%M") == reply
            classes += 1
        elif question.startswith("I need seats"):
            people, seats = map(int, re.findall(r"\d+", question))
            assert int(reply.split()[0]) == ceil(people / seats)
            seating += 1
    assert min(classes, seating) >= 8
