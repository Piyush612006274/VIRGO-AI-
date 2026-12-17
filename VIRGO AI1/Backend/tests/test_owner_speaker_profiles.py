from virgo.capabilities.authentication.owner import OwnerVerification
from virgo.capabilities.voice.speaker_profiles import SpeakerProfiles
import pytest


def test_owner_email_must_verify_and_code_is_single_use(tmp_path):
    sent = []
    auth = OwnerVerification(tmp_path, sender=lambda email, code: sent.append((email, code)), clock=lambda: 10)
    auth.request_code('Owner@Example.com')
    assert auth.owner() is None
    assert not auth.verify('00000000' if sent[0][1] != '00000000' else '00000001')
    assert auth.verify(sent[0][1])
    assert auth.owner() == 'owner@example.com'
    assert not auth.verify(sent[0][1])
    with pytest.raises(ValueError, match='different owner'):
        OwnerVerification(tmp_path, sender=lambda *_: None).request_code('other@example.com')


def test_code_expiry_attempt_limit_and_delivery_failure(tmp_path):
    now = [0]
    sent = []
    auth = OwnerVerification(tmp_path, sender=lambda email, code: sent.append(code), clock=lambda: now[0])
    auth.request_code('a@example.com')
    now[0] = 301
    assert not auth.verify(sent[0])
    auth.request_code('a@example.com')
    for _ in range(5):
        assert not auth.verify('x')
    assert not auth.verify(sent[-1])
    fail = OwnerVerification(tmp_path, sender=lambda *_: (_ for _ in ()).throw(OSError('delivery')))
    with pytest.raises(OSError):
        fail.request_code('a@example.com')
    assert not fail.verify('12345678')
    assert fail.owner() is None


def test_speaker_match_unknown_and_profile_removal(tmp_path):
    profiles = SpeakerProfiles(tmp_path)
    profiles.save('Alice', [1., 0.])
    assert profiles.identify([1., 0.]) == 'Alice'
    assert profiles.identify([0., 1.]) is None
    profiles.save('Bob', [0., 1.])
    assert profiles.identify([0.707, 0.707]) is None
    with pytest.raises(ValueError):
        profiles.save('Alice', [1., 0.])
    assert profiles.remove('Alice')
    assert profiles.names() == ['Bob']


def test_speaker_matching_normalizes_vectors_and_rejects_invalid(tmp_path):
    profiles = SpeakerProfiles(tmp_path)
    profiles.save('Alice', [5., 0.])
    profiles.save('Bob', [0., 3.])
    assert profiles.identify([10., 0.]) == 'Alice'
    assert profiles.identify([0., 20.]) == 'Bob'
    assert profiles.identify([1., 1.]) is None
    with pytest.raises(ValueError):
        profiles.save('Invalid', [0., 0.])
    with pytest.raises(ValueError):
        profiles.identify([float('nan'), 0.])


def test_login_dialog_validates_code_before_accepting(app, tmp_path):
    from PySide6.QtWidgets import QDialog
    from apps.desktop.owner_login import OwnerLoginDialog
    sent = []
    dialog = OwnerLoginDialog(tmp_path)
    dialog.auth.sender = lambda email, code: sent.append(code)
    dialog.email.setText('owner@example.com')
    dialog.auth.request_code(dialog.email.text())
    dialog.code.setText('00000000' if sent[0] != '00000000' else '00000001')
    dialog.verify_code()
    assert dialog.result() != QDialog.DialogCode.Accepted
    dialog.code.setText(sent[0])
    dialog.verify_code()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.auth.owner() == 'owner@example.com'


def test_smtp_sender_uses_tls_and_delivers_code(monkeypatch):
    from virgo.capabilities.authentication import owner
    events = []
    class SMTP:
        def __init__(self, host, port, timeout):
            events.append(('connect', host, port))
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def ehlo(self): events.append(('ehlo',))
        def starttls(self, context): events.append(('tls',))
        def login(self, user, password): events.append(('login', user))
        def send_message(self, message): events.append(('send', message['To'], message.get_content()))
    for key, value in {'VIRGO_SMTP_HOST':'smtp.example.com', 'VIRGO_SMTP_PORT':'587',
                       'VIRGO_SMTP_USER':'sender', 'VIRGO_SMTP_PASSWORD':'secret',
                       'VIRGO_SMTP_FROM':'sender@example.com'}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(owner.smtplib, 'SMTP', SMTP)
    owner.send_code('recipient@example.com', '12345678')
    assert ('tls',) in events
    assert events[-1][0:2] == ('send', 'recipient@example.com')
    assert '12345678' in events[-1][2]
    assert events.index(('tls',)) < events.index(('login', 'sender'))
