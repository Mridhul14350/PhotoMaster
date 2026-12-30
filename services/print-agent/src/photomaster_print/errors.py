"""Shared structured errors for translating application failures to HTTP."""

from typing import Any


class AgentError(Exception):
    code: str
    message: str
    status: int

    def __init__(self, code: str, message: str, status: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status

    def to_dict(self) -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message}}
