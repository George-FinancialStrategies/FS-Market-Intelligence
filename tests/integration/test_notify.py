import smtplib
import socket
import threading
from datetime import UTC, datetime, timedelta

import pytest
from app.config import Settings
from app.db.connection import connect, migrate
from app.jobs.scheduler import run_cycle
from app.main import create_app
from app.providers.fixture import FixtureProvider
from app.services.audit import get_or_create_user
from app.services.ingestion import IngestionService
from app.services.investments import ImportRow, create_investment
from app.services.notify import MAX_ATTEMPTS, EmailNotifier, NotifyError, clean_header
from fastapi.testclient import TestClient

NOW = datetime(2026, 12, 3, 1, 0, tzinfo=UTC)


def ts(delta: timedelta) -> str:
    return (NOW + delta).strftime("%Y-%m-%dT%H:%M:%SZ")


def smtp_settings(**kw) -> Settings:
    base = {"scheduler_enabled": False, "default_user": "alice", "smtp_host": "mail.example.test", "smtp_from": "alerts@firm.test"}
    base.update(kw)
    return Settings(**base)


class Outbox:
    def __init__(self):
        self.sent, self.fail = [], None

    def __call__(self, msg):
        if self.fail:
            raise self.fail
        self.sent.append(msg)


@pytest.fixture
def env():
    conn = connect(":memory:")
    migrate(conn)
    inv = create_investment(conn, ImportRow("Fisher & Paykel", "SHARE", "NZD", "FPH", "XNZE"), approved_status="approved")
    uid = get_or_create_user(conn, "alice")
    out = Outbox()
    notifier = EmailNotifier(conn, smtp_settings(), source_note="generated sample data, not market data", clock=lambda: NOW, sender=out)

    class E:
        pass
    e = E()
    e.conn, e.inv, e.uid, e.out, e.n = conn, inv, uid, out, notifier
    rule = conn.execute("INSERT INTO alert_rule(user_id, investment_id, name, kind, condition_json) VALUES (?,?,?,?,?)",
                        (uid, inv, "Close above 30", "price", "{}")).lastrowid
    e.rule = rule

    def event(fired: timedelta, bar="2026-12-02", message="FPH closed above 30.00", acked=False):
        return conn.execute(
            "INSERT INTO alert_event(rule_id, bar_timestamp, source_timestamp, value, message, fired_at, acknowledged_at) VALUES (?,?,?,?,?,?,?)",
            (rule, bar, ts(fired), 30.5, message, ts(fired), ts(fired) if acked else None)).lastrowid
    e.event = event
    return e


def turn_on(e, address="alice@firm.test"):
    """Switch email on two hours before NOW, so events fired in the last two hours count as 'after switching on'."""
    earlier = EmailNotifier(e.conn, smtp_settings(), clock=lambda: NOW - timedelta(hours=2), sender=e.out)
    return earlier.set_prefs(e.uid, email=address, enabled=True)


# ----------------------------------------------------------------------------------------------- preferences
def test_cannot_switch_email_on_when_the_server_has_no_mail_settings(env):
    n = EmailNotifier(env.conn, Settings(scheduler_enabled=False, smtp_host="", smtp_from=""), clock=lambda: NOW)
    assert n.get_prefs(env.uid)["email_available"] is False
    with pytest.raises(NotifyError, match="not set up"):
        n.set_prefs(env.uid, email="alice@firm.test", enabled=True)


@pytest.mark.parametrize("bad", ["nobody", "a@b", "a b@firm.test", "a@firm.test\nBcc: x@evil.test", "@firm.test", "x" * 260 + "@firm.test"])
def test_bad_addresses_are_rejected(env, bad):
    with pytest.raises(NotifyError):
        env.n.set_prefs(env.uid, email=bad, enabled=True)
    assert env.n.get_prefs(env.uid)["email"] is None


def test_enabling_needs_an_address(env):
    with pytest.raises(NotifyError, match="address first"):
        env.n.set_prefs(env.uid, email=None, enabled=True)


def test_domain_allow_list_keeps_alerts_inside_the_firm(env):
    n = EmailNotifier(env.conn, smtp_settings(email_allowed_domains=frozenset({"firm.test"})), clock=lambda: NOW, sender=env.out)
    with pytest.raises(NotifyError, match="@firm.test"):
        n.set_prefs(env.uid, email="alice@gmail.com", enabled=True)
    assert n.set_prefs(env.uid, email="Alice@FIRM.test", enabled=True)["email_enabled"] is True


# ----------------------------------------------------------------------------------------------- delivery
async def test_an_event_is_mailed_once_with_provenance_and_the_disclaimer(env):
    turn_on(env)
    env.event(timedelta(minutes=-5))
    assert await env.n.send_pending() == {"sent": 1, "failed": 0}
    assert await env.n.send_pending() == {"sent": 0, "failed": 0}                       # never twice
    [msg] = env.out.sent
    assert msg["To"] == "alice@firm.test" and msg["Subject"] == "Alert: FPH: FPH closed above 30.00"
    body = msg.get_content()
    assert "Bar: 2026-12-02" in body and "generated sample data, not market data" in body and "not advice" in body
    row = env.conn.execute("SELECT status, attempts, sent_at FROM alert_delivery").fetchone()
    assert (row["status"], row["attempts"]) == ("sent", 1) and row["sent_at"]


async def test_switching_on_never_mails_the_backlog(env):
    env.event(timedelta(hours=-3), bar="2026-12-01")        # fired before email was switched on (at -2h)
    turn_on(env)
    env.event(timedelta(minutes=-1), bar="2026-12-02")
    await env.n.send_pending()
    assert [m["Subject"] for m in env.out.sent] == ["Alert: FPH: FPH closed above 30.00"] and len(env.out.sent) == 1


async def test_off_by_default_acknowledged_and_old_events_are_not_mailed(env):
    env.event(timedelta(minutes=-5), bar="2026-12-01")
    assert await env.n.send_pending() == {"sent": 0, "failed": 0}                        # nobody opted in
    env.conn.execute("DELETE FROM alert_event")
    turn_on(env)
    env.event(timedelta(minutes=-4), bar="2026-12-02", acked=True)                       # already read in the app
    assert await env.n.send_pending() == {"sent": 0, "failed": 0}
    n2 = EmailNotifier(env.conn, smtp_settings(), clock=lambda: NOW + timedelta(days=2), sender=env.out)
    env.event(timedelta(hours=1), bar="2026-12-03")
    assert await n2.send_pending() == {"sent": 0, "failed": 0}                           # outage: do not mail day-old news
    assert env.out.sent == []


async def test_a_failing_mail_server_is_recorded_retried_and_given_up_on(env):
    turn_on(env)
    eid = env.event(timedelta(minutes=-5))
    env.out.fail = smtplib.SMTPAuthenticationError(535, b"bad password hunter2")
    for attempt in range(1, MAX_ATTEMPTS + 1):
        assert await env.n.send_pending() == {"sent": 0, "failed": 1}
        row = env.conn.execute("SELECT * FROM alert_delivery WHERE event_id=?", (eid,)).fetchone()
        assert (row["status"], row["attempts"]) == ("failed", attempt)
    assert row["last_error"] == "the mail server rejected the login" and "hunter2" not in row["last_error"]
    assert await env.n.send_pending() == {"sent": 0, "failed": 0}                        # gave up after MAX_ATTEMPTS


async def test_a_failed_send_succeeds_on_a_later_cycle(env):
    turn_on(env)
    eid = env.event(timedelta(minutes=-5))
    env.out.fail = ConnectionRefusedError()
    assert (await env.n.send_pending())["failed"] == 1
    env.out.fail = None
    assert await env.n.send_pending() == {"sent": 1, "failed": 0}
    row = env.conn.execute("SELECT status, attempts FROM alert_delivery WHERE event_id=?", (eid,)).fetchone()
    assert (row["status"], row["attempts"]) == ("sent", 2)


async def test_a_message_cannot_inject_headers(env):
    turn_on(env)
    env.event(timedelta(minutes=-5), message="FPH hit 30\r\nBcc: attacker@evil.test\r\nSubject: spoof")
    await env.n.send_pending()
    [msg] = env.out.sent
    assert msg["Bcc"] is None and "\n" not in msg["Subject"] and "\r" not in msg["Subject"]
    assert clean_header("a\r\nb\x00c") == "a  b c"


async def test_test_message_goes_to_the_saved_address_and_reports_failures(env):
    with pytest.raises(NotifyError, match="save an email address"):
        await env.n.send_test(env.uid)
    env.n.set_prefs(env.uid, email="alice@firm.test", enabled=False)
    await env.n.send_test(env.uid)
    assert env.out.sent[0]["Subject"] == "FS Market Intelligence: test message"
    env.out.fail = TimeoutError()
    with pytest.raises(NotifyError, match="could not reach the mail server"):
        await env.n.send_test(env.uid)


async def test_unconfigured_server_sends_nothing_and_does_not_fail(env):
    turn_on(env)
    env.event(timedelta(minutes=-5))
    n = EmailNotifier(env.conn, Settings(scheduler_enabled=False, smtp_host=""), clock=lambda: NOW, sender=env.out)
    assert await n.send_pending() == {"sent": 0, "failed": 0} and env.out.sent == []


async def test_a_broken_mail_server_never_stops_the_scheduler_cycle(env):
    class Exploding(EmailNotifier):
        async def send_pending(self):
            raise RuntimeError("boom")
    out = await run_cycle(IngestionService(env.conn, FixtureProvider()), None, Exploding(env.conn, smtp_settings()))
    assert out["email"] is None and out["alerts"] is None
    ok = await run_cycle(IngestionService(env.conn, FixtureProvider()), None, env.n)
    assert ok["email"] == {"sent": 0, "failed": 0}


# ----------------------------------------------------------------------------------------------- API
@pytest.fixture
def api():
    conn = connect(":memory:")
    migrate(conn)
    out = Outbox()
    app = create_app(smtp_settings(), FixtureProvider(), conn)
    with TestClient(app) as c:
        c.app.state.ctx.notifier._sender = out
        c.out = out
        yield c


def test_api_round_trip_never_exposes_smtp_details(api):
    r = api.get("/api/alerts/notifications").json()
    assert r == {"email_available": True, "email": None, "email_enabled": False, "allowed_domains": []}
    r = api.put("/api/alerts/notifications", json={"email": "alice@firm.test", "email_enabled": True})
    assert r.status_code == 200 and r.json()["email_enabled"] is True
    assert "mail.example.test" not in r.text and "alerts@firm.test" not in r.text
    assert api.put("/api/alerts/notifications", json={"email": "nope", "email_enabled": True}).status_code == 422
    assert api.get("/api/alerts/notifications").json()["email"] == "alice@firm.test"          # a bad edit changed nothing


def test_api_test_message_and_preferences_are_per_user(api):
    assert api.post("/api/alerts/notifications/test").status_code == 422                      # no address yet
    api.put("/api/alerts/notifications", json={"email": "alice@firm.test", "email_enabled": False})
    assert api.post("/api/alerts/notifications/test").json() == {"sent": True}
    assert api.out.sent[0]["To"] == "alice@firm.test"
    bob = api.get("/api/alerts/notifications", headers={"x-fs-user": "bob"}).json()
    assert bob["email"] is None and bob["email_enabled"] is False


# ----------------------------------------------------------------------------------------------- real SMTP path
class TinySmtp:
    """A minimal SMTP server on localhost, so the real smtplib code path is exercised (no mocks)."""

    def __init__(self):
        self.messages: list[str] = []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn, conn.makefile("rwb") as f:
                def say(line):
                    f.write(line.encode() + b"\r\n")
                    f.flush()
                say("220 tiny ESMTP")
                data, in_data = [], False
                for raw in f:
                    line = raw.decode().rstrip("\r\n")
                    if in_data:
                        if line == ".":
                            self.messages.append("\n".join(data))
                            data, in_data = [], False
                            say("250 queued")
                        else:
                            data.append(line)
                        continue
                    cmd = line.upper()
                    if cmd.startswith(("EHLO", "HELO")):
                        say("250 tiny")
                    elif cmd.startswith("DATA"):
                        in_data = True
                        say("354 go ahead")
                    elif cmd.startswith("QUIT"):
                        say("221 bye")
                        break
                    else:
                        say("250 ok")

    def close(self):
        self.sock.close()


async def test_real_smtplib_delivery_end_to_end(env):
    server = TinySmtp()
    try:
        settings = smtp_settings(smtp_host="127.0.0.1", smtp_port=server.port, smtp_security="none")
        real = EmailNotifier(env.conn, settings, source_note="generated sample data, not market data", clock=lambda: NOW)
        earlier = EmailNotifier(env.conn, settings, clock=lambda: NOW - timedelta(hours=2))
        earlier.set_prefs(env.uid, email="alice@firm.test", enabled=True)
        env.event(timedelta(minutes=-5))
        assert await real.send_pending() == {"sent": 1, "failed": 0}
        [raw] = server.messages
        assert "Subject: Alert: FPH: FPH closed above 30.00" in raw and "To: alice@firm.test" in raw and "From: alerts@firm.test" in raw
        assert "not advice" in raw
    finally:
        server.close()


async def test_unreachable_mail_server_is_reported_not_raised(env):
    dead = socket.socket()
    dead.bind(("127.0.0.1", 0))
    port = dead.getsockname()[1]
    dead.close()                                                  # nothing is listening on this port any more
    settings = smtp_settings(smtp_host="127.0.0.1", smtp_port=port, smtp_security="none")
    n = EmailNotifier(env.conn, settings, clock=lambda: NOW)
    EmailNotifier(env.conn, settings, clock=lambda: NOW - timedelta(hours=2)).set_prefs(env.uid, email="alice@firm.test", enabled=True)
    env.event(timedelta(minutes=-5))
    assert await n.send_pending() == {"sent": 0, "failed": 1}
    assert "could not reach the mail server" in env.conn.execute("SELECT last_error FROM alert_delivery").fetchone()[0]
