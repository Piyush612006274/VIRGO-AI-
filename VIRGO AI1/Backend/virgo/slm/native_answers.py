"""Local answer verification and bounded tools, separate from raw LM scoring."""
import ast
import re
from collections import Counter
from decimal import Decimal
from functools import lru_cache
from math import log

from virgo.slm.dialogue import question_without_address, short_reply
from virgo.slm.native import generate, normalized_question, predict_addition, tokenize
from virgo.slm.quick_replies import quick_reply


_SECONDS = {unit: seconds for seconds, units in (
    (1, "second seconds sec secs सेकंड"),
    (60, "minute minutes min mins मिनट"),
    (3600, "hour hours hr hrs ghanta ghante घंटे घंटा"),
    (86400, "day days din दिन"),
    (604800, "week weeks hafta hafte saptah सप्ताह हफ्ते हफ्ता"),
) for unit in units.split()}
_QUANTITIES = {"a": "1", "an": "1", "one": "1", "ek": "1", "एक": "1",
               "half": "0.5", "aadha": "0.5", "आधा": "0.5", "quarter": "0.25"}


def duration(text):
    """Convert fixed time units. Avoid approximating calendar months and years."""
    text = " ".join(text.casefold().split())
    text = re.sub(r"^(?:convert |please convert |a (?=quarter|half))", "", text)
    text = re.sub(r"\b(?:half|quarter) (?:of )?(?:a|an) ", lambda m: m[0].split()[0] + " ", text)
    text = re.sub(r"^(how many \S+ (?:are )?in )a (quarter|half) ", r"\1\2 ", text)
    if m := re.fullmatch(r"how many (\S+) (?:are )?in (?:(\S+) )?(\S+)", text):
        target, number, source = m.groups()
    elif m := re.fullmatch(r"(?:(\S+) )?(\S+) (?:to|in|mein kitne|me kitne|में कितने) (\S+)(?: (?:hai|hain|हैं))?", text):
        number, source, target = m.groups()
    else:
        return None
    number = _QUANTITIES.get(number, number or "1")
    if source not in _SECONDS or target not in _SECONDS or not re.fullmatch(r"\d{1,9}(?:\.\d{1,4})?", number):
        return None
    result = Decimal(number) * _SECONDS[source] / _SECONDS[target]
    return format(result.normalize(), "f") + " " + target


def numeric_answer(text):
    """Accept only a single calculation or a length of a literal flat sequence."""
    if len(text) > 256:
        return None
    value = re.sub(r"(?i)[?.!]\s*(?:reply with (?:the |a )?number|number only|just the answer)\.?$", "", text)
    value = value.rstrip("?.!। ").strip()
    if converted := duration(value):
        return converted
    if re.search(r"\d", value):
        calc = quick_reply(value)
        if calc and re.fullmatch(r"-?\d+(?:\.\d+)?", calc):
            return calc
    match = re.fullmatch(
        r"(?i)(?:what does |what is |evaluate |print )?len\((.+)\)(?: return| give)?", value
    )
    if match and re.fullmatch(r"""[\w\s'".,\[\]()-]+""", match[1]):
        try:
            data = ast.literal_eval(match[1])
        except (ValueError, SyntaxError, RecursionError):
            return None
        if isinstance(data, (list, tuple, str)):
            return str(len(data))
    return None


_FILLER = set("is the a an what please tell me in how do you of i to s explain simple words one line answer hindi roman mein mujhe bhi kyon kyun se hai ki ka ko ke aur hain batao samjhao ek kya kis liye kar do virgo".split())


def terms(text):
    aliases = {"pani": "paani", "zaruri": "zaroori", "jaruri": "zaroori",
               "important": "zaroori", "zarurat": "zaroori", "need": "zaroori",
               "rajdhani": "capital", "bharat": "india", "hindustan": "india",
               "kaunsi": "which", "kaunsa": "which", "roshni": "light",
               "chand": "moon", "chaand": "moon", "kaise": "how", "chamakta": "light"}
    words = set()
    for token in tokenize(text.casefold()):
        token = token.removesuffix("'s")
        if token.isalnum() or re.fullmatch(r"[\u0900-\u0963]+", token):
            words.add(aliases.get(token, token))
    return words - _FILLER - {"par", "kahan", "kahaan", "aati", "aata", "which", "bolo",
                              "name", "naam", "city", "does", "for", "bata", "dogi",
                              "hota", "hoti", "ha", "define", "mean", "means", "meaning",
                              "matlab", "samjha", "baare", "about", "किसे", "है", "क्या",
                              "का", "मतलब", "होता", "होती", "समझाओ", "के", "बारे", "में", "मुझे", "बताओ"}


def _hindi(text):
    return bool(re.search(
        r"[\u0900-\u097f]|\b(?:hai|kya|mujhe|batao|kyun|kaise|ka|ki|karo|hoon|mein|se|ho|par|ko|kab|kaam|kaun|samjha|samjhao|matlab)\b",
        text, re.I,
    ))


@lru_cache(maxsize=2)
def _reference_terms(examples, hindi):
    # Cache only the public training set, never a user's text.
    pairs = [(terms(q), a) for _, q, a in examples if _hindi(q) == hindi]
    counts = Counter(t for words, _ in pairs for t in words)
    return pairs, counts


def nearest(text, examples):
    query = terms(text)
    hindi = _hindi(text)
    exact = text.casefold().strip().rstrip("?.!।")
    for _, q, reply in examples:
        if q.casefold().rstrip("?.!।") == exact:
            return 1., reply
    # Fuzzy matching a different quantity or expression can change the result.
    if not query or re.search(r"\d|\b(?:quarter|half|aadha|double|twice)\b", text, re.I):
        return 0., ""
    pairs, counts = _reference_terms(tuple(map(tuple, examples)), hindi)

    def weight(tokens):
        return sum(log((len(pairs)+1)/(counts[t]+1)) + 1 for t in tokens)

    query_weight = weight(query)
    best = (0., "")
    for words, reply in pairs:
        common = query & words
        if not common:
            continue
        score = 2 * weight(common) / (query_weight + weight(words))
        if score > best[0]:
            best = score, reply
    return best


def neural_response(model, vocab, text, cancellation=None):
    """Revision 2 decoder and arithmetic, with no training-example retrieval."""
    tokens = normalized_question(text)
    if not tokens:
        return "I didn't catch any words. Could you repeat your question?", "clarification"
    if re.search(r"\d", text) and re.search(r"\+|\bplus\b", text, re.I):
        result = predict_addition(model, text)
        if result is not None:
            return result, "neural_addition"
    if re.search(r"\d\s*[-*/×÷]|\blen\(|\d\s+(?:minus|times|divided by)\b", text, re.I):
        result = numeric_answer(text)
        if result is not None:
            return result, "calculation"
    confidence = []
    raw = generate(model, vocab, [text], cancellation=cancellation, use_column=False,
                   confidence=confidence)[0]
    unseen = sum(t not in vocab.index for t in tokens)
    missing_subject = tokens[0].startswith("<definition-") and unseen >= len(tokens)-1
    # A fluent completion can be unrelated when the encoder skipped words.
    # Require stronger token probabilities for partially understood input.
    minimum = 0.96 if unseen else 0.84
    if (raw and confidence and confidence[0] >= minimum and not missing_subject
            and unseen <= 1 and unseen <= len(tokens) / 2 and not re.search(r"(.{5,})\1{2}", raw)):
        return raw, "decoder"
    if missing_subject:
        if _hindi(text):
            return "Mujhe iske baare mein abhi nahi pata. Iska koi example de sakte ho?", "clarification"
        return "I don't know that term yet. Where did you come across it?", "clarification"
    if _hindi(text):
        return "Mujhe iska pakka jawab abhi nahi pata. Ek example de sakte ho?", "clarification"
    return "I'm not sure I understood. Could you rephrase that or give me an example?", "clarification"


def answer(model, vocab, examples, text, cancellation=None, *, prefer_original=False):
    reply = short_reply(text)
    if examples is None:
        question = question_without_address(text.strip())
        # A user may have taught a custom reply to an addressed question or
        # greeting. Let a confident learned answer win before simplifying it.
        if prefer_original and (reply or question != text):
            learned, route = neural_response(model, vocab, text, cancellation)
            if route != "clarification":
                return learned, route
        if reply:
            return reply, "dialogue"
        return neural_response(model, vocab, question, cancellation)
    if reply:
        return reply, "dialogue"
    computed = numeric_answer(text)
    if computed is not None:
        return computed, "calculation"
    short = quick_reply(text)
    if short:
        return short, "local_response"
    raw = generate(model, vocab, [text], cancellation=cancellation)[0]
    score, reference = nearest(text, examples)
    # Never let the small model invent an action or ungrounded fact.
    if score >= 0.68 and reference:
        if raw == reference:
            return raw, "native_verified"
        return reference, "retrieval"
    if _hindi(text):
        return "Mujhe iska pakka jawab abhi nahi pata. Thoda aur context doge?", "clarification"
    return "I'm not sure about that yet. Could you give me a little more context?", "clarification"
