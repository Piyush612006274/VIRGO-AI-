from contextlib import nullcontext
from types import SimpleNamespace, MethodType
from unittest.mock import Mock

from apps.desktop.controller import DesktopApplicationController
from apps.desktop.views.stage_one import ConversationView
from virgo.contracts.models import AudioChunk, STTTranscriptionResult


def test_dictation_records_and_inserts_without_sending(app):
    view = ConversationView()
    view._can_chat = True
    view.text_input.setText('Existing draft')
    device = SimpleNamespace(device_id=1, default_sample_rate=16000, input_channels=1)
    chunk = AudioChunk(pcm_bytes=b'\0\0' * 160, sample_rate=16000, channels=1,
                       sample_format='int16', frame_count=160, sequence=0, captured_at_ns=1)
    capture = Mock()
    capture.get_chunk.side_effect = [chunk, None, None]
    result = STTTranscriptionResult(transcript='hello Virgo', detected_language='en',
        language_confidence=0.9, duration_seconds=0.01, provider_name='fake', model_name='fake')
    stt = SimpleNamespace(is_ready=True, transcribe=Mock(return_value=result))
    controller = SimpleNamespace(
        screens=SimpleNamespace(conversation=view, settings=SimpleNamespace(microphone=SimpleNamespace(currentText=lambda: 'mic'), identify_speakers=SimpleNamespace(isChecked=lambda: False))),
        _dictation_capture=None, _dictation_chunks=[], _dictation_started=0.0,
        _dictation_timer=Mock(), _closed=False, _recognizing=False, _active_correlation_id=None,
        _voice_mode_enabled=False, hands_free=SimpleNamespace(running=False), _capture=None,
        _inventory=SimpleNamespace(input_devices=[device]), _selected_device=lambda devices, label: device,
        _capture_factory=lambda config: capture, stt=stt, resources=SimpleNamespace(acquire=lambda name: nullcontext()),
    )
    for name in ('_toggle_dictation', '_poll_dictation', '_finish_dictation'):
        setattr(controller, name, MethodType(getattr(DesktopApplicationController, name), controller))
    def run(operation, received, on_finished=None):
        received(operation())
        on_finished()
    controller._run = run
    controller._toggle_dictation()
    assert view.dictate.text() == 'Stop dictation'
    controller._poll_dictation()
    controller._toggle_dictation()
    assert view.text_input.toPlainText() == 'Existing draft hello Virgo'
    assert view.dictate.text() == 'Dictate'
    assert not controller._recognizing
    capture.close.assert_called_once()
    stt.transcribe.assert_called_once()


def test_dictation_does_not_interrupt_active_voice(app):
    view = ConversationView()
    c = SimpleNamespace(screens=SimpleNamespace(conversation=view), _dictation_capture=None,
        _closed=False, _recognizing=False, _active_correlation_id=None, _voice_mode_enabled=True,
        hands_free=SimpleNamespace(running=False), _capture=None)
    DesktopApplicationController._toggle_dictation(c)
    assert 'End voice mode' in view.voice_state.text()

