"""Localhost-only TCP JSON-line IPC server and client."""

from __future__ import annotations

import logging
import socket
import socketserver
import threading
from typing import Any, Callable

from positron.ipc.protocol import IPCRequest, IPCResponse, verify_token

logger = logging.getLogger("positron.ipc")

MAX_LINE_BYTES = 65536


class _AuthenticatedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_class: type[socketserver.BaseRequestHandler],
        token: str,
        dispatcher: Callable[[IPCRequest], IPCResponse],
    ) -> None:
        self.token = token
        self.dispatcher = dispatcher
        super().__init__(server_address, handler_class)


class _IPCHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        raw = self.rfile.readline(MAX_LINE_BYTES + 1)
        if not raw or len(raw) > MAX_LINE_BYTES:
            resp = IPCResponse(ok=False, error="Invalid or oversized IPC frame.")
            self.wfile.write((resp.model_dump_json() + "\n").encode("utf-8"))
            return
        try:
            req = IPCRequest.model_validate_json(raw.decode("utf-8"))
        except Exception as exc:
            resp = IPCResponse(ok=False, error=f"Malformed request: {exc}")
            self.wfile.write((resp.model_dump_json() + "\n").encode("utf-8"))
            return

        server: _AuthenticatedTCPServer = self.server  # type: ignore[assignment]
        if not verify_token(server.token, req.token):
            logger.warning("Rejected unauthorized IPC request for command=%s", req.command)
            resp = IPCResponse(ok=False, error="Unauthorized IPC token.")
            self.wfile.write((resp.model_dump_json() + "\n").encode("utf-8"))
            return

        try:
            resp = server.dispatcher(req)
        except Exception as exc:
            logger.error("IPC handler error: %s", exc)
            resp = IPCResponse(ok=False, error=f"Internal handler error: {exc}")
        self.wfile.write((resp.model_dump_json() + "\n").encode("utf-8"))


class LocalIPCServer:
    """Runs an authenticated loopback-only IPC server on 127.0.0.1."""

    def __init__(
        self,
        token: str,
        dispatcher: Callable[[IPCRequest], IPCResponse],
        port: int = 0,
    ) -> None:
        self._token = token
        self._dispatcher = dispatcher
        self._port = port
        self._server: _AuthenticatedTCPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        if self._server is None:
            return self._port
        return int(self._server.server_address[1])

    def start(self) -> int:
        if self._server is not None:
            return self.port
        self._server = _AuthenticatedTCPServer(
            ("127.0.0.1", self._port),
            _IPCHandler,
            token=self._token,
            dispatcher=self._dispatcher,
        )
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None


class LocalIPCClient:
    """Synchronous client for sending authenticated requests to LocalIPCServer."""

    def __init__(self, port: int, token: str, timeout: float = 5.0) -> None:
        self.port = port
        self.token = token
        self.timeout = timeout

    def send(self, command: str, payload: dict[str, Any] | None = None) -> IPCResponse:
        req = IPCRequest(token=self.token, command=command, payload=payload or {})  # type: ignore[arg-type]
        raw = (req.model_dump_json() + "\n").encode("utf-8")
        with socket.create_connection(("127.0.0.1", self.port), timeout=self.timeout) as sock:
            sock.settimeout(self.timeout)
            sock.sendall(raw)
            buf = bytearray()
            while len(buf) < MAX_LINE_BYTES:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                buf.extend(chunk)
                if b"\n" in chunk:
                    break
        line = bytes(buf).split(b"\n", 1)[0].decode("utf-8")
        return IPCResponse.model_validate_json(line)
