import smtplib

import pytest

from surfalindo.mailer import build_message, MailerError, send


def test_build_message_sets_headers():
    msg = build_message("me@example.com", "Subject here", "Body here")
    assert msg["To"] == "me@example.com"
    assert msg["From"] == "me@example.com"
    assert msg["Subject"] == "Subject here"
    assert "Body here" in msg.get_content()


def test_password_never_appears_in_the_message():
    msg = build_message("me@example.com", "Subj", "Body")
    assert "hunter2" not in str(msg)


def test_send_without_password_is_actionable(monkeypatch):
    monkeypatch.delenv("SURFALINDO_GMAIL_APP_PASSWORD", raising=False)
    with pytest.raises(MailerError) as e:
        send("me@example.com", "s", "b")
    assert "SURFALINDO_GMAIL_APP_PASSWORD" in str(e.value)


class _DisconnectsOnQuitSMTP:
    """Stub SMTP: send_message succeeds, but __exit__ (quit) disconnects.

    Reproduces a server that drops the connection after accepting the
    message but during the QUIT handshake - the message was already
    delivered, so this must not be retried.
    """

    instances = []

    def __init__(self, host, port, timeout=30):
        self.send_message_calls = 0
        _DisconnectsOnQuitSMTP.instances.append(self)

    def starttls(self):
        pass

    def login(self, user, password):
        pass

    def send_message(self, msg):
        self.send_message_calls += 1

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        raise smtplib.SMTPServerDisconnected("connection lost during quit")


def test_disconnect_during_quit_after_successful_send_is_not_retried(monkeypatch):
    _DisconnectsOnQuitSMTP.instances = []
    monkeypatch.setenv("SURFALINDO_GMAIL_APP_PASSWORD", "hunter2")
    monkeypatch.setattr(smtplib, "SMTP", _DisconnectsOnQuitSMTP)

    send("me@example.com", "s", "b")  # must not raise

    assert len(_DisconnectsOnQuitSMTP.instances) == 1
    assert _DisconnectsOnQuitSMTP.instances[0].send_message_calls == 1
