"""Live reader test: shows exactly what a barcode reader sends. Nothing is saved or sent to MES, WMS or a PLC."""
from __future__ import annotations

import threading
from datetime import datetime

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QSpinBox,
    QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from ..config import MODES, Station
from ..processing import check_barcode
from ..scanner import ScannerClient
from . import theme

MAX_ROWS = 200


class ReaderTestDialog(QDialog):
    # Emitted from the reader thread; the first value tells old connections from the current one.
    _data = Signal(int, str)
    _status = Signal(int, bool)
    _error = Signal(int, str)

    def __init__(self, st: Station, parent=None) -> None:
        super().__init__(parent)
        self.st = st
        self.setWindowTitle(f"Reader test – {st.display_name}")
        self.resize(860, 460)
        self._client: ScannerClient | None = None
        self._run_id = 0
        self._count = 0

        title = QLabel(st.display_name)
        title.setObjectName("title")
        note = QLabel("Shows live data from the reader. Nothing is saved or sent to MES, WMS or the PLC.\n"
                      f"Station type: {MODES.get(st.mode, st.mode).split(' – ')[0]}")
        note.setObjectName("subtitle")

        self.ip = QLineEdit(st.reader_ip)
        self.ip.setPlaceholderText("Reader IP")
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(st.reader_port or 9004)
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.clicked.connect(self._toggle)
        clear = QPushButton("Clear")
        row = QHBoxLayout()
        row.addWidget(QLabel("Reader IP"))
        row.addWidget(self.ip, 1)
        row.addWidget(QLabel("Port"))
        row.addWidget(self.port)
        row.addWidget(self.connect_btn)
        row.addWidget(clear)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Time", "Data received from reader", "Serial", "Check"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        clear.clicked.connect(self._clear)

        lay = QVBoxLayout(self)
        for w in (title, note):
            lay.addWidget(w)
        lay.addLayout(row)
        lay.addWidget(self.status)
        lay.addWidget(self.table, 1)

        self._data.connect(self._on_data)
        self._status.connect(self._on_status)
        self._error.connect(self._on_error)
        self.finished.connect(lambda _=0: self.disconnect_reader())
        if self.ip.text().strip():
            self.connect_reader()
        else:
            self._say("Enter the reader IP and press Connect.", theme.MUTED)

    # ------------------------------------------------------------------
    def _say(self, text: str, color: str) -> None:
        self.status.setText(text)
        self.status.setStyleSheet(f"color:{color}; font-weight:600;")

    def _toggle(self) -> None:
        if self._client:
            self.disconnect_reader()
        else:
            self.connect_reader()

    def connect_reader(self) -> None:
        ip = self.ip.text().strip()
        if not ip:
            self._say("Enter the reader IP first.", theme.WARN)
            return
        self._run_id += 1
        run = self._run_id
        self._say(f"Connecting to {ip}:{self.port.value()} …", theme.WARN)
        self._client = ScannerClient(
            ip, self.port.value(),
            on_data=lambda text: self._data.emit(run, text),
            on_status=lambda ok: self._status.emit(run, ok),
            on_error=lambda msg: self._error.emit(run, msg),
            reconnect_seconds=2,
        )
        self._client.start()
        self._lock(True)

    def disconnect_reader(self) -> None:
        client, self._client = self._client, None
        self._run_id += 1  # ignore anything the old connection still delivers
        if client:
            threading.Thread(target=client.stop, daemon=True).start()  # may wait for a pending connect
        self._lock(False)
        self._say("Disconnected.", theme.MUTED)

    def _lock(self, on: bool) -> None:
        self.ip.setEnabled(not on)
        self.port.setEnabled(not on)
        self.connect_btn.setText("Disconnect" if on else "Connect")

    # ------------------------------------------------------------------
    def _on_status(self, run: int, ok: bool) -> None:
        if run == self._run_id and ok:
            self._say("Connected. Scan a barcode now; it will appear below.", theme.OK)

    def _on_error(self, run: int, msg: str) -> None:
        if run == self._run_id:
            self._say(f"Not connected: {msg}. Trying again… (Check the IP and port, and that no other program, "
                      "such as the old app, is using this reader.)", theme.FAIL)

    def _on_data(self, run: int, text: str) -> None:
        if run != self._run_id:
            return
        serial, ok, note = check_barcode(self.st, text)
        self._count += 1
        self._say(f"Connected. {self._count} scan{'' if self._count == 1 else 's'} received.", theme.OK)
        self.table.insertRow(0)
        # Show control characters (STX, tabs …) instead of hiding them.
        shown = "".join(c if c.isprintable() else f"<{ord(c):02X}>" for c in text)
        for col, value in enumerate((datetime.now().strftime("%H:%M:%S"), shown, serial, note)):
            item = QTableWidgetItem(value)
            item.setToolTip(value)
            if col in (1, 2):
                item.setFont(QFont("Consolas", 10))
            if col == 3:
                item.setForeground(QColor(theme.OK if ok else theme.FAIL))
            self.table.setItem(0, col, item)
        if self.table.rowCount() > MAX_ROWS:
            self.table.removeRow(self.table.rowCount() - 1)

    def _clear(self) -> None:
        self.table.setRowCount(0)
        self._count = 0
