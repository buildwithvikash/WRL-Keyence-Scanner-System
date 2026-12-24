"""PLC Scanner Integration – Python edition of PLCApplication (frmPLC)."""
from __future__ import annotations

import sys

from PySide6.QtCore import QLockFile, QDir
from PySide6.QtWidgets import QApplication, QMessageBox

from plc_app.config import AppConfig
from plc_app.logs import log, setup_logging
from plc_app.ui.main_window import MainWindow
from plc_app.ui.theme import STYLESHEET


def selftest() -> int:
    """`PLCScannerIntegration.exe --selftest` – checks every component, writes selftest.txt next to the app."""
    from plc_app.config import APP_DIR

    cfg = AppConfig.load()
    lines = [f"App folder: {APP_DIR}", f"Config: {len(cfg.stations)} stations, simulation={cfg.simulation}"]

    def check(name, fn):
        try:
            lines.append(f"OK    {name}: {fn() or ''}")
        except Exception as exc:  # noqa: BLE001
            lines.append(f"FAIL  {name}: {exc}")

    def avatar():
        from plc_app.mes import AvatarMes

        mes = AvatarMes(cfg.dll_dir, cfg.db_connection or "Data Source=.;Connect Timeout=1")
        return f"Avatar.dll loaded from {mes.dll_dir}"

    check("PySide6", lambda: __import__("PySide6").__version__)
    check("Siemens (snap7)", lambda: (__import__("snap7").client.Client(), "library loaded")[1])
    check("Mitsubishi (pymcprotocol)", lambda: (__import__("pymcprotocol").Type3E(), "ok")[1])
    check(".NET bridge + MES (Avatar.dll)", avatar)
    (APP_DIR / "selftest.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if not any(line.startswith("FAIL") for line in lines) else 1


def main() -> int:
    setup_logging()
    if "--selftest" in sys.argv:
        return selftest()
    app = QApplication(sys.argv)
    app.setApplicationName("PLC Scanner Integration")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)
    app.setQuitOnLastWindowClosed(False)  # keeps running while hidden in the tray

    # Only one copy may run: two copies would fight over the same readers.
    lock = QLockFile(QDir.temp().absoluteFilePath("plc_scanner_integration.lock"))
    if not lock.tryLock(100):
        QMessageBox.warning(None, "Already running", "PLC Scanner Integration is already running (check the system tray).")
        return 1

    try:
        cfg = AppConfig.load()
    except Exception as exc:  # noqa: BLE001
        QMessageBox.critical(None, "Configuration error", f"config.json could not be read:\n{exc}")
        return 1

    win = MainWindow(cfg)
    win.show()
    sys.excepthook = lambda t, v, tb: log.error("Unhandled error: %s", v, exc_info=(t, v, tb))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
