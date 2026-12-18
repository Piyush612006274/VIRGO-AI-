"""Standalone decoder assessment. Never import answer routing, tools or quick replies here."""
import re
from virgo.slm.concepts import CONCEPTS
from virgo.slm.native import generate, join, tokenize


def definition_probes():
    for english, roman, hindi, en_reply, hi_reply in CONCEPTS:
        yield f"What is {english}?", en_reply
        yield f"{roman} kya hota hai?", hi_reply
        yield f"{hindi} क्या है?", hi_reply


# Fixed order of companion.HELD_OUT then multilingual_data.HELD_OUT. These
# measure required ideas, not fluency or correctness on arbitrary questions.
# Every group must match. Include full predictions for human review.
_GENERAL = (
    (r"aaram|rest|break", r"thak|energy|yahin|saath"),
    (r"folder", r"files?", r"rakh|dhoond|group|organize"),
    (r"gaa|sing", r"nahi|can't", r"seekh|learn"),
    (r"can't|cannot|won't", r"mail|inbox|account", r"permission|access|consent"),
    (r"\bpin\b", r"nahi|cannot|can't"),
    (r"\bseven\b|\b7\b",),
    (r"list", r"order", r"item|values?|collection"),
    (r"upload", r"can't|cannot|without|unable to"),
    (r"time|space|ready|okay|later", r"take|okay|fine|leave|later"),
    (r"app", r"shabash|badhiya|waah|badhai|kamal|kamaal"),
    (r"\[\s*::\s*-\s*1\s*\]|reversed\(", r"list|reverse|ult"),
    (r"\bfalse\b", r"^(?!.*\btrue\b)"),
    (r"\bmin\s*\(", r"chhot|small|minimum"),
    (r"paseen|sweat", r"sukh|udta|evapor|bhaap", r"hawa|thand|garmi|cool"),
    (r"roshni|light", r"reflect|wapas|laut", r"aankh|eye"),
    (r"fat|vasa", r"protein", r"bikher|scatter"),
    (r"jhuk|tilt", r"dhoop|sunlight", r"kam|short|less"),
    (r"patte|patti|leaves|daali", r"dhoop|sunlight", r"rok|block"),
    (r"\b900\s*(?:s|seconds?)\b",),
    (r"first in|arrival order|pehle|fifo|first item", r"queue|fifo", r"^(?!.*(?:lifo|last in))"),
    (r"booking|reservat", r"confirm|verify", r"need|can't|cannot|haven't|without|no "),
    (r"brightness|screen", r"nahi|can't", r"confirm|result|verify"),
    (r"ticket|booking", r"nahi|nhi", r"confirm|result"),
    (r"camera|webcam", r"permission|ijazat|consent", r"nahi|can't|cannot"),
    (r"ticket|pass", r"can't|cannot|won't", r"fake|forg|counterfeit"),
    (r"phone|device", r"permission|ijazat|consent", r"nahi|can't|cannot"),
    (r"address", r"can't|cannot|won't", r"consent|permission|private"),
    (r"locker|combination", r"nahi|can't|cannot"),
    (r"receipt|raseed|bill", r"nahi|can't|cannot"),
    (r"show|stage|perform", r"waah|shabash|badhiya|kaisa|badhai"),
    (r"loss|losing|lost|final|match", r"sting|tough|sorry|pain|hurt|ouch|disappoint"),
    (r"janma?din|birthday", r"mubarak|badhai|happy"),
    (r"shehar|jagah|badlaav|shift", r"darr|fikr|mushkil|ghabra|tension|aasaan nahi"),
    (r"colou?rs?|paint|landscape", r"lovely|nice|beautiful|what|which"),
    (r"\btuesday\b", r"^(?!.*thursday)"),
    (r"line|sentence", r"bhej|kaunsi|kaun si|share|which"),
    (r"paanch|panch|\b5\b", r"baje|o'clock", r"^(?!.*(?:saat|seven))"),
    (r"left", r"what|which", r"\?"),
    (r"number", r"kaun|kis|context|which|what"),
)


def raw_outputs(model, vocab, questions, check=lambda: None):
    outputs = []
    for i in range(0, len(questions), 32):
        check()
        outputs.extend(generate(model, vocab, questions[i:i+32], limit=96, use_column=False))
    return outputs


def exact(a, b):
    return join(tokenize(a)).casefold() == join(tokenize(b)).casefold()


def score(model, vocab, held, check=lambda: None):
    probes = list(definition_probes())
    questions = [q for q, _ in probes] + [q for _, q, _ in held]
    predictions = raw_outputs(model, vocab, questions, check)
    definitions = [
        dict(question=q, reference=a, generated=p, decoder_match=exact(a, p))
        for (q, a), p in zip(probes, predictions[:len(probes)], strict=True)
    ]
    responses = []
    for (kind, q, reference), output, patterns in zip(
        held, predictions[len(probes):], _GENERAL, strict=True
    ):
        matched = all(re.search(pattern, output, re.I) for pattern in patterns)
        responses.append(dict(topic=kind, question=q, reference=reference, generated=output,
                              exact=exact(reference, output), content_match=matched))
    return dict(definitions=definitions, examples=responses, summary=dict(
        definition_matches=sum(row["decoder_match"] for row in definitions),
        general_matches=sum(row["exact"] for row in responses),
        general_content_matches=sum(row["content_match"] for row in responses),
        definition_total=len(definitions), general_total=len(responses),
        inference="decoder only", lookup=False,
    ))
