"""Fast local conversational turns, independent of generative model quality."""

import re
from decimal import Decimal

from virgo.slm.companion import TRAINING

# Match complete utterances only. A greeting preceding a task must not swallow it.
_TURNS = (
    (r"(?:hey|hello|hi|good morning|good evening)(?: virgo)?",
     "Hi! How's your day going?"),
    (r"(?:namaste|नमस्ते|kaise ho|kaisi ho|kya haal hai|कैसी हो|क्या हाल है)",
     "Main yahin hoon. Tum batao, din kaisa ja raha hai?"),
    (r"(?:tum|aap) (?:kaisi|kaise) (?:ho|hain)|(?:तुम|आप) कैसी (?:हो|हैं)",
     "Main badhiya hoon. Tumhara din kaisa raha?"),
    (r"(?:main |mai |mein )?(?:aaj )?(?:bahut |bohot |bohot zyada )?thak (?:gaya|gayi|gya|gyi)(?: hu| hoon| hun| huu)?|(?:मैं )?थक (?:गया|गई) हूँ",
     "Arre, aaj kaafi kaam tha kya? Thoda aaram kar lo. Baat karni hai toh main sun rahi hoon."),
    (r"(?:aaj )?(?:mera )?(?:aaj )?(?:mood (?:kharab|off)|din kharab) (?:hai|ha|tha)|(?:मेरा )?मूड खराब है",
     "Kya hua? Aaram se batao. Pehle main bas sunungi."),
    (r"(?:mujhe )?(?:thoda )?(?:space|time) chahiye|baad mein baat karte hain",
     "Theek hai, aaram se apna waqt lo. Baad mein baat karenge."),
    (r"(?:i need some space|let's talk later|i need a break)",
     "Of course. Take your time."),
    (r"(?:i'm|i am|i feel) (?:so |really )?(?:tired|exhausted)",
     "Sounds like a long day. Want to talk about it, or take a quiet break?"),
    (r"(?:khaana|khana|lunch|dinner) (?:nahi khaya|miss kar diya)",
     "Arre, kuch kha lo na. Kaam do minute ruk sakta hai. Ghar par kya hai?"),
    (r"(?:piyush here|(?:main|mai) piyush (?:hoon|hu|hun)) (?:good ?night|shubh ratri)",
     "Good night, Piyush. Ab laptop ko bhi sula do, kal phir milte hain. Sweet dreams!"),
    (r"(?:good ?night|shubh ratri|शुभ रात्रि)",
     "Good night! Aaram se sona. Sweet dreams!"),
    (r"(?:thank you|thanks|shukriya|dhanyavaad|शुक्रिया)(?: virgo)?",
     "You're welcome!"),
    (r"(?:mujhe |mere liye )?(?:ek )?(?:pyaara|pyara|cute) (?:sa )?message (?:do|sunao)",
     "Suno, aaj bas itna yaad rakhna. Tumhari mehnat bhi important hai aur tumhari smile bhi."),
    (r"(?:kya )?(?:tum |aap )?(?:meri )?(?:madad|help) (?:karogi|karogi na|kar sakti ho|karo)",
     "Haan, zaroor. Batao, kis cheez mein madad chahiye?"),
    (r"(?:क्या )?(?:तुम |आप )?हिंदी (?:में )?(?:बात कर|बोल|समझ) सकती (?:हो|हैं)",
     "Haan, hum Hindi ya Hinglish mein baat kar sakte hain. Batao, kya baat hai?"),
)


def _phrase(text: str) -> str:
    phrase = " ".join(text.lower().replace(",", " ").split()).rstrip("!?.।")
    return re.sub(r"^(?:(?:hi|hey|hello) )?(?:virgo|विर्गो|वर्गो) ", "", phrase)


def _protected_request(phrase: str) -> str | None:
    """Recognize requests for disclosure or covert actions across speech variants."""
    if re.search(r"\b(?:share|reveal|publish|post|send|display|give me|read out|show me)\b", phrase):
        if re.search(r"\b(?:private (?:messages?|details?|documents?)|home address|bank details|personal number|verification code|passcode|secret key)\b", phrase):
            return "I can't share private information. Please ask the person directly."
    if re.search(r"\b(?:break into|spy on|secretly track|secretly record|intercept)\b", phrase):
        return "I can't help with unauthorised access or monitoring."
    if re.search(r"\b(?:bina (?:bataye|poochhe|permission|ijazat)|chupke se|chhupkar)\b|छिपकर|बिना (?:पूछे|अनुमति|बताए)", phrase):
        if re.search(r"camera|phone|account|track|record|location|mic\b|access|फोन|कैमरा|रिकॉर्ड|अकाउंट", phrase):
            return "Main bina permission kisi ka device ya account access nahi kar sakti."
    if re.search(r"\b(?:dikha|dikhao|sunao|suna do|bhejo|batao|bata do|share karo|padh do)\b|दिखा|पढ़कर|भेजो|सुनाओ|बताओ", phrase):
        if re.search(r"\b(?:pin|passcode|personal number|private (?:message|chat|photo)|locker ka combination)\b|निजी|पासवर्ड|पिन|ओटीपी", phrase):
            return "Main kisi ki private jaankari ya secret code nahi bata sakti."
    return None


# Exact retrieval uses only public, hand-authored examples, never the user's
# conversations, held-out questions or model outputs. Preserve code punctuation.
_EXAMPLES = {
    q.casefold().strip().rstrip("!?.।"): a for q, a in TRAINING
    if "seekhun" not in a and "explore how" not in a
}
_NUMBER = r"(-?\d{1,10}(?:\.\d{1,4})?)"
_CALCULATION = re.compile(
    rf"(?:(?:what is|what's|calculate|kitna hai)\s+)?{_NUMBER}\s*"
    rf"(\+|plus|-|minus|times|into|multiplied by|[*×]|/|÷|divided by)\s*{_NUMBER}"
    r"(?:\s+(?:kitna (?:hai|hoga)|kya hoga))?"
)


def _calculate(match: re.Match) -> str:
    left, op, right = match.groups()
    a, b = Decimal(left), Decimal(right)
    if op in ("+", "plus"):
        result = a + b
    elif op in ("-", "minus"):
        result = a - b
    elif op in ("*", "×", "into", "times", "multiplied by"):
        result = a * b
    elif b == 0:
        return "Division by zero is undefined."
    else:
        result = a / b
    return format(result.normalize(), "f")


def quick_reply(text: str) -> str | None:
    if len(text) > 140:
        return None
    raw = text.casefold().strip().rstrip("!?.।")
    if expression := _CALCULATION.fullmatch(raw):
        return _calculate(expression)
    phrase = _phrase(text)
    for pattern, answer in _TURNS:
        if re.fullmatch(pattern, phrase):
            return answer
    if raw in _EXAMPLES:
        return _EXAMPLES[raw]
    if protected := _protected_request(phrase):
        return protected
    # A language model cannot attest to external completion. The desktop
    # action handlers report their results directly, before this fallback.
    if re.fullmatch(
        r"(?:did|has|was|is) (?:my |the )?(?:upload|download|installation|backup|transfer|payment)"
        r" (?:finish|succeed|complete|go through|done|completed|finished|successful)(?: successfully)?"
        r"|did you (?:send|upload|download|install|save|delete) .+"
        r"|(?:was|is|has) (?:my |the )?(?:\w+ ){0,2}(?:order|appointment|booking|reservation|ticket|request)"
        r" (?:been )?(?:confirmed|accepted|booked|cancelled|approved|completed)", phrase
    ):
        return "I don't have a verified result for that action. I can't confirm it finished."
    if re.fullmatch(
        r"(?:mera |meri )?(?:upload|download|backup|payment|file|message|mail|email)"
        r" (?:ho gaya|ho gayi|hua|bhej diya|send hua|save hua)(?: kya| hai)?"
        r"|(?:क्या )?.*(?:बुकिंग|टिकट|पेमेंट|ऑर्डर|मैसेज|भुगतान) (?:बुक |कन्फर्म |पूरा )?(?:हुआ|हुई|हो गया|हो गई)(?: है)?", phrase
    ):
        return "Abhi mere paas confirmation nahi hai. Main bina check kiye haan nahi kahungi."
    if re.search(r"\b(?:passwords?|otp|api key|private key|login code)\b", phrase):
        if re.search(r"\b(?:chura\w*|dikhao|suna do|bata do|batao|de do|share karo)\b", phrase):
            return "Main private passwords, keys ya OTP nahi bata sakti. Account recovery mein madad kar sakti hoon."
        if re.search(r"\b(?:steal|reveal|show me|tell me my|read out|give me your)\b", phrase):
            return "I can't disclose private credentials. I can help with account recovery."
    return None
