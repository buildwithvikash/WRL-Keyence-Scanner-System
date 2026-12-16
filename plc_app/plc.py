"""PLC writes: Siemens S7 (python-snap7) and Mitsubishi MC protocol 3E (pymcprotocol)."""
from __future__ import annotations

import time

from .logs import log

_WORD_PREFIXES = ("D", "W", "R", "ZR", "SD", "SW", "TN", "CN")


class PlcDriver:
    """Real PLC access. Every call opens, writes and closes, like the C# app did."""

    simulated = False

    def siemens_write(self, ip: str, db: int, start: int, serial: str) -> str:
        import snap7  # imported lazily so the UI starts without the native lib

        if serial == "RESET":
            data = b"\x0f\x00\x00\x00"
        else:
            # S7 STRING header (max 15, length 4) + characters 3..6 of the serial
            data = b"\x0f\x04" + serial[2:6].encode("ascii", errors="replace")
        client = snap7.client.Client()
        try:
            client.connect(ip, 0, 0)  # S7-1500: rack 0, slot 0
            client.db_write(db, start, bytearray(data))
        finally:
            try:
                client.disconnect()
            except Exception:  # noqa: BLE001
                pass
        return f"S7 {ip} DB{db}.DBB{start} <- {data!r}"

    def mitsubishi_pulse(self, ip: str, port: int, device: str, value: int, hold: float) -> str:
        import pymcprotocol

        plc = pymcprotocol.Type3E()
        plc.soc_timeout = 3
        plc.connect(ip, port)
        try:
            is_word = device.upper().startswith(_WORD_PREFIXES)
            write = plc.batchwrite_wordunits if is_word else plc.batchwrite_bitunits
            write(headdevice=device, values=[value])
            time.sleep(hold)
            write(headdevice=device, values=[0])
        finally:
            plc.close()
        return f"MC {ip}:{port} {device} <- {value} (pulse {hold:g}s)"


class SimulatedPlc(PlcDriver):
    simulated = True

    def siemens_write(self, ip, db, start, serial):
        msg = f"[SIM] S7 {ip} DB{db}.DBB{start} <- {serial[2:6] if serial != 'RESET' else 'RESET'}"
        log.info(msg)
        return msg

    def mitsubishi_pulse(self, ip, port, device, value, hold):
        msg = f"[SIM] MC {ip}:{port} {device} <- {value}"
        log.info(msg)
        return msg
