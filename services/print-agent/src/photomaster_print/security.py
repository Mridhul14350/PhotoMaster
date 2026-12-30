"""In-memory single-use handoffs and short-lived sessions."""

import hashlib
import hmac
import secrets
import threading
from dataclasses import dataclass
from datetime import datetime, timezone

from .errors import AgentError
from .models import SessionResponse


_ALLOWED_ORIGIN = "https://photomaster.example"
_TICKET_TTL_SECONDS = 60
_TICKET_REPLAY_WINDOW_SECONDS = 60
_MAX_RETAINED_TICKETS = 256
_SESSION_TTL_SECONDS = 30 * 60
_MAX_LIVE_SESSIONS = 64


@dataclass
class _Ticket:
    expires_at: float
    consumed: bool = False


class HandoffStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tickets: dict[str, _Ticket] = {}
        self._sessions: list[tuple[bytes, float]] = []

    def invalidate(self) -> None:
        """Invalidate all outstanding launch tickets and API sessions."""
        with self._lock:
            self._tickets.clear()
            self._sessions.clear()

    def create(self, now: float) -> str:
        with self._lock:
            self._prune_tickets(now)
            if len(self._tickets) >= _MAX_RETAINED_TICKETS:
                raise self._busy_error()

            ticket = secrets.token_urlsafe(32)
            while ticket in self._tickets:
                ticket = secrets.token_urlsafe(32)
            self._tickets[ticket] = _Ticket(now + _TICKET_TTL_SECONDS)
            return ticket

    def exchange(self, ticket: str, origin: str, now: float) -> SessionResponse:
        if origin != _ALLOWED_ORIGIN:
            raise AgentError(
                "ORIGIN_NOT_ALLOWED",
                "The request origin is not allowed.",
                403,
            )

        with self._lock:
            self._prune_tickets(now)
            self._prune_sessions(now)
            record = self._tickets.get(ticket)
            if record is None:
                raise AgentError("HANDOFF_INVALID", "The handoff ticket is invalid.", 401)
            if record.consumed:
                raise AgentError("HANDOFF_REUSED", "The handoff ticket was already used.", 401)
            if now >= record.expires_at:
                raise AgentError("HANDOFF_EXPIRED", "The handoff ticket has expired.", 401)
            if len(self._sessions) >= _MAX_LIVE_SESSIONS:
                raise self._busy_error()

            token = secrets.token_urlsafe(32)
            token_digest = hashlib.sha256(token.encode("ascii")).digest()
            record.consumed = True
            self._sessions.append((token_digest, now + _SESSION_TTL_SECONDS))

            return SessionResponse(
                token,
                datetime.fromtimestamp(now + _SESSION_TTL_SECONDS, tz=timezone.utc),
            )

    def validate_session(self, token: str, now: float) -> bool:
        if not isinstance(token, str):
            return False

        candidate_digest = hashlib.sha256(token.encode("utf-8")).digest()
        valid = False
        with self._lock:
            self._prune_sessions(now)
            for session_digest, expires_at in self._sessions:
                matches = hmac.compare_digest(candidate_digest, session_digest)
                if matches and now < expires_at:
                    valid = True
        return valid

    def _prune_tickets(self, now: float) -> None:
        self._tickets = {
            ticket: record
            for ticket, record in self._tickets.items()
            if now < record.expires_at + _TICKET_REPLAY_WINDOW_SECONDS
        }

    def _prune_sessions(self, now: float) -> None:
        self._sessions = [
            (session_digest, expires_at)
            for session_digest, expires_at in self._sessions
            if now < expires_at
        ]

    @staticmethod
    def _busy_error() -> AgentError:
        return AgentError(
            "AGENT_BUSY",
            "The print agent is at capacity. Try again shortly.",
            503,
        )
