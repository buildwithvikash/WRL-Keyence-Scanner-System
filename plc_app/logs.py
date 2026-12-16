"""Daily text logs, in the same file layout the C# application used."""
from __future__ import annotations

import logging
import threading
from datetime import datetime

from .config import LOG_DIR

log = logging.getLogger("plc_app")
_lock = threading.Lock()


def _append(filename: str, line: str) -> None:
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with _lock, open(LOG_DIR / filename, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        log.exception("Could not write log file %s", filename)


def scan_log(name: str, barcode: str) -> None:
    now = datetime.now()
    _append(f"{name}-{now:%d-%b-%Y}.txt", f"{barcode.strip()} {now:%d-%m-%Y %H:%M:%S}")


def connection_log(ip: str, text: str) -> None:
    now = datetime.now()
    _append(f"SCANNER-CONNECTION-{ip}-{now:%d-%b-%Y}.txt", f"{text}-{ip}-{now:%d-%m-%Y %H:%M:%S}")


class ErrorFileHandler(logging.Handler):
    """Writes WARNING and above to Logs/Error-dd-MM-yyyy.txt."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)

    def emit(self, record: logging.LogRecord) -> None:
        now = datetime.now()
        _append(f"Error-{now:%d-%m-%Y}.txt", f"{now:%H:%M:%S} {self.format(record)}")


def setup_logging() -> None:
    log.setLevel(logging.INFO)
    if not any(isinstance(h, ErrorFileHandler) for h in log.handlers):
        h = ErrorFileHandler()
        h.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        log.addHandler(h)
