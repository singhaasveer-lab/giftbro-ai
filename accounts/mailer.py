"""Provider-neutral e-mail delivery over SMTP (standard library only: no vendor SDK, no paid service, no dependency).

Everything comes from environment variables (see AccountsConfig). Nothing is hardcoded. When the configuration is incomplete the mailer is
**NOT CONFIGURED**: `configured` is False and `send` refuses to do anything, so no message is ever attempted without credentials.

Logging policy: this module logs only that a delivery failed and the exception CLASS. It never logs the recipient, the subject, the body,
the reset link, a token, the SMTP username or the SMTP password.
"""
from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from .config import AccountsConfig

logger = logging.getLogger("giftbro.mail")


class Mailer:
    def __init__(self, cfg: AccountsConfig):
        self.cfg = cfg

    @property
    def configured(self) -> bool:
        return self.cfg.email_configured

    def send(self, to: str, subject: str, body: str) -> bool:
        """Deliver one plain-text message. Returns True only if the SMTP server accepted it. Never raises."""
        c = self.cfg
        if not c.email_configured:
            logger.warning("e-mail delivery is NOT CONFIGURED; no message was sent")
            return False
        try:
            msg = EmailMessage()
            msg["From"], msg["To"], msg["Subject"] = c.smtp_from, to, subject
            msg["Date"] = formatdate(localtime=False)
            msg["Message-ID"] = make_msgid(domain=c.smtp_from.rsplit("@", 1)[-1] or "giftbro.invalid")
            msg["Auto-Submitted"] = "auto-generated"
            msg.set_content(body)
            ctx = ssl.create_default_context()  # verifies the server certificate and host name
            if c.smtp_security == "ssl":
                server: smtplib.SMTP = smtplib.SMTP_SSL(c.smtp_host, c.smtp_port, timeout=c.smtp_timeout_s, context=ctx)
            else:
                server = smtplib.SMTP(c.smtp_host, c.smtp_port, timeout=c.smtp_timeout_s)
            with server:
                server.ehlo()
                if c.smtp_security == "starttls":
                    server.starttls(context=ctx)  # refuses to continue in clear text if the server cannot upgrade
                    server.ehlo()
                if c.smtp_username:
                    server.login(c.smtp_username, c.smtp_password)
                refused = server.send_message(msg)
            return not refused
        except Exception as exc:  # network, TLS, authentication, refusal: all reported the same way, without any detail
            logger.error("e-mail delivery failed (%s)", type(exc).__name__)
            return False

    def send_password_reset(self, to: str, token: str) -> bool:
        link = f"{self.cfg.public_url}/reset-password#token={token}"  # a URL FRAGMENT: browsers never send it to servers, logs or referrers
        body = (
            "Someone asked to reset the password for your GiftBro account.\n\n"
            f"To choose a new password, open this link within {self.cfg.reset_token_minutes} minutes:\n\n{link}\n\n"
            "The link works once. If you did not ask for this, ignore this message: your password has not changed and the link will expire.\n"
        )
        return self.send(to, "Reset your GiftBro password", body)
