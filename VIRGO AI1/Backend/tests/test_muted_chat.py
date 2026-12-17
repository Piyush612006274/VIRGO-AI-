from types import SimpleNamespace
from apps.desktop.controller import DesktopApplicationController
from apps.desktop.views.stage_one import ConversationView


def test_muted_live_voice_routes_typed_chat_to_normal_model(app):
    view = ConversationView()
    view.text_input.setText('What is new?')
    sent = []
    controller = SimpleNamespace(
        screens=SimpleNamespace(conversation=view), _chat_image_path=None,
        _route_self_build_decision=lambda text: False,
        _route_repository_request=lambda text: False, _route_navigation_request=lambda text: False, _route_self_build_request=lambda text: False,
        _live_enabled=True, _voice_mode_enabled=True, _active_correlation_id=None,
        _recognizing=False, _settings=SimpleNamespace(local_llm_model='gemini'),
        _is_long_read_aloud_request=lambda text: False,
        _start_conversation=lambda text, source, speak: sent.append((text, speak)),
    )
    DesktopApplicationController.send_text(controller)
    assert sent == [('What is new?', False)]
    assert view.text_input.text() == ''


def test_busy_chat_preserves_draft(app):
    view = ConversationView()
    view.text_input.setText('Keep this draft')
    controller = SimpleNamespace(
        screens=SimpleNamespace(conversation=view), _chat_image_path=None,
        _route_self_build_decision=lambda text: False,
        _route_repository_request=lambda text: False, _route_navigation_request=lambda text: False, _route_self_build_request=lambda text: False,
        _live_enabled=False, _voice_mode_enabled=False, _active_correlation_id='busy',
        _recognizing=False,
    )
    DesktopApplicationController.send_text(controller)
    assert view.text_input.text() == 'Keep this draft'
