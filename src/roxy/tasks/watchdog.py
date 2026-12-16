"""Cloud cost guard and inactivity email watchdog for ROXY."""

import logging
import smtplib
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any, Protocol

import httpx

from roxy.memory.manager import MemoryManager

logger = logging.getLogger(__name__)

WATCHDOG_PREF_KEY = "inactivity_watchdog_v1"


class EmailTransport(Protocol):
    """Protocol for sending inactivity notification emails (mockable in tests)."""

    def send_email(self, *, to_addr: str, subject: str, body: str) -> None:
        ...


class SmtplibEmailTransport:
    """Zero-dependency SMTP email sender (supports Gmail App Passwords via SSL/STARTTLS)."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        username: str,
        password: str,
        from_addr: str | None = None,
        timeout_seconds: float = 12.0,
    ) -> None:
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.from_addr = from_addr or username
        self.timeout_seconds = timeout_seconds

    def send_email(self, *, to_addr: str, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.from_addr
        msg["To"] = to_addr
        msg.set_content(body)

        if self.port == 465:
            with smtplib.SMTP_SSL(self.host, self.port, timeout=self.timeout_seconds) as smtp:
                smtp.login(self.username, self.password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout_seconds) as smtp:
                smtp.starttls()
                smtp.login(self.username, self.password)
                smtp.send_message(msg)


class ResendEmailTransport:
    """Resend HTTPS API email sender (alternative when SMTP ports are blocked)."""

    def __init__(
        self,
        *,
        api_key: str,
        from_addr: str = "ROXY Watchdog <onboarding@resend.dev>",
        timeout_seconds: float = 12.0,
    ) -> None:
        self.api_key = api_key
        self.from_addr = from_addr
        self.timeout_seconds = timeout_seconds

    def send_email(self, *, to_addr: str, subject: str, body: str) -> None:
        with httpx.Client(timeout=self.timeout_seconds) as client:
            resp = client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "from": self.from_addr,
                    "to": [to_addr],
                    "subject": subject,
                    "text": body,
                },
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"Resend API failed ({resp.status_code}): {resp.text[:200]}")


@dataclass(frozen=True)
class WatchdogCheckResult:
    """Outcome of evaluating inactivity threshold and optional email notification."""

    idle_days: float
    threshold_days: float
    alert_sent: bool
    reason: str
    alerts_sent_count: int


class InactivityWatchdog:
    """Tracks real user interactions and emails a shutdown reminder when ROXY goes idle."""

    def __init__(
        self,
        memory: MemoryManager,
        *,
        alert_email_to: str | None = None,
        threshold_days: float = 6.0,
        cooldown_hours: float = 72.0,
        public_url: str | None = None,
        email_transport: EmailTransport | None = None,
    ) -> None:
        self.memory = memory
        self.alert_email_to = alert_email_to.strip() if alert_email_to else None
        self.threshold_days = threshold_days
        self.cooldown_hours = cooldown_hours
        self.public_url = public_url.strip().rstrip("/") if public_url else None
        self.email_transport = email_transport
        self._ensure_initialized()

    @property
    def is_configured(self) -> bool:
        return bool(self.alert_email_to and self.email_transport is not None)

    def _load_state(self) -> dict[str, Any]:
        raw = self.memory.load_preference(WATCHDOG_PREF_KEY)
        return dict(raw) if isinstance(raw, dict) else {}

    def _save_state(self, state: dict[str, Any]) -> None:
        self.memory.save_preference(WATCHDOG_PREF_KEY, state, category="watchdog")

    def _ensure_initialized(self) -> None:
        state = self._load_state()
        if not state.get("last_activity_at"):
            self._save_state(
                {
                    "last_activity_at": datetime.now(UTC).isoformat(),
                    "last_source": "startup",
                    "last_alert_sent_at": None,
                    "alerts_sent_count": 0,
                }
            )

    def record_activity(self, source: str = "user_request", *, now: datetime | None = None) -> None:
        """Record real user interaction and clear prior inactivity alert lock."""
        ref = (now if now is not None else datetime.now(UTC)).astimezone(UTC)
        state = self._load_state()
        state["last_activity_at"] = ref.isoformat()
        state["last_source"] = source
        # Reset alert timestamp once user returns so a future idle streak can alert again
        state["last_alert_sent_at"] = None
        self._save_state(state)

    def status_dict(self, *, now: datetime | None = None) -> dict[str, Any]:
        ref = (now if now is not None else datetime.now(UTC)).astimezone(UTC)
        state = self._load_state()
        last_raw = state.get("last_activity_at")
        idle_days = 0.0
        if isinstance(last_raw, str):
            try:
                last_dt = datetime.fromisoformat(last_raw).astimezone(UTC)
                idle_days = max(0.0, (ref - last_dt).total_seconds() / 86400.0)
            except ValueError:
                idle_days = 0.0
        return {
            "configured": self.is_configured,
            "alert_email_to": self.alert_email_to,
            "threshold_days": self.threshold_days,
            "cooldown_hours": self.cooldown_hours,
            "idle_days": round(idle_days, 3),
            "last_activity_at": last_raw,
            "last_source": state.get("last_source"),
            "last_alert_sent_at": state.get("last_alert_sent_at"),
            "alerts_sent_count": int(state.get("alerts_sent_count") or 0),
        }

    def _build_email(self, idle_days: float, last_activity_at: str | None) -> tuple[str, str]:
        url_line = f"Instance: {self.public_url}/ui/\n" if self.public_url else ""
        subject = f"ROXY Cost Guard: Inactive for {idle_days:.1f} days — Pause/Delete Cloud VM?"
        body = (
            f"Hi,\n\n"
            f"ROXY has not received any user commands for {idle_days:.1f} days "
            f"(last activity: {last_activity_at or 'unknown'}).\n"
            f"{url_line}\n"
            "If you are taking a break from using ROXY, consider pausing or deleting your cloud VM "
            "and Public IP (`roxy-ip` in Resource Group `Personal_AI` on portal.azure.com) so your "
            "Azure student credits aren't spent while idle.\n\n"
            "To silence this reminder, simply send any message to ROXY.\n"
        )
        return subject, body

    def evaluate_and_notify(
        self,
        *,
        now: datetime | None = None,
        force: bool = False,
    ) -> WatchdogCheckResult:
        """Check inactivity duration and email the user once per cooldown window."""
        ref = (now if now is not None else datetime.now(UTC)).astimezone(UTC)
        state = self._load_state()
        status = self.status_dict(now=ref)
        idle_days = float(status["idle_days"])
        count = int(status["alerts_sent_count"])

        if not force and idle_days < self.threshold_days:
            return WatchdogCheckResult(
                idle_days=idle_days,
                threshold_days=self.threshold_days,
                alert_sent=False,
                reason="active_within_threshold",
                alerts_sent_count=count,
            )

        last_alert_raw = state.get("last_alert_sent_at")
        if not force and isinstance(last_alert_raw, str):
            try:
                last_alert_dt = datetime.fromisoformat(last_alert_raw).astimezone(UTC)
                hours_since = (ref - last_alert_dt).total_seconds() / 3600.0
                if hours_since < self.cooldown_hours:
                    return WatchdogCheckResult(
                        idle_days=idle_days,
                        threshold_days=self.threshold_days,
                        alert_sent=False,
                        reason="cooldown_active",
                        alerts_sent_count=count,
                    )
            except ValueError:
                pass

        if not self.is_configured or self.email_transport is None or not self.alert_email_to:
            return WatchdogCheckResult(
                idle_days=idle_days,
                threshold_days=self.threshold_days,
                alert_sent=False,
                reason="email_not_configured",
                alerts_sent_count=count,
            )

        subject, body = self._build_email(idle_days, status.get("last_activity_at"))
        self.email_transport.send_email(to_addr=self.alert_email_to, subject=subject, body=body)
        state["last_alert_sent_at"] = ref.isoformat()
        state["alerts_sent_count"] = count + 1
        self._save_state(state)
        logger.info("Sent inactivity alert email to %s (idle_days=%.2f)", self.alert_email_to, idle_days)
        return WatchdogCheckResult(
            idle_days=idle_days,
            threshold_days=self.threshold_days,
            alert_sent=True,
            reason="alert_sent" if not force else "forced_test_alert",
            alerts_sent_count=count + 1,
        )
