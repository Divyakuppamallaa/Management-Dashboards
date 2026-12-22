import asyncio
from html import escape
from urllib.parse import urlsplit
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from logging import getLogger
from smtplib import SMTP, SMTPException
from ssl import create_default_context
from uuid import uuid4

from sqlalchemy import insert, or_, select, update
from sqlalchemy.exc import SQLAlchemyError

from .schema import candidate_mail, users

logger = getLogger(__name__)


def send_message(settings, recipient, subject, body, *, message_id=None, action_url=None, action_label="Open HireFlow"):
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = f"HireFlow <{settings.mail_from}>", recipient, subject
    if message_id:
        message["Message-ID"] = message_id
    message.set_content(body)
    html_body = escape(body).replace(chr(10), "<br>")
    if action_url:
        target = urlsplit(action_url)
        base = urlsplit(settings.public_url)
        if target.scheme == "https" and target.netloc == base.netloc and base.scheme == "https":
            html_body += f"<p><a href={chr(34)}{escape(action_url, quote=True)}{chr(34)} style={chr(34)}background:#3159db;color:white;padding:14px 24px;text-decoration:none;border-radius:6px;display:inline-block{chr(34)}>{escape(action_label)}</a></p>"
    message.add_alternative(f"<html><body><div style=\"background:#172554;color:white;padding:24px\"><h1>HireFlow</h1><p>Recruitment &amp; Talent Management</p></div><div style=\"padding:28px\"><h2>{escape(subject)}</h2><p>{html_body}</p><p>Best regards,<br><strong>HireFlow Team</strong></p></div><hr><p>This is an automated email.</p></body></html>", subtype="html")
    try:
        with SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            smtp.starttls(context=create_default_context())
            if settings.smtp_user and settings.smtp_password:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(message)
    except (OSError, SMTPException):
        logger.error("HireFlow could not deliver email")
        return False
    return True


def queue_candidate_mail(db, user_id, subject, message, path, *, required_delivery=False):
    db.execute(insert(candidate_mail).values(id=str(uuid4()), userId=user_id, subject=subject,
               message=message, path=path, requiredDelivery=required_delivery, attempts=0, retryAt=datetime.now(UTC)))


def deliver_pending(engine, settings):
    from .candidate_profiles import notification_enabled

    with engine.begin() as db:
        if db.dialect.name == "sqlite":
            db.exec_driver_sql("BEGIN IMMEDIATE")
        stamp = datetime.now(UTC)
        row = db.execute(select(candidate_mail).where(
            candidate_mail.c.sentAt.is_(None), candidate_mail.c.retryAt <= stamp,
            candidate_mail.c.attempts < 5,
        ).order_by(candidate_mail.c.retryAt, candidate_mail.c.id).limit(1).with_for_update(skip_locked=True)).mappings().first()
        if not row:
            return False
        recipient = db.scalar(select(users.c.email).where(users.c.id == row["userId"],
                              users.c.active.is_(True), users.c.deletedAt.is_(None),
                              or_(users.c.notify.is_(True), row["requiredDelivery"])))
        if recipient and not row["requiredDelivery"] and not notification_enabled(db, row["userId"], row["path"]):
            recipient = None
        action_label = {"HireFlow interview update": "View Interviews", "HireFlow application received": "View Applications"}.get(row["subject"], "Open HireFlow")
        delivered = recipient and send_message(settings, recipient, row["subject"],
            f"{row['message']}\n\n{settings.public_url}{row['path']}", message_id=f"<{row['id']}@hireflow>", action_url=settings.public_url + row["path"], action_label=action_label)
        fields = {"sentAt": stamp} if delivered else {"attempts": row["attempts"] + 1 if recipient else 5,
                                                      "retryAt": stamp + timedelta(minutes=2 ** row["attempts"])}
        db.execute(update(candidate_mail).where(candidate_mail.c.id == row["id"]).values(**fields))
        return True


async def candidate_mail_loop(engine, settings):
    while True:
        try:
            worked = await asyncio.to_thread(deliver_pending, engine, settings)
        except SQLAlchemyError:
            logger.warning("Candidate email queue is temporarily unavailable")
            worked = False
        if not worked:
            await asyncio.sleep(10)
