"""What happens when a barcode arrives at a station (ported from frmPLC.cs Recieve1..10)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .config import Station
from .logs import log, scan_log
from .mes import MesBackend, clean_error
from .plc import PlcDriver
from .wms import parse_fg_serial, strip_brackets

SUCCESS_CODES = (11, 21)


@dataclass
class ScanOutcome:
    station_index: int
    station_name: str
    raw: str
    serial: str = ""
    result: str = ""
    code: int = 0
    ok: bool | None = None          # True pass, False fail, None not a valid serial / error
    plc_actions: list[str] = field(default_factory=list)
    error: str = ""
    saved: bool = False
    wms: str = ""                   # WMS Dispatch Unloading result ("" = not enabled for this station)
    wms_ok: bool | None = None
    time: datetime = field(default_factory=datetime.now)


def _plc_bit(st: Station, plc: PlcDriver, value: int, hold: float, out: ScanOutcome) -> None:
    if st.plc_make != "M":
        return
    if not (st.plc_ready and st.plc_port and st.plc_bit):
        out.plc_actions.append("PLC bit skipped (PLC IP/port/bit not set)")
        return
    try:
        out.plc_actions.append(plc.mitsubishi_pulse(st.plc_ip, st.plc_port, st.plc_bit, value, hold))
    except Exception as exc:  # noqa: BLE001 - a PLC fault must not stop the MES record
        log.error("%s: PLC write %s failed: %s", st.display_name, st.plc_bit, exc)
        out.plc_actions.append(f"PLC write failed: {exc}")


def _siemens(st: Station, plc: PlcDriver, serial: str, out: ScanOutcome) -> None:
    if st.plc_make != "S" or not st.s7_writes:
        return
    if not st.plc_ready:
        out.plc_actions.append("Siemens write skipped (PLC IP not set)")
        return
    for db, start in st.s7_writes:
        try:
            out.plc_actions.append(plc.siemens_write(st.plc_ip, int(db), int(start), serial))
        except Exception as exc:  # noqa: BLE001
            log.error("%s: S7 write DB%s.%s failed: %s", st.display_name, db, start, exc)
            out.plc_actions.append(f"S7 write DB{db}.{start} failed: {exc}")


def _valid_serial(serial: str, prefix: str) -> bool:
    return len(serial) == 15 and (not prefix or serial.startswith(prefix))


def check_barcode(st: Station, raw: str) -> tuple[str, bool, str]:
    """(serial, usable, note) for a barcode at this station, by the same rules as process_scan. No side effects."""
    serial = raw.replace("\r", "").strip()
    if st.mode != "fg_packing":
        if _valid_serial(serial, st.serial_prefix):
            return serial, True, "OK"
        start = f" starting with {st.serial_prefix}" if st.serial_prefix else ""
        return serial, False, f"Not valid here: {len(serial)} characters, needs 15{start}"
    if ";" not in raw:
        return serial, False, "Not an FG label (no ';' in it)"
    parts = raw.split(";")
    if len(parts) < 5:
        return "", False, f"FG label has {len(parts)} fields, needs at least 5"
    serial = strip_brackets(parts[4])
    if st.wms_unloading and not parse_fg_serial(raw):
        return serial, False, f"OK for MES, but WMS needs 6 fields and a serial (label has {len(parts)} fields)"
    return (serial, True, "OK") if serial else ("", False, "Serial field is empty")


def process_scan(st: Station, raw: str, mes: MesBackend, plc: PlcDriver, pulse: float = 1.0,
                 wms=None) -> ScanOutcome:
    out = ScanOutcome(st.index, st.display_name, raw)
    scan_log(st.log_name or st.display_name, raw)
    _process_mes(st, raw, mes, plc, pulse, out)
    if st.wms_unloading:
        _process_wms(st, raw, wms, out)
    return out


def _process_wms(st: Station, raw: str, wms, out: ScanOutcome) -> None:
    """Logistics step, independent of the MES result (as in the Dispatch Unloading app)."""
    from .wms import WmsReject

    if wms is None:
        out.wms_ok, out.wms = False, "Not saved: WMS connection is not set up (Settings → General)"
        log.warning("%s: '%s' was not saved to WMS: connection is not set up", st.display_name, raw)
        return
    try:
        m = wms.unload(raw, st.scanner_no)
        out.wms_ok, out.wms = True, f"Unloaded ({m.model_name})"
        log.info("%s: WMS Dispatch Unloading saved %s (%s)", st.display_name, m.serial, m.model_name)
    except WmsReject as exc:
        out.wms_ok, out.wms = False, str(exc)
        log.warning("%s: WMS unloading rejected '%s': %s", st.display_name, raw, exc)
    except Exception as exc:  # noqa: BLE001
        out.wms_ok, out.wms = False, f"WMS error: {clean_error(exc)}"
        log.error("%s: WMS unloading failed for '%s': %s", st.display_name, raw, exc)


def _process_mes(st: Station, raw: str, mes: MesBackend, plc: PlcDriver, pulse: float, out: ScanOutcome) -> None:
    label = st.display_name
    serial = raw.replace("\r", "").strip()
    try:
        if st.mode in ("foaming_in", "foaming_out", "assembly_loading"):
            if _valid_serial(serial, st.serial_prefix):
                if st.mode == "foaming_in":
                    out.code = mes.scan_in(serial, st.station_code)
                elif st.mode == "foaming_out":
                    out.code = mes.scan_out(serial, st.station_code)
                else:
                    out.code = mes.scan_inout(serial, st.station_code)
                out.ok = out.code in SUCCESS_CODES
                out.result = f"{label} - {'Success' if out.ok else 'Fail'}"
                if st.mode == "foaming_in":
                    _siemens(st, plc, serial, out)
                if st.mode == "assembly_loading":
                    _plc_bit(st, plc, 1, pulse, out)
            elif st.mode == "assembly_loading":
                _plc_bit(st, plc, 0, pulse, out)

        elif st.mode == "prev_process_check":
            if _valid_serial(serial, st.serial_prefix):
                out.ok = mes.prev_process_complete(serial, st.station_code)
                out.code = 1 if out.ok else 0
                out.result = f"{label} - {'Success' if out.ok else 'Fail'}"
                _plc_bit(st, plc, out.code, pulse, out)

        elif st.mode == "fg_packing":
            if ";" in raw:
                parts = raw.split(";")
                if len(parts) < 5:
                    raise ValueError(f"label has {len(parts)} fields, expected at least 5")
                serial = strip_brackets(parts[4])  # real FG labels wrap fields: "[42540260800605]"
                out.code = mes.scan_inout(serial, st.station_code)
                out.ok = out.code in SUCCESS_CODES
                out.result = f"{label} - {'Success' if out.ok else 'Fail'}"
                _plc_bit(st, plc, 1, pulse, out)
            else:
                _plc_bit(st, plc, 0, pulse, out)
        else:
            raise ValueError(f"unknown station mode '{st.mode}'")
    except Exception as exc:  # noqa: BLE001
        # Same as the C# app: an MES failure is logged and no record is written.
        out.serial, out.ok, out.error = serial, None, clean_error(exc)
        out.result = f"{label} - Error"
        log.error("%s: scan '%s' failed: %s", label, serial, exc)
        return

    out.serial = serial
    if out.ok is None:  # misread / wrong label: log file only, so the database holds real scans
        out.result = "Not a valid serial for this station"
        log.warning("%s: '%s' is not a valid serial for this station (not saved to database)", label, raw)
        return
    if not out.ok:
        log.warning("%s: MES check failed for %s (code %s)", label, serial, out.code)
    try:
        mes.save_record({
            "StationCode": st.station_code, "SerialNo": serial, "Process": st.process_code,
            "Location": st.location, "ScannerIP": st.reader_ip, "ScannerPort": str(st.reader_port),
            "PLCIP": st.plc_ip, "PLCPORT": str(st.plc_port), "PLCMake": st.plc_make,
            "Result": out.result, "Status": out.code,
        })
        out.saved = True
    except Exception as exc:  # noqa: BLE001
        out.error = f"Database save failed: {clean_error(exc)}"
        log.error("%s: saving '%s' to MachReadDtls failed: %s", label, serial, exc)
