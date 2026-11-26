"""Deliver approved applications and follow-ups by email.

Called only from the Supervisor's `execute` step, which only runs for approvals
the user marked "approved". Where mail actually goes is decided by EMAIL_MODE
(see app/services/mailer.py): dry_run by default, so nothing leaves the machine
until the user deliberately switches to live.
"""

from __future__ import annotations

import re
import smtplib
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Application, Document, Job, Resume, User
from app.services import mailer
from app.services.application_drafts import resume_docx, split_email


def _candidate_name(db: Session, user_id: int) -> str:
    resume = db.scalar(select(Resume).where(Resume.user_id == user_id, Resume.is_primary.is_(True))
                       .order_by(Resume.id.desc()))
    name = ((resume.parsed or {}).get("name") if resume else None)
    return name or db.get(User, user_id).full_name


def _log(app_row: Application, entry: dict) -> None:
    app_row.deliveries = list(app_row.deliveries or []) + [entry]


def _deliver(app_row: Application, kind: str, email: mailer.OutgoingEmail) -> dict:
    try:
        result = mailer.send(email)
    except (mailer.MailerConfigError, smtplib.SMTPException, OSError) as e:
        out = {"sent": False, "reason": f"Could not send: {e}"}
        _log(app_row, {"kind": kind, "to": email.to, "error": str(e),
                       "at": datetime.now(timezone.utc).isoformat()})
        return out
    entry = {"kind": kind, "to": email.to, **result.as_dict()}
    _log(app_row, entry)
    if result.mode == "dry_run":
        reason = f"Dry-run mode: saved to {result.outbox_file} instead of sending."
    elif result.mode == "redirect":
        reason = f"Test mode: sent to your own inbox ({result.delivered_to}), not to {email.to}."
    else:
        reason = f"Sent to {email.to}."
    return {"sent": result.reached_recipient, "mode": result.mode, "reason": reason,
            "outbox_file": result.outbox_file}


class EmailSender:
    def send(self, db: Session, application: Application) -> dict:
        job = db.get(Job, application.job_id)
        if not application.recipient_email:
            return {"sent": False, "manual_apply_url": job.url,
                    "reason": f"This job takes applications on its website. Apply here: {job.url}"}
        email_doc = db.get(Document, application.email_document_id) if application.email_document_id else None
        resume_doc = db.get(Document, application.resume_document_id) if application.resume_document_id else None
        if email_doc is None:
            return {"sent": False, "reason": "No application email draft found."}
        subject, body = split_email(email_doc.content)
        name = _candidate_name(db, application.user_id)
        attachments = []
        if resume_doc is not None:
            safe = re.sub(r"[^\w .-]", "", name).strip() or "Resume"
            attachments.append(mailer.Attachment(f"{safe} - Resume.docx", resume_docx(resume_doc.content)))
        return _deliver(application, "application", mailer.OutgoingEmail(
            to=application.recipient_email, subject=subject or f"Application for {job.title}",
            body=body, attachments=attachments))

    def send_follow_up(self, db: Session, document: Document, application: Application) -> dict:
        if not application.recipient_email:
            return {"sent": False, "reason": "No email address on file for this application."}
        subject, body = split_email(document.content)
        return _deliver(application, "follow_up", mailer.OutgoingEmail(
            to=application.recipient_email, subject=subject or "Following up on my application",
            body=body))
