"""Local owner binding with emailed, single-use verification codes."""
import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from pathlib import Path

_EMAIL = re.compile(r"^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$")


def smtp_configured():
    return all(os.environ.get(key) for key in ('VIRGO_SMTP_HOST', 'VIRGO_SMTP_USER', 'VIRGO_SMTP_PASSWORD', 'VIRGO_SMTP_FROM'))


def send_code(email, code):
    if not smtp_configured():
        raise RuntimeError('Email verification is not configured. Set VIRGO_SMTP_HOST, VIRGO_SMTP_USER, VIRGO_SMTP_PASSWORD and VIRGO_SMTP_FROM.')
    message = EmailMessage()
    message['Subject'] = 'Virgo sign-in code'
    message['From'] = os.environ['VIRGO_SMTP_FROM']
    message['To'] = email
    message.set_content(f'Your Virgo sign-in code is {code}. It expires in 5 minutes. If you did not request this code, ignore this email.')
    host = os.environ['VIRGO_SMTP_HOST']
    port = int(os.environ.get('VIRGO_SMTP_PORT', '587'))
    with smtplib.SMTP(host, port, timeout=20) as client:
        client.ehlo()
        client.starttls(context=ssl.create_default_context())
        client.ehlo()
        client.login(os.environ['VIRGO_SMTP_USER'], os.environ['VIRGO_SMTP_PASSWORD'])
        client.send_message(message)


class OwnerVerification:
    def __init__(self, data_directory, sender=send_code, clock=time.monotonic):
        self.path = Path(data_directory) / 'auth' / 'owner.json'
        self.sender = sender
        self.clock = clock
        self._pending = None
        self._last_request = None

    def owner(self):
        if not self.path.exists():
            return None
        data = json.loads(self.path.read_text(encoding='utf-8'))
        email = data.get('email')
        if not isinstance(email, str) or not _EMAIL.fullmatch(email):
            raise ValueError('Owner verification file is invalid.')
        return email

    def request_code(self, email):
        email = email.strip().casefold()
        if len(email) > 254 or not _EMAIL.fullmatch(email):
            raise ValueError('Enter a valid email address.')
        owner = self.owner()
        if owner and not hmac.compare_digest(email.encode('utf-8'), owner.encode('utf-8')):
            raise ValueError('This workspace is bound to a different owner email.')
        now = self.clock()
        if self._last_request is not None and now - self._last_request < 60:
            raise ValueError('Please wait 60 seconds before requesting another code.')
        code = f'{secrets.randbelow(100000000):08d}'
        key = secrets.token_bytes(32)
        digest = hmac.digest(key, code.encode('ascii'), hashlib.sha256)
        self._pending = None
        self._last_request = now
        self.sender(email, code)
        self._pending = {'email': email, 'key': key, 'digest': digest, 'expires': now + 300, 'attempts': 0}

    def verify(self, code):
        pending = self._pending
        if pending is None or self.clock() >= pending['expires']:
            self._pending = None
            return False
        pending['attempts'] += 1
        candidate = str(code).strip().encode('utf-8')
        valid = hmac.compare_digest(hmac.digest(pending['key'], candidate, hashlib.sha256), pending['digest'])
        if not valid:
            if pending['attempts'] >= 5:
                self._pending = None
            return False
        self._pending = None
        if self.owner() is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open('x', encoding='utf-8') as file:
                json.dump({'email': pending['email']}, file)
        return True
