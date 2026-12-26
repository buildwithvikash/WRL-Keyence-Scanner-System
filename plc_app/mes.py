"""MES access.

``AvatarMes`` calls the plant's existing Avatar.dll (via pythonnet) for the
routing checks, so production behaviour is identical to the C# app, and
writes the MachReadDtls audit row with a parameterised SQL insert.
``SimulatedMes`` lets the app be tried without the plant network.
"""
from __future__ import annotations

import csv
import os
import sys
import threading
from datetime import datetime
from pathlib import Path

from .config import LOG_DIR, find_dll_dir, find_dotnet_config


INSERT_SQL = (
    "INSERT INTO [dbo].[MachReadDtls] ([StationCode],[SerialNo],[Process],[Location],[ScannerIP],"
    "[ScannerPort],[PLCIP],[PLCPORT],[PLCMake],[ReadDateTime],[Result],[Status]) VALUES "
    "(@StationCode,@SerialNo,@Process,@Location,@ScannerIP,@ScannerPort,@PLCIP,@PLCPORT,@PLCMake,"
    "GETDATE(),@Result,@Status)"
)


_clr_lock = threading.Lock()
_clr_loaded = False


def load_clr() -> None:
    """Start the .NET Framework runtime once (needed for Avatar.dll and System.Data.SqlClient)."""
    global _clr_loaded
    with _clr_lock:
        if _clr_loaded:
            return
        from pythonnet import load

        load("netfx")
        import clr

        clr.AddReference("System.Data")
        _clr_loaded = True


def sql_value(value):
    """Python value -> .NET value. SqlClient rejects raw Python ints ("No mapping exists ... PyInt")."""
    from System import DBNull, Int32, String

    if value is None:
        return DBNull.Value
    return Int32(value) if isinstance(value, int) else String(str(value))


def clean_error(exc: BaseException) -> str:
    """Short operator-friendly text: .NET exceptions carry a stack trace in str(exc)."""
    msg = getattr(exc, "Message", None) or str(exc)
    return str(msg).strip().splitlines()[0] if str(msg).strip() else type(exc).__name__


class MesBackend:
    simulated = False

    def scan_in(self, serial: str, station: str) -> int: ...
    def scan_out(self, serial: str, station: str) -> int: ...
    def scan_inout(self, serial: str, station: str) -> int: ...
    def prev_process_complete(self, serial: str, station: str) -> bool: ...
    def save_record(self, row: dict) -> None: ...
    def test_connection(self) -> str: ...


class AvatarMes(MesBackend):
    _lock = threading.Lock()

    def __init__(self, dll_dir: str, conn_str: str) -> None:
        if not conn_str:
            raise ValueError("Database connection string is empty (Settings → General).")
        dll_dir = self.dll_dir = str(find_dll_dir(dll_dir))
        self.conn_str = conn_str
        load_clr()
        with AvatarMes._lock:
            import clr
            import System

            dotnet_cfg = find_dotnet_config()
            if dotnet_cfg:  # binding redirects / settings the DLLs may expect
                System.AppDomain.CurrentDomain.SetData("APP_CONFIG_FILE", str(dotnet_cfg))
            if dll_dir not in sys.path:
                sys.path.append(dll_dir)
            clr.AddReference(os.path.join(dll_dir, "Avatar.dll"))
            clr.AddReference("System.Data")
        from Avatar import AVMachineIntegration, WrapperAvatar, WrapperAvatarWIN
        from System.Data.SqlClient import SqlCommand, SqlConnection

        self._AV, self._WA, self._WAW = AVMachineIntegration, WrapperAvatar, WrapperAvatarWIN
        self._SqlConnection, self._SqlCommand = SqlConnection, SqlCommand
        self._init_db()

    def _init_db(self) -> None:
        self._WA.InitalizeDatabaseConnection(self.conn_str)
        self._WAW.InitalizeDatabaseConnection(self.conn_str)

    def scan_in(self, serial, station):
        self._init_db()
        return int(self._AV().ScanSerialIN(serial, station))

    def scan_out(self, serial, station):
        self._init_db()
        return int(self._AV().ScanSerialOUT(serial, station))

    def scan_inout(self, serial, station):
        self._init_db()
        return int(self._AV().ScanSerialINOUT(serial, station))

    def prev_process_complete(self, serial, station):
        self._init_db()
        return bool(self._AV().PrevProcessCompleteStatus(serial, station))

    def save_record(self, row: dict) -> None:
        conn = self._SqlConnection(self.conn_str)
        try:
            conn.Open()
            cmd = self._SqlCommand(INSERT_SQL, conn)
            for key, value in row.items():
                cmd.Parameters.AddWithValue("@" + key, sql_value(value))
            cmd.ExecuteNonQuery()
        finally:
            conn.Close()

    def test_connection(self) -> str:
        conn = self._SqlConnection(self.conn_str)
        try:
            conn.Open()
            return f"Connected to {conn.DataSource} / {conn.Database}"
        finally:
            conn.Close()


class SimulatedMes(MesBackend):
    """Pretends to be MES: serials ending in an even digit pass, odd ones fail."""

    simulated = True
    path: Path = LOG_DIR / "simulated-MachReadDtls.csv"

    @staticmethod
    def _code(serial: str) -> int:
        last = serial.strip()[-1:] if serial.strip() else ""
        return 11 if last.isdigit() and int(last) % 2 == 0 else 0

    def scan_in(self, serial, station):
        return self._code(serial)

    scan_out = scan_inout = scan_in

    def prev_process_complete(self, serial, station):
        return self._code(serial) == 11

    def save_record(self, row: dict) -> None:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        new = not self.path.exists()
        with open(self.path, "a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["ReadDateTime", *row.keys()])
            if new:
                w.writeheader()
            w.writerow({"ReadDateTime": datetime.now().isoformat(timespec="seconds"), **row})

    def test_connection(self) -> str:
        return "Simulation mode – no database is used."
