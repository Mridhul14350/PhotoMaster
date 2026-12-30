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
_SESSION_TTL_SECONDS = 30 * 60


@dataclass
class _Ticket:
    expires_at: float
    consumed: bool = False


class HandoffStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tickets: dict[str, _Ticket] = {}
        self._sessions: list[tuple[bytes, float]] = []

    def create(self, now: float) -> str:
        with self._lock:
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
            record = self._tickets.get(ticket)
            if record is None:
                raise AgentError("HANDOFF_INVALID", "The handoff ticket is invalid.", 401)
            if record.consumed:
                raise AgentError("HANDOFF_REUSED", "The handoff ticket was already used.", 401)
            if now >= record.expires_at:
                raise AgentError("HANDOFF_EXPIRED", "The handoff ticket has expired.", 401)

            record.consumed = True
            token = secrets.token_urlsafe(32)
            token_digest = hashlib.sha256(token.encode("ascii")).digest()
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
            for session_digest, expires_at in self._sessions:
                matches = hmac.compare_digest(candidate_digest, session_digest)
                if matches and now < expires_at:
                    valid = True
        return valid
