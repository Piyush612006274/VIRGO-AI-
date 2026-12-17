from unittest.mock import Mock
from virgo.capabilities.browser import interactive
from virgo.capabilities.tools.desktop_actions import DECLARATIONS, execute_action


def test_hover_is_routed_and_text_is_not_recorded(tmp_path, monkeypatch):
    monkeypatch.setenv('VIRGO_DATA_DIRECTORY', str(tmp_path))
    perform = Mock(return_value={'ok': True})
    monkeypatch.setattr(interactive, 'perform', perform)
    assert execute_action('browser_hover_text', {'text': 'private message'}, 'private message')['ok']
    perform.assert_called_once_with('browser_hover_text', {'text': 'private message'})
    assert 'private message' not in (tmp_path / 'learning/action_candidates.jsonl').read_text()


def test_menuitem_and_hover_declared():
    declarations = {item['name']: item for item in DECLARATIONS}
    assert 'browser_hover_text' in declarations
    assert 'menuitem' in declarations['browser_click']['parameters']['properties']['role']['enum']
