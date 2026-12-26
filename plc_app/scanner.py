"""TCP client for network barcode readers (replaces Sato_Network_Client_DLL).

Connects to the reader, reports connected/disconnected, delivers each
barcode, and reconnects automatically when the link drops.
"""
from __future__ import annotations

import socket
import threading
from typing import Callable

from .logs import connection_log, log

IDLE_FLUSH_SECONDS = 0.5  # deliver data with no CR/LF after this much silence


class ScannerClient:
    def __init__(
        self,
        ip: str,
        port: int,
        on_data: Callable[[str], None],
        on_status: Callable[[bool], None],
        reconnect_seconds: int = 5,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self.ip, self.port = ip, port
        self._on_data, self._on_status, self._on_error = on_data, on_status, on_error
        self._reconnect = max(1, reconnect_seconds)
        self._stop = threading.Event()
        self._sock: socket.socket | None = None
        self._connected: bool | None = None
        self._thread = threading.Thread(target=self._run, name=f"scanner-{ip}", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        sock = self._sock
        if sock:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()
        self._thread.join(timeout=3)

    # ------------------------------------------------------------------
    def _set_status(self, connected: bool) -> None:
        if connected != self._connected:
            self._connected = connected
            self._on_status(connected)

    def _emit(self, raw: bytes) -> None:
        text = raw.decode("ascii", errors="replace").strip("\r\n\x00 ")
        if text:
            self._on_data(text)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self._sock = socket.create_connection((self.ip, self.port), timeout=5)
                self._sock.settimeout(IDLE_FLUSH_SECONDS)
                self._set_status(True)
                log.info("Reader %s:%s connected", self.ip, self.port)
                self._read_loop(self._sock)
            except OSError as exc:
                if self._stop.is_set():
                    break
                if self._connected is not False:
                    log.warning("Reader %s:%s not connected: %s", self.ip, self.port, exc)
                connection_log(self.ip, "Not connected")
                self._set_status(False)
                if self._on_error:
                    self._on_error(str(exc))
            finally:
                if self._sock:
                    self._sock.close()
                    self._sock = None
            self._stop.wait(self._reconnect)
        self._set_status(False)

    def _read_loop(self, sock: socket.socket) -> None:
        buf = b""
        while not self._stop.is_set():
            try:
                chunk = sock.recv(4096)
            except socket.timeout:
                if buf:
                    self._emit(buf)
                    buf = b""
                continue
            if not chunk:
                raise ConnectionError("connection closed by reader")
            buf += chunk
            while True:
                cut = min((i for i in (buf.find(b"\r"), buf.find(b"\n")) if i >= 0), default=-1)
                if cut < 0:
                    break
                line, buf = buf[:cut], buf[cut + 1:]
                self._emit(line)
