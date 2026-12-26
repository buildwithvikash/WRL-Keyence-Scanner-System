"""Application configuration: stations, database and runtime options.

Settings live in ``config.json`` next to the app. On first run they come from
the settings built into the exe (see build_exe.bat); without those they are
imported from the old .NET ``PLCApplication.exe.config`` / ``App.config``
so nothing has to be typed in again.
"""
from __future__ import annotations

import json
import os
import sys
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

if getattr(sys, "frozen", False):  # running as the packaged .exe: keep files next to the exe
    APP_DIR = Path(sys.executable).resolve().parent
else:
    APP_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = APP_DIR.parent
CONFIG_PATH = APP_DIR / "config.json"
LOG_DIR = APP_DIR / "Logs"
BUILTIN_CONFIG = Path(getattr(sys, "_MEIPASS", APP_DIR / "none")) / "default_config.json"  # packed into the exe

STATION_COUNT = 10  # readers in the old .NET config; stations can now be added/removed freely

# What each station does with a scanned barcode.
MODES: dict[str, str] = {
    "foaming_in": "Foaming IN – 15-char serial, MES Scan IN, optional Siemens write",
    "foaming_out": "Foaming OUT – 15-char serial, MES Scan OUT",
    "assembly_loading": "Assembly Loading – 15-char serial, MES Scan IN/OUT, PLC bit pulse",
    "prev_process_check": "Previous-process check – MES routing check, PLC bit pulse",
    "fg_packing": "FG Packing – ';' separated label (5th field = serial, [brackets] removed), MES Scan IN/OUT, PLC bit pulse",
}

PLC_MAKES = {"S": "Siemens (S7)", "M": "Mitsubishi (MC protocol)"}


@dataclass
class Station:
    index: int
    location: str = ""
    enabled: bool = False
    reader_ip: str = ""
    reader_port: int = 9004
    station_code: str = ""
    process_code: str = ""
    plc_ip: str = ""
    plc_port: int = 0
    plc_make: str = "M"
    mode: str = "fg_packing"
    serial_prefix: str = ""          # first letter a valid serial must start with
    plc_bit: str = ""                # Mitsubishi device pulsed after a scan, e.g. M599
    s7_writes: list[list[int]] = field(default_factory=list)  # Siemens [[db, start_byte], ...]
    log_name: str = ""               # prefix of the daily scan log file
    wms_unloading: bool = False      # also record FG scans in WWMS DispatchUnloading (logistics)
    wms_scanner_no: str = ""         # saved as DispatchUnloading.ScannerNo (blank = location name)

    @property
    def display_name(self) -> str:
        return self.location or f"Reader {self.index}"

    @property
    def scanner_no(self) -> str:
        return (self.wms_scanner_no or self.display_name).strip()

    @property
    def reader_ready(self) -> bool:
        return bool(self.reader_ip and self.reader_port and self.reader_ip != "0.0.0.0")

    @property
    def plc_ready(self) -> bool:
        return bool(self.plc_ip and self.plc_ip != "0.0.0.0")


@dataclass
class AppConfig:
    db_connection: str = ""
    # Logistics (WWMS) server used by stations with "WMS Dispatch Unloading" ticked
    wms_connection: str = "Data Source=10.100.95.134;Initial Catalog=WWMS;uid=;pwd="
    dll_dir: str = str(APP_DIR if (APP_DIR / "Avatar.dll").exists() else PROJECT_DIR / "bin" / "Debug")
    simulation: bool = True
    reconnect_seconds: int = 5
    minimize_to_tray: bool = True
    plc_pulse_seconds: float = 1.0
    stations: list[Station] = field(default_factory=list)

    # ---- persistence -------------------------------------------------
    def save(self, path: Path = CONFIG_PATH) -> None:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        os.replace(tmp, path)

    @classmethod
    def load(cls, path: Path = CONFIG_PATH) -> "AppConfig":
        if not path.exists():
            if BUILTIN_CONFIG.exists():
                cfg = cls.load(BUILTIN_CONFIG)
            else:
                cfg = import_dotnet_config(find_dotnet_config())
            cfg.save(path)
            return cfg
        data = json.loads(path.read_text(encoding="utf-8"))
        stations = [Station(**s) for s in data.pop("stations", [])]
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        cfg = cls(**known, stations=sorted(stations, key=lambda s: s.index))
        if not cfg.stations:
            _pad_stations(cfg)
        return cfg

    def export_builtin(self, path: Path) -> None:
        """Write the settings that get packed into the exe: no PC-specific folder, and Simulation on."""
        path.parent.mkdir(parents=True, exist_ok=True)
        replace(self, dll_dir="", simulation=True).save(path)

    def next_station_index(self) -> int:
        return max((s.index for s in self.stations), default=0) + 1


# Behaviour of each reader in the original C# form (frmPLC.cs), by index.
_LEGACY = {
    1: dict(mode="foaming_in", serial_prefix="F", s7_writes=[[78, 96], [43, 110]], log_name="FOAMING IN A"),
    2: dict(mode="foaming_in", serial_prefix="F", s7_writes=[[78, 114], [43, 132]], log_name="FOAMING IN B"),
    3: dict(mode="foaming_out", serial_prefix="F", log_name="FOAMING OUT A"),
    4: dict(mode="foaming_out", serial_prefix="F", log_name="FOAMING OUT B"),
    5: dict(mode="assembly_loading", serial_prefix="S", plc_bit="M599", log_name="AssemblyLoading"),
    6: dict(mode="prev_process_check", serial_prefix="S", log_name="AFTERNH5"),
    7: dict(mode="fg_packing", plc_bit="M599", log_name="FGPACKING"),
    8: dict(mode="prev_process_check", serial_prefix="S", log_name="AFTERHLD"),
    9: dict(mode="fg_packing", plc_bit="M499", log_name="FGPACKING9"),
    10: dict(mode="fg_packing", log_name="FGPACKING10"),
}


def _to_int(value: str, default: int = 0) -> int:
    try:
        return int(str(value).strip() or default)
    except ValueError:
        return default


def _pad_stations(cfg: AppConfig) -> None:
    have = {s.index for s in cfg.stations}
    for i in range(1, STATION_COUNT + 1):
        if i not in have:
            cfg.stations.append(Station(index=i, location=f"Reader {i}", **_LEGACY.get(i, {})))
    cfg.stations.sort(key=lambda s: s.index)


# Avatar.dll and everything it references that is not part of .NET Framework.
MES_DLLS = ("Avatar.dll", "Yojak.dll", "Akaar.dll", "TMEICErp.dll", "Newtonsoft.Json.dll", "QRCoder.dll",
            "AjaxControlToolkit.dll", "DocumentFormat.OpenXml.dll")


def find_dll_dir(configured: str = "") -> Path:
    """Folder holding the MES DLLs: the configured one, else the app folder or its ``dlls`` subfolder.

    The saved path may come from another PC, so it is not trusted blindly.
    """
    places = [Path(configured)] if configured else []
    places += [APP_DIR / "dlls", APP_DIR]
    problems = []
    for folder in places:
        missing = [n for n in MES_DLLS if not (folder / n).exists()]
        if not missing:
            return folder.resolve()
        problems.append(f"{folder}  (missing: {', '.join(missing) if len(missing) < len(MES_DLLS) else 'all'})")
    raise FileNotFoundError("MES DLL files not found. Copy these files into a 'dlls' folder next to the app:\n"
                            + ", ".join(MES_DLLS) + "\n\nLooked in:\n" + "\n".join(problems))


def find_dotnet_config() -> Path | None:
    for candidate in (
        APP_DIR / "PLCApplication.exe.config",
        PROJECT_DIR / "PLCApplication.exe.config",
        PROJECT_DIR / "bin" / "Debug" / "PLCApplication.exe.config",
        PROJECT_DIR / "App.config",
    ):
        if candidate.exists():
            return candidate
    return None


def import_dotnet_config(path: Path | None) -> AppConfig:
    """Build an AppConfig from the old .NET app.config file."""
    cfg = AppConfig()
    settings: dict[str, str] = {}
    if path and path.exists():
        root = ET.parse(path).getroot()
        for add in root.iter("add"):
            if "key" in add.attrib:
                settings[add.attrib["key"]] = add.attrib.get("value", "")
            elif add.attrib.get("name") == "conStr":
                cfg.db_connection = add.attrib.get("connectionString", "")

    for i in range(1, STATION_COUNT + 1):
        g = lambda k, d="": settings.get(f"{k}{i}", d)  # noqa: E731
        st = Station(
            index=i,
            location=g("Location", f"Reader {i}"),
            enabled=g("WorkStatus", "0") != "0",
            reader_ip=g("ReaderIp"),
            reader_port=_to_int(g("ReaderPort"), 0) or 9004,
            station_code=g("Station"),
            process_code=g("Process"),
            plc_ip=g("PLC"),
            plc_port=_to_int(g("PLCPORT"), 0),
            plc_make=g("PLCMAKE", "M") or "M",
            **_LEGACY.get(i, {}),
        )
        cfg.stations.append(st)
    return cfg
