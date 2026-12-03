"""Email delivery of alert events.

Rules this module keeps (each covered by tests/integration/test_notify.py):
  * Opt-in per user. Switching email on stamps `email_enabled_since`, so the backlog is never mailed.
  * An event is mailed at most once. A failed send is retried on later cycles, up to MAX_ATTEMPTS, and the error is kept.
  * Only events that are still unacknowledged and fired within MAX_AGE are mailed (no stale mail after downtime).
  * A failing mail server never breaks alert evaluation: errors are recorded, not raised.
  * The SMTP password is read server-side only (env, secret file or Credential Manager) and never logged or returned.
  * Header injection is impossible: control characters are stripped from everything placed in a header.
  * Optional allow-list of recipient domains (FS_EMAIL_ALLOWED_DOMAINS), so alerts cannot be mailed outside the firm.

The blocking SMTP call runs in a worker thread; all database access stays on the event-loop thread.
"""
from __future__ import annotations

import asyncio
import logging
import re
import smtplib
import sqlite3
import ssl
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

from app.config import Settings
from app.db.connection import transaction
from app.secrets import get_secret

log = logging.getLogger("fsmi.notify")

MAX_ATTEMPTS = 3
MAX_AGE = timedelta(hours=24)
BATCH = 50
_EMAIL = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class NotifyError(ValueError):
    """A request the user can fix (bad address, email not configured)."""


def clean_header(text: str, limit: int = 150) -> str:
    return _CONTROL.sub(" ", text).strip()[:limit]


def _ts(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class EmailNotifier:
    def __init__(self, conn: sqlite3.Connection, settings: Settings, *, source_note: str = "", clock: Callable[[], datetime] | None = None,
                 sender: Callable[[EmailMessage], None] | None = None) -> None:
        self.conn = conn
        self.settings = settings
        self.source_note = source_note
        self.clock = clock or (lambda: datetime.now(UTC))
        self._sender = sender or self._smtp_send

    # ------------------------------------------------------------------ configuration
    @property
    def configured(self) -> bool:
        return bool(self.settings.smtp_host and self.settings.smtp_from)

    def _smtp_send(self, msg: EmailMessage) -> None:
        s = self.settings
        timeout = 20
        if s.smtp_security == "ssl":
            server: smtplib.SMTP = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=timeout, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=timeout)
        with server:
            if s.smtp_security == "starttls":
                server.starttls(context=ssl.create_default_context())
            if s.smtp_user:
                server.login(s.smtp_user, get_secret("SMTP_PASSWORD") or "")
            server.send_message(msg)

    # ------------------------------------------------------------------ preferences
    def get_prefs(self, user_id: int) -> dict:
        r = self.conn.execute("SELECT email, email_enabled FROM app_user WHERE id=?", (user_id,)).fetchone()
        return {"email_available": self.configured, "email": r["email"], "email_enabled": bool(r["email_enabled"]),
                "allowed_domains": sorted(self.settings.email_allowed_domains)}

    def validate_address(self, address: str) -> str:
        a = address.strip()
        if len(a) > 254 or not _EMAIL.match(a):
            raise NotifyError("that does not look like an email address")
        domain = a.rsplit("@", 1)[1].lower()
        allowed = self.settings.email_allowed_domains
        if allowed and domain not in allowed:
            raise NotifyError(f"alerts can only be sent to: {', '.join('@' + d for d in sorted(allowed))}")
        return a

    def set_prefs(self, user_id: int, *, email: str | None, enabled: bool) -> dict:
        cur = self.conn.execute("SELECT email, email_enabled FROM app_user WHERE id=?", (user_id,)).fetchone()
        address = self.validate_address(email) if email else None
        if email is None or email.strip() == "":
            address = cur["email"]
        if enabled:
            if not self.configured:
                raise NotifyError("email is not set up on this server (an administrator must set FS_SMTP_HOST and FS_SMTP_FROM)")
            if not address:
                raise NotifyError("enter an email address first")
        now = _ts(self.clock())
        restamp = enabled and (not cur["email_enabled"] or address != cur["email"])
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE app_user SET email=?, email_enabled=?, email_enabled_since=CASE WHEN ? THEN ? ELSE email_enabled_since END WHERE id=?",
                (address, int(enabled), int(restamp), now, user_id))
        return self.get_prefs(user_id)

    # ------------------------------------------------------------------ messages
    def _compose(self, to: str, subject: str, lines: list[str]) -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = clean_header(self.settings.smtp_from, 254)
        msg["To"] = clean_header(to, 254)
        msg["Subject"] = clean_header(subject)
        footer = ["", "--", "FS Market Intelligence: an internal research and monitoring tool. This message is not advice and is not for clients.",
                  f"Data: {self.source_note or 'unknown source'}.", "Always check the app for data quality before acting."]
        msg.set_content("\n".join(lines + footer))
        return msg

    async def _send(self, msg: EmailMessage) -> None:
        await asyncio.to_thread(self._sender, msg)

    async def send_test(self, user_id: int) -> None:
        if not self.configured:
            raise NotifyError("email is not set up on this server")
        row = self.conn.execute("SELECT email FROM app_user WHERE id=?", (user_id,)).fetchone()
        if not row["email"]:
            raise NotifyError("save an email address first")
        msg = self._compose(row["email"], "FS Market Intelligence: test message", ["This is a test. Alert emails will look like this."])
        try:
            await self._send(msg)
        except Exception as exc:  # noqa: BLE001 - reported to the person who asked
            raise NotifyError(f"the test message could not be sent: {_describe(exc)}") from None

    # ------------------------------------------------------------------ delivery
    def _pending(self) -> list[sqlite3.Row]:
        oldest = _ts(self.clock() - MAX_AGE)
        return self.conn.execute(
            """SELECT e.id, e.message, e.bar_timestamp, e.source_timestamp, e.fired_at, e.value, r.name AS rule_name, r.investment_id,
                      u.email, d.attempts AS prior_attempts
               FROM alert_event e
               JOIN alert_rule r ON r.id = e.rule_id
               JOIN app_user u ON u.id = r.user_id
               LEFT JOIN alert_delivery d ON d.event_id = e.id AND d.channel = 'email'
               WHERE u.email_enabled = 1 AND u.email IS NOT NULL
                 AND e.fired_at >= u.email_enabled_since AND e.fired_at >= ?
                 AND e.acknowledged_at IS NULL
                 AND (d.event_id IS NULL OR (d.status = 'failed' AND d.attempts < ?))
               ORDER BY e.id LIMIT ?""", (oldest, MAX_ATTEMPTS, BATCH)).fetchall()

    def _ticker(self, investment_id: str) -> str:
        r = self.conn.execute("SELECT value FROM identifier WHERE investment_id=? AND scheme='TICKER' AND valid_to IS NULL LIMIT 1",
                              (investment_id,)).fetchone()
        return r["value"] if r else "?"

    async def send_pending(self) -> dict:
        out = {"sent": 0, "failed": 0}
        if not self.configured:
            return out
        for ev in self._pending():
            ticker = self._ticker(ev["investment_id"])
            msg = self._compose(ev["email"], f"Alert: {ticker}: {ev['message']}", [
                ev["message"], "", f"Investment: {ticker}", f"Rule: {ev['rule_name'] or '(unnamed)'}",
                f"Bar: {ev['bar_timestamp'][:10]}", f"Source as of: {ev['source_timestamp'] or 'unknown'}", f"Fired: {ev['fired_at']}"])
            now = _ts(self.clock())
            try:
                await self._send(msg)
            except Exception as exc:  # noqa: BLE001 - never let a mail problem stop alert evaluation
                err = _describe(exc)
                log.warning("alert email for event %s failed: %s", ev["id"], err)
                self._record(ev["id"], "failed", err, now)
                out["failed"] += 1
            else:
                self._record(ev["id"], "sent", None, now)
                out["sent"] += 1
        return out

    def _record(self, event_id: int, status: str, error: str | None, now: str) -> None:
        with transaction(self.conn):
            self.conn.execute(
                """INSERT INTO alert_delivery(event_id, channel, status, attempts, last_error, last_attempt_at, sent_at)
                   VALUES (?, 'email', ?, 1, ?, ?, ?)
                   ON CONFLICT(event_id, channel) DO UPDATE SET status=excluded.status, attempts=alert_delivery.attempts+1,
                       last_error=excluded.last_error, last_attempt_at=excluded.last_attempt_at, sent_at=excluded.sent_at""",
                (event_id, status, error, now, now if status == "sent" else None))


def _describe(exc: Exception) -> str:
    """A short, secret-free reason. Never include the SMTP password or the full exception text of a login failure."""
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return "the mail server rejected the login"
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "the mail server refused the recipient"
    if isinstance(exc, smtplib.SMTPException):
        return f"the mail server reported an error ({type(exc).__name__})"
    if isinstance(exc, (TimeoutError, OSError)):
        return f"could not reach the mail server ({type(exc).__name__})"
    return f"{type(exc).__name__}"
