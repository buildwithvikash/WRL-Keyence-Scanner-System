"""Settings editor: database, DLL folder, mode, and per-station configuration."""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from ..config import MODES, PLC_MAKES, AppConfig, Station, find_dotnet_config, import_dotnet_config


def _parse_s7(text: str) -> list[list[int]]:
    """'78:96, 43:110' -> [[78, 96], [43, 110]]"""
    out = []
    for part in text.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        db, _, start = part.partition(":")
        out.append([int(db), int(start)])
    return out


class SettingsDialog(QDialog):
    def __init__(self, cfg: AppConfig, parent=None, add_new: bool = False) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.resize(980, 760)
        self.cfg = copy.deepcopy(cfg)
        self._current: Station | None = None

        self.tabs = tabs = QTabWidget()
        tabs.addTab(self._general_tab(), "General")
        tabs.addTab(self._stations_tab(), "Stations")

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        imp = QPushButton("Import from old .NET config…")
        imp.clicked.connect(self._import)
        bottom = QHBoxLayout()
        bottom.addWidget(imp)
        bottom.addStretch()
        bottom.addWidget(buttons)

        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addLayout(bottom)
        self._load_general()
        self.station_list.setCurrentRow(0)
        self._update_buttons()
        if add_new:
            tabs.setCurrentIndex(1)
            self._add_station()

    # ---- General -----------------------------------------------------
    def _general_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setLabelAlignment(Qt.AlignRight)

        self.simulation = QCheckBox("Simulation mode (no MES, database or PLC writes — for testing)")
        form.addRow("Mode", self.simulation)

        self.db = QLineEdit()
        self.db.setEchoMode(QLineEdit.Password)
        self.db.setPlaceholderText("Data Source=SERVER;Initial Catalog=DB;uid=USER;pwd=PASSWORD")
        show = QCheckBox("Show")
        show.toggled.connect(lambda on: self.db.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        row = QHBoxLayout()
        row.addWidget(self.db, 1)
        row.addWidget(show)
        form.addRow("SQL Server connection", row)

        self.dll = QLineEdit()
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_dll)
        row2 = QHBoxLayout()
        row2.addWidget(self.dll, 1)
        row2.addWidget(browse)
        form.addRow("MES DLL folder (Avatar.dll)", row2)

        self.wms = QLineEdit()
        self.wms.setEchoMode(QLineEdit.Password)
        self.wms.setPlaceholderText("Data Source=10.100.95.134;Initial Catalog=WWMS;uid=USER;pwd=PASSWORD")
        show_w = QCheckBox("Show")
        show_w.toggled.connect(lambda on: self.wms.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        test_w = QPushButton("Test")
        test_w.setToolTip("Connect to the WMS server and read DispatchUnloading")
        test_w.clicked.connect(self._test_wms)
        row3 = QHBoxLayout()
        row3.addWidget(self.wms, 1)
        row3.addWidget(show_w)
        row3.addWidget(test_w)
        form.addRow("WMS / Logistics connection", row3)
        hint = QLabel("Used by stations with “Log FG to WMS Dispatch Unloading” ticked. "
                      "FG model/asset lookup uses the SQL Server (MES) connection above.")
        hint.setWordWrap(True)
        hint.setProperty("class", "muted")
        form.addRow("", hint)

        self.reconnect = QSpinBox()
        self.reconnect.setRange(1, 300)
        self.reconnect.setSuffix(" s")
        form.addRow("Reader reconnect every", self.reconnect)

        self.pulse = QDoubleSpinBox()
        self.pulse.setRange(0.1, 10)
        self.pulse.setSingleStep(0.1)
        self.pulse.setSuffix(" s")
        form.addRow("Mitsubishi bit pulse length", self.pulse)

        self.tray = QCheckBox("Minimise to the system tray instead of the taskbar")
        form.addRow("Window", self.tray)
        return w

    def _load_general(self) -> None:
        c = self.cfg
        self.simulation.setChecked(c.simulation)
        self.db.setText(c.db_connection)
        self.dll.setText(c.dll_dir)
        self.wms.setText(c.wms_connection)
        self.reconnect.setValue(c.reconnect_seconds)
        self.pulse.setValue(c.plc_pulse_seconds)
        self.tray.setChecked(c.minimize_to_tray)
        self.station_list.clear()
        for st in c.stations:
            item = QListWidgetItem(self._item_text(st))
            self.station_list.addItem(item)
            self._style_item(item, st)

    def _browse_dll(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Folder containing Avatar.dll", self.dll.text())
        if d:
            self.dll.setText(d)

    # ---- Stations ----------------------------------------------------
    @staticmethod
    def _item_text(st: Station) -> str:
        return f"{st.index}. {st.display_name}" + ("" if st.enabled else "  (inactive)")

    @staticmethod
    def _style_item(item: QListWidgetItem, st: Station) -> None:
        item.setForeground(QColor("#e6edf3" if st.enabled else "#8b98a5"))

    def _stations_tab(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        self.station_list = QListWidget()
        self.station_list.currentRowChanged.connect(self._select_station)
        self.add_btn = QPushButton("＋  Add station")
        self.add_btn.setToolTip("Add a new station / barcode reader")
        self.add_btn.clicked.connect(self._add_station)
        self.dup_btn = QPushButton("Duplicate")
        self.dup_btn.setToolTip("Copy the selected station's settings into a new station")
        self.dup_btn.clicked.connect(self._duplicate_station)
        self.del_btn = QPushButton("Remove")
        self.del_btn.setToolTip("Delete the selected station")
        self.del_btn.clicked.connect(self._remove_station)
        self.station_list.currentRowChanged.connect(lambda _row: self._update_buttons())
        btns = QHBoxLayout()
        btns.addWidget(self.dup_btn)
        btns.addWidget(self.del_btn)
        left = QVBoxLayout()
        left.addWidget(self.station_list, 1)
        left.addWidget(self.add_btn)
        left.addLayout(btns)
        left_w = QWidget()
        left_w.setFixedWidth(260)
        left_w.setLayout(left)
        left.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(left_w)

        self.form_panel = QWidget()
        right = QVBoxLayout(self.form_panel)
        right.setContentsMargins(0, 0, 0, 0)
        g1 = QGroupBox("Station")
        f1 = QFormLayout(g1)
        self.f_enabled = QCheckBox("Active (connect this reader when started)")
        self.f_location = QLineEdit()
        self.f_mode = QComboBox()
        for key, desc in MODES.items():
            self.f_mode.addItem(desc.split(" – ")[0], key)
        self.f_mode_help = QLabel()
        self.f_mode_help.setWordWrap(True)
        self.f_mode_help.setProperty("class", "muted")
        self.f_mode.currentIndexChanged.connect(self._mode_changed)
        self.f_station = QLineEdit()
        self.f_process = QLineEdit()
        self.f_prefix = QLineEdit()
        self.f_prefix.setMaxLength(1)
        self.f_prefix.setPlaceholderText("any")
        self.f_logname = QLineEdit()
        f1.addRow("", self.f_enabled)
        f1.addRow("Location name", self.f_location)
        f1.addRow("What it does", self.f_mode)
        f1.addRow("", self.f_mode_help)
        f1.addRow("MES station code", self.f_station)
        f1.addRow("Process code", self.f_process)
        f1.addRow("Serial must start with", self.f_prefix)
        f1.addRow("Scan log file name", self.f_logname)

        g2 = QGroupBox("Barcode reader")
        f2 = QFormLayout(g2)
        self.f_rip = QLineEdit()
        self.f_rport = QSpinBox()
        self.f_rport.setRange(0, 65535)
        f2.addRow("IP address", self.f_rip)
        f2.addRow("Port", self.f_rport)

        g3 = QGroupBox("PLC")
        f3 = QFormLayout(g3)
        self.f_make = QComboBox()
        for key, name in PLC_MAKES.items():
            self.f_make.addItem(name, key)
        self.f_pip = QLineEdit()
        self.f_pport = QSpinBox()
        self.f_pport.setRange(0, 65535)
        self.f_bit = QLineEdit()
        self.f_bit.setPlaceholderText("e.g. M599")
        self.f_s7 = QLineEdit()
        self.f_s7.setPlaceholderText("DB:start byte, e.g. 78:96, 43:110")
        f3.addRow("Make", self.f_make)
        f3.addRow("IP address", self.f_pip)
        f3.addRow("Port (Mitsubishi)", self.f_pport)
        f3.addRow("Bit to pulse (Mitsubishi)", self.f_bit)
        f3.addRow("Serial writes (Siemens)", self.f_s7)

        g4 = QGroupBox("Logistics (WMS)")
        f4 = QFormLayout(g4)
        self.f_wms = QCheckBox("Log FG to WMS Dispatch Unloading (10.100.95.134 · WWMS)")
        self.f_wms.setToolTip("Every FG label scanned here is also inserted into WWMS.dbo.DispatchUnloading")
        self.f_scanner_no = QLineEdit()
        self.f_scanner_no.setPlaceholderText("blank = location name")
        self.f_wms.toggled.connect(self.f_scanner_no.setEnabled)
        f4.addRow("", self.f_wms)
        f4.addRow("ScannerNo", self.f_scanner_no)

        right.addWidget(g1)
        right.addWidget(g4)
        row = QHBoxLayout()
        row.addWidget(g2)
        row.addWidget(g3, 1)
        right.addLayout(row)
        right.addStretch()
        lay.addWidget(self.form_panel, 1)
        return w

    def _mode_changed(self) -> None:
        self.f_mode_help.setText(MODES.get(self.f_mode.currentData(), ""))

    def _select_station(self, row: int) -> None:
        if not self._store_current():
            return
        if row < 0 or row >= len(self.cfg.stations):
            self._current = None
            self.form_panel.setEnabled(False)
            return
        self.form_panel.setEnabled(True)
        st = self._current = self.cfg.stations[row]
        self.f_enabled.setChecked(st.enabled)
        self.f_location.setText(st.location)
        self.f_mode.setCurrentIndex(max(0, self.f_mode.findData(st.mode)))
        self._mode_changed()
        self.f_station.setText(st.station_code)
        self.f_process.setText(st.process_code)
        self.f_prefix.setText(st.serial_prefix)
        self.f_logname.setText(st.log_name)
        self.f_rip.setText(st.reader_ip)
        self.f_rport.setValue(st.reader_port or 9004)
        self.f_make.setCurrentIndex(max(0, self.f_make.findData(st.plc_make)))
        self.f_pip.setText(st.plc_ip)
        self.f_pport.setValue(st.plc_port)
        self.f_bit.setText(st.plc_bit)
        self.f_s7.setText(", ".join(f"{d}:{s}" for d, s in st.s7_writes))
        self.f_wms.setChecked(st.wms_unloading)
        self.f_scanner_no.setText(st.wms_scanner_no)
        self.f_scanner_no.setEnabled(st.wms_unloading)

    def _store_current(self) -> bool:
        st = self._current
        if st is None:
            return True
        try:
            s7 = _parse_s7(self.f_s7.text())
        except ValueError:
            QMessageBox.warning(self, "Settings", f"Station {st.index}: Siemens writes must look like 78:96, 43:110")
            return False
        st.enabled = self.f_enabled.isChecked()
        st.location = self.f_location.text().strip()
        st.mode = self.f_mode.currentData()
        st.station_code = self.f_station.text().strip()
        st.process_code = self.f_process.text().strip()
        st.serial_prefix = self.f_prefix.text().strip().upper()
        st.log_name = self.f_logname.text().strip()
        st.reader_ip = self.f_rip.text().strip()
        st.reader_port = self.f_rport.value()
        st.plc_make = self.f_make.currentData()
        st.plc_ip = self.f_pip.text().strip()
        st.plc_port = self.f_pport.value()
        st.plc_bit = self.f_bit.text().strip().upper()
        st.s7_writes = s7
        st.wms_unloading = self.f_wms.isChecked()
        st.wms_scanner_no = self.f_scanner_no.text().strip()
        item = self._item_for(st)
        if item:
            item.setText(self._item_text(st))
            self._style_item(item, st)
        return True

    # ---- add / duplicate / remove ------------------------------------
    def _item_for(self, st: Station) -> QListWidgetItem | None:
        for row, s in enumerate(self.cfg.stations):
            if s is st:
                return self.station_list.item(row)
        return None

    def _update_buttons(self) -> None:
        has = self._current is not None
        self.dup_btn.setEnabled(has)
        self.del_btn.setEnabled(has)

    def _append(self, st: Station) -> None:
        self.cfg.stations.append(st)
        item = QListWidgetItem(self._item_text(st))
        self.station_list.addItem(item)
        self._style_item(item, st)
        self.station_list.setCurrentRow(len(self.cfg.stations) - 1)
        self._update_buttons()
        self.f_location.setFocus()
        self.f_location.selectAll()

    def _add_station(self) -> None:
        if not self._store_current():
            return
        n = self.cfg.next_station_index()
        self._append(Station(index=n, location=f"Station {n}", enabled=True, reader_port=9004,
                             mode="foaming_in", serial_prefix="F"))

    def _duplicate_station(self) -> None:
        if self._current is None or not self._store_current():
            return
        st = copy.deepcopy(self._current)
        st.index = self.cfg.next_station_index()
        st.location = f"{self._current.display_name} (copy)"
        st.log_name = ""
        st.enabled = False  # same reader IP as the original until changed
        self._append(st)

    def _remove_station(self) -> None:
        st = self._current
        if st is None:
            return
        if QMessageBox.question(self, "Remove station",
                                f"Remove station {st.index} \"{st.display_name}\"?\n"
                                "This takes effect when you press Save.") != QMessageBox.Yes:
            return
        row = next(i for i, s in enumerate(self.cfg.stations) if s is st)
        self._current = None
        del self.cfg.stations[row]
        self.station_list.takeItem(row)
        self.station_list.setCurrentRow(min(row, len(self.cfg.stations) - 1))
        self._update_buttons()

    def _test_wms(self) -> None:
        from PySide6.QtGui import QGuiApplication

        from ..wms import WmsBackend

        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            msg = WmsBackend(self.wms.text().strip(), self.db.text().strip()).test_connection()
            ok = True
        except Exception as exc:  # noqa: BLE001
            from ..mes import clean_error

            msg, ok = clean_error(exc), False
        finally:
            QGuiApplication.restoreOverrideCursor()
        (QMessageBox.information if ok else QMessageBox.warning)(self, "WMS connection", msg)

    def _validate(self) -> str:
        if any(s.enabled and s.wms_unloading for s in self.cfg.stations) and not self.simulation.isChecked():
            w = self.wms.text().replace(" ", "").lower()
            if not w or "uid=;" in w:
                return "A station has WMS Dispatch Unloading ticked, but the WMS connection (General tab) has no user name."
        seen: dict[tuple, Station] = {}
        for st in self.cfg.stations:
            if st.enabled and not st.reader_ready:
                return f"Station {st.index} \"{st.display_name}\" is active but has no reader IP/port."
            if st.enabled and st.reader_ready:
                key = (st.reader_ip, st.reader_port)
                if key in seen:
                    return (f"Stations \"{seen[key].display_name}\" and \"{st.display_name}\" both use reader "
                            f"{st.reader_ip}:{st.reader_port}. A reader can only serve one active station.")
                seen[key] = st
        return ""

    # ---- actions -----------------------------------------------------
    def _import(self) -> None:
        start = str(find_dotnet_config() or "")
        path, _ = QFileDialog.getOpenFileName(self, "Old .NET config", start, "Config (*.config);;All files (*)")
        if not path:
            return
        from pathlib import Path

        try:
            imported = import_dotnet_config(Path(path))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Import", f"Could not read {path}:\n{exc}")
            return
        imported.simulation = self.simulation.isChecked()
        imported.dll_dir = self.dll.text()
        self.cfg, self._current = imported, None
        self._load_general()
        self.station_list.setCurrentRow(0)
        QMessageBox.information(self, "Import", "Stations and database connection imported. Review and press Save.")

    def _accept(self) -> None:
        if not self._store_current():
            return
        problem = self._validate()
        if problem:
            self.tabs.setCurrentIndex(1)
            QMessageBox.warning(self, "Check stations", problem)
            return
        c = self.cfg
        c.simulation = self.simulation.isChecked()
        c.db_connection = self.db.text().strip()
        c.dll_dir = self.dll.text().strip()
        c.wms_connection = self.wms.text().strip()
        c.reconnect_seconds = self.reconnect.value()
        c.plc_pulse_seconds = self.pulse.value()
        c.minimize_to_tray = self.tray.isChecked()
        self.accept()
