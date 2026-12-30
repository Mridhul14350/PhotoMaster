import io
import threading
import time
import unittest
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from fastapi.testclient import TestClient

from photomaster_print.application import AgentApplication
from photomaster_print.cli import (
    CliDependencies,
    _shutdown_agent_services,
    main,
)
from photomaster_print.errors import AgentError
from photomaster_print.protocol import RETURN_URL
from photomaster_print.security import HandoffStore


ORIGIN = "https://photomaster.example"
STATE = "b" * 64
LAUNCH_URI = (
    "photomaster-print://connect?return="
    "https%3A%2F%2Fphotomaster.example%2Fprint-studio%2F&state="
    + STATE
)


class FakeJobs:
    def __init__(self, events):
        self.events = events

    def shutdown(self):
        self.events.append("jobs-shutdown")


class CountingHandoffs(HandoffStore):
    def __init__(self, events):
        super().__init__()
        self.events = events
        self.created = 0

    def create(self, now):
        self.created += 1
        return super().create(now)

    def invalidate(self):
        self.events.append("handoffs-invalidated")
        super().invalidate()


class FakeSocket:
    def __init__(self):
        self.bound = None
        self.listened = False
        self.closed = False

    def bind(self, address):
        self.bound = address

    def listen(self, backlog):
        self.listened = True

    def getsockname(self):
        return self.bound[0], 43123

    def close(self):
        self.closed = True


class FakeServer:
    def __init__(self, app, jobs, handoffs, started, events):
        self.app = app
        self.jobs = jobs
        self.handoffs = handoffs
        self.started_event = started
        self.events = events
        self.stop_event = threading.Event()
        self.started = False
        self._should_exit = False

    @property
    def should_exit(self):
        return self._should_exit

    @should_exit.setter
    def should_exit(self, value):
        self._should_exit = value
        if value:
            self.stop_event.set()

    def run(self, sockets):
        self.sockets = sockets
        self.started = True
        self.started_event.set()
        if getattr(self, "auto_stop", False):
            self.should_exit = True
        self.stop_event.wait()

        async def stop_listener():
            self.events.append("server-stopped")

        import asyncio

        asyncio.run(_shutdown_agent_services(self.jobs, self.handoffs, stop_listener))


class CliTests(unittest.TestCase):
    def _dependencies(self, on_open=None, auto_stop=False):
        events = []
        output = io.StringIO()
        sock = FakeSocket()
        handoffs = CountingHandoffs(events)
        jobs = FakeJobs(events)
        application = AgentApplication(None, None, None, None, jobs, None)
        from photomaster_print.api.app import create_app

        api_app = create_app(application, handoffs)
        started = threading.Event()
        servers = []

        def server_factory(app, host, port, server_jobs, server_handoffs, event):
            self.assertEqual(host, "127.0.0.1")
            self.assertEqual(port, 43123)
            server = FakeServer(app, server_jobs, server_handoffs, event, events)
            server.auto_stop = auto_stop
            servers.append(server)
            return server

        def runtime_factory():
            return application, handoffs

        def socket_factory(family, socket_type):
            return sock

        def open_url(url):
            if on_open is not None:
                on_open(url, api_app, handoffs, servers[-1])
            servers[-1].should_exit = True
            return True

        dependencies = CliDependencies(
            runtime_factory=runtime_factory,
            socket_factory=socket_factory,
            server_factory=server_factory,
            open_url=open_url,
            output=output,
            registry=object(),
            executable=r"C:\Python\python.exe",
        )
        return dependencies, events, output, sock, handoffs, servers

    def test_cli_requires_exactly_one_supported_command(self):
        dependencies, _, _, _, _, _ = self._dependencies()

        for args in (
            [],
            ["serve", "install-protocol"],
            ["unexpected"],
            ["--launch-uri"],
            ["--launch-uri", LAUNCH_URI, "--launch-uri", LAUNCH_URI],
            ["serve", "--launch-uri", LAUNCH_URI],
        ):
            with self.subTest(args=args):
                with self.assertRaises(SystemExit):
                    main(args, dependencies=dependencies)

    def test_explicit_protocol_commands_use_the_injected_registry_only(self):
        dependencies, _, output, _, _, _ = self._dependencies()
        with patch("photomaster_print.cli.register_protocol") as register:
            result = main(["install-protocol"], dependencies=dependencies)
        self.assertEqual(result, 0)
        register.assert_called_once_with(
            dependencies.registry,
            executable=dependencies.executable,
        )
        self.assertIn("Registered photomaster-print", output.getvalue())

        with patch("photomaster_print.cli.unregister_protocol", return_value=True) as unregister:
            result = main(["uninstall-protocol"], dependencies=dependencies)
        self.assertEqual(result, 0)
        unregister.assert_called_once_with(
            dependencies.registry,
            executable=dependencies.executable,
        )
        self.assertIn("Removed the photomaster-print registration", output.getvalue())

    def test_invalid_launch_uri_is_rejected_before_runtime_or_browser_start(self):
        dependencies, _, output, _, _, _ = self._dependencies()
        runtime_calls = []
        dependencies.runtime_factory = lambda: runtime_calls.append("runtime")

        result = main(
            ["--launch-uri", LAUNCH_URI + "&unexpected=1"],
            dependencies=dependencies,
        )

        self.assertEqual(result, 2)
        self.assertEqual(runtime_calls, [])
        self.assertIn("launch URI is invalid", output.getvalue())

    def test_launch_opens_only_canonical_return_and_health_works_in_test_client(self):
        def exercise_api(url, api_app, handoffs, server):
            parts = urlsplit(url)
            self.assertEqual(parts.scheme, "https")
            self.assertEqual(parts.netloc + parts.path, "photomaster.example/print-studio/")
            self.assertEqual(parts._replace(fragment="").geturl(), RETURN_URL)
            params = parse_qs(parts.fragment, strict_parsing=True)
            self.assertEqual(set(params), {"port", "handoff", "state"})
            self.assertEqual(params["port"], ["43123"])
            self.assertEqual(params["state"], [STATE])
            with TestClient(api_app) as client:
                exchanged = client.post(
                    "/api/session/exchange",
                    headers={"Origin": ORIGIN},
                    json={"handoff": params["handoff"][0]},
                )
                self.assertEqual(exchanged.status_code, 200)
                session_token = exchanged.json()["sessionToken"]
                health = client.get(
                    "/api/health",
                    headers={"Origin": ORIGIN, "X-Session-Token": session_token},
                )
                self.assertEqual(health.status_code, 200)
                self.assertEqual(health.json(), {"status": "ok"})

        dependencies, events, output, sock, handoffs, servers = self._dependencies(exercise_api)

        result = main(["--launch-uri", LAUNCH_URI], dependencies=dependencies)

        self.assertEqual(result, 0)
        self.assertEqual(len(servers), 1)
        self.assertEqual(handoffs.created, 1)
        self.assertEqual(sock.bound, ("127.0.0.1", 0))
        self.assertTrue(sock.listened)
        self.assertTrue(sock.closed)
        self.assertEqual(events, ["jobs-shutdown", "handoffs-invalidated", "server-stopped"])
        self.assertIn("127.0.0.1:43123", output.getvalue())
        self.assertIn(ORIGIN, output.getvalue())
        self.assertNotIn("sessionToken", output.getvalue())

    def test_serve_starts_without_handoff_or_protocol_registry_access(self):
        dependencies, events, output, sock, handoffs, servers = self._dependencies(auto_stop=True)
        dependencies.open_url = lambda _url: self.fail("serve must not open a URL")

        result = main(["serve"], dependencies=dependencies)

        self.assertEqual(result, 0)
        self.assertEqual(handoffs.created, 0)
        self.assertEqual(events, ["jobs-shutdown", "handoffs-invalidated", "server-stopped"])
        self.assertEqual(len(servers), 1)
        self.assertTrue(sock.closed)
        self.assertIn("127.0.0.1:43123", output.getvalue())
        self.assertIn(ORIGIN, output.getvalue())

    def test_shutdown_drains_jobs_and_invalidates_handoffs_before_server_stop(self):
        events = []
        jobs = FakeJobs(events)
        handoffs = CountingHandoffs(events)
        ticket = handoffs.create(time.time())

        async def stop_server():
            events.append("server-stop-requested")

        import asyncio

        asyncio.run(_shutdown_agent_services(jobs, handoffs, stop_server))

        self.assertEqual(
            events,
            ["jobs-shutdown", "handoffs-invalidated", "server-stop-requested"],
        )
        with self.assertRaises(AgentError) as raised:
            handoffs.exchange(ticket, ORIGIN, time.time())
        self.assertEqual(raised.exception.code, "HANDOFF_INVALID")


if __name__ == "__main__":
    unittest.main()
