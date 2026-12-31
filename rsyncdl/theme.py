"""Tema moderno di RsyncDownloader: palette, icone vettoriali e foglio di stile Qt.

* Quattro temi: Chiaro, Intermedio (grigio medio riposante), Scuro, Alto contrasto; più
  "Segui il sistema". Contrasto del testo almeno 4.5:1 (WCAG 2.1 AA), 7:1 nel tema ad alto
  contrasto; focus da tastiera sempre visibile (bordo di 2 px); bersagli di almeno 32 px.
* Le icone sono disegnate qui come SVG a tratto (stile "line icons") e colorate con il
  colore del testo del tema, così restano nitide a ogni scala e leggibili in ogni tema.
* Nessuna dimensione del carattere fissa: si rispetta la dimensione scelta nel sistema.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QStyleFactory

from . import core
from .i18n import N_

# testo / sfondi / accento / selezione / stati. Contrasti verificati da tests/test_theme.py
PALETTES: dict[str, dict[str, str]] = {
    "light": dict(window="#f4f5f7", surface="#ffffff", input="#ffffff", alt="#f7f8fa", hover="#eef1f6",
                  text="#1b1d21", muted="#5a616c", border="#d5d9e0", strong_border="#8a929e",
                  accent="#2563eb", accent_text="#ffffff", accent_hover="#1d4ed8", focus="#1d4ed8",
                  sel="#dbe6ff", sel_text="#0b1b3f", ok="#17703a", warn="#8a5a00", err="#b4232c",
                  link="#1d4ed8", scroll="#c3c8d0"),
    "medium": dict(window="#8f969f", surface="#a9afb7", input="#b9bec5", alt="#a2a8b0", hover="#b3b8bf",
                   text="#0f1114", muted="#24282d", border="#7b828c", strong_border="#3d4148",
                   accent="#1c46a0", accent_text="#ffffff", accent_hover="#163a86", focus="#0c2a6b",
                   sel="#8ea7d6", sel_text="#0b1020", ok="#0b4a1d", warn="#4a3000", err="#6e0d14",
                   link="#0f2d70", scroll="#6f7680"),
    "dark": dict(window="#17181b", surface="#212327", input="#2a2d32", alt="#25282c", hover="#2f3238",
                 text="#e8e9eb", muted="#a6abb3", border="#363a40", strong_border="#7d838c",
                 accent="#2563eb", accent_text="#ffffff", accent_hover="#1d4ed8", focus="#8ab4ff",
                 sel="#1f3b6e", sel_text="#ffffff", ok="#4cc46d", warn="#e8b949", err="#ff8078",
                 link="#8ab4ff", scroll="#4a4f57"),
    "contrast": dict(window="#000000", surface="#000000", input="#000000", alt="#0a0a0a", hover="#1a1a1a",
                     text="#ffffff", muted="#e6e6e6", border="#ffffff", strong_border="#ffffff",
                     accent="#ffd400", accent_text="#000000", accent_hover="#ffe14d", focus="#00e5ff",
                     sel="#ffd400", sel_text="#000000", ok="#5cff9a", warn="#ffd400", err="#ff8a8a",
                     link="#6fe3ff", scroll="#ffffff"),
}
THEME_LABELS = {
    "system": N_("Segui il sistema"),
    "light": N_("Chiaro"),
    "medium": N_("Intermedio"),
    "dark": N_("Scuro"),
    "contrast": N_("Alto contrasto"),
}

# Icone 24x24 a tratto. Disegnate per questo progetto.
_ICONS: dict[str, str] = {
    "up": '<path d="M12 19V5"/><path d="M6 11l6-6 6 6"/>',
    "home": '<path d="M4 11l8-7 8 7"/><path d="M6 10v10h4v-6h4v6h4V10"/>',
    "refresh": '<path d="M20 12a8 8 0 1 1-2.3-5.6"/><path d="M20 4v5h-5"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "folder-plus": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
                   '<path d="M12 10v6"/><path d="M9 13h6"/>',
    "folder-open": '<path d="M3 17V7a2 2 0 0 1 2-2h4l2 2h6a2 2 0 0 1 2 2v1"/>'
                   '<path d="M3 17l2.5-6h16L19 17.5a2 2 0 0 1-1.9 1.5H5a2 2 0 0 1-2-2z"/>',
    "external": '<path d="M14 4h6v6"/><path d="M20 4l-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5'
                'a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    "file": '<path d="M7 3h7l5 5v12a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/><path d="M14 3v5h5"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/>'
            '<path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    "download": '<path d="M12 4v11"/><path d="M7 10l5 5 5-5"/><path d="M5 20h14"/>',
    "arrow-right": '<path d="M4 12h15"/><path d="M13 6l6 6-6 6"/>',
    "play": '<path d="M8 5l11 7-11 7z"/>',
    "pause": '<path d="M9 5v14"/><path d="M15 5v14"/>',
    "resume": '<path d="M20 12a8 8 0 1 1-2.3-5.6"/><path d="M20 4v5h-5"/><path d="M10 9l5 3-5 3z"/>',
    "cancel": '<path d="M6 6l12 12"/><path d="M18 6L6 18"/>',
    "clear": '<path d="M4 7h16"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M6 7l1 13h10l1-13"/>'
             '<path d="M9 7V4h6v3"/>',
    "log": '<path d="M7 3h7l5 5v12a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/><path d="M14 3v5h5"/>'
           '<path d="M9 13h6"/><path d="M9 17h6"/>',
    "server": '<rect x="4" y="4" width="16" height="7" rx="2"/><rect x="4" y="13" width="16" height="7" rx="2"/>'
              '<path d="M8 7.5h.01"/><path d="M8 16.5h.01"/>',
    "laptop": '<rect x="5" y="5" width="14" height="10" rx="1.5"/><path d="M3 19h18"/>',
    "cloud": '<path d="M7 18a4.5 4.5 0 0 1-.6-9 6 6 0 0 1 11.4 1.5A4 4 0 0 1 17.5 18z"/>',
    "plug": '<path d="M9 3v5"/><path d="M15 3v5"/><path d="M6 8h12v3a6 6 0 0 1-12 0z"/><path d="M12 17v4"/>',
    "power": '<path d="M12 3v8"/><path d="M6.3 6.3a8 8 0 1 0 11.4 0"/>',
    "sites": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/><path d="M8 13h8"/>'
             '<path d="M8 16h5"/>',
    "size": '<path d="M4 20V10"/><path d="M10 20V4"/><path d="M16 20v-7"/><path d="M22 20H2"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8'
            'a2 2 0 0 0 2 2h2"/>',
    "chevron-down": '<path d="M6 9l6 6 6-6"/>',
    "chevron-up": '<path d="M6 15l6-6 6 6"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6"/><path d="M12 7.5h.01"/>',
    "warning": '<path d="M12 4l9 16H3z"/><path d="M12 10v4"/><path d="M12 17h.01"/>',
    "shield": '<path d="M12 3l8 3v6c0 4.5-3.4 8-8 9-4.6-1-8-4.5-8-9V6z"/>',
}


def svg_markup(name: str, color: str, stroke: float = 1.9) -> str:
    body = _ICONS[name]
    fill = color if name == "play" else "none"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{fill}" stroke="{color}" '
            f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')


_icon_cache: dict[tuple[str, str], QIcon] = {}


def icon(name: str, color: str) -> QIcon:
    key = (name, color)
    if key in _icon_cache:
        return _icon_cache[key]
    renderer = QSvgRenderer(QByteArray(svg_markup(name, color).encode("utf-8")))
    ic = QIcon()
    for size in (16, 20, 24, 32, 48):
        for dpr in (1.0, 2.0):
            pm = QPixmap(int(size * dpr), int(size * dpr))
            pm.fill(Qt.GlobalColor.transparent)
            pm.setDevicePixelRatio(dpr)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            renderer.render(p, QRectF(0, 0, size, size))
            p.end()
            ic.addPixmap(pm)
    _icon_cache[key] = ic
    return ic


def resolve(name: str) -> str:
    if name in PALETTES:
        return name
    hints = QGuiApplication.styleHints()
    if hasattr(hints, "colorScheme") and hints.colorScheme() == Qt.ColorScheme.Dark:
        return "dark"
    return "light"


def _asset_dir(theme: str, c: dict[str, str]) -> str:
    """Scrive i piccoli SVG usati dal foglio di stile (frecce, spunta) e restituisce la cartella."""
    d = core.state_dir() / "theme-assets" / theme
    d.mkdir(parents=True, exist_ok=True)
    assets = {"chevron-down": c["text"], "chevron-up": c["text"], "check": c["accent_text"]}
    for name, color in assets.items():
        path = d / f"{name}.svg"
        markup = svg_markup(name, color, stroke=2.4)
        if not path.exists() or path.read_text(encoding="utf-8") != markup:
            path.write_text(markup, encoding="utf-8")
    return Path(d).as_posix()


def _base_font(app: QApplication) -> None:
    if sys.platform == "win32":
        f = QFont(app.font())
        f.setFamilies(["Segoe UI Variable Text", "Segoe UI"])
        app.setFont(f)


def apply(app: QApplication, theme_name: str) -> dict[str, str]:
    """Applica il tema a tutta l'applicazione e restituisce la palette usata."""
    name = resolve(theme_name)
    c = dict(PALETTES[name])
    c["name"] = name
    app.setStyle(QStyleFactory.create("Fusion"))
    _base_font(app)
    pal = QPalette()
    role = QPalette.ColorRole
    mapping = {
        role.Window: "window", role.WindowText: "text", role.Base: "input", role.AlternateBase: "alt",
        role.Text: "text", role.Button: "surface", role.ButtonText: "text", role.Highlight: "sel",
        role.HighlightedText: "sel_text", role.ToolTipBase: "surface", role.ToolTipText: "text",
        role.Link: "link", role.PlaceholderText: "muted", role.BrightText: "err", role.Mid: "border",
        role.Dark: "strong_border", role.Light: "surface", role.Midlight: "hover",
    }
    for r, key in mapping.items():
        pal.setColor(r, QColor(c[key]))
    for r in (role.Text, role.WindowText, role.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, r, QColor(c["muted"]))
    app.setPalette(pal)
    assets = _asset_dir(name, c)
    bw = "2px" if name == "contrast" else "1px"
    app.setStyleSheet(f"""
    QMainWindow, QDialog {{ background: {c['window']}; }}
    QFrame#card {{ background: {c['surface']}; border: {bw} solid {c['border']}; border-radius: 12px; }}
    QFrame#topbar {{ background: {c['surface']}; border: {bw} solid {c['border']}; border-radius: 12px; }}
    QFrame#banner {{ background: {c['hover']}; border: {bw} solid {c['accent']}; border-radius: 10px; }}
    QLabel#title {{ font-weight: 600; }}
    QLabel#muted, QLabel#hint {{ color: {c['muted']}; }}
    QLabel#empty {{ color: {c['muted']}; }}
    QLabel#badge {{ background: {c['hover']}; color: {c['text']}; border-radius: 10px; padding: 2px 10px; }}

    QLineEdit, QSpinBox, QComboBox, QPlainTextEdit, QTextBrowser, QListWidget {{
        background: {c['input']}; color: {c['text']}; border: {bw} solid {c['border']};
        border-radius: 8px; padding: 5px 9px; min-height: 22px;
        selection-background-color: {c['sel']}; selection-color: {c['sel_text']};
    }}
    QLineEdit:hover, QSpinBox:hover, QComboBox:hover, QPlainTextEdit:hover {{ border-color: {c['strong_border']}; }}
    QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus, QListWidget:focus,
    QTextBrowser:focus {{ border: 2px solid {c['focus']}; padding: 4px 8px; }}
    QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ color: {c['muted']}; background: {c['alt']}; }}

    QComboBox::drop-down {{ border: none; width: 26px; }}
    QComboBox::down-arrow {{ image: url("{assets}/chevron-down.svg"); width: 14px; height: 14px; }}
    QComboBox QAbstractItemView {{ background: {c['surface']}; border: {bw} solid {c['border']};
        selection-background-color: {c['sel']}; selection-color: {c['sel_text']}; outline: none; padding: 4px; }}
    QSpinBox {{ padding-right: 24px; }}
    QSpinBox::up-button, QSpinBox::down-button {{ subcontrol-origin: border; width: 22px; border: none;
        background: transparent; }}
    QSpinBox::up-button {{ subcontrol-position: top right; }}
    QSpinBox::down-button {{ subcontrol-position: bottom right; }}
    QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {c['hover']}; border-radius: 6px; }}
    QSpinBox::up-arrow {{ image: url("{assets}/chevron-up.svg"); width: 12px; height: 12px; }}
    QSpinBox::down-arrow {{ image: url("{assets}/chevron-down.svg"); width: 12px; height: 12px; }}

    QPushButton {{ background: {c['surface']}; color: {c['text']}; border: {bw} solid {c['border']};
        border-radius: 8px; padding: 6px 14px; min-height: 22px; }}
    QPushButton:hover {{ background: {c['hover']}; border-color: {c['strong_border']}; }}
    QPushButton:pressed {{ background: {c['alt']}; }}
    QPushButton:focus {{ border: 2px solid {c['focus']}; padding: 5px 13px; }}
    QPushButton:disabled {{ color: {c['muted']}; background: {c['alt']}; }}
    QPushButton#primary {{ background: {c['accent']}; color: {c['accent_text']}; border: 2px solid {c['accent']};
        font-weight: 600; padding: 6px 16px; }}
    QPushButton#primary:hover {{ background: {c['accent_hover']}; border-color: {c['accent_hover']}; }}
    QPushButton#primary:focus {{ border: 2px solid {c['focus']}; }}
    QPushButton#primary:disabled {{ background: {c['alt']}; color: {c['muted']}; border-color: {c['border']}; }}
    QToolButton {{ background: transparent; color: {c['text']}; border: 2px solid transparent;
        border-radius: 8px; padding: 4px; min-width: 24px; min-height: 24px; }}
    QToolButton:hover {{ background: {c['hover']}; }}
    QToolButton:focus {{ border: 2px solid {c['focus']}; }}
    QToolButton:disabled {{ color: {c['muted']}; }}

    QCheckBox {{ spacing: 8px; padding: 3px 0; }}
    QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 2px solid {c['strong_border']};
        background: {c['input']}; }}
    QCheckBox::indicator:hover {{ border-color: {c['accent']}; }}
    QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']};
        image: url("{assets}/check.svg"); }}
    QCheckBox:focus {{ outline: none; }}
    QCheckBox::indicator:focus {{ border: 2px solid {c['focus']}; background: {c['hover']}; }}
    QCheckBox::indicator:checked:focus {{ border: 2px solid {c['focus']}; background: {c['accent']}; }}
    QCheckBox:disabled {{ color: {c['muted']}; }}
    QListView::indicator, QListWidget::indicator {{ width: 18px; height: 18px; border-radius: 5px;
        border: 2px solid {c['strong_border']}; background: {c['input']}; }}
    QListView::indicator:checked, QListWidget::indicator:checked {{ background: {c['accent']};
        border-color: {c['accent']}; image: url("{assets}/check.svg"); }}

    QTreeView, QTableView, QListView {{ background: {c['surface']}; alternate-background-color: {c['alt']};
        border: none; outline: none; selection-background-color: {c['sel']}; selection-color: {c['sel_text']}; }}
    QTreeView:focus, QTableView:focus {{ border: 2px solid {c['focus']}; border-radius: 8px; }}
    QTreeView::item, QTableView::item, QListWidget::item {{ padding: 5px 4px; }}
    QTreeView::item:hover, QListWidget::item:hover {{ background: {c['hover']}; }}
    QTreeView::item:selected, QTableView::item:selected, QListWidget::item:selected {{
        background: {c['sel']}; color: {c['sel_text']}; }}
    QHeaderView {{ background: transparent; }}
    QHeaderView::section {{ background: {c['surface']}; color: {c['muted']}; border: none;
        border-bottom: {bw} solid {c['border']}; padding: 6px 8px; font-weight: 600; }}
    QTableCornerButton::section {{ background: {c['surface']}; border: none; }}

    QTabWidget::pane {{ border: none; border-top: {bw} solid {c['border']}; top: -1px; }}
    QTabBar::tab {{ background: transparent; color: {c['muted']}; padding: 9px 16px; margin-right: 4px;
        border: none; border-bottom: 3px solid transparent; }}
    QTabBar::tab:hover {{ color: {c['text']}; }}
    QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 3px solid {c['accent']}; font-weight: 600; }}
    QTabBar::tab:focus {{ background: {c['hover']}; border-radius: 6px; }}

    QProgressBar {{ background: {c['alt']}; border: {bw} solid {c['border']}; border-radius: 7px;
        text-align: center; color: {c['text']}; min-height: 14px; }}
    QProgressBar::chunk {{ background: {c['accent']}; border-radius: 6px; }}

    QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
    QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
    QScrollBar::handle {{ background: {c['scroll']}; border-radius: 4px; min-height: 32px; min-width: 32px; }}
    QScrollBar::handle:hover {{ background: {c['strong_border']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

    QSplitter::handle {{ background: transparent; }}
    QSplitter::handle:hover {{ background: {c['hover']}; }}
    QMenuBar {{ background: {c['window']}; padding: 2px 6px; }}
    QMenuBar::item {{ padding: 6px 10px; border-radius: 6px; }}
    QMenuBar::item:selected {{ background: {c['hover']}; }}
    QMenu {{ background: {c['surface']}; border: {bw} solid {c['border']}; border-radius: 10px; padding: 6px; }}
    QMenu::item {{ padding: 7px 26px 7px 14px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {c['sel']}; color: {c['sel_text']}; }}
    QMenu::separator {{ height: 1px; background: {c['border']}; margin: 5px 8px; }}
    QMenu::indicator {{ width: 16px; height: 16px; }}
    QToolTip {{ background: {c['surface']}; color: {c['text']}; border: {bw} solid {c['strong_border']};
        border-radius: 6px; padding: 6px 8px; }}
    QStatusBar {{ background: {c['window']}; color: {c['text']}; }}
    QStatusBar::item {{ border: none; }}
    QScrollArea {{ background: transparent; border: none; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    """)
    return c
