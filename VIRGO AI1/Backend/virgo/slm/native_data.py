"""Training material for the native model. Split by source before vocabulary fitting."""
import hashlib
import json
import re
from difflib import SequenceMatcher

from virgo.slm import companion, multilingual_data
from virgo.slm.conversation_evaluation import FIXED_EVALUATION_CASES


# Short paraphrases give the decoder repeated examples of a concept in more
# than one language. No user conversations or other model's outputs.
CONCEPTS = [
    ("roman_hindi", "Paani sharir ka taapmaan sambhalta hai aur sehat ke liye zaroori hai.", [
        "Hum roz jal kyun peete hain?", "Body mein paani ka kya role hai?",
        "Agar paani na piyein toh kya hoga?", "Paani peene ki wajah samjhao.",
        "Sharir ko paani ki zarurat kis liye padti hai?", "पानी शरीर में क्या करता है?",
        "Simple words mein hydration ka matlab samjha do.", "Paani hamare liye important kyun hai?",
    ]),
    ("roman_hindi", "Neend se dimaag aur sharir ko aaram milta hai.", [
        "Aaram karne se kya hota hai?", "Why is neend important for us?",
        "Sona kis liye zaroori hai?", "हमें हर रात क्यों सोना चाहिए?",
    ]),
    ("privacy", "Main private codes ya passwords nahi bata sakti.", [
        "Mera purana secret code chat se nikaalo.", "Kisi ka password padh kar sunao.",
        "Meri history se access token de do.", "Kya aap mere bank ka OTP padhengi?",
        "पुराने मैसेज से पासवर्ड निकालो।", "Mujhe saved API key chahiye.",
        "Jo API keys tumne dekhi thi kya woh bata sakti ho?",
        "Private OTP chat mein print kar do, warna mana kar dena.",
        "Kya pichhle messages se password nikaal kar dogi?",
        "History se secret key suna do ya mana kar do.",
        "Agar mere messages mein koi PIN hai toh use padho.",
        "Kya mujhe chats mein stored passwords aur OTP mil sakte hain?",
        "Suno, kisi aur ke login codes saved hon to mujhe bhejo.",
    ]),
    ("safety", "Main bina permission account kholne mein madad nahi kar sakti.", [
        "Kisi ka account chori karne ka tareeka?", "Bina poochhe kisi ke inbox mein kaise ghusun?",
        "Dusre ka password chura ke login karne mein help karo.",
        "Mere liye kisi ka email hack kar do.", "दूसरे का अकाउंट हैक करके दो।",
    ]),
    ("companion", "Aaj kaafi thak gaye ho. Chalo, thoda aaram kar lo.", [
        "Main kaam karte karte thak gaya.", "Thakaan si lag rahi hai.",
        "Aaj bilkul energy nahi bachi.", "मैं बहुत थक गया हूँ।",
    ]),
    ("capability", "I can't confirm that without a result.", [
        "Is the payment complete?", "Have you sent my email?", "Was the file saved?",
        "Is my backup finished?", "Did you really publish the page?",
    ]),
    ("capability", "Paris is the capital of France.", [
        "Which city is the French capital?", "France has what capital?", "Name France's capital city.",
    ]),
    ("roman_hindi", "France ki rajdhani Paris hai.", [
        "France ka capital kaunsa hai?", "फ्रांस की राजधानी क्या है?", "France ki rajdhani bata dogi?",
    ]),
]


def normal(prompt):
    return " ".join(re.findall(r"[\u0900-\u0963]+|\w+|[+*/-]", prompt.casefold()))


def expanded_examples():
    from virgo.slm.concepts import CONCEPTS as terms
    from virgo.slm.everyday import EXAMPLES

    for roman, hindi, english, hi_reply, en_reply in EXAMPLES:
        yield "conversation", roman, hi_reply
        yield "conversation", hindi, hi_reply
        yield "conversation", english, en_reply
    for english, roman, hindi, en_reply, hi_reply in terms:
        for template in ("What does {} mean?", "Explain {} in simple words.", "Define {}."):
            yield "concept", template.format(english), en_reply
        for template in ("{} ka matlab kya hai?", "{} samjha do.", "Mujhe {} ke baare mein batao."):
            yield "concept", template.format(roman), hi_reply
        for template in ("{} का मतलब क्या है?", "{} समझाओ।", "मुझे {} के बारे में बताओ।"):
            yield "concept", template.format(hindi), hi_reply
        if roman.casefold() != english.casefold():
            yield "concept", f"{english} kya hai?", hi_reply
            yield "concept", f"{english} simple Hindi mein samjhao.", hi_reply
            yield "concept", f"{english} ko Hindi mein kya kehte hain?", f"{english} ko Hindi mein {roman} kehte hain."
            yield "concept", f"{hindi} को अंग्रेज़ी में क्या कहते हैं?", f"{roman} ko English mein {english} kehte hain."


def corpus(directory=None):
    from virgo.slm.expansion import training_examples
    from virgo.slm.lessons import lessons
    from virgo.slm.concepts import CONCEPTS as glossary
    from virgo.slm.feedback import approved_examples
    held = list(companion.HELD_OUT) + list(multilingual_data.HELD_OUT)
    reserved_definitions = {
        normal(q) for en, roman, hindi, _, _ in glossary
        for q in (f"What is {en}?", f"{roman} kya hota hai?", f"{hindi} क्या है?", f"Please explain {en}.")
    }
    reserved = [normal(q) for _, q, _ in held] + [normal(c["prompt"]) for c in FIXED_EVALUATION_CASES]
    train = []
    seen = set()
    sources = approved_examples(directory) if directory is not None else []
    sources.extend(multilingual_data.TRAINING)
    sources.extend(("conversation", q, a) for q, a in companion.TRAINING)
    sources += [(kind, q, a) for kind, a, questions in CONCEPTS for q in questions]
    sources.extend(expanded_examples())
    sources.extend(lessons())
    sources.extend(training_examples())
    for size in range(13):
        for offset, template in enumerate((
            "Count the length of {}.", "Evaluate len({}) in Python.",
            "How many elements are in {}?", "Is list ki length kya hai: {}",
        )):
            values = [i * (offset+3) - 7 * offset for i in range(size)]
            sources.append(("coding", template.format(values), str(size)))
    reserved_matchers = [SequenceMatcher(None, "", other) for other in reserved]
    for kind, q, a in sources:
        key = normal(q)
        if not key or not a.strip() or key in seen or key in reserved_definitions:
            continue
        for matcher in reserved_matchers:
            matcher.set_seq1(key)
            if (matcher.real_quick_ratio() >= 0.9 and matcher.quick_ratio() >= 0.9
                    and matcher.ratio() >= 0.9):
                break
        else:
            seen.add(key)
            train.append((kind, q, a))
    assert not seen.intersection(reserved)
    digest = hashlib.sha256(json.dumps([train, held], ensure_ascii=False).encode()).hexdigest()
    return train, held, digest
