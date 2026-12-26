# WRL Keyence Scanner System

**PLC Scanner Integration** is a Windows desktop application that connects factory-floor **network barcode readers (Keyence)** to the plant **MES**, the **PLCs** and the **WMS / logistics** database.

It is the Python / PySide6 rewrite of the original C# WinForms application `PLCApplication` (`frmPLC`).

```
Barcode reader ──► MES routing check ──► PLC signal ──► MachReadDtls audit record
   (TCP)            (Avatar.dll)         (Siemens / Mitsubishi)      (SQL Server)
                          └──────────► optional: WMS Dispatch Unloading (WWMS)
```

---

## Table of contents

1. [Features](#features)
2. [How it works](#how-it-works)
3. [Requirements](#requirements)
4. [Quick start](#quick-start)
5. [Simulation mode](#simulation-mode)
6. [Going to production](#going-to-production)
7. [Stations and modes](#stations-and-modes)
8. [Logistics: WMS Dispatch Unloading](#logistics-wms-dispatch-unloading)
9. [Configuration reference](#configuration-reference)
10. [The dashboard](#the-dashboard)
11. [Logs and output files](#logs-and-output-files)
12. [Project structure](#project-structure)
13. [Building a standalone .exe](#building-a-standalone-exe)
14. [Self-test](#self-test)
15. [Migrating from the C# application](#migrating-from-the-c-application)
16. [Troubleshooting](#troubleshooting)
17. [Security notes](#security-notes)
18. [Known limitations](#known-limitations)

---

## Features

- Any number of **stations**, each with its own barcode reader, PLC and behaviour (add, duplicate, remove from the UI).
- Five processing **modes**: Foaming IN, Foaming OUT, Assembly Loading, Previous-process check, FG Packing.
- **Automatic reader reconnect** with connection logging.
- **MES integration** through the plant's existing `Avatar.dll` (called via pythonnet), so behaviour is identical to the C# app.
- **PLC output** to Siemens S7 (`python-snap7`) and Mitsubishi MC protocol 3E (`pymcprotocol`).
- **Audit trail**: one row per valid serial scanned in `dbo.MachReadDtls` (misreads go to the log files only), written with a parameterised insert.
- Optional **WMS Dispatch Unloading** for finished-goods labels, with duplicates and errors written to the log files.
- **Simulation mode** to test everything without the plant network. The app always starts in it.
- Live dashboard with pass/fail counters, event log, system tray icon and single-instance protection.
- Daily text logs in the same file layout as the old application.
- One-click first-run import of settings from the old `PLCApplication.exe.config`.

---

## How it works

1. **Reader client (`scanner.py`)**: one thread per reader opens a TCP connection, splits incoming data on CR/LF (or flushes after 0.5 s of silence), and reconnects automatically if the link drops.
2. **Engine (`engine.py`)**: starts and stops the readers and puts every scan into **one queue**. A **single worker thread** handles scans one at a time in arrival order, as the C# app did. Results are sent to the UI through Qt signals.
3. **Processing (`processing.py`)**: applies the rule for the station's mode (validate the serial, call MES, drive the PLC, save the record).
4. **MES (`mes.py`)**: `AvatarMes` calls `Avatar.dll` for routing checks. `SimulatedMes` is used in Simulation mode.
5. **PLC (`plc.py`)**: each write opens a connection, writes, holds, resets and closes.
6. **WMS (`wms.py`)**: an independent logistics step. A failure in WMS, MES or the PLC never blocks the others.

**Failure rules** (same as the C# app):

- A misread or wrong label (for example `NOREAD`) is written to the log files only, never to the database.
- An MES exception means **no `MachReadDtls` record is written**; the error is logged and shown on the dashboard.
- A PLC fault is logged and shown, but does **not** stop the MES record from being saved.
- MES success codes are **`11`** and **`21`**.

---

## Requirements

| Item             | Requirement                                                                                                                                     |
| ---------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| Operating system | **Windows** (uses .NET Framework through pythonnet)                                                                                             |
| Python           | 3.10 or newer, added to `PATH`                                                                                                                  |
| .NET             | .NET Framework 4.8 (built into Windows 10/11)                                                                                                   |
| Python packages  | `PySide6>=6.6`, `pythonnet>=3.0`, `python-snap7>=2.0`, `pymcprotocol>=0.3`                                                                      |
| Production only  | `Avatar.dll` and its dependencies, a SQL Server connection string, network access to readers, PLCs, MES and (optionally) WMS at `10.100.95.134` |
| Internet         | Needed only on the first run, to install the Python packages                                                                                    |

> The real MES path cannot run on Linux or macOS. Simulation mode needs only Python and the packages.

---

## Quick start

1. Extract the project to a normal folder, for example `C:\WRL-Keyence-Scanner-System\`.
2. Install Python 3.10+ from python.org and tick **Add python.exe to PATH**.
3. Double-click **`run.bat`**.
   - On the first run it creates a `.venv` folder and installs `requirements.txt` (a few minutes).
   - Later runs start immediately.
4. The dashboard opens in **Simulation** mode.

To see start-up errors, run it from Command Prompt:

```bat
.venv\Scripts\python.exe main.py
```

---

## Simulation mode

Simulation is **on by default every time the app starts**. It never touches MES, the databases or any PLC.

| Component      | Simulated behaviour                                                                                                               |
| -------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| MES            | A serial ending in an **even digit passes** (code `11`); an odd digit fails                                                       |
| `MachReadDtls` | Rows are appended to `Logs\simulated-MachReadDtls.csv`                                                                            |
| PLC            | Writes are only logged, for example `[SIM] MC 10.0.0.5:5000 M599 <- 1`                                                            |
| WMS            | Any well-formed FG label is accepted once; a repeat gives "FG Already Scanned". Rows go to `Logs\simulated-DispatchUnloading.csv` |

### Try it

1. **Settings → Stations**: select a station, tick **Enabled**, set a reader IP and port (for example `127.0.0.1` / `9004`), then **Save**.
2. Press **▶ START**. An unreachable reader shows _disconnected_ and retries every few seconds; this is normal.
3. Click **Test scan** on the station card and enter a barcode:
   - Foaming / Assembly / Previous-process: 15 characters starting with the station prefix, for example `F12345678901234`.
   - FG Packing: a label such as `[MAT];[IN];[BLK];[G1];[42540260800604];[V1]`.

### Testing the TCP reader path with a fake reader

Start this in a second Command Prompt **before** pressing START, then type barcodes into it:

```bat
python -c "import socket;s=socket.socket();s.setsockopt(1,2,1);s.bind(('127.0.0.1',9004));s.listen();c,_=s.accept();print('connected');[c.send((input('barcode: ')+'\r\n').encode()) for _ in iter(int,1)]"
```

---

## Going to production

1. Put **`Avatar.dll`** and the DLLs it depends on in a `dlls` folder next to the app (or in the app folder itself), or set **Settings → General → MES DLL folder**.
2. Enter the **SQL Server connection** in Settings → General, for example:
   `Data Source=SERVER;Initial Catalog=DB;uid=USER;pwd=PASSWORD`
   If `PLCApplication.exe.config` is found next to the app (or in its parent folder) on first run, the connection string and all station settings are imported automatically.
3. If any station logs to WMS, enter the **WMS / Logistics connection** and press **Test**.
4. Confirm every active station has a reader IP/port, and PLC details where the mode needs them.
5. **Untick Simulation** in Settings → General and save.
6. Press **▶ START**. The header badge changes from **SIMULATION** to **LIVE**.
7. After the first real scans, check the Event log tab and `Logs\Error-<date>.txt`.

Settings can only be changed while the readers are **stopped**.

---

## Stations and modes

A station is one reader plus the rules and PLC settings that go with it. When you save, the app checks that every active station has a reader and that **no two active stations share the same reader IP:port**.

| Mode                 | Serial rule                                                     | MES call                    | PLC action                                                                         |
| -------------------- | --------------------------------------------------------------- | --------------------------- | ---------------------------------------------------------------------------------- |
| `foaming_in`         | 15 chars, starts with the station prefix (e.g. `F`)             | `ScanSerialIN`              | Siemens: writes characters 3–6 of the serial to each configured `[DB, start byte]` |
| `foaming_out`        | 15 chars, starts with the prefix                                | `ScanSerialOUT`             | none                                                                               |
| `assembly_loading`   | 15 chars, starts with the prefix (e.g. `S`)                     | `ScanSerialINOUT`           | Mitsubishi bit pulsed to **1**. An invalid serial pulses **0**                     |
| `prev_process_check` | 15 chars, starts with the prefix                                | `PrevProcessCompleteStatus` | Mitsubishi bit pulsed to **1** (complete) or **0** (not complete)                  |
| `fg_packing`         | `;`-separated label; **5th field** is the serial, `[ ]` removed | `ScanSerialINOUT`           | Mitsubishi bit pulsed to **1**. A scan with no `;` pulses **0**                    |

Notes:

- A label with `;` but fewer than 5 fields is an error and no record is saved.
- The Mitsubishi device is chosen per station (for example `M599`). Devices starting with `D, W, R, ZR, SD, SW, TN, CN` are written as words, everything else as bits.
- The pulse length is **Settings → General → Mitsubishi bit pulse length** (default 1 s).
- Siemens writes use rack 0, slot 0 (S7-1500). The value is an S7 STRING (max length 15) holding serial characters 3–6. The special serial `RESET` clears it.

### Default stations (imported from the C# app)

| #   | Mode               | Serial prefix | PLC bit / S7 writes   | Log name        |
| --- | ------------------ | ------------- | --------------------- | --------------- |
| 1   | foaming_in         | F             | S7 DB78.96, DB43.110  | FOAMING IN A    |
| 2   | foaming_in         | F             | S7 DB78.114, DB43.132 | FOAMING IN B    |
| 3   | foaming_out        | F             |                       | FOAMING OUT A   |
| 4   | foaming_out        | F             |                       | FOAMING OUT B   |
| 5   | assembly_loading   | S             | M599                  | AssemblyLoading |
| 6   | prev_process_check | S             |                       | AFTERNH5        |
| 7   | fg_packing         |               | M599                  | FGPACKING       |
| 8   | prev_process_check | S             |                       | AFTERHLD        |
| 9   | fg_packing         |               | M499                  | FGPACKING9      |
| 10  | fg_packing         |               |                       | FGPACKING10     |

---

## Logistics: WMS Dispatch Unloading

Tick **Log FG to WMS Dispatch Unloading** on a station (Settings → Stations → Logistics) and every FG label scanned there is also recorded in `WWMS.dbo.DispatchUnloading` on `10.100.95.134`. This is the same logic as the WRLDispatchApp "FG Unloading" screen.

1. The label `[MAT];[COUNTRY];[COLOR];[GRAPHICS];[SERIAL];[VSERIAL]` must have exactly **6 fields**. SERIAL is the 5th, with brackets removed.
2. The serial is looked up in `MaterialBarcode` / `Material` (the **MES database**) to get the ModelName and AssetCode.
3. **Bad label**: written to the log file only and shown as "Invalid FG Label Format".
4. **Unknown serial**: written to the log file only and shown as "Invalid FG Serial Number".
5. **Duplicate**: written to the log file only and shown as "FG Already Scanned". Races between two scanners are caught through the SQL unique-key errors 2627 / 2601.
6. **Success**: a row is inserted into `DispatchUnloading` with `BatchCode = NA` and `ScannerNo` set to the station's _WMS ScannerNo_, or its location name if blank.

The error log `Session_ID` is `UNLOADING-<ScannerNo>`.

Set the WMS user and password in **Settings → General → WMS / Logistics connection** and press **Test**.

---

## Configuration reference

Settings are stored in **`config.json`** next to the app (or next to the `.exe`). It is created on first run from the settings built into the `.exe`, otherwise from the old `PLCApplication.exe.config`, otherwise from defaults. Edit it through **Settings** rather than by hand.

### General

| Key                 | Default                                                    | Meaning                                                           |
| ------------------- | ---------------------------------------------------------- | ----------------------------------------------------------------- |
| `simulation`        | `true`                                                     | No MES, DB or PLC writes. Always on at startup of a fresh install |
| `db_connection`     | empty                                                      | SQL Server connection string for MES and `MachReadDtls`           |
| `wms_connection`    | `Data Source=10.100.95.134;Initial Catalog=WWMS;uid=;pwd=` | WMS / logistics database                                          |
| `dll_dir`           | app folder if `Avatar.dll` is there, else `..\bin\Debug`   | Folder containing `Avatar.dll`                                    |
| `reconnect_seconds` | `5`                                                        | Delay between reader reconnect attempts (1–300)                   |
| `plc_pulse_seconds` | `1.0`                                                      | How long a Mitsubishi bit is held (0.1–10)                        |
| `minimize_to_tray`  | `true`                                                     | Minimise to the system tray                                       |

### Station

| Key                              | Meaning                                                               |
| -------------------------------- | --------------------------------------------------------------------- |
| `index`                          | Unique station number                                                 |
| `location`                       | Display name; also saved in `MachReadDtls.Location`                   |
| `enabled`                        | Station is active                                                     |
| `reader_ip`, `reader_port`       | Barcode reader TCP endpoint (default port 9004)                       |
| `station_code`, `process_code`   | Values passed to MES and saved in `MachReadDtls`                      |
| `plc_ip`, `plc_port`, `plc_make` | PLC endpoint; make is `S` (Siemens) or `M` (Mitsubishi)               |
| `mode`                           | One of the five modes above                                           |
| `serial_prefix`                  | First letter a valid serial must start with                           |
| `plc_bit`                        | Mitsubishi device to pulse, e.g. `M599`                               |
| `s7_writes`                      | Siemens targets as `[[db, start_byte], ...]`                          |
| `log_name`                       | Prefix of the daily scan log file                                     |
| `wms_unloading`                  | Also log FG scans to WMS Dispatch Unloading                           |
| `wms_scanner_no`                 | Saved as `DispatchUnloading.ScannerNo` (blank uses the location name) |

---

## The dashboard

- **Header**: SIMULATION / LIVE badge, clock, **START / STOP**, and **Settings**.
- **Stat tiles**: active stations, connected readers, total scans, passed, failed.
- **Station cards**: status dot, mode chip (plus a WMS chip), reader and PLC info, last serial and result, pass/fail counts and a **Test scan** button.
- **＋ Add station** tile to create a station without opening Settings.
- **Bottom tabs**: _Scans_ (newest first, last 500) and _Event log_ (a ● appears on new errors).
- **System tray**: icon colour shows stopped / all readers connected / some disconnected. The app keeps running when the window is closed to the tray.
- **Single instance**: a second copy shows "Already running", because two copies would fight over the same readers.

Settings and adding stations are disabled while the readers are running.

---

## Logs and output files

All files are written to the `Logs\` folder next to the app, using the **old C# file names**.

| File                                      | Content                                             |
| ----------------------------------------- | --------------------------------------------------- |
| `<LogName>-dd-MMM-yyyy.txt`               | Every raw barcode with a timestamp, per station     |
| `Error-dd-MM-yyyy.txt`                    | All warnings and errors                             |
| `SCANNER-CONNECTION-<ip>-dd-MMM-yyyy.txt` | Reader connection failures                          |
| `simulated-MachReadDtls.csv`              | Simulation only: records that would be saved to SQL |
| `simulated-DispatchUnloading.csv`         | Simulation only: WMS rows that would be saved       |

**`dbo.MachReadDtls`** columns written per valid serial: `StationCode, SerialNo, Process, Location, ScannerIP, ScannerPort, PLCIP, PLCPORT, PLCMake, ReadDateTime (GETDATE()), Result, Status`.

---

## Project structure

```
WRL-Keyence-Scanner-System/
├── main.py                 Entry point, single-instance lock, --selftest
├── run.bat                 Creates .venv on first run, then starts the app
├── build_exe.bat           Builds dist\PLCScannerIntegration.exe (PyInstaller)
├── requirements.txt
├── app.ico
├── README.md
└── plc_app/
    ├── config.py           Station / AppConfig, config.json, .NET config import
    ├── engine.py           Reader lifecycle, scan queue, worker thread, Qt signals
    ├── scanner.py          TCP client for readers with auto-reconnect
    ├── processing.py       Per-mode scan rules (ported from Recieve1..10)
    ├── mes.py              AvatarMes (Avatar.dll via pythonnet), SimulatedMes
    ├── plc.py              Siemens (snap7) and Mitsubishi (pymcprotocol) writes
    ├── wms.py              WMS Dispatch Unloading logic and simulated backend
    ├── logs.py             Daily text logs and error log handler
    └── ui/
        ├── main_window.py  Dashboard, station cards, tray icon
        ├── settings_dialog.py  General and Stations settings
        └── theme.py        Stylesheet and colours
```

---

## Building a standalone .exe

Double-click **`build_exe.bat`**. It creates the venv if needed, installs PyInstaller and produces:

```
dist\PLCScannerIntegration.exe
```

If a `config.json` exists in the project folder, its settings are packed into the `.exe` and used on a PC that has no `config.json` yet (always starting in Simulation). An existing `config.json` is never overwritten.

> **The `.exe` then contains the database passwords.** Share it only inside the company and never upload it to GitHub.

Create a `dlls` folder next to the `.exe` and copy these files into it from the old app's `bin\Debug`: `Avatar.dll`, `Yojak.dll`, `Akaar.dll`, `TMEICErp.dll`, `Newtonsoft.Json.dll`, `QRCoder.dll`, `AjaxControlToolkit.dll`, `DocumentFormat.OpenXml.dll`. If the DLL folder saved in `config.json` does not exist on that PC, the app uses this one. On first start it creates `config.json` and `Logs\` beside itself.

---

## Self-test

```bat
PLCScannerIntegration.exe --selftest
```

or, from source:

```bat
.venv\Scripts\python.exe main.py --selftest
```

This checks PySide6, snap7, pymcprotocol and the .NET bridge with `Avatar.dll`, and writes the result to **`selftest.txt`** next to the app. Each line starts with `OK` or `FAIL`.

---

## Migrating from the C# application

| C#                            | Python                                                       |
| ----------------------------- | ------------------------------------------------------------ |
| WinForms `frmPLC`             | `plc_app/ui` (PySide6 dashboard, settings editor, tray icon) |
| `Sato_Network_Client_DLL`     | `scanner.py` (TCP client with auto-reconnect)                |
| `S7.Net`                      | `python-snap7` (`plc.py`)                                    |
| `McProtocol`                  | `pymcprotocol` (`plc.py`)                                    |
| `Avatar.AVMachineIntegration` | **Same DLL**, called through pythonnet (`mes.py`)            |
| `Yojak.DataWrapper` insert    | Parameterised `SqlClient` insert (`mes.py`)                  |
| `Recieve1..10`                | `processing.py`, one rule per station _mode_                 |

Steps:

1. Place `PLCApplication.exe.config` in the app folder (or its parent) before the first run, or use **Settings → Import from old .NET config**.
2. Review the imported stations and connection string, then save.
3. Run in Simulation first, compare results with the C# app, then switch to LIVE.

---

## Troubleshooting

| Problem                               | Fix                                                                                    |
| ------------------------------------- | -------------------------------------------------------------------------------------- |
| `python` is not recognised            | Reinstall Python with "Add to PATH" ticked, or use the full path to `python.exe`       |
| Setup fails in `run.bat`              | Check internet access and that Python is 3.10 or newer                                 |
| "Already running" message             | Look in the system tray, or end the old `pythonw.exe` in Task Manager                  |
| Window does not appear                | Run `.venv\Scripts\python.exe main.py` and read the error                              |
| "MES DLL files not found"             | Copy the files listed in the message into a `dlls` folder next to the app, or set the folder in Settings → General → MES DLL folder                          |
| Avatar.dll fails to load              | Its bitness (32/64-bit) must match the Python installation. Run `--selftest`           |
| "Database connection string is empty" | Fill in the SQL Server connection in Settings → General                                |
| "WMS connection is not set up"        | Enter a user name and password in the WMS connection and press **Test**                |
| Reader stays _disconnected_           | Check the IP/port, the network path, and that nothing else holds the reader connection |
| "Both use reader ip:port" on save     | A reader can serve only one active station; fix the duplicate                          |
| S7 write fails                        | Reinstall packages with `pip install -r requirements.txt`; check PLC IP and DB number  |
| Mitsubishi write fails                | Check PLC IP, port and the MC protocol 3E setting on the PLC; check the device name    |
| "PLC bit skipped"                     | The station is missing a PLC IP, port or bit in its settings                           |
| Settings will not open or save        | Stop the readers first                                                                 |
| `config.json could not be read`       | The file is corrupt; fix the JSON or delete it to re-import defaults                   |

Always check `Logs\Error-<date>.txt` first.

---

## Security notes

- `config.json` stores the **database and WMS connection strings, including passwords, in plain text**. It is listed in `.gitignore`; do not commit or share it, and restrict file access on the PC.
- Use a SQL account with only the permissions needed (insert into `MachReadDtls`, the MES lookups, and the WMS tables).
- All SQL uses parameters.
- Readers and PLCs communicate without encryption, as with the original application. Keep them on the plant network.

---

## Known limitations

- **Windows only**, and the live MES path needs `Avatar.dll`, which is not part of this repository.
- Scans are processed **strictly one at a time**. A slow MES or PLC call delays every station, and the PLC pulse (default 1 s) holds the worker while it runs.
- Settings cannot be edited while the readers are running.
- PLC connections are opened and closed for every write, as in the C# app.
- A scan with no `;` at an FG Packing station sends a 0 to the PLC and saves a row with an empty result.
- Scan and event tables on the dashboard keep only the latest 500 rows (the text logs are complete).

---

_Internal tool for WRL production lines. Ask the project owner before sharing it outside the organisation._
