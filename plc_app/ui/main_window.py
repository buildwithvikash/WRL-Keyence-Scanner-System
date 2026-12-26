"""Main dashboard window."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
    QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy,
    QSplitter, QSystemTrayIcon, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from ..config import MODES, PLC_MAKES, AppConfig, Station
from ..engine import Engine
from ..processing import ScanOutcome
from . import theme
from .reader_test import ReaderTestDialog
from .settings_dialog import SettingsDialog

MAX_ROWS = 500


def dot_icon(color: str, size: int = 64) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(theme.SURFACE_2))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(0, 0, size, size, 14, 14)
    p.setBrush(QColor(color))
    p.drawEllipse(size // 4, size // 4, size // 2, size // 2)
    p.end()
    return QIcon(pm)


class Dot(QLabel):
    def __init__(self, size: int = 12) -> None:
        super().__init__()
        self._size = size
        self.setFixedSize(size, size)
        self.set_color(theme.IDLE)

    def set_color(self, color: str) -> None:
        self.setStyleSheet(f"background:{color}; border-radius:{self._size // 2}px;")


class StationCard(QFrame):
    def __init__(self, st: Station, on_test, on_reader_test) -> None:
        super().__init__()
        self.setObjectName("card")
        self.st = st
        self._on_test = on_test
        self.ok_count = self.fail_count = 0
        self.setMinimumWidth(250)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        self.dot = Dot()
        self.title = QLabel()
        self.title.setObjectName("cardTitle")
        self.state = QLabel()
        self.state.setObjectName("subtitle")
        head = QHBoxLayout()
        head.addWidget(self.dot)
        head.addWidget(self.title, 1)
        head.addWidget(self.state)

        self.mode = QLabel()
        self.mode.setObjectName("chip")
        self.wms_chip = QLabel("WMS")
        self.wms_chip.setObjectName("chip")
        self.wms_chip.setToolTip("FG scans are also logged to WMS Dispatch Unloading")
        self.wms_chip.setStyleSheet(f"color:{theme.ACCENT};")
        self.wms_line = QLabel()
        self.wms_line.setWordWrap(True)
        self.info = QLabel()
        self.info.setObjectName("subtitle")
        self.info.setWordWrap(True)

        self.serial = QLabel("—")
        self.serial.setObjectName("serial")
        self.serial.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.result = QLabel("Waiting for first scan")
        self.result.setObjectName("subtitle")
        self.result.setWordWrap(True)
        self.counts = QLabel()
        test = QPushButton("Test scan")
        test.setObjectName("small")
        test.setToolTip("Send a barcode to this station by hand")
        test.clicked.connect(lambda: self._on_test(self.st))
        reader = QPushButton("Reader test")
        reader.setObjectName("small")
        reader.setToolTip("See live what the real reader is sending (nothing is saved)")
        reader.clicked.connect(lambda: on_reader_test(self.st))
        foot = QHBoxLayout()
        foot.addWidget(self.counts, 1)
        foot.addWidget(reader)
        foot.addWidget(test)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)
        lay.addLayout(head)
        mode_row = QHBoxLayout()
        mode_row.addWidget(self.mode)
        mode_row.addWidget(self.wms_chip)
        mode_row.addStretch()
        lay.addLayout(mode_row)
        lay.addWidget(self.info)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet(f"color:{theme.BORDER};")
        lay.addWidget(line)
        lay.addWidget(QLabel("Last scan", objectName="statLabel"))
        lay.addWidget(self.serial)
        lay.addWidget(self.result)
        lay.addWidget(self.wms_line)
        lay.addLayout(foot)
        self.refresh_config(st)
        self.set_state("idle")

    def refresh_config(self, st: Station) -> None:
        self.st = st
        self.title.setText(st.display_name)
        self.mode.setText(MODES.get(st.mode, st.mode).split(" – ")[0])
        self.wms_chip.setVisible(st.wms_unloading)
        self.wms_line.setVisible(st.wms_unloading)
        if st.wms_unloading and not self.wms_line.text():
            self.wms_line.setText("WMS: waiting for first FG")
            self.wms_line.setStyleSheet(f"color:{theme.MUTED};")
        plc = f"{st.plc_ip}{':' + str(st.plc_port) if st.plc_port else ''} · {PLC_MAKES.get(st.plc_make, st.plc_make).split(' ')[0]}" if st.plc_ready else "not set"
        self.info.setText(
            f"Reader  {st.reader_ip or '—'}:{st.reader_port or '—'}\n"
            f"PLC       {plc}\n"
            f"Station {st.station_code or '—'}  ·  Process {st.process_code or '—'}"
        )
        self.setProperty("disabledStation", not st.enabled)
        self.style().unpolish(self)
        self.style().polish(self)
        self._update_counts()
        if not st.enabled:
            self.set_state("idle")

    def set_state(self, state: str) -> None:
        if not self.st.enabled:
            self.dot.set_color(theme.IDLE)
            self.state.setText("Inactive – reader off")
            return
        self.dot.set_color(theme.STATE_COLORS.get(state, theme.IDLE))
        self.state.setText(theme.STATE_TEXT.get(state, state))

    def show_outcome(self, o: ScanOutcome) -> None:
        self.serial.setText(o.serial or o.raw or "—")
        color = theme.FAIL if (o.error or o.ok is False) else theme.OK if o.ok else theme.MUTED
        text = o.result + (f" (code {o.code})" if o.ok is not None else "")
        if o.error:
            text += f"\n{o.error}"
        self.result.setText(f"{o.time:%H:%M:%S}  {text}")
        self.result.setStyleSheet(f"color:{color};")
        if o.wms:
            self.wms_line.setText(f"WMS: {o.wms}")
            self.wms_line.setStyleSheet(f"color:{theme.OK if o.wms_ok else theme.FAIL};")
        if o.ok:
            self.ok_count += 1
        elif o.ok is False:
            self.fail_count += 1
        self._update_counts()

    def _update_counts(self) -> None:
        self.counts.setText(
            f"<span style='color:{theme.OK}'>✔ {self.ok_count}</span>&nbsp;&nbsp;"
            f"<span style='color:{theme.FAIL}'>✘ {self.fail_count}</span>"
        )


class StatTile(QFrame):
    def __init__(self, label: str) -> None:
        super().__init__()
        self.setObjectName("stat")
        self.value = QLabel("0")
        self.value.setObjectName("statValue")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(0)
        lay.addWidget(self.value)
        lay.addWidget(QLabel(label, objectName="statLabel"))

    def set(self, v, color: str | None = None) -> None:
        self.value.setText(str(v))
        self.value.setStyleSheet(f"color:{color};" if color else "")


class MainWindow(QMainWindow):
    def __init__(self, cfg: AppConfig) -> None:
        super().__init__()
        self._reader_dlg: ReaderTestDialog | None = None
        self.cfg = cfg
        self.engine = Engine(cfg)
        self.states: dict[int, str] = {}
        self.total = self.passed = self.failed = 0
        self._quitting = False

        self.setWindowTitle("PLC Scanner Integration")
        self.setWindowIcon(dot_icon(theme.ACCENT))
        self.resize(1500, 920)

        central = QWidget(objectName="central")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)
        root.addLayout(self._header())
        root.addLayout(self._stats())

        split = QSplitter(Qt.Vertical)
        split.addWidget(self._station_grid())
        split.addWidget(self._bottom_tabs())
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setChildrenCollapsible(False)
        root.addWidget(split, 1)

        self._tray()
        e = self.engine
        e.station_state.connect(self._on_state)
        e.scan_done.connect(self._on_scan)
        e.log_message.connect(self._on_log)
        e.running_changed.connect(self._on_running)
        e.start_failed.connect(self._on_start_failed)

        self._clock_timer = QTimer(self, interval=1000, timeout=self._tick)
        self._clock_timer.start()
        self._tick()
        self._refresh_mode_badge()
        self._update_stats()
        self._on_log("INFO", "Ready. Press START to connect the readers.")

    # ---- layout ------------------------------------------------------
    def _header(self) -> QHBoxLayout:
        title = QLabel("PLC Scanner Integration", objectName="title")
        sub = QLabel("Barcode readers → MES → PLC", objectName="subtitle")
        box = QVBoxLayout()
        box.setSpacing(0)
        box.addWidget(title)
        box.addWidget(sub)
        self.badge = QLabel()
        self.clock = QLabel(objectName="clock")
        self.settings_btn = QPushButton("⚙  Settings")
        self.settings_btn.clicked.connect(self._open_settings)
        logs_btn = QPushButton("📂  Logs")
        logs_btn.setToolTip("Open the log folder")
        logs_btn.clicked.connect(self._open_logs)
        self.start_btn = QPushButton("▶  START", objectName="start")
        self.start_btn.setMinimumWidth(150)
        self.start_btn.clicked.connect(self._toggle)
        h = QHBoxLayout()
        h.addLayout(box)
        h.addSpacing(16)
        h.addWidget(self.badge, 0, Qt.AlignVCenter)
        h.addStretch()
        h.addWidget(self.clock)
        h.addSpacing(12)
        h.addWidget(logs_btn)
        h.addWidget(self.settings_btn)
        h.addWidget(self.start_btn)
        return h

    def _stats(self) -> QHBoxLayout:
        self.t_active = StatTile("Active readers")
        self.t_conn = StatTile("Connected")
        self.t_total = StatTile("Scans this session")
        self.t_pass = StatTile("Passed")
        self.t_fail = StatTile("Failed")
        h = QHBoxLayout()
        h.setSpacing(12)
        for t in (self.t_active, self.t_conn, self.t_total, self.t_pass, self.t_fail):
            h.addWidget(t)
        return h

    def _station_grid(self) -> QWidget:
        holder = QWidget()
        self.grid = QGridLayout(holder)
        self.grid.setSpacing(12)
        self.grid.setContentsMargins(0, 0, 4, 0)
        self.cards: dict[int, StationCard] = {}
        self._build_cards()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(holder)
        return scroll

    def _build_cards(self) -> None:
        """(Re)lay out one card per station plus the 'Add station' tile; keeps counters of kept stations."""
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w is not None and w not in self.cards.values():
                w.deleteLater()
        for r in range(self.grid.rowCount()):
            self.grid.setRowStretch(r, 0)
        keep = {st.index for st in self.cfg.stations}
        for idx in [i for i in self.cards if i not in keep]:
            self.cards.pop(idx).deleteLater()
            self.states.pop(idx, None)
        cols = 5
        for i, st in enumerate(self.cfg.stations):
            card = self.cards.get(st.index)
            if card is None:
                card = self.cards[st.index] = StationCard(st, self._test_scan, self._reader_test)
            else:
                card.refresh_config(st)
            self.grid.addWidget(card, i // cols, i % cols)
        n = len(self.cfg.stations)
        add = QPushButton("＋\nAdd station", objectName="addTile")
        add.setToolTip("Add a new station / barcode reader")
        add.setMinimumHeight(120)
        add.setEnabled(not self.engine.running)
        add.clicked.connect(lambda: self._open_settings(add_new=True))
        self.add_tile = add
        self.grid.addWidget(add, n // cols, n % cols)
        self.grid.setRowStretch(n // cols + 1, 1)

    def _bottom_tabs(self) -> QWidget:
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["Time", "Station", "Barcode / Serial", "Result", "Code", "WMS Unloading", "PLC"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(6, QHeaderView.Stretch)

        self.log_view = QPlainTextEdit(readOnly=True)
        self.log_view.setMaximumBlockCount(2000)
        self.log_view.setStyleSheet("font-family: Consolas, monospace; font-size: 9.5pt;")

        self.tabs = QTabWidget()
        self.tabs.addTab(self.table, "Live activity")
        self.tabs.addTab(self.log_view, "Event log")
        return self.tabs

    def _tray(self) -> None:
        self.tray = QSystemTrayIcon(dot_icon(theme.IDLE), self)
        self.tray.setToolTip("PLC Scanner Integration – stopped")
        menu = QMenu()
        menu.addAction(QAction("Show window", self, triggered=self._show_from_tray))
        self.tray_toggle = QAction("Start", self, triggered=self._toggle)
        menu.addAction(self.tray_toggle)
        menu.addSeparator()
        menu.addAction(QAction("Exit", self, triggered=self._quit))
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self._show_from_tray() if reason == QSystemTrayIcon.Trigger else None
        )
        self.tray.show()

    # ---- behaviour ---------------------------------------------------
    def _tick(self) -> None:
        self.clock.setText(datetime.now().strftime("%a %d %b %Y   %H:%M:%S"))

    def _refresh_mode_badge(self) -> None:
        if self.cfg.simulation:
            self.badge.setText("SIMULATION")
            self.badge.setObjectName("badgeSim")
            self.badge.setToolTip("No MES, database or PLC writes. Turn off in Settings for production.")
        else:
            self.badge.setText("LIVE")
            self.badge.setObjectName("badgeLive")
            self.badge.setToolTip("Connected to production MES and PLCs.")
        self.badge.style().unpolish(self.badge)
        self.badge.style().polish(self.badge)

    def _toggle(self) -> None:
        if self.engine.running:
            if QMessageBox.question(self, "Stop", "Stop all readers? Scans will not be processed while stopped.") \
                    != QMessageBox.Yes:
                return
            self.start_btn.setEnabled(False)
            self.start_btn.setText("Stopping…")
            self.engine.stop()
        else:
            self.start_btn.setEnabled(False)
            self.start_btn.setText("Starting…")
            self._close_reader_test()  # a reader usually accepts one connection
            self.engine.start()

    def _on_running(self, running: bool) -> None:
        self.start_btn.setEnabled(True)
        self.start_btn.setText("■  STOP" if running else "▶  START")
        self.start_btn.setProperty("running", running)
        self.start_btn.style().unpolish(self.start_btn)
        self.start_btn.style().polish(self.start_btn)
        self.settings_btn.setEnabled(not running)
        self.add_tile.setEnabled(not running)
        self.add_tile.setToolTip("Stop first to add stations" if running else "Add a new station / barcode reader")
        self.settings_btn.setToolTip("Stop first to change settings" if running else "")
        self.tray_toggle.setText("Stop" if running else "Start")
        self._update_stats()

    def _on_start_failed(self, msg: str) -> None:
        self._on_running(False)
        QMessageBox.critical(self, "Could not start", msg)

    def _on_state(self, index: int, state: str) -> None:
        self.states[index] = state
        if card := self.cards.get(index):
            card.set_state(state)
        self._update_stats()

    def _on_scan(self, o: ScanOutcome) -> None:
        if card := self.cards.get(o.station_index):
            card.show_outcome(o)
        if o.ok is not None:
            self.total += 1
            self.passed += bool(o.ok)
            self.failed += not o.ok
        self._update_stats()

        color = QColor(theme.FAIL if (o.error or o.ok is False) else theme.OK if o.ok else theme.MUTED)
        result = o.result + (f" – {o.error}" if o.error else "")
        values = [o.time.strftime("%H:%M:%S"), o.station_name, o.serial or o.raw, result,
                  "" if o.ok is None else str(o.code), o.wms, "; ".join(o.plc_actions)]
        self.table.insertRow(0)
        for col, v in enumerate(values):
            item = QTableWidgetItem(v)
            if col == 3:
                item.setForeground(color)
            if col == 5 and o.wms:
                item.setForeground(QColor(theme.OK if o.wms_ok else theme.FAIL))
            if col == 2:
                item.setToolTip(o.raw)
            self.table.setItem(0, col, item)
        if self.table.rowCount() > MAX_ROWS:
            self.table.removeRow(self.table.rowCount() - 1)

    def _on_log(self, level: str, text: str) -> None:
        color = {"WARNING": theme.WARN, "ERROR": theme.FAIL, "CRITICAL": theme.FAIL}.get(level, theme.MUTED)
        ts = datetime.now().strftime("%H:%M:%S")
        safe = text.replace("&", "&amp;").replace("<", "&lt;")
        self.log_view.appendHtml(f"<span style='color:{theme.MUTED}'>{ts}</span> "
                                 f"<span style='color:{color}'>{level:<7}</span> {safe}")
        if level in ("ERROR", "CRITICAL") and self.tabs.currentIndex() != 1:
            self.tabs.setTabText(1, "Event log  ●")

    def _update_stats(self) -> None:
        active = [s for s in self.cfg.stations if s.enabled and s.reader_ready]
        conn = sum(1 for s in active if self.states.get(s.index) == "connected")
        self.t_active.set(f"{len(active)} / {len(self.cfg.stations)}")
        if self.engine.running:
            self.t_conn.set(f"{conn} / {len(active)}", theme.OK if conn == len(active) else theme.WARN)
        else:
            self.t_conn.set("—")
        self.t_total.set(self.total)
        self.t_pass.set(self.passed, theme.OK if self.passed else None)
        self.t_fail.set(self.failed, theme.FAIL if self.failed else None)
        status = "running" if self.engine.running else "stopped"
        color = theme.IDLE if not self.engine.running else theme.OK if conn == len(active) else theme.WARN
        self.tray.setIcon(dot_icon(color))
        self.tray.setToolTip(f"PLC Scanner Integration – {status}" +
                             (f", {conn}/{len(active)} readers connected" if self.engine.running else ""))

    def _test_scan(self, st: Station) -> None:
        if not self.engine.running:
            QMessageBox.information(self, "Test scan", "Press START first.")
            return
        hint = {"fg_packing": "e.g. A;B;C;D;S12345678901234", "foaming_in": "15 characters starting with F",
                "foaming_out": "15 characters starting with F"}.get(st.mode, "15 characters starting with S")
        text, ok = QInputDialog.getText(self, f"Test scan – {st.display_name}",
                                        f"Barcode to send ({hint}):")
        if ok and text.strip():
            self.engine.inject(st.index, text.strip())

    def _reader_test(self, st: Station) -> None:
        if self.engine.uses_reader(st.reader_ip, st.reader_port):
            QMessageBox.information(self, "Reader test", "This reader is in use because the app is running.\n\n"
                                    "Its scans are shown in the Event log tab as \"received '…' from reader\". "
                                    "To use the test window, press STOP first.")
            return
        self._close_reader_test()
        self._reader_dlg = ReaderTestDialog(st, self)
        self._reader_dlg.show()

    def _close_reader_test(self) -> None:
        if self._reader_dlg:
            self._reader_dlg.close()
            self._reader_dlg = None

    def _open_settings(self, add_new: bool = False) -> None:
        if self.engine.running:
            QMessageBox.information(self, "Settings", "Stop the readers first to change settings.")
            return
        dlg = SettingsDialog(self.cfg, self, add_new=add_new)
        if dlg.exec():
            new = dlg.cfg
            new.save()
            self.cfg.__dict__.update(new.__dict__)
            self._build_cards()
            self._refresh_mode_badge()
            self._update_stats()
            self._on_log("INFO", "Settings saved.")

    def _open_logs(self) -> None:
        import os

        from ..config import LOG_DIR

        LOG_DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(LOG_DIR)  # noqa: S606 - Windows only, opens Explorer

    # ---- window / tray -----------------------------------------------
    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == event.Type.WindowStateChange and self.isMinimized() and self.cfg.minimize_to_tray:
            QTimer.singleShot(0, self.hide)
            self.tray.showMessage("Still running", "PLC Scanner Integration is in the system tray.",
                                  QSystemTrayIcon.Information, 2500)
        if event.type() == event.Type.ActivationChange and self.isActiveWindow():
            self.tabs.setTabText(1, "Event log")

    def _show_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _quit(self) -> None:
        self._quitting = True
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.engine.running and QMessageBox.question(
            self, "Exit", "Readers are running. Stop them and exit?"
        ) != QMessageBox.Yes:
            event.ignore()
            self._quitting = False
            return
        self._close_reader_test()
        self.engine.shutdown()
        self.tray.hide()
        event.accept()
        QApplication.quit()
