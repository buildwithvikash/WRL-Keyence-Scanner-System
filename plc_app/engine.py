"""Runs the readers and processes scans in the background, reporting to the UI via Qt signals."""
from __future__ import annotations

import logging
import queue
import threading

from PySide6.QtCore import QObject, Signal

from .config import AppConfig, Station
from .logs import log
from .mes import AvatarMes, MesBackend, SimulatedMes
from .plc import PlcDriver, SimulatedPlc
from .processing import ScanOutcome, process_scan
from .scanner import ScannerClient
from .wms import SimulatedWms, WmsBackend

# Reader states shown on the station cards
IDLE, CONNECTING, CONNECTED, DISCONNECTED = "idle", "connecting", "connected", "disconnected"


class _QtLogHandler(logging.Handler):
    def __init__(self, engine: "Engine") -> None:
        super().__init__(level=logging.INFO)
        self.engine = engine

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.engine.log_message.emit(record.levelname, record.getMessage())
        except RuntimeError:
            pass  # UI already closed


class Engine(QObject):
    station_state = Signal(int, str)
    scan_done = Signal(object)            # ScanOutcome
    log_message = Signal(str, str)        # level, text
    running_changed = Signal(bool)
    start_failed = Signal(str)

    def __init__(self, cfg: AppConfig) -> None:
        super().__init__()
        self.cfg = cfg
        self.running = False
        self._scanners: dict[int, ScannerClient] = {}
        self._queue: queue.Queue = queue.Queue()
        self._worker: threading.Thread | None = None
        self._mes: MesBackend | None = None
        self._plc: PlcDriver | None = None
        self._wms = None
        self._busy = threading.Lock()
        log.addHandler(_QtLogHandler(self))

    # ---- lifecycle ---------------------------------------------------
    def start(self) -> None:
        if self.running or self._busy.locked():
            return
        threading.Thread(target=self._start, name="engine-start", daemon=True).start()

    def _start(self) -> None:
        with self._busy:
            try:
                if self.cfg.simulation:
                    self._mes, self._plc = SimulatedMes(), SimulatedPlc()
                    log.info("Starting in SIMULATION mode – no MES, database or PLC writes.")
                else:
                    log.info("Loading MES components …")
                    self._mes, self._plc = AvatarMes(self.cfg.dll_dir, self.cfg.db_connection), PlcDriver()
                    log.info("MES ready (DLLs from %s).", self._mes.dll_dir)
                # Inactive stations count too: "Test scan" works on them.
                wms_stations = [s for s in self.cfg.stations if s.wms_unloading]
                self._wms = None
                if wms_stations:
                    try:
                        self._wms = SimulatedWms() if self.cfg.simulation else WmsBackend(
                            self.cfg.wms_connection, self.cfg.db_connection)
                    except ValueError as exc:
                        if any(s.enabled for s in wms_stations):
                            raise
                        log.warning("WMS Dispatch Unloading is off: %s", exc)
                if self._wms:
                    log.info("WMS Dispatch Unloading on: %s", ", ".join(s.display_name for s in wms_stations))
            except Exception as exc:  # noqa: BLE001
                log.error("Could not start: %s", exc)
                self.start_failed.emit(str(exc))
                return

            self._queue = queue.Queue()
            self._worker = threading.Thread(target=self._work, name="scan-worker", daemon=True)
            self._worker.start()
            for st in self.cfg.stations:
                if st.enabled and st.reader_ready:
                    self.station_state.emit(st.index, CONNECTING)
                    sc = ScannerClient(
                        st.reader_ip, st.reader_port,
                        on_data=lambda text, s=st: self._on_reader_data(s, text),
                        on_status=lambda ok, i=st.index: self.station_state.emit(i, CONNECTED if ok else DISCONNECTED),
                        reconnect_seconds=self.cfg.reconnect_seconds,
                    )
                    self._scanners[st.index] = sc
                    sc.start()
                elif st.reader_ip and st.reader_ip != "0.0.0.0":
                    why = "it has no reader port" if st.enabled else "the station is not Active"
                    log.warning("%s: reader %s is NOT connected because %s (Settings → Stations).",
                                st.display_name, st.reader_ip, why)
            self.running = True
            n = len(self._scanners)
            log.info("Started – %d reader%s active.", n, "" if n == 1 else "s")
            self.running_changed.emit(True)

    def stop(self) -> None:
        if not self.running:
            return
        threading.Thread(target=self._stop, name="engine-stop", daemon=True).start()

    def _stop(self) -> None:
        with self._busy:
            for idx, sc in list(self._scanners.items()):
                sc.stop()
                self.station_state.emit(idx, IDLE)
            self._scanners.clear()
            self._queue.put(None)
            if self._worker:
                self._worker.join(timeout=10)
            self.running = False
            log.info("Stopped – all readers disconnected.")
            self.running_changed.emit(False)

    def shutdown(self) -> None:
        """Blocking stop used when the window closes."""
        if self.running:
            self._stop()

    # ---- scans -------------------------------------------------------
    def inject(self, index: int, barcode: str) -> None:
        """Feed a barcode as if the reader had sent it (commissioning / testing)."""
        if not self.running:
            raise RuntimeError("Press START first.")
        self._queue.put((index, barcode))

    def _on_reader_data(self, st: Station, text: str) -> None:
        log.info("%s: received '%s' from reader", st.display_name, text)
        self._queue.put((st.index, text))

    def uses_reader(self, ip: str, port: int) -> bool:
        return any((c.ip, c.port) == (ip, port) for c in self._scanners.values())

    def _station(self, index: int) -> Station | None:
        return next((s for s in self.cfg.stations if s.index == index), None)

    def _work(self) -> None:
        # One worker: scans are handled one at a time, in arrival order, as in the C# app.
        while True:
            item = self._queue.get()
            if item is None:
                return
            index, text = item
            st = self._station(index)
            if st is None:
                continue
            try:
                outcome = process_scan(st, text, self._mes, self._plc, self.cfg.plc_pulse_seconds, self._wms)
            except Exception as exc:  # noqa: BLE001
                log.exception("Unexpected error processing scan at %s", st.display_name)
                outcome = ScanOutcome(st.index, st.display_name, text, error=str(exc), result="Error")
            self.scan_done.emit(outcome)
