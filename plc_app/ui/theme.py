"""Colours and the Qt stylesheet (dark, high contrast for the shop floor)."""

BG = "#0f1419"
SURFACE = "#171d24"
SURFACE_2 = "#1e262f"
BORDER = "#2a343f"
TEXT = "#e6edf3"
MUTED = "#8b98a5"
ACCENT = "#3b82f6"
OK = "#22c55e"
FAIL = "#ef4444"
WARN = "#f59e0b"
IDLE = "#4b5563"

STATE_COLORS = {"idle": IDLE, "connecting": WARN, "connected": OK, "disconnected": FAIL}
STATE_TEXT = {"idle": "Stopped", "connecting": "Connecting…", "connected": "Connected", "disconnected": "No connection"}

STYLESHEET = f"""
* {{ font-family: 'Segoe UI', sans-serif; font-size: 10pt; color: {TEXT}; }}
QMainWindow, QDialog {{ background: {BG}; }}
QWidget#central {{ background: {BG}; }}
QLabel#title {{ font-size: 17pt; font-weight: 600; }}
QLabel#subtitle, QLabel[class="muted"] {{ color: {MUTED}; }}
QLabel#clock {{ color: {MUTED}; font-size: 11pt; }}
QFrame#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; }}
QFrame#card[disabledStation="true"] {{ background: #12171d; }}
QFrame#stat {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; }}
QLabel#statValue {{ font-size: 18pt; font-weight: 600; }}
QLabel#statLabel {{ color: {MUTED}; font-size: 9pt; }}
QLabel#cardTitle {{ font-size: 11pt; font-weight: 600; }}
QLabel#serial {{ font-family: Consolas, monospace; font-size: 11pt; }}
QLabel#chip {{ background: {SURFACE_2}; border-radius: 8px; padding: 2px 8px; color: {MUTED}; font-size: 8.5pt; }}
QLabel#badgeSim {{ background: {WARN}; color: #111; border-radius: 8px; padding: 3px 10px; font-weight: 600; }}
QLabel#badgeLive {{ background: {OK}; color: #062; border-radius: 8px; padding: 3px 10px; font-weight: 600; }}
QPushButton {{ background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 8px; padding: 7px 14px; }}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: {MUTED}; }}
QPushButton#start {{ background: {OK}; color: #04210f; border: none; font-weight: 700; font-size: 11pt; padding: 9px 26px; }}
QPushButton#start[running="true"] {{ background: {FAIL}; color: white; }}
QPushButton#addTile {{ background: transparent; border: 2px dashed {BORDER}; border-radius: 10px;
    color: {MUTED}; font-size: 12pt; }}
QPushButton#addTile:hover {{ border-color: {ACCENT}; color: {TEXT}; }}
QPushButton#small {{ padding: 3px 10px; font-size: 9pt; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 8px; background: {SURFACE}; }}
QTabBar::tab {{ background: transparent; padding: 8px 16px; color: {MUTED}; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QTableWidget, QPlainTextEdit, QListWidget {{ background: {SURFACE}; border: none; gridline-color: {BORDER};
    selection-background-color: #26405f; }}
QHeaderView::section {{ background: {SURFACE_2}; color: {MUTED}; border: none; padding: 6px; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: {SURFACE_2}; border: 1px solid {BORDER};
    border-radius: 6px; padding: 5px 8px; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {SURFACE_2}; selection-background-color: #26405f; }}
QCheckBox::indicator {{ width: 16px; height: 16px; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 8px; margin-top: 14px; padding-top: 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; color: {MUTED}; }}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; }}
"""
