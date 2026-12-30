"""Command-line lifecycle for the local Print Agent."""

import argparse
import socket
import sys
import threading
import time
import webbrowser
from dataclasses import dataclass
from typing import Callable, TextIO
from urllib.parse import urlencode

from .application import AgentApplication
from .errors import AgentError
from .images import FileDialog, ImageStore
from .imaging.preview import PreviewRenderer
from .jobs import JobService
from .printers import PrinterService, WindowsPrinterAdapter
from .printers.gdi import GDIPrintAdapter
from .protocol import ProtocolError, RETURN_URL, parse_launch_uri, register_protocol, unregister_protocol
from .security import HandoffStore
from .storage import StateStore


_HOST = "127.0.0.1"
_ALLOWED_ORIGIN = "https://photomaster.example"


class _CloseableHandoffStore(HandoffStore):
    """Keep launch/session secrets unusable once this agent runtime shuts down."""

    def invalidate(self) -> None:
        with self._lock:
            self._tickets.clear()
            self._sessions.clear()


@dataclass
class CliDependencies:
    runtime_factory: Callable | None = None
    socket_factory: Callable | None = None
    server_factory: Callable | None = None
    open_url: Callable[[str], bool] | None = None
    output: TextIO | None = None
    registry: object | None = None
    executable: str | None = None


def _create_runtime() -> tuple[AgentApplication, _CloseableHandoffStore]:
    state_store = StateStore()
    images = ImageStore()
    printers = WindowsPrinterAdapter()
    printer_service = PrinterService(printers, state_store)
    jobs = JobService(images, printer_service, GDIPrintAdapter(), state_store)
    application = AgentApplication(
        state_store,
        printer_service,
        images,
        PreviewRenderer(images),
        jobs,
        FileDialog(),
    )
    return application, _CloseableHandoffStore()


def _create_server(application, host, port, jobs, handoffs, started_event):
    import uvicorn

    class AgentServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            started_event.set()

        async def shutdown(self, sockets=None):
            parent_shutdown = super().shutdown

            async def stop_listener():
                await parent_shutdown(sockets=sockets)

            await _shutdown_agent_services(jobs, handoffs, stop_listener)

    config = uvicorn.Config(
        application,
        host=host,
        port=port,
        log_level="warning",
        access_log=False,
    )
    return AgentServer(config)


async def _shutdown_agent_services(jobs, handoffs, stop_server):
    """Drain jobs and invalidate handoffs before Uvicorn closes its listener."""
    try:
        jobs.shutdown()
    finally:
        try:
            handoffs.invalidate()
        finally:
            await stop_server()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="photomaster-print")
    parser.add_argument(
        "command",
        nargs="?",
        choices=("serve", "install-protocol", "uninstall-protocol"),
    )
    parser.add_argument("--launch-uri", action="append")
    return parser


def main(argv: list[str] | None = None, *, dependencies: CliDependencies | None = None) -> int:
    deps = dependencies or CliDependencies()
    output = deps.output if deps.output is not None else sys.stdout
    args = _parser().parse_args(argv)
    if args.launch_uri is not None and len(args.launch_uri) != 1:
        _parser().error("--launch-uri may be specified only once")
    launch_uri = args.launch_uri[0] if args.launch_uri else None
    if (args.command is None) == (launch_uri is None) or (
        args.command is not None and launch_uri is not None
    ):
        _parser().error("choose one command or --launch-uri")

    if args.command == "install-protocol":
        try:
            register_protocol(deps.registry, executable=deps.executable or sys.executable)
        except ProtocolError as error:
            print(str(error), file=output)
            return 1
        print("Registered photomaster-print for the current Windows user.", file=output)
        return 0

    if args.command == "uninstall-protocol":
        try:
            removed = unregister_protocol(deps.registry, executable=deps.executable or sys.executable)
        except ProtocolError as error:
            print(str(error), file=output)
            return 1
        message = (
            "Removed the photomaster-print registration for the current Windows user."
            if removed
            else "No photomaster-print registration was present for the current Windows user."
        )
        print(message, file=output)
        return 0

    launch = None
    if launch_uri is not None:
        try:
            launch = parse_launch_uri(launch_uri)
        except ProtocolError:
            print("The Print Agent launch URI is invalid.", file=output)
            return 2

    try:
        application, handoffs = (deps.runtime_factory or _create_runtime)()
        from .api.app import create_app

        api_app = create_app(application, handoffs, allowed_origin=_ALLOWED_ORIGIN)
        port = _serve(
            api_app,
            application.jobs,
            handoffs,
            launch,
            deps,
            output,
        )
        return 0 if port is not None else 1
    except AgentError as error:
        print(error.message, file=output)
        return 1
    except Exception:
        print("The local Print Agent could not start or complete its command.", file=output)
        return 1


def _serve(api_app, jobs, handoffs, launch, deps, output) -> int | None:
    socket_factory = deps.socket_factory or socket.socket
    server_factory = deps.server_factory or _create_server
    open_url = deps.open_url or webbrowser.open
    sock = socket_factory(socket.AF_INET, socket.SOCK_STREAM)
    server = None
    server_thread = None
    server_error: list[BaseException] = []
    started_event = threading.Event()

    try:
        sock.bind((_HOST, 0))
        sock.listen(socket.SOMAXCONN)
        port = int(sock.getsockname()[1])
        if not 1 <= port <= 65535:
            raise RuntimeError("The operating system did not assign a valid port.")

        server = server_factory(api_app, _HOST, port, jobs, handoffs, started_event)

        def run_server():
            try:
                server.run(sockets=[sock])
            except BaseException as error:
                server_error.append(error)
            finally:
                started_event.set()

        server_thread = threading.Thread(
            target=run_server,
            name="photomaster-print-api",
            daemon=False,
        )
        server_thread.start()
        started_event.wait()
        if server_error or not getattr(server, "started", False):
            raise RuntimeError("The local Print Agent server did not start.")

        print(f"Print Agent listening on {_HOST}:{port}; allowed origin: {_ALLOWED_ORIGIN}", file=output)
        if launch is not None:
            handoff = handoffs.create(time.time())
            fragment = urlencode(
                {"port": port, "handoff": handoff, "state": launch.state}
            )
            return_url = f"{RETURN_URL}#{fragment}"
            if not open_url(return_url):
                raise RuntimeError("The canonical Print Studio return page could not be opened.")
        server_thread.join()
        if server_error:
            raise RuntimeError("The local Print Agent server stopped unexpectedly.") from server_error[0]
        return port
    except KeyboardInterrupt:
        if server is not None:
            server.should_exit = True
        if server_thread is not None:
            server_thread.join()
        return None
    finally:
        if server is not None and server_thread is not None and server_thread.is_alive():
            server.should_exit = True
            server_thread.join()
        sock.close()


if __name__ == "__main__":
    raise SystemExit(main())
