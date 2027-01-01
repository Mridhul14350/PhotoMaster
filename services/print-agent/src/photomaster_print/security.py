"""Shared-token authorization for the local Print Agent API."""

import hashlib
import hmac


class ConnectionToken:
    __slots__ = ("_digest",)

    def __init__(self, token: str) -> None:
        if not isinstance(token, str):
            raise ValueError("PHOTOMASTER_PRINT_TOKEN must be a string.")
        if len(token) < 32:
            raise ValueError("PHOTOMASTER_PRINT_TOKEN must contain at least 32 characters.")
        try:
            encoded = token.encode("ascii")
        except UnicodeEncodeError:
            raise ValueError("PHOTOMASTER_PRINT_TOKEN must use visible ASCII characters.") from None
        if any(character < 0x21 or character > 0x7E for character in encoded):
            raise ValueError("PHOTOMASTER_PRINT_TOKEN must use visible ASCII characters.")
        self._digest = hashlib.sha256(encoded).digest()

    def validate(self, candidate: str) -> bool:
        if not isinstance(candidate, str):
            return False
        try:
            candidate_digest = hashlib.sha256(candidate.encode("ascii")).digest()
        except UnicodeEncodeError:
            return False
        return hmac.compare_digest(self._digest, candidate_digest)
