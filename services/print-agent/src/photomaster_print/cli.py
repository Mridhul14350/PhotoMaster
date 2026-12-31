"""Command-line lifecycle for the local Print Agent."""

import argparse
import os
import socket
import sys
import threading
from dataclasses import dataclass
from typing import Callable, TextIO

from .application import AgentApplication
from .errors import AgentError
from .images import ImageStore
from .imaging.preview import PreviewRenderer
from .jobs import JobService
from .printers import PrinterService, WindowsPrinterAdapter
from .printers.gdi import GDIPrintAdapter
from .protocol import DEV_ORIGIN, PRODUCTION_ORIGIN, ProtocolError, unregister_protocol
from .security import ConnectionToken
from .storage import StateStore


_HOST = "127.0.0.1"
_TOKEN_ENV = "PHOTOMASTER_PRINT_TOKEN"


@dataclass
class CliDependencies:
    runtime_factory: Callable[[], AgentApplication] | None = None
    socket_factory: Callable | None = None
    server_factory: Callable | None = None
    output: TextIO | None = None
    registry: object | None = None
    executable: str | None = None


def _create_runtime() -> AgentApplication:
    state_store = StateStore()
    images = ImageStore()
    printers = WindowsPrinterAdapter()
    printer_service = PrinterService(printers, state_store)
    jobs = JobService(images, printer_service, GDIPrintAdapter(), state_store)
    return AgentApplication(
        state_store,
        printer_service,
        images,
        PreviewRenderer(images),
        jobs,
    )


def _create_server(application, host, port, jobs, started_event):
    import uvicorn

    class AgentServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            started_event.set()

        async def shutdown(self, sockets=None):
            parent_shutdown = super().shutdown

            async def stop_listener():
                await parent_shutdown(sockets=sockets)

            await _shutdown_agent_services(jobs, stop_listener)

    config = uvicorn.Config(
        application,
        host=host,
        port=port,
        log_level="warning",
        access_log=False,
    )
    return AgentServer(config)


async def _shutdown_agent_services(jobs, stop_server):
    """Drain queued print work before Uvicorn closes its listener."""
    try:
        jobs.shutdown()
    finally:
        await stop_server()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="photomaster-print")
    parser.add_argument(
        "command",
        nargs="?",
        choices=("serve", "uninstall-protocol"),
    )
    parser.add_argument("--allow-dev-origin", action="store_true")
    return parser


def main(argv: list[str] | None = None, *, dependencies: CliDependencies | None = None) -> int:
    deps = dependencies or CliDependencies()
    output = deps.output if deps.output is not None else sys.stdout
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.error("choose a command")
    if args.allow_dev_origin and args.command != "serve":
        parser.error("--allow-dev-origin is supported only with serve")

    if args.command == "uninstall-protocol":
        try:
            removed = unregister_protocol(
                deps.registry,
                executable=deps.executable or sys.executable,
            )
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

    configured_token = os.environ.get(_TOKEN_ENV)
    if configured_token is None:
        print(
            f"Set {_TOKEN_ENV} to a random token with at least 32 characters before starting.",
            file=output,
        )
        return 2
    try:
        connection_token = ConnectionToken(configured_token)
    except ValueError as error:
        print(str(error), file=output)
        return 2

    allowed_origin = DEV_ORIGIN if args.allow_dev_origin else PRODUCTION_ORIGIN
    try:
        application = (deps.runtime_factory or _create_runtime)()
        from .api.app import create_app

        api_app = create_app(
            application,
            connection_token,
            allowed_origin=allowed_origin,
        )
        try:
            port = _serve(
                api_app,
                application.jobs,
                allowed_origin,
                deps,
                output,
            )
            return 0 if port is not None else 1
        finally:
            application.images.close()
    except AgentError as error:
        print(error.message, file=output)
        return 1
    except Exception:
        print("The local Print Agent could not start or complete its command.", file=output)
        return 1


def _serve(api_app, jobs, allowed_origin, deps, output) -> int | None:
    socket_factory = deps.socket_factory or socket.socket
    server_factory = deps.server_factory or _create_server
    api_socket = socket_factory(socket.AF_INET, socket.SOCK_STREAM)
    server = None
    server_thread = None
    server_error: list[BaseException] = []
    started_event = threading.Event()

    try:
        api_socket.bind((_HOST, 0))
        api_socket.listen(socket.SOMAXCONN)
        port = int(api_socket.getsockname()[1])
        if not 1 <= port <= 65535:
            raise RuntimeError("The operating system did not assign a valid port.")

        server = server_factory(
            api_app,
            _HOST,
            port,
            jobs,
            started_event,
        )

        def run_server():
            try:
                server.run(sockets=[api_socket])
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

        print(
            f"Print Agent API: http://{_HOST}:{port}; allowed origin: {allowed_origin}",
            file=output,
        )
        server_thread.join()
        if server_error:
            raise RuntimeError("The local Print Agent server stopped unexpectedly.") from server_error[0]
        return port
    except KeyboardInterrupt:
        return None
    finally:
        if server is not None and server_thread is not None:
            server.should_exit = True
        if server_thread is not None:
            server_thread.join()
        api_socket.close()


if __name__ == "__main__":
    raise SystemExit(main())
