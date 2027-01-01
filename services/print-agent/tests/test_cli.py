import io
import threading
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from photomaster_print.application import AgentApplication
from photomaster_print.cli import CliDependencies, main
from photomaster_print.images import ImageStore


ORIGIN = "https://photomaster.example"
DEV_ORIGIN = "http://127.0.0.1:4319"
TOKEN = "configured-agent-token-" + ("a" * 32)


class FakeJobs:
    def __init__(self, events):
        self.events = events

    def shutdown(self):
        self.events.append("jobs-shutdown")


class FakeSocket:
    def __init__(self, assigned_port):
        self.assigned_port = assigned_port
        self.bound = None
        self.listened = False
        self.closed = False

    def bind(self, address):
        self.bound = address

    def listen(self, _backlog):
        self.listened = True

    def getsockname(self):
        return self.bound[0], self.bound[1] or self.assigned_port

    def close(self):
        self.closed = True


class FakeServer:
    def __init__(self, app, jobs, started_event, events, auto_stop):
        self.app = app
        self.jobs = jobs
        self.started_event = started_event
        self.events = events
        self.auto_stop = auto_stop
        self.started = False
        self._stop = threading.Event()
        self._should_exit = False

    @property
    def should_exit(self):
        return self._should_exit

    @should_exit.setter
    def should_exit(self, value):
        self._should_exit = value
        if value:
            self._stop.set()

    def run(self, sockets):
        self.sockets = sockets
        self.started = True
        self.started_event.set()
        if self.auto_stop:
            self.should_exit = True
        self._stop.wait()

        async def stop_listener():
            self.events.append("server-stopped")

        import asyncio

        asyncio.run(self.jobs_shutdown(stop_listener))

    async def jobs_shutdown(self, stop_listener):
        from photomaster_print.cli import _shutdown_agent_services

        await _shutdown_agent_services(self.jobs, stop_listener)


class CliTests(unittest.TestCase):
    def _dependencies(self, *, auto_stop=True):
        events = []
        output = io.StringIO()
        sockets = []
        servers = []
        jobs = FakeJobs(events)
        application = AgentApplication(None, None, ImageStore(), None, jobs)
        apps = []

        def runtime_factory():
            return application

        def socket_factory(_family, _socket_type):
            sock = FakeSocket(43123)
            sockets.append(sock)
            return sock

        def server_factory(app, host, port, server_jobs, started_event):
            self.assertEqual(host, "127.0.0.1")
            self.assertEqual(port, 43123)
            server = FakeServer(
                app,
                server_jobs,
                started_event,
                events,
                auto_stop,
            )
            apps.append(app)
            servers.append(server)
            return server

        dependencies = CliDependencies(
            runtime_factory=runtime_factory,
            socket_factory=socket_factory,
            server_factory=server_factory,
            output=output,
            registry=object(),
            executable=r"C:\Python\python.exe",
        )
        return dependencies, events, output, sockets, servers, apps

    def test_parser_removes_protocol_install_and_launch_entry_points(self):
        from photomaster_print.cli import _parser

        parser = _parser()
        command = next(action for action in parser._actions if action.dest == "command")
        self.assertEqual(set(command.choices), {"serve", "uninstall-protocol"})
        self.assertFalse(any(action.dest == "launch_uri" for action in parser._actions))

    def test_serve_requires_connection_token_before_runtime_or_socket_creation(self):
        dependencies, _, output, sockets, _, apps = self._dependencies()
        runtime_calls = []
        dependencies.runtime_factory = lambda: runtime_calls.append("runtime")

        with patch.dict("os.environ", {}, clear=True):
            result = main(["serve"], dependencies=dependencies)

        self.assertNotEqual(result, 0)
        self.assertIn("PHOTOMASTER_PRINT_TOKEN", output.getvalue())
        self.assertEqual(runtime_calls, [])
        self.assertEqual(sockets, [])
        self.assertEqual(apps, [])

    def test_serve_rejects_short_token_before_runtime_or_socket_creation(self):
        dependencies, _, output, sockets, _, _ = self._dependencies()
        runtime_calls = []
        dependencies.runtime_factory = lambda: runtime_calls.append("runtime")

        with patch.dict("os.environ", {"PHOTOMASTER_PRINT_TOKEN": "short"}, clear=True):
            result = main(["serve"], dependencies=dependencies)

        self.assertNotEqual(result, 0)
        self.assertIn("32", output.getvalue())
        self.assertEqual(runtime_calls, [])
        self.assertEqual(sockets, [])

    def test_serve_binds_loopback_reports_url_and_never_prints_token(self):
        dependencies, events, output, sockets, servers, apps = self._dependencies()

        with patch.dict("os.environ", {"PHOTOMASTER_PRINT_TOKEN": TOKEN}, clear=True):
            result = main(["serve"], dependencies=dependencies)

        self.assertEqual(result, 0)
        self.assertEqual([sock.bound for sock in sockets], [("127.0.0.1", 0)])
        self.assertTrue(all(sock.listened and sock.closed for sock in sockets))
        self.assertEqual(len(servers), 1)
        self.assertEqual(len(apps), 1)
        self.assertEqual(events, ["jobs-shutdown", "server-stopped"])
        self.assertIn("http://127.0.0.1:43123", output.getvalue())
        self.assertIn(ORIGIN, output.getvalue())
        self.assertNotIn(TOKEN, output.getvalue())
        with TestClient(servers[0].app) as client:
            health = client.get(
                "/api/health",
                headers={"Origin": ORIGIN, "Authorization": f"Bearer {TOKEN}"},
            )
        self.assertEqual(health.status_code, 200)

    def test_development_origin_requires_explicit_serve_flag(self):
        dependencies, _, output, _, servers, _ = self._dependencies()
        with patch.dict("os.environ", {"PHOTOMASTER_PRINT_TOKEN": TOKEN}, clear=True):
            try:
                result = main(["serve", "--allow-dev-origin"], dependencies=dependencies)
            except SystemExit as error:
                self.fail(f"serve must accept explicit development origin: {error}")

        self.assertEqual(result, 0)
        self.assertIn(DEV_ORIGIN, output.getvalue())
        with TestClient(servers[0].app) as client:
            accepted = client.get(
                "/api/health",
                headers={"Origin": DEV_ORIGIN, "Authorization": f"Bearer {TOKEN}"},
            )
            rejected = client.get(
                "/api/health",
                headers={"Origin": ORIGIN, "Authorization": f"Bearer {TOKEN}"},
            )
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(rejected.status_code, 403)

    def test_uninstall_protocol_remains_explicit(self):
        dependencies, _, output, _, _, _ = self._dependencies()

        with patch("photomaster_print.cli.unregister_protocol", return_value=True) as uninstall:
            result = main(["uninstall-protocol"], dependencies=dependencies)

        self.assertEqual(result, 0)
        uninstall.assert_called_once_with(
            dependencies.registry,
            executable=dependencies.executable,
        )
        self.assertIn("Removed the photomaster-print registration", output.getvalue())


if __name__ == "__main__":
    unittest.main()
