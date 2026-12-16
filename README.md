# PLC Scanner Integration (Python)

Python/PySide6 version of `PLCApplication` (frmPLC). Network barcode readers → MES routing check → PLC signal → `MachReadDtls` record.

## Run

Double-click `run.bat`. The first run creates `.venv` and installs `requirements.txt`. Needs Python 3.10+ on Windows with .NET Framework 4.8.

On first start, settings are imported from `..\PLCApplication.exe.config` into `config.json`. The app always starts in **Simulation** mode: no MES, database or PLC writes, and serials ending in an even digit pass. Turn Simulation off in **Settings → General** for production.

## Stations

You can have any number of stations. Add one with the **＋ Add station** tile on the dashboard, or in **Settings → Stations**, which also has **Duplicate** and **Remove**. Readers must be stopped first. Each station chooses what it does (Foaming IN/OUT, Assembly Loading, Previous-process check, FG Packing) and has its own reader and PLC settings. When you save, the app checks that every active station has a reader and that no two active stations share one.

## Logistics: WMS Dispatch Unloading

Tick **Log FG to WMS Dispatch Unloading** on a station (Settings → Stations → Logistics) and every FG label scanned there is also recorded in `WWMS.dbo.DispatchUnloading` on 10.100.95.134. This is the same logic as the WRLDispatchApp "FG Unloading" screen:

- The FG label `[MAT];[COUNTRY];[COLOR];[GRAPHICS];[SERIAL];[VSERIAL]` is parsed and SERIAL is looked up in `MaterialBarcode`/`Material` (the MES database) to get ModelName and AssetCode.
- Duplicates are refused and logged to `DispatchDuplicate`. Bad labels and unknown serials are logged to `DispatchErrorLog` (Session_ID `UNLOADING-<ScannerNo>`).
- BatchCode is `NA`. ScannerNo is the station's ScannerNo, or its location name if blank.

Set the WMS user and password in **Settings → General → WMS / Logistics connection** and press **Test**. The WMS step runs separately from MES and the PLC, so a problem in one never blocks the others.

## What replaced what

| C# | Python |
|---|---|
| WinForms `frmPLC` | `plc_app/ui` (PySide6 dashboard, settings editor, tray icon) |
| `Sato_Network_Client_DLL` | `scanner.py` (TCP client with auto-reconnect) |
| `S7.Net` | `python-snap7` (`plc.py`) |
| `McProtocol` | `pymcprotocol` (`plc.py`) |
| `Avatar.AVMachineIntegration` | **same DLL**, called via pythonnet (`mes.py`) |
| `Yojak.DataWrapper` insert | parameterised `SqlClient` insert (`mes.py`) |
| `Recieve1..10` | `processing.py`, one rule per station *mode* |

Logs are written to `Logs\` with the old file names (`FOAMING IN A-dd-MMM-yyyy.txt`, `Error-dd-MM-yyyy.txt`, `SCANNER-CONNECTION-…`).
