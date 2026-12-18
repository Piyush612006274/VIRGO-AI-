from PySide6.QtCore import QMimeData
from apps.desktop.views.stage_one import ConversationView
from virgo.contracts.models import ConversationInput


def test_long_paste_card_preserves_complete_multiline_content(app):
    view = ConversationView()
    text = 'def example():\n    return "hello"\n' * 200
    mime = QMimeData()
    mime.setText(text)
    view.text_input.insertFromMimeData(mime)
    assert view.text_input.toPlainText() == ''
    assert view.text_input.text() == text
    assert not view.pasted_text_frame.isHidden()
    assert 'Pasted text' in view.pasted_text_layout.itemAt(0).widget().text()
    view.text_input.setPlainText('Explain this code')
    message = view.text_input.text()
    assert message == 'Explain this code\n\n' + text
    assert ConversationInput(text=message).text == message.strip()
    view.text_input.clear()
    assert not view.text_input.text()
    assert view.pasted_text_frame.isHidden()


def test_multiple_pastes_can_be_removed_individually(app):
    view = ConversationView()
    for value in ('a' * 1000, 'b' * 1200):
        mime = QMimeData()
        mime.setText(value)
        view.text_input.insertFromMimeData(mime)
    view.pasted_text_layout.itemAt(0).widget().click()
    assert view.text_input.text() == 'b' * 1200
    assert len(view.text_input._pasted_texts) == 1


def test_short_paste_remains_editable(app):
    view = ConversationView()
    mime = QMimeData()
    mime.setText('small text')
    view.text_input.insertFromMimeData(mime)
    assert view.text_input.toPlainText() == 'small text'
    assert view.pasted_text_frame.isHidden()


def test_send_button_path_sends_complete_pasted_content(app):
    from types import SimpleNamespace
    from apps.desktop.controller import DesktopApplicationController
    view = ConversationView()
    mime = QMimeData()
    original = 'Heading\n    indented line\n' * 120
    mime.setText(original)
    view.text_input.insertFromMimeData(mime)
    view.text_input.setPlainText('Explain this')
    sent = []
    controller = SimpleNamespace(
        screens=SimpleNamespace(conversation=view), _chat_image_path=None,
        _route_repository_request=lambda text: False, _route_navigation_request=lambda text: False,
        _route_self_build_decision=lambda text: False,
        _route_self_build_request=lambda text: False,
        _live_enabled=False, _voice_mode_enabled=False, _active_correlation_id=None, _recognizing=False,
        _settings=SimpleNamespace(local_llm_model='gemini'),
        _is_long_read_aloud_request=lambda text: False,
        _start_conversation=lambda text, source, speak: sent.append(text),
    )
    DesktopApplicationController.send_text(controller)
    assert sent == [('Explain this\n\n' + original).strip()]
    assert not view.text_input.text()
