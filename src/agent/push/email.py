from __future__ import annotations

import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from agent.push.models import PushChannel, PushMessage, PushResult


def send_email(channel: PushChannel, message: PushMessage) -> PushResult:
    config = channel.config
    host = str(config.get("host", "")).strip()
    port = int(config.get("port", 587))
    user = str(config.get("user", "")).strip()
    password = str(config.get("password", ""))
    use_tls = bool(config.get("use_tls", True))
    mail_from = str(config.get("from", user)).strip()
    recipients = config.get("to") or []
    if isinstance(recipients, str):
        recipients = [recipients]
    recipients = [str(r).strip() for r in recipients if str(r).strip()]

    if not host or not recipients:
        return PushResult(channel.id, channel.type, False, "Missing SMTP host or recipients")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = message.title
    msg["From"] = mail_from
    msg["To"] = ", ".join(recipients)
    msg.attach(MIMEText(message.body, "plain", "utf-8"))

    try:
        with smtplib.SMTP(host, port, timeout=30) as server:
            if use_tls:
                server.starttls()
            if user:
                server.login(user, password)
            server.sendmail(mail_from, recipients, msg.as_string())
        return PushResult(channel.id, channel.type, True, "sent")
    except Exception as exc:  # noqa: BLE001 - surfaced to caller
        return PushResult(channel.id, channel.type, False, str(exc))
