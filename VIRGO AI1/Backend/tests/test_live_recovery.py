import asyncio
from contextlib import asynccontextmanager, contextmanager
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from google.genai.errors import APIError

from virgo.providers.llm.live_recovery import classify, retry_pause, record_failure


@pytest.mark.parametrize("code", [500, 503, 1000, 1006, 1011, 1012, 1013])
def test_transient_server_and_websocket_errors_reconnect(code):
    assert classify(APIError(code, "Temporary connection failure")).retry


@pytest.mark.parametrize(
    "code,reason",
    [
        (429, "quota exhausted"),
        (403, "permission denied"),
        (1007, "invalid payload"),
        (1008, "quota exhausted"),
    ],
)
def test_permanent_errors_do_not_loop(code, reason):
    assert not classify(APIError(code, reason)).retry


def test_resume_rejection_starts_fresh_session():
    failure = classify(APIError(1008, "Invalid session resumption handle"))
    assert failure.retry and failure.reset_session


def test_empty_runtime_error_reconnects_instead_of_rejecting_voice():
    failure = classify(RuntimeError())
    assert failure.retry
    assert "connection interrupted" in failure.message


def test_diagnostics_hide_key(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "private-key-123")
    error = APIError(1007, "Invalid key=private-key-123")
    failure = classify(error)
    record_failure(error, failure, 0)
    log = (tmp_path / "runtime/logs/live-connection.jsonl").read_text()
    assert "private-key-123" not in log and "private-key-123" not in failure.message
    assert "1007" in log


def test_retry_limit_and_stop_are_respected():
    async def run():
        stopped = Event()
        sleep = AsyncMock()
        error = APIError(1011, "internal error")
        with pytest.raises(APIError):
            await retry_pause(error, 3, stopped, lambda text: None, sleep)
        sleep.assert_not_called()
        stopped.set()
        assert await retry_pause(error, 0, stopped, lambda text: None, sleep) is None
        sleep.assert_not_called()

    asyncio.run(run())


def test_receive_api_error_reconnects_with_resume_handle(app, monkeypatch):
    from google import genai
    from virgo.providers.llm.live_voice import LiveVoice

    voice = LiveVoice()
    handles = []

    class Session:
        def __init__(self, number):
            self.number = number

        async def receive(self):
            if self.number == 1:
                yield SimpleNamespace(
                    session_resumption_update=SimpleNamespace(
                        resumable=True, new_handle="resume-token"
                    ),
                    tool_call=None,
                    server_content=None,
                )
                raise APIError(1011, "internal server error")
            voice.stopped.set()
            return
            yield  # make both branches an async generator

        async def send_realtime_input(self, **kwargs):
            pass

    @asynccontextmanager
    async def connect(*, model, config):
        handles.append(config.session_resumption.handle)
        yield Session(len(handles))

    close = AsyncMock()
    client = SimpleNamespace(
        aio=SimpleNamespace(live=SimpleNamespace(connect=connect), aclose=close)
    )
    monkeypatch.setattr(genai, "Client", lambda **kwargs: client)

    @contextmanager
    def audio(*args):
        yield ({"device": 1}, {"device": 2})

    monkeypatch.setattr("virgo.providers.llm.live_voice.open_audio", audio)
    asyncio.run(voice._main())
    assert handles == [None, "resume-token"]
    close.assert_awaited_once()


def test_shutdown_suppresses_late_ui_signals(app):
    from virgo.providers.llm.live_voice import LiveVoice

    voice = LiveVoice()
    events = []
    voice.error.connect(events.append)
    voice.shutdown()
    voice._emit(voice.error, "late network failure")
    assert not events and not voice.start()
