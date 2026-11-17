"""Classify Live HTTP/WebSocket failures without exposing credentials."""

from dataclasses import dataclass
from datetime import datetime, UTC
import json
import os
from pathlib import Path
import re
import traceback


@dataclass(frozen=True)
class LiveFailure:
    code: int | None
    reason: str
    retry: bool
    reset_session: bool
    message: str


def classify(error):
    code = getattr(error, "code", None)
    received = getattr(error, "rcvd", None)
    if received is not None:
        code = received.code
    reason = getattr(error, "message", None)
    if not reason:
        details = getattr(error, "details", None)
        reason = (
            details if isinstance(details, str) else getattr(received, "reason", None)
        )
    if not reason:
        reason = str(error).strip()
    if not reason and getattr(error, "__cause__", None) is not None:
        reason = str(error.__cause__).strip()
    reason = str(reason or type(error).__name__)
    secret = os.environ.get("GEMINI_API_KEY")
    if secret:
        reason = reason.replace(secret, "[REDACTED]")
    reason = re.sub(
        r"(?i)(key|token|authorization|handle)([=:]\s*)[^\s&,;]+",
        r"\1\2[REDACTED]",
        reason,
    )
    reason = " ".join(reason.split())[:350]
    lower = reason.casefold()
    if code == 429 or any(
        word in lower for word in ("quota", "resource_exhausted", "rate limit")
    ):
        return LiveFailure(
            code,
            reason,
            False,
            False,
            "Gemini Live quota/rate limit reached. Wait for quota to reset or check your Google API quota.",
        )
    if code in {401, 403} or any(
        word in lower
        for word in ("api key not valid", "permission denied", "unauthenticated")
    ):
        return LiveFailure(
            code,
            reason,
            False,
            False,
            "Gemini Live authentication/access failed. Check the API key and model permissions.",
        )
    if code in {400, 1008} and any(
        word in lower for word in ("resum", "session handle")
    ):
        return LiveFailure(
            code,
            reason,
            True,
            True,
            "Previous voice session expired; starting a fresh connection.",
        )
    retry = code in {
        408,
        500,
        502,
        503,
        504,
        1000,
        1001,
        1006,
        1011,
        1012,
        1013,
    } or isinstance(error, (ConnectionError, TimeoutError))
    if isinstance(error, OSError) and type(error).__name__ != "PortAudioError":
        retry = True
    # The Live SDK can terminate a receive/send task with an empty RuntimeError.
    # Reconnect this transient session failure instead of leaving voice disabled.
    if isinstance(error, RuntimeError) and not str(error).strip():
        retry = True
    suffix = f" (code {code})" if code is not None else ""
    if retry:
        message = (
            "Gemini Live connection interrupted"
            + suffix
            + ". Automatic reconnection attempts were exhausted; use Start voice to retry."
        )
    else:
        message = "Gemini Live rejected the connection" + suffix + ": " + reason
    return LiveFailure(code, reason, retry, False, message)


def record_failure(error, failure, attempt):
    """Bounded diagnostics: no prompts, audio, API keys or resume handles."""
    try:
        root = Path(os.environ.get("VIRGO_DATA_DIRECTORY", "data")) / "runtime" / "logs"
        root.mkdir(parents=True, exist_ok=True)
        path = root / "live-connection.jsonl"
        if path.exists() and path.stat().st_size > 128_000:
            path.replace(path.with_suffix(".previous.jsonl"))
        row = {
            "time": datetime.now(UTC).isoformat(),
            "type": type(error).__name__,
            "code": failure.code,
            "reason": failure.reason,
            "retryable": failure.retry,
            "attempt": attempt,
        }
        frames = traceback.extract_tb(error.__traceback__)
        if frames:
            last = frames[-1]
            row["origin"] = f"{Path(last.filename).name}:{last.lineno}:{last.name}"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


async def retry_pause(error, attempt, stopped, status, sleep):
    failure = classify(error)
    record_failure(error, failure, attempt)
    if stopped.is_set():
        return None
    if not failure.retry or attempt >= 3:
        raise error
    status(
        "Reconnecting"
        if not failure.reset_session
        else "Reconnecting · session expired"
    )
    await sleep(2**attempt)
    return None if stopped.is_set() else failure
