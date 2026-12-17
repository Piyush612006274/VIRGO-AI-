"""Browser screenshot analysis requires a local vision model."""


def describe(image: bytes, question: str = "") -> dict:
    return {"ok": False, "message": "Local screenshot understanding is not configured."}
