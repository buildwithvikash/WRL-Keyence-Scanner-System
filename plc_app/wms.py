"""Logistics: FG Dispatch Unloading in the WWMS database (server 10.100.95.134).

Port of WRLDispatchApp Db.scanUnloading (Kotlin) / fgUnloadingScan.controller.js:
  1. parse the FG label "[MAT];[COUNTRY];[COLOR];[GRAPHICS];[SERIAL];[VSERIAL]" -> SERIAL
  2. look the serial up in MaterialBarcode/Material (Garuda MES database) for ModelName / AssetCode
  3. refuse duplicates (logged to DispatchDuplicate), log bad labels to DispatchErrorLog
  4. INSERT INTO DispatchUnloading (ModelName, FGSerialNo, AssetCode, BatchCode, ScannerNo, DateTime)
"""
from __future__ import annotations

import csv
import threading
from dataclasses import dataclass
from datetime import datetime

from .config import LOG_DIR
from .mes import clean_error, load_clr

UNLOADING_BATCH_CODE = "NA"


class WmsReject(Exception):
    """Validation failure; the message is shown to the operator as-is."""


@dataclass
class FgRecord:
    serial: str
    model_name: str
    asset_code: str | None


def strip_brackets(s: str) -> str:
    s = s.strip()
    if s.startswith("["):
        s = s[1:]
    if s.endswith("]"):
        s = s[:-1]
    return s.strip()


def parse_fg_serial(raw: str) -> str | None:
    """Field 5 of a 6-field FG label, brackets removed; None if the label is malformed."""
    parts = raw.strip().split(";")
    if len(parts) != 6:
        return None
    return strip_brackets(parts[4]) or None


class WmsBackend:
    simulated = False

    def __init__(self, wms_conn: str, material_conn: str) -> None:
        if not wms_conn or "uid=;" in wms_conn.replace(" ", "").lower():
            raise ValueError("WMS connection is not set up (Settings → General → WMS / Logistics connection).")
        if not material_conn:
            raise ValueError("MES database connection is empty; it is needed for the FG model lookup.")
        load_clr()
        from System.Data.SqlClient import SqlCommand, SqlConnection, SqlException

        self._Conn, self._Cmd, self._SqlException = SqlConnection, SqlCommand, SqlException
        self.wms_conn, self.material_conn = wms_conn, material_conn

    # ---- SQL helpers (one short-lived connection per call) ----------
    def _cmd(self, conn, sql: str, *args):
        cmd = self._Cmd(sql, conn)
        for i, a in enumerate(args):
            from System import DBNull

            cmd.Parameters.AddWithValue(f"@p{i}", DBNull.Value if a is None else a)
        return cmd

    def _open(self, conn_str: str, label: str):
        conn = self._Conn(conn_str)
        try:
            conn.Open()
        except Exception as exc:  # noqa: BLE001
            raise WmsReject(f"Can't reach the {label} server: {clean_error(exc)}") from exc
        return conn

    def _lookup(self, serial: str) -> FgRecord | None:
        conn = self._open(self.material_conn, "Material (Garuda)")
        try:
            r = self._cmd(conn,
                          "SELECT mb.Serial, m.Name, mb.VSerial FROM dbo.MaterialBarcode mb "
                          "INNER JOIN dbo.Material m ON m.MatCode = mb.Material WHERE mb.Serial = @p0",
                          serial).ExecuteReader()
            try:
                if r.Read():
                    return FgRecord(str(r[0]), str(r[1]), None if r.IsDBNull(2) else str(r[2]))
                return None
            finally:
                r.Close()
        finally:
            conn.Close()

    def unload(self, raw: str, scanner_no: str) -> FgRecord:
        tag = f"UNLOADING-{scanner_no}"[:50]
        conn = self._open(self.wms_conn, "WMS")
        try:
            def log_error(msg: str, err_id: int, serial: str | None = None) -> None:
                self._cmd(conn, "INSERT INTO DispatchErrorLog (Session_ID, FGSerialNo, AssetNo, ModelName, ModelCode, "
                                "ErrorMessage, ErrorID, ErrorOn) VALUES (@p0, @p1, NULL, NULL, NULL, @p2, @p3, GETDATE())",
                          tag, serial, msg, err_id).ExecuteNonQuery()

            def log_duplicate(m: FgRecord) -> None:
                self._cmd(conn, "INSERT INTO DispatchDuplicate (ModelName, FGSerialNo, Datetime) VALUES (@p0, @p1, GETDATE())",
                          m.model_name, m.serial).ExecuteNonQuery()

            serial = parse_fg_serial(raw)
            if not serial:
                log_error("Improper Data Format for FG", 3)
                raise WmsReject("Invalid FG Label Format")
            m = self._lookup(serial)
            if m is None:
                log_error("Invalid FG Serial Number", 7, serial)
                raise WmsReject("Invalid FG Serial Number")
            if self._cmd(conn, "SELECT 1 FROM DispatchUnloading WHERE FGSerialNo = @p0", m.serial).ExecuteScalar() is not None:
                log_duplicate(m)
                raise WmsReject("FG Already Scanned")
            try:
                self._cmd(conn, "INSERT INTO DispatchUnloading (ModelName, FGSerialNo, AssetCode, BatchCode, ScannerNo, DateTime) "
                                "VALUES (@p0, @p1, @p2, @p3, @p4, GETDATE())",
                          m.model_name, m.serial, m.asset_code, UNLOADING_BATCH_CODE, scanner_no).ExecuteNonQuery()
            except self._SqlException as exc:
                if exc.Number in (2627, 2601):  # another scanner unloaded it between check and insert
                    log_duplicate(m)
                    raise WmsReject("FG Already Scanned") from exc
                raise
            return m
        finally:
            conn.Close()

    def test_connection(self) -> str:
        conn = self._open(self.wms_conn, "WMS")
        try:
            self._cmd(conn, "SELECT TOP 1 1 FROM dbo.DispatchUnloading").ExecuteScalar()
            return f"WMS OK: {conn.DataSource} / {conn.Database} (DispatchUnloading readable)"
        finally:
            conn.Close()


class SimulatedWms:
    """In-memory stand-in: any well-formed label is accepted once; model name is faked."""

    simulated = True
    path = LOG_DIR / "simulated-DispatchUnloading.csv"

    def __init__(self) -> None:
        self._seen: set[str] = set()
        self._lock = threading.Lock()

    def unload(self, raw: str, scanner_no: str) -> FgRecord:
        serial = parse_fg_serial(raw)
        if not serial:
            raise WmsReject("Invalid FG Label Format")
        with self._lock:
            if serial in self._seen:
                raise WmsReject("FG Already Scanned")
            self._seen.add(serial)
        m = FgRecord(serial, f"SIM-MODEL-{serial[1:5]}", None)
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        new = not self.path.exists()
        with open(self.path, "a", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            if new:
                w.writerow(["DateTime", "ModelName", "FGSerialNo", "AssetCode", "BatchCode", "ScannerNo"])
            w.writerow([datetime.now().isoformat(timespec="seconds"), m.model_name, serial, "", UNLOADING_BATCH_CODE, scanner_no])
        return m

    def test_connection(self) -> str:
        return "Simulation mode – WMS is not contacted."
