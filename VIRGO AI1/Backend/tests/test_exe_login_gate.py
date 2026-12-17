from types import SimpleNamespace
from PySide6.QtWidgets import QDialog
from apps.desktop import bootstrap, owner_login
from virgo.infrastructure.config import AppSettings


def test_source_workspace_skips_login_even_when_smtp_is_configured(app, tmp_path, monkeypatch):
    monkeypatch.delattr(bootstrap.sys, 'frozen', raising=False)
    monkeypatch.setenv('VIRGO_SMTP_HOST', 'configured')
    calls = []
    monkeypatch.setattr(bootstrap, 'load_settings', lambda *_: AppSettings(data_directory=tmp_path))
    monkeypatch.setattr(bootstrap, 'configure_logging', lambda *_: SimpleNamespace(shutdown=lambda: None))
    monkeypatch.setattr(bootstrap, '_get_or_create_application', lambda *_: SimpleNamespace(exec=lambda: 0))
    monkeypatch.setattr(bootstrap, 'VirgoMainWindow', lambda *_: SimpleNamespace(controller=None, show=lambda: calls.append('workspace')))
    monkeypatch.setattr(owner_login, 'OwnerLoginDialog', lambda *_: (_ for _ in ()).throw(AssertionError('source must not require login')))
    assert bootstrap.run() == 0
    assert calls == ['workspace']


def test_exe_without_remote_config_shows_setup_error_and_never_opens_workspace(app, tmp_path, monkeypatch):
    monkeypatch.setattr(bootstrap.sys, 'frozen', True, raising=False)
    monkeypatch.setattr(bootstrap, 'load_settings', lambda *_: AppSettings(data_directory=tmp_path))
    monkeypatch.setattr(bootstrap, 'configure_logging', lambda *_: SimpleNamespace(shutdown=lambda: None))
    monkeypatch.setattr(bootstrap, '_get_or_create_application', lambda *_: app)
    monkeypatch.setattr(bootstrap, 'VirgoMainWindow', lambda *_: (_ for _ in ()).throw(AssertionError('workspace must remain closed')))
    shown = []
    monkeypatch.setattr(bootstrap.QMessageBox, 'critical', lambda *args: shown.append(args))
    assert bootstrap.run() == 1
    assert shown and 'config.env' in shown[0][-1]
