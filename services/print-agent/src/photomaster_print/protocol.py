"""Explicit per-user Windows registration for the Print Agent URL protocol."""

import importlib
import re
import sys
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlsplit


PROTOCOL_SCHEME = "photomaster-print"
PROTOCOL_KEY = r"Software\Classes\photomaster-print"
RETURN_URL = "https://photomaster.example/print-studio/"
_STATE_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_PROTOCOL_DESCRIPTION = "URL:PhotoMaster Print Protocol"


class ProtocolError(ValueError):
    """A launch URI or protocol registration is invalid or not owned."""


@dataclass(frozen=True)
class LaunchRequest:
    return_url: str
    state: str


def parse_launch_uri(uri: str) -> LaunchRequest:
    """Validate the one public protocol URI shape accepted by the agent."""
    if not isinstance(uri, str) or "#" in uri:
        raise ProtocolError("The Print Agent launch URI is invalid.")
    try:
        parsed = urlsplit(uri)
        pairs = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True)
    except (TypeError, ValueError):
        raise ProtocolError("The Print Agent launch URI is invalid.") from None

    if (
        uri.partition(":")[0] != PROTOCOL_SCHEME
        or not uri.startswith(PROTOCOL_SCHEME + "://")
        or parsed.scheme != PROTOCOL_SCHEME
        or parsed.netloc != "connect"
        or parsed.path
        or parsed.fragment
        or len(parsed.query.split("&")) != 2
        or any(not part or "=" not in part for part in parsed.query.split("&"))
        or len(pairs) != 2
        or {key for key, _ in pairs} != {"return", "state"}
        or len({key for key, _ in pairs}) != len(pairs)
    ):
        raise ProtocolError("The Print Agent launch URI is invalid.")

    parameters = dict(pairs)
    state = parameters["state"]
    raw_parameters = dict(part.split("=", 1) for part in parsed.query.split("&"))
    if (
        parameters["return"] != RETURN_URL
        or set(raw_parameters) != {"return", "state"}
        or not _STATE_PATTERN.fullmatch(state)
        or not _STATE_PATTERN.fullmatch(raw_parameters["state"])
    ):
        raise ProtocolError("The Print Agent launch URI is invalid.")
    return LaunchRequest(RETURN_URL, state)


def build_protocol_command(executable: str = sys.executable) -> str:
    """Build the exact command installed for the current Python interpreter."""
    return f'"{executable}" -m photomaster_print --launch-uri "%1"'


def register_protocol(registry=None, executable: str = sys.executable) -> str:
    """Register the URI handler under HKCU only; never called implicitly."""
    winreg = registry if registry is not None else _load_winreg()
    command = build_protocol_command(executable)
    if _registration_exists(winreg):
        if _is_owned(winreg, command):
            return command
        raise ProtocolError("The photomaster-print protocol is registered by another application.")

    try:
        root = winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            PROTOCOL_KEY,
            0,
            winreg.KEY_READ | winreg.KEY_WRITE,
        )
        try:
            winreg.SetValueEx(root, "", 0, winreg.REG_SZ, _PROTOCOL_DESCRIPTION)
            winreg.SetValueEx(root, "URL Protocol", 0, winreg.REG_SZ, "")
        finally:
            _close_key(winreg, root)
        shell = winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            PROTOCOL_KEY + r"\shell",
            0,
            winreg.KEY_READ | winreg.KEY_WRITE,
        )
        _close_key(winreg, shell)
        open_key = winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            PROTOCOL_KEY + r"\shell\open",
            0,
            winreg.KEY_READ | winreg.KEY_WRITE,
        )
        _close_key(winreg, open_key)
        command_key = winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            PROTOCOL_KEY + r"\shell\open\command",
            0,
            winreg.KEY_READ | winreg.KEY_WRITE,
        )
        try:
            winreg.SetValueEx(command_key, "", 0, winreg.REG_SZ, command)
        finally:
            _close_key(winreg, command_key)
    except OSError as error:
        raise ProtocolError("The photomaster-print protocol could not be registered for this user.") from error
    return command


def unregister_protocol(registry=None, executable: str = sys.executable) -> bool:
    """Remove only an exact registration previously installed by this package."""
    winreg = registry if registry is not None else _load_winreg()
    if not _registration_exists(winreg):
        return False
    if not _is_owned(winreg, build_protocol_command(executable)):
        raise ProtocolError("The photomaster-print protocol is not owned by this application.")

    try:
        for suffix in (
            r"\shell\open\command",
            r"\shell\open",
            r"\shell",
            "",
        ):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, PROTOCOL_KEY + suffix)
    except OSError as error:
        raise ProtocolError("The photomaster-print registration contains data this application will not remove.") from error
    return True


def _registration_exists(winreg) -> bool:
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, PROTOCOL_KEY, 0, winreg.KEY_READ)
    except FileNotFoundError:
        return False
    except OSError as error:
        raise ProtocolError("The photomaster-print registration could not be inspected for this user.") from error
    _close_key(winreg, key)
    return True


def _is_owned(winreg, expected_command: str) -> bool:
    paths = (
        PROTOCOL_KEY,
        PROTOCOL_KEY + r"\shell",
        PROTOCOL_KEY + r"\shell\open",
        PROTOCOL_KEY + r"\shell\open\command",
    )
    keys = []
    try:
        for path in paths:
            keys.append(winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ))
        root, shell, open_key, command_key = keys
        if (
            winreg.QueryValueEx(root, "")[0] != _PROTOCOL_DESCRIPTION
            or winreg.QueryValueEx(root, "URL Protocol")[0] != ""
            or winreg.QueryValueEx(command_key, "")[0] != expected_command
        ):
            return False
        return (
            _key_shape(winreg, root, {"shell"}, {"", "URL Protocol"})
            and _key_shape(winreg, shell, {"open"}, set())
            and _key_shape(winreg, open_key, {"command"}, set())
            and _key_shape(winreg, command_key, set(), {""})
        )
    except OSError:
        return False
    finally:
        for key in keys:
            _close_key(winreg, key)


def _key_shape(winreg, key, expected_subkeys: set[str], expected_values: set[str]) -> bool:
    subkey_count, value_count, _ = winreg.QueryInfoKey(key)
    return (
        subkey_count == len(expected_subkeys)
        and value_count == len(expected_values)
        and _enum_names(winreg.EnumKey, key, subkey_count) == expected_subkeys
        and _enum_names(winreg.EnumValue, key, value_count) == expected_values
    )


def _enum_names(enumerator, key, count: int) -> set[str]:
    names = set()
    for index in range(count):
        item = enumerator(key, index)
        names.add(item[0] if isinstance(item, tuple) else item)
    return names


def _close_key(winreg, key) -> None:
    close = getattr(winreg, "CloseKey", None)
    if close is not None:
        close(key)


def _load_winreg():
    if sys.platform != "win32":
        raise ProtocolError("Windows protocol registration is available only on Windows.")
    try:
        return importlib.import_module("winreg")
    except ImportError as error:
        raise ProtocolError("Windows protocol registration is unavailable.") from error
