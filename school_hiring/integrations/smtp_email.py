"""SMTP email delivery adapter."""

from __future__ import annotations

import smtplib
from collections.abc import Mapping
from email.message import EmailMessage
from email.utils import formataddr
from typing import TYPE_CHECKING, Any

from . import NotificationDeliveryError

if TYPE_CHECKING:
    from ..models import Notification


def as_bool(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


class SMTPEmailAdapter:
    def __init__(self, config: Mapping[str, Any]):
        self.config = config

    def required(self, key: str) -> str:
        value = str(self.config.get(key, "")).strip()
        if not value:
            raise NotificationDeliveryError(f"{key} is not configured")
        return value

    def send(self, notification: Notification) -> str:
        host = self.required("SMTP_HOST")
        from_email = self.required("SMTP_FROM_EMAIL")
        port = int(self.config.get("SMTP_PORT", 587))
        timeout = int(self.config.get("SMTP_TIMEOUT", 15))
        use_ssl = as_bool(self.config.get("SMTP_USE_SSL", False))
        use_tls = as_bool(self.config.get("SMTP_USE_TLS", True))

        message = EmailMessage()
        message["From"] = formataddr(
            (str(self.config.get("SMTP_FROM_NAME", "SD Public School")), from_email)
        )
        message["To"] = notification.recipient
        reply_to = str((notification.payload or {}).get("reply_to", "")).strip()
        if reply_to:
            message["Reply-To"] = reply_to
        message["Subject"] = notification.subject
        message.set_content(notification.body)

        smtp_class = smtplib.SMTP_SSL if use_ssl else smtplib.SMTP
        try:
            with smtp_class(host, port, timeout=timeout) as server:
                if use_tls and not use_ssl:
                    server.starttls()
                username = str(self.config.get("SMTP_USERNAME", "")).strip()
                if username:
                    server.login(username, str(self.config.get("SMTP_PASSWORD", "")))
                server.send_message(message)
        except (OSError, smtplib.SMTPException) as exc:
            raise NotificationDeliveryError(f"Email delivery failed: {exc}") from exc
        return ""
