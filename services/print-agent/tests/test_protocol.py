import builtins
import importlib
import sys
import unittest
from unittest.mock import patch
from urllib.parse import quote

from photomaster_print.protocol import (
    PROTOCOL_KEY,
    ProtocolError,
    build_protocol_command,
    parse_launch_uri,
    register_protocol,
    unregister_protocol,
)


RETURN_URL = "https://photomaster.example/print-studio/"
STATE = "a" * 64


class _RegistryKey:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class FakeRegistry:
    HKEY_CURRENT_USER = object()
    REG_SZ = 1
    KEY_READ = 2
    KEY_WRITE = 4
    KEY_SET_VALUE = 8

    def __init__(self):
        self.values = {"" : {}}
        self.children = {"" : set()}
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
        return (
            len(self.children[key.path]),
            len(self.values[key.path]),
            0,
        )

    def DeleteKey(self, root, path):
        if self.children[path]:
            raise OSError("registry key is not empty")
        parent, _, name = path.rpartition("\\")
        self.children[parent].remove(name)
        del self.children[path]
        del self.values[path]
        self.operations.append(("delete", root, path))


class ProtocolTests(unittest.TestCase):
    def test_accepts_only_the_canonical_return_and_one_64_hex_state(self):
        uri = (
            "photomaster-print://connect?return="
            + quote(RETURN_URL, safe="")
            + "&state="
            + STATE
        )

        launch = parse_launch_uri(uri)

        self.assertEqual(launch.return_url, RETURN_URL)
        self.assertEqual(launch.state, STATE)

    def test_rejects_wrong_protocol_shape_or_return_url(self):
        invalid_uris = (
            "https://connect?return=" + quote(RETURN_URL, safe="") + "&state=" + STATE,
            "photomaster-print://other?return=" + quote(RETURN_URL, safe="") + "&state=" + STATE,
            "PHOTOMASTER-PRINT://connect?return=" + quote(RETURN_URL, safe="") + "&state=" + STATE,
            "photomaster-print://CONNECT?return=" + quote(RETURN_URL, safe="") + "&state=" + STATE,
            "photomaster-print://connect?return="
            + quote("https://attacker.example/print-studio/", safe="")
            + "&state="
            + STATE,
            "photomaster-print://connect?return="
            + quote(RETURN_URL, safe="")
            + "&state="
            + "A" * 64,
        )
        for uri in invalid_uris:
            with self.subTest(uri=uri):
                with self.assertRaises(ProtocolError):
                    parse_launch_uri(uri)

    def test_rejects_duplicate_and_extra_query_parameters(self):
        base = "photomaster-print://connect?return=" + quote(RETURN_URL, safe="")
        invalid_uris = (
            base + "&state=" + STATE + "&state=" + STATE,
            base + "&state=" + STATE + "&extra=1",
            base + "&state=" + STATE + "&return=" + quote(RETURN_URL, safe=""),
            base + "&state=" + STATE + "&",
            base + "&state=" + STATE + "#",
        )
        for uri in invalid_uris:
            with self.subTest(uri=uri):
                with self.assertRaises(ProtocolError):
                    parse_launch_uri(uri)

    def test_generates_current_user_protocol_registration_command(self):
        executable = r"C:\Python\python.exe"
        registry = FakeRegistry()

        command = register_protocol(registry, executable=executable)

        self.assertEqual(
            command,
            build_protocol_command(executable),
        )
        self.assertEqual(
            registry.operations[0],
            ("create", registry.HKEY_CURRENT_USER, PROTOCOL_KEY, registry.KEY_READ | registry.KEY_WRITE),
        )
        self.assertIn(
            ("set", PROTOCOL_KEY + r"\shell\open\command", "", command),
            registry.operations,
        )
        self.assertTrue(all(operation[1] is registry.HKEY_CURRENT_USER for operation in registry.operations if operation[0] in ("create", "delete")))

    def test_install_refuses_to_replace_a_registration_owned_by_another_app(self):
        registry = FakeRegistry()
        key = registry.CreateKeyEx(registry.HKEY_CURRENT_USER, PROTOCOL_KEY)
        registry.SetValueEx(key, "", 0, registry.REG_SZ, "Another application")
        command_key = registry.CreateKeyEx(
            registry.HKEY_CURRENT_USER,
            PROTOCOL_KEY + r"\shell\open\command",
        )
        registry.SetValueEx(command_key, "", 0, registry.REG_SZ, '"C:\\other\\handler.exe" "%1"')
        operations_before = list(registry.operations)

        with self.assertRaises(ProtocolError):
            register_protocol(registry, executable=r"C:\Python\python.exe")

        self.assertEqual(registry.operations, operations_before)

    def test_registry_access_errors_are_reported_without_overwriting_keys(self):
        class UnreadableRegistry(FakeRegistry):
            def OpenKey(self, root, path, reserved=0, access=0):
                raise PermissionError("private registry detail")

        with self.assertRaises(ProtocolError) as raised:
            register_protocol(UnreadableRegistry(), executable=r"C:\Python\python.exe")

        self.assertIn("could not be inspected", str(raised.exception))
        self.assertNotIn("private registry detail", str(raised.exception))

    def test_uninstall_refuses_registration_not_owned_by_this_package(self):
        registry = FakeRegistry()
        key = registry.CreateKeyEx(registry.HKEY_CURRENT_USER, PROTOCOL_KEY)
        registry.SetValueEx(key, "", 0, registry.REG_SZ, "Other application")
        command_key = registry.CreateKeyEx(
            registry.HKEY_CURRENT_USER,
            PROTOCOL_KEY + r"\shell\open\command",
        )
        registry.SetValueEx(command_key, "", 0, registry.REG_SZ, '"C:\\other\\handler.exe" "%1"')
        operations_before = list(registry.operations)

        with self.assertRaises(ProtocolError):
            unregister_protocol(registry, executable=r"C:\Python\python.exe")

        self.assertEqual(registry.operations, operations_before)

    def test_uninstall_removes_only_the_exact_owned_registration(self):
        registry = FakeRegistry()
        command = register_protocol(registry, executable=r"C:\Python\python.exe")

        removed = unregister_protocol(registry, executable=r"C:\Python\python.exe")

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
        self.assertEqual(command, build_protocol_command(r"C:\Python\python.exe"))
        self.assertFalse(unregister_protocol(registry, executable=r"C:\Python\python.exe"))

    def test_import_and_normal_import_do_not_load_or_access_winreg(self):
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


if __name__ == "__main__":
    unittest.main()
