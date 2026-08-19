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
