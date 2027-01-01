"""Explicit cleanup for the Print Agent's former Windows URL registration."""

import importlib
import sys


PROTOCOL_KEY = r"Software\Classes\photomaster-print"
PRODUCTION_ORIGIN = "https://photomaster.example"
DEV_ORIGIN = "http://127.0.0.1:4319"
_PROTOCOL_DESCRIPTION = "URL:PhotoMaster Print Protocol"


class ProtocolError(ValueError):
    """A protocol registration is invalid or not owned."""


def build_protocol_command(
    executable: str = sys.executable,
    *,
    allow_dev_origin: bool = False,
) -> str:
    """Build a previous command string for exact registration ownership checks."""
    dev_flag = " --allow-dev-origin" if allow_dev_origin else ""
    return f'"{executable}" -m photomaster_print{dev_flag} --launch-uri "%1"'


def unregister_protocol(registry=None, executable: str = sys.executable) -> bool:
    """Remove only an exact registration previously installed by this package."""
    winreg = registry if registry is not None else _load_winreg()
    if not _registration_exists(winreg):
        return False
    if not any(
        _is_owned(winreg, build_protocol_command(executable, allow_dev_origin=allow_dev_origin))
        for allow_dev_origin in (False, True)
    ):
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
        raise ProtocolError(
            "The photomaster-print registration contains data this application will not remove."
        ) from error
    return True


def _registration_exists(winreg) -> bool:
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, PROTOCOL_KEY, 0, winreg.KEY_READ)
    except FileNotFoundError:
        return False
    except OSError as error:
        raise ProtocolError(
            "The photomaster-print registration could not be inspected for this user."
        ) from error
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
        expected_values = (
            (root, "", _PROTOCOL_DESCRIPTION),
            (root, "URL Protocol", ""),
            (command_key, "", expected_command),
        )
        if any(
            winreg.QueryValueEx(key, name) != (value, winreg.REG_SZ)
            for key, name, value in expected_values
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
        raise ProtocolError("Windows protocol cleanup is available only on Windows.")
    try:
        return importlib.import_module("winreg")
    except ImportError as error:
        raise ProtocolError("Windows protocol cleanup is unavailable.") from error
