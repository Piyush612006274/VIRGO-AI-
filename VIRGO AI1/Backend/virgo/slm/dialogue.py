"""Short conversational turns handled before loading the native decoder."""
from __future__ import annotations

import re

from virgo.capabilities.voice.speech_text import normalize_voice_turn


_NAME = r"(?:virgo|विर्गो|वर्गो|विरगो)"
_HELLO = r"(?:hi+|hey+|hel+o+|hallo|hlo|good (?:morning|afternoon|evening)|namaste|namaskar|नमस्ते|नमस्कार|हेलो|हैलो)"
_ADDRESS = re.compile(rf"^(?:{_HELLO} (?:{_NAME} )?|{_NAME} (?:{_HELLO} )?)")
_QUESTION = re.compile(
    r"^(?:what|who|why|where|how|when|which|explain|define|calculate|tell me|"
    r"kya|kaise|kyun|kab|kaun|mujhe|क्या|कैसे|क्यों|कब|कौन|मुझे)(?:\s|['’])",
    re.I,
)


def _spoken(text: str) -> str:
    text = normalize_voice_turn(text).casefold().replace("’", "'")
    return re.sub(r"[\s,.?!:।]+", " ", text).strip()


def question_without_address(text: str) -> str:
    """Keep names inside the question and preserve punctuation in code and numbers."""
    prefix = re.match(
        rf"^(?:(?:{_HELLO})[\s,.!?:।]+)?(?:{_NAME}[\s,.!?:।]+)?",
        text, re.I,
    )
    if prefix and prefix.end() and _QUESTION.match(rest := text[prefix.end():]):
        return rest
    return text


def short_reply(text: str) -> str | None:
    """Only handle entire utterances. A greeting must never absorb a command."""
    if len(text) > 160 or "\n" in text:
        return None
    phrase = _spoken(text)
    if re.fullmatch(rf"{_HELLO}(?: {_NAME})?|{_NAME} {_HELLO}", phrase):
        if re.search(r"[\u0900-\u097f]|\b(?:namaste|namaskar)\b", phrase):
            return "Namaste! Main Virgo hoon. Kaise ho?"
        return "Hi! I'm Virgo. How's your day going?"
    if re.fullmatch(_NAME, phrase):
        return "Haan, main yahin hoon. Bolo?"

    # Check-ins are not evidence that the microphone, network or device is healthy.
    request = _ADDRESS.sub("", phrase, count=1)
    request = re.sub(rf" {_NAME}$", "", request)
    if re.fullmatch(
        r"(?:how (?:are you(?: doing| feeling)?|are things|have you been|do you feel)|how's it going|"
        r"how is it going|what(?:'s| is) your (?:condition|mood|status)|are you (?:ok|okay|fine|alright))"
        r"(?: today| now| right now)?", request,
    ):
        return "I'm here and ready to chat. How are you doing?"
    if re.fullmatch(
        r"(?:(?:tum|aap|ap) )?(?:kaisi|kaise|kesi|kese) (?:ho|ho aap|hain|hai|h)|"
        r"(?:kya ha+l(?: cha+l)?|(?:tumhara |aapka )?ha+l (?:kaisa|kaise)|sab th(?:i|ee)k)(?: hai| ha| h| hain)?|"
        r"(?:tumhari|aapki) (?:condition|tabiyat|haalat) kaisi (?:hai|ha|h)|"
        r"(?:(?:तुम|आप) )?कैस[ेी] (?:हो|हैं|है)|क्या हाल(?: चाल)? (?:है|हैं)|सब ठीक है", request,
    ):
        return "Main badhiya hoon. Tum batao, aaj ka din kaisa raha?"
    if re.fullmatch(r"(?:i am|i'm) (?:doing )?(?:good|fine|ok|okay|great|well)(?: too| thanks)?", request):
        return "Glad to hear that! What's on your mind?"
    if re.fullmatch(r"(?:(?:main|mai|mein) )?(?:bhi )?th(?:i|ee)k (?:hu+|hoon|hun)", request):
        return "Achha laga sunke! Batao, kya chal raha hai?"
    if re.fullmatch(r"(?:are )?you there|(?:are you|can you) (?:listen(?:ing)?|hear me|read me)|are you working", request):
        return "I got your message. What would you like to talk about?"
    if re.fullmatch(
        r"(?:(?:meri )?(?:aawaaz|awaaz|awaz) )?sun(?:ai de rahi hai| rahi ho| sakti ho)|"
        r"(?:kya )?tum (?:meri baat |mujhe )?sun (?:rahi|sakti) ho|सुन रही हो|मेरी आवाज़ आ रही है", request,
    ):
        return "Haan, tumhara message mila. Bolo, kya baat hai?"
    if re.fullmatch(r"(?:what|which) level(?: is it)?|level", request):
        return "Which level do you mean? My training progress, the difficulty of a task, or something else?"
    if re.fullmatch(r"(?:kya|kaunsa|kaun sa|kis) level(?: hai| ha| h)?|कौन सा लेवल(?: है)?", request):
        return "Kis level ki baat kar rahe ho? Meri training ki ya kisi kaam ki difficulty ki?"
    if re.fullmatch(
        r"what (?:can you do|do you know|level are you(?: at)?)|what(?:'s| is) your level|"
        r"how (?:can you help(?: me)?|advanced are you)|what are your (?:skills|capabilities)", request,
    ):
        return ("I can chat in English, Hindi and Hinglish, explain simple concepts and open supported apps. "
                "I can miss unfamiliar topics. What would you like to try?")
    if re.fullmatch(
        r"(?:(?:tum|aap) )?(?:kya )?kya (?:kar sakti|karti|jaanti|janti) (?:ho|hain)|"
        r"(?:tumhara|aapka) level kya (?:hai|ha|h)|(?:तुम |आप )?क्या कर सकती (?:हो|हैं)", request,
    ):
        return ("Main Hindi, Hinglish aur English mein baat kar sakti hoon, simple sawaal samjha sakti hoon "
                "aur supported apps khol sakti hoon. Kya try karein?")
    if re.fullmatch(r"(?:can|could|will) you help(?: me)?|i need (?:some )?help", request):
        return "Of course. What do you need help with?"
    if re.fullmatch(r"how (?:can|do) i (?:train|teach) you|how do you learn", request):
        return "Open Training to review a correction. Once you approve it, send /train to start a local run."
    return None
