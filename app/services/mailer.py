"""Outgoing email with a hard safety switch.

EMAIL_MODE controls where mail goes:
  dry_run  (default) nothing is sent; the message is saved to OUTBOX_DIR as .eml
  redirect the message is sent, but only to EMAIL_REDIRECT_TO (your own inbox),
           with the intended recipient shown in the subject
  live     the message is sent to the real recipient

Only `live` delivery counts as "sent" for an application. Callers must already
hold the user's approval; this module does not decide whether to send.
"""

from __future__ import annotations

import re
import smtplib
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path

from app.config import get_settings

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
VALID_MODES = {"dry_run", "redirect", "live"}


class MailerConfigError(RuntimeError):
    pass


@dataclass
class Attachment:
    filename: str
    content: bytes
    mime: str = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@dataclass
class OutgoingEmail:
    to: str
    subject: str
    body: str
    attachments: list[Attachment] = field(default_factory=list)
    reply_to: str | None = None


@dataclass
class DeliveryResult:
    mode: str
    delivered_to: str | None  # who actually received it (None for dry_run)
    reached_recipient: bool   # True only when the real recipient got it (live mode)
    message_id: str
    outbox_file: str | None = None

    def as_dict(self) -> dict:
        return {"mode": self.mode, "delivered_to": self.delivered_to,
                "reached_recipient": self.reached_recipient, "message_id": self.message_id,
                "outbox_file": self.outbox_file,
                "at": datetime.now(timezone.utc).isoformat()}


def _build(email: OutgoingEmail, to: str, subject: str, sender: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1] if "@" in sender else "majhet.local")
    if email.reply_to:
        msg["Reply-To"] = email.reply_to
    msg.set_content(email.body)
    for a in email.attachments:
        maintype, subtype = a.mime.split("/", 1)
        msg.add_attachment(a.content, maintype=maintype, subtype=subtype, filename=a.filename)
    return msg


def send(email: OutgoingEmail) -> DeliveryResult:
    s = get_settings()
    mode = (s.email_mode or "dry_run").lower()
    if mode not in VALID_MODES:
        raise MailerConfigError(f"EMAIL_MODE must be one of {sorted(VALID_MODES)}, got {mode!r}")
    if not EMAIL_RE.match(email.to or ""):
        raise MailerConfigError(f"Invalid recipient address: {email.to!r}")
    sender = s.smtp_from or s.smtp_username or "me@localhost"

    if mode == "dry_run":
        msg = _build(email, email.to, email.subject, sender)
        out = Path(s.outbox_dir)
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:8]}.eml"
        path.write_bytes(bytes(msg))
        return DeliveryResult("dry_run", None, False, msg["Message-ID"], str(path))

    if mode == "redirect":
        if not s.email_redirect_to or not EMAIL_RE.match(s.email_redirect_to):
            raise MailerConfigError("EMAIL_MODE=redirect needs EMAIL_REDIRECT_TO (your own address)")
        to, subject = s.email_redirect_to, f"[TEST, would go to {email.to}] {email.subject}"
    else:
        to, subject = email.to, email.subject

    if not (s.smtp_username and s.smtp_password):
        raise MailerConfigError("SMTP_USERNAME and SMTP_PASSWORD must be set in .env to send email")
    msg = _build(email, to, subject, sender)
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30) as smtp:
        smtp.starttls()
        smtp.login(s.smtp_username, s.smtp_password)
        smtp.send_message(msg)
    return DeliveryResult(mode, to, mode == "live", msg["Message-ID"])
