"""Exercise the header and real dispatcher without sending data or opening audio."""
from functools import partial
from unittest.mock import Mock

from apps.desktop.controller import (
    AudioDeviceInventory, CustomVoiceCapability, DesktopApplicationController, VoiceProfileSelection,
)
from apps.desktop.windows.main_window import VirgoMainWindow
from virgo.contracts.models import LLMStreamChunk, SessionMessage, SessionMessageRole
from virgo.infrastructure.config import AppSettings


def ready(tmp_path, monkeypatch, *, key=True, local=True, saved_cloud=False):
    monkeypatch.delenv("VIRGO_LLM_MODE", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key" if key else "")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test")
    window = VirgoMainWindow(
        AppSettings(data_directory=tmp_path),
        controller_factory=partial(DesktopApplicationController, auto_voice=False),
    )
    c = window.controller
    c.repository.initialize()
    if saved_cloud:
        from dataclasses import replace
        c._settings = replace(c._settings, local_llm_model="gemini-test")
        c.repository.save_settings(c._settings)
    c.knowledge_repository.initialize()
    c._ensure_active_session()
    c._inventory = AudioDeviceInventory()
    monkeypatch.setattr(c, "refresh_health", Mock())
    monkeypatch.setattr(c._native, "list_models", lambda: (c._native.model_name,) if local else ())
    c._apply_readiness(dict(
        inventory=c._inventory, models=c.llm.list_models(), stt_ready=False, voices=(),
        voice_selection=VoiceProfileSelection(
            active=None, profiles=(), custom_voice_capability=CustomVoiceCapability.NOT_CONFIGURED
        ),
    ))
    return window


def test_picker_routes_real_chat_and_protects_local_context(app, tmp_path, monkeypatch):
    window = ready(tmp_path, monkeypatch)
    c = window.controller
    view = c.screens.conversation
    calls = []

    def stream(request, cancellation=None):
        calls.append(request)
        yield LLMStreamChunk(text_delta="A synthetic reply.", model=request.model, done=False)
        yield LLMStreamChunk(text_delta="", model=request.model, done=True)

    monkeypatch.setattr(c._gemini, "stream", stream)
    monkeypatch.setattr(c._native, "stream", stream)
    try:
        assert c.llm.list_models() == (c._native.model_name,)
        assert view.native_model_action.isChecked() and not c._live_enabled
        assert view.gemini_model_action.isEnabled()
        view.text_input.setText("Explain the purpose of a bicycle.")
        c.send_text()
        assert c.thread_pool.waitForDone(5000)
        app.processEvents()
        assert calls[-1].model == c._native.model_name
        view.text_input.setText("Explain the purpose of a river.")
        view.gemini_model_action.trigger()
        assert view.model_label.text() == "Gemini"
        assert c.llm.list_models() == ("gemini-test",)
        assert c.screens.settings.model.currentText() == "gemini-test"
        assert not c._live_enabled and not view.microphone.isChecked()
        assert view.text_input.text() == "Explain the purpose of a river."
        c.send_text()
        view.native_model_action.trigger()
        assert view.gemini_model_action.isChecked()  # wait for the reply
        assert c.thread_pool.waitForDone(5000)
        app.processEvents()
        assert len(calls) == 2 and calls[-1].model == "gemini-test"
        assert "bicycle" not in calls[-1].system_instruction
        assert "river" in calls[-1].prompt
        view.native_model_action.trigger()
        assert view.model_label.text() == "Virgo Native"
        assert c.llm.list_models() == (c._native.model_name,)
        assert not c.screens.settings.pipeline.isEnabled()
        assert not c._live_enabled
        assert c.repository.load_settings().local_llm_model == c._native.model_name
        assert len(calls) == 2
    finally:
        window.close()


def test_local_default_and_long_stream_are_preserved(app, tmp_path, monkeypatch):
    window = ready(tmp_path, monkeypatch, saved_cloud=True)
    c = window.controller
    view = c.screens.conversation
    pieces = [f"Token{i} " for i in range(500)]
    updates = []

    def stream(request, cancellation=None):
        for part in pieces:
            yield LLMStreamChunk(text_delta=part, model=request.model, done=False)
        yield LLMStreamChunk(text_delta="", model=request.model, done=True)

    try:
        assert view.native_model_action.isChecked()
        assert c.repository.load_settings().local_llm_model == c._native.model_name
        c.assistant_chunk.connect(updates.append)
        monkeypatch.setattr(c._native, "stream", stream)
        view.text_input.setText("Write a long reply.")
        c.send_text()
        assert c.thread_pool.waitForDone(5000)
        app.processEvents()
        assert "".join(updates) == "".join(pieces)
        assert len(updates) < len(pieces)
        assert view._message_bubbles[-1].text.strip() == "".join(pieces).strip()
    finally:
        window.close()


def test_picker_missing_key_and_history_window(app, tmp_path, monkeypatch):
    window = ready(tmp_path, monkeypatch, key=False)
    c = window.controller
    try:
        assert not c.screens.conversation.gemini_model_action.isEnabled()
        for index in range(9):
            c.repository.append_message(SessionMessage.create(
                session_id=c._active_session_id, role=SessionMessageRole.USER, text=str(index),
            ))
        full = c.repository.load_history(c._active_session_id)
        assert len(full) == 9 and c._recent_history(c._active_session_id) == full[-5:]
        assert not c.repository.load_history(c._active_session_id, limit=0)
    finally:
        window.close()


def test_no_automatic_cloud_when_native_missing(app, tmp_path, monkeypatch):
    window = ready(tmp_path, monkeypatch, local=False)
    c = window.controller
    view = c.screens.conversation
    try:
        assert not c._configured_models and c.llm.list_models() == ()
        assert not view.native_model_action.isEnabled()
        view.gemini_model_action.trigger()
        assert c._configured_models == ("gemini-test",)
        assert c.llm.list_models() == ("gemini-test",)
        assert not c._live_enabled
    finally:
        window.close()
