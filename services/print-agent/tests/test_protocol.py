import builtins
import importlib
import sys
import unittest
from unittest.mock import patch

import photomaster_print.protocol as protocol
from photomaster_print.protocol import (
    PROTOCOL_KEY,
    ProtocolError,
    build_protocol_command,
    unregister_protocol,
)


_PROTOCOL_DESCRIPTION = "URL:PhotoMaster Print Protocol"


class _RegistryKey:
    def __init__(self, path):
        self.path = path


class FakeRegistry:
    HKEY_CURRENT_USER = object()
    REG_SZ = 1
    KEY_READ = 2
    KEY_WRITE = 4
    KEY_SET_VALUE = 8

    def __init__(self):
        self.values = {"": {}}
        self.children = {"": set()}
        self.operations = []

    def _ensure(self, path):
        current = ""
        for part in path.split("\\"):
            next_path = part if not current else current + "\\" + part
            self.children.setdefault(current, set()).add(part)
            self.children.setdefault(next_path, set())
            self.values.setdefault(next_path, {})
            current = next_path
        return current

    def OpenKey(self, root, path, reserved=0, access=0):
        full = self._ensure(path) if path == "" else path
        if full not in self.values:
            raise FileNotFoundError(path)
        return _RegistryKey(full)

    def CreateKeyEx(self, root, path, reserved=0, access=0):
        self.operations.append(("create", root, path, access))
        return _RegistryKey(self._ensure(path))

    def SetValueEx(self, key, name, reserved, value_type, value):
        self.operations.append(("set", key.path, name, value))
        self.values[key.path][name] = (value, value_type)

    def QueryValueEx(self, key, name):
        try:
            return self.values[key.path][name]
        except KeyError:
            raise FileNotFoundError(name) from None

    def EnumKey(self, key, index):
        try:
            return sorted(self.children[key.path])[index]
        except IndexError:
            raise OSError("no more keys") from None

    def EnumValue(self, key, index):
        try:
            name, (value, value_type) = sorted(self.values[key.path].items())[index]
            return name, value, value_type
        except IndexError:
            raise OSError("no more values") from None

    def QueryInfoKey(self, key):
        return len(self.children[key.path]), len(self.values[key.path]), 0

    def DeleteKey(self, root, path):
        if self.children[path]:
            raise OSError("registry key is not empty")
        parent, _, name = path.rpartition("\\")
        self.children[parent].remove(name)
        del self.children[path]
        del self.values[path]
        self.operations.append(("delete", root, path))


def seed_previous_registration(registry, executable, allow_dev_origin=False):
    root = registry.CreateKeyEx(registry.HKEY_CURRENT_USER, PROTOCOL_KEY)
    registry.SetValueEx(root, "", 0, registry.REG_SZ, _PROTOCOL_DESCRIPTION)
    registry.SetValueEx(root, "URL Protocol", 0, registry.REG_SZ, "")
    registry.CreateKeyEx(registry.HKEY_CURRENT_USER, PROTOCOL_KEY + r"\shell")
    registry.CreateKeyEx(registry.HKEY_CURRENT_USER, PROTOCOL_KEY + r"\shell\open")
    command_key = registry.CreateKeyEx(
        registry.HKEY_CURRENT_USER,
        PROTOCOL_KEY + r"\shell\open\command",
    )
    command = build_protocol_command(
        executable,
        allow_dev_origin=allow_dev_origin,
    )
    registry.SetValueEx(command_key, "", 0, registry.REG_SZ, command)
    return command


class ProtocolTests(unittest.TestCase):
    def test_launch_and_install_entry_points_are_removed(self):
        self.assertFalse(hasattr(protocol, "parse_launch_uri"))
        self.assertFalse(hasattr(protocol, "register_protocol"))

    def test_uninstall_removes_only_the_exact_owned_registration(self):
        registry = FakeRegistry()
        executable = r"C:\Python\python.exe"
        command = seed_previous_registration(registry, executable)

        removed = unregister_protocol(registry, executable=executable)

        self.assertTrue(removed)
        self.assertEqual(
            [operation[2] for operation in registry.operations if operation[0] == "delete"],
            [
                PROTOCOL_KEY + r"\shell\open\command",
                PROTOCOL_KEY + r"\shell\open",
                PROTOCOL_KEY + r"\shell",
                PROTOCOL_KEY,
            ],
        )
        self.assertEqual(command, build_protocol_command(executable))
        self.assertFalse(unregister_protocol(registry, executable=executable))

    def test_uninstall_accepts_exact_owned_development_registration(self):
        registry = FakeRegistry()
        executable = r"C:\Python\python.exe"
        seed_previous_registration(registry, executable, allow_dev_origin=True)

        self.assertTrue(unregister_protocol(registry, executable=executable))

    def test_uninstall_refuses_registration_not_owned_or_with_extra_values(self):
        registry = FakeRegistry()
        root = registry.CreateKeyEx(registry.HKEY_CURRENT_USER, PROTOCOL_KEY)
        registry.SetValueEx(root, "", 0, registry.REG_SZ, "Another application")
        command_key = registry.CreateKeyEx(
            registry.HKEY_CURRENT_USER,
            PROTOCOL_KEY + r"\shell\open\command",
        )
        registry.SetValueEx(command_key, "", 0, registry.REG_SZ, '"C:\\other\\handler.exe" "%1"')
        operations_before = list(registry.operations)

        with self.assertRaises(ProtocolError):
            unregister_protocol(registry, executable=r"C:\Python\python.exe")
        self.assertEqual(registry.operations, operations_before)

        owned_registry = FakeRegistry()
        seed_previous_registration(owned_registry, r"C:\Python\python.exe")
        owned_root = owned_registry.OpenKey(
            owned_registry.HKEY_CURRENT_USER,
            PROTOCOL_KEY,
        )
        owned_registry.SetValueEx(owned_root, "unexpected", 0, registry.REG_SZ, "keep")
        with self.assertRaises(ProtocolError):
            unregister_protocol(owned_registry, executable=r"C:\Python\python.exe")

    def test_import_never_accesses_winreg(self):
        original_import = builtins.__import__
        imported = []

        def guarded_import(name, *args, **kwargs):
            if name == "winreg":
                imported.append(name)
                raise AssertionError("registry access is explicit only")
            return original_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=guarded_import):
            for name in ("photomaster_print.protocol", "photomaster_print.cli"):
                sys.modules.pop(name, None)
                importlib.import_module(name)

        self.assertEqual(imported, [])
