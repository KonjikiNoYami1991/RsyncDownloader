"""Interfaccia grafica di RsyncDownloader (PySide6).

Navigatore a doppio pannello in stile MobaXterm/FileZilla pensato per scaricare: a sinistra la
VM (remoto), a destra questo computer (locale). Si scarica trascinando da sinistra a destra, con
il pulsante «Scarica ▶» o con Ctrl+D. Sotto: coda dei trasferimenti, opzioni rsync, strumenti
Nextcloud e log.

Accessibilità: ogni controllo ha nome e descrizione accessibili, etichette con scorciatoia
(Alt+lettera), ordine di tabulazione logico, focus sempre visibile, alternative da tastiera al
trascinamento, annunci per gli screen reader a fine operazione, nessuna informazione affidata
al solo colore, tema ad alto contrasto, dimensione del testo di sistema rispettata.

Versione e changelog: vedi rsyncdl/core.py.
"""

from __future__ import annotations

import ctypes
import os
import posixpath
import shutil
import sys
import threading
import time
import traceback
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Callable, ClassVar

# Exe senza console: stdout/stderr possono essere None e far crashare qualunque print().
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from PySide6.QtCore import (
    QAbstractTableModel,
    QByteArray,
    QEasingCurve,
    QFileInfo,
    QLibraryInfo,
    QLocale,
    QMimeData,
    QModelIndex,
    QObject,
    QProcess,
    QPropertyAnimation,
    QRunnable,
    QSize,
    QSortFilterProxyModel,
    Qt,
    QThreadPool,
    QTimer,
    QTranslator,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QAbstractFileIconProvider,
    QAccessible,
    QAccessibleAnnouncementEvent,
    QAction,
    QActionGroup,
    QColor,
    QDesktopServices,
    QDrag,
    QFont,
    QGuiApplication,
    QIcon,
    QKeySequence,
    QPalette,
    QStandardItem,
    QStandardItemModel,
    QTextDocumentFragment,
)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFileSystemModel,
    QFormLayout,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionProgressBar,
    QTableView,
    QTabWidget,
    QTextBrowser,
    QToolButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from . import core, i18n, theme
from . import dest as dest_mod
from .core import (
    APP_NAME,
    AppConfig,
    Profile,
    RemoteEntry,
    RsyncDlError,
    SshContext,
    TransferJob,
    TransferOptions,
    __build_date__,
    __version__,
    human_size,
)
from .i18n import N_, _

REMOTE_MIME = "application/x-rsyncdl-remote-paths"


# --------------------------------------------------------------------------- #
# Risorse, errori globali, accessibilità                                        #
# --------------------------------------------------------------------------- #
def resource_path(name: str) -> str:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        cand = Path(base) / "rsyncdl" / "resources" / name
        if cand.exists():
            return str(cand)
    return str(Path(__file__).resolve().parent / "resources" / name)


def app_icon() -> QIcon:
    return QIcon(resource_path("icon.svg"))


def _crash_log(text: str) -> str:
    try:
        path = core.log_dir() / "crash.log"
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} {APP_NAME} {__version__} =====\n{text}\n")
        return str(path)
    except OSError:
        return "-"


def install_excepthooks() -> None:
    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            return
        path = _crash_log("".join(traceback.format_exception(exc_type, exc, tb)))
        if QApplication.instance() is not None and threading.current_thread() is threading.main_thread():
            QMessageBox.critical(None, APP_NAME, _("Si è verificato un errore imprevisto. Il programma prova a "
                                                   "continuare.\n\nDettagli salvati in:\n{path}", path=path))

    def thook(args):
        _crash_log("".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))

    sys.excepthook = hook
    threading.excepthook = thook


def announce(widget: QObject, text: str) -> None:
    """Fa leggere un messaggio agli screen reader (Qt 6.8+); altrimenti non fa nulla."""
    try:
        QAccessible.updateAccessibility(QAccessibleAnnouncementEvent(widget, text))
    except (RuntimeError, TypeError):
        pass


def a11y(widget: QWidget, name: str, description: str = "") -> QWidget:
    widget.setAccessibleName(name)
    if description:
        widget.setAccessibleDescription(description)
        widget.setToolTip(description)
    return widget


_translators: list[QTranslator] = []


def install_translator(app: QApplication) -> None:
    """Testi standard di Qt (pulsanti dei dialoghi, intestazioni del pannello locale) nella lingua attiva."""
    for tr in _translators:
        app.removeTranslator(tr)
    _translators.clear()
    if i18n.get_language() == "en":
        return
    tr = QTranslator(app)
    qt_dir = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if tr.load(QLocale(QLocale.Language.Italian), "qtbase", "_", qt_dir):
        app.installTranslator(tr)
        _translators.append(tr)


def set_windows_app_id() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{APP_NAME}.App.{__version__}")
        except (AttributeError, OSError):
            pass


# --------------------------------------------------------------------------- #
# Lavori in background                                                          #
# --------------------------------------------------------------------------- #
class TaskSignals(QObject):
    done = Signal(object)
    error = Signal(str)


class FnTask(QRunnable):
    """Esegue fn() in un thread del pool e consegna esito o errore nel thread della GUI."""

    def __init__(self, fn: Callable[[], Any]):
        super().__init__()
        self.fn = fn
        self.signals = TaskSignals()
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            res = self.fn()
        except RsyncDlError as exc:
            self.signals.error.emit(str(exc))
        except Exception:
            tb = traceback.format_exc()
            path = _crash_log(tb)
            self.signals.error.emit(_("Errore imprevisto: {err}\nDettagli in {path}",
                                      err=tb.strip().splitlines()[-1], path=path))
        else:
            self.signals.done.emit(res)


_live_tasks: set[FnTask] = set()


def run_bg(fn: Callable[[], Any], on_done: Callable[[Any], None] | None = None,
           on_error: Callable[[str], None] | None = None, pool: QThreadPool | None = None) -> None:
    task = FnTask(fn)
    _live_tasks.add(task)

    def finish_ok(res: Any) -> None:
        _live_tasks.discard(task)
        if on_done:
            on_done(res)

    def finish_err(msg: str) -> None:
        _live_tasks.discard(task)
        if on_error:
            on_error(msg)

    task.signals.done.connect(finish_ok)
    task.signals.error.connect(finish_err)
    (pool or QThreadPool.globalInstance()).start(task)


# --------------------------------------------------------------------------- #
# Widget di base                                                                #
# --------------------------------------------------------------------------- #
class IconRegistry:
    """Ricorda quali widget hanno quale icona, per ricolorarle quando cambia il tema."""

    def __init__(self) -> None:
        self.items: list[tuple[Any, str, str]] = []
        self.colors: dict[str, str] = theme.PALETTES["light"]

    def set(self, widget: Any, name: str, color_key: str = "text") -> None:
        self.items = [it for it in self.items if it[0] is not widget]
        self.items.append((widget, name, color_key))
        widget.setIcon(theme.icon(name, self.colors[color_key]))

    def get(self, name: str, color_key: str = "text") -> QIcon:
        return theme.icon(name, self.colors[color_key])

    def recolor(self, colors: dict[str, str]) -> None:
        self.colors = colors
        alive = []
        for widget, name, key in self.items:
            try:
                widget.setIcon(theme.icon(name, colors[key]))
                alive.append((widget, name, key))
            except RuntimeError:  # widget già distrutto
                pass
        self.items = alive


ICONS = IconRegistry()


def tool_button(icon_name: str, name: str, description: str, slot: Callable[[], None]) -> QToolButton:
    b = QToolButton()
    ICONS.set(b, icon_name)
    b.setIconSize(QSize(20, 20))
    b.setMinimumSize(36, 36)
    b.setAutoRaise(True)
    b.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    a11y(b, name, description)
    b.clicked.connect(slot)
    return b


def push_button(text: str, description: str, slot: Callable[[], Any], icon_name: str = "",
                primary: bool = False) -> QPushButton:
    b = QPushButton(text)
    if icon_name:
        ICONS.set(b, icon_name, "accent_text" if primary else "text")
        b.setIconSize(QSize(18, 18))
    if primary:
        b.setObjectName("primary")
    b.setMinimumHeight(36)
    a11y(b, text.replace("&", ""), description)
    b.clicked.connect(lambda _c=False: slot())
    return b


def card(parent_layout: QHBoxLayout | QVBoxLayout | None = None) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(12, 10, 12, 10)
    lay.setSpacing(8)
    if parent_layout is not None:
        parent_layout.addWidget(f)
    return f, lay


def title_label(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("title")
    f = QFont(lab.font())
    f.setPointSizeF(max(f.pointSizeF(), 9.0) * 1.2)  # relativo al font di sistema: rispetta lo zoom
    f.setWeight(QFont.Weight.DemiBold)
    lab.setFont(f)
    return lab


def muted_label(text: str = "") -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("muted")
    lab.setWordWrap(True)
    return lab


class ThemedIconProvider(QAbstractFileIconProvider):
    """Icone di file e cartelle del pannello locale coerenti con quelle del pannello remoto."""

    def icon(self, arg):  # type: ignore[override]
        if isinstance(arg, QFileInfo):
            return ICONS.get("folder", "accent") if arg.isDir() else ICONS.get("file", "muted")
        if arg == QAbstractFileIconProvider.IconType.Folder:
            return ICONS.get("folder", "accent")
        return ICONS.get("file", "muted")


# --------------------------------------------------------------------------- #
# Pannello remoto (a sinistra)                                                  #
# --------------------------------------------------------------------------- #
ENTRY_ROLE = Qt.ItemDataRole.UserRole + 1


class RemoteProxy(QSortFilterProxyModel):
    """Cartelle sempre prima dei file; la colonna dimensione si ordina per numero."""

    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:
        src = self.sourceModel()
        le = src.index(left.row(), 0).data(ENTRY_ROLE)
        re_ = src.index(right.row(), 0).data(ENTRY_ROLE)
        asc = self.sortOrder() == Qt.SortOrder.AscendingOrder
        if le is not None and re_ is not None and le.is_dir != re_.is_dir:
            return le.is_dir if asc else re_.is_dir
        if left.column() == 1 and le is not None and re_ is not None:
            return le.size < re_.size
        return str(left.data()).lower() < str(right.data()).lower()


class RemoteView(QTreeView):
    """Albero remoto: trascinare gli elementi sul pannello locale avvia il download."""

    def __init__(self, pane: RemotePane):
        super().__init__()
        self.pane = pane

    def startDrag(self, actions) -> None:
        paths = self.pane.selected_paths()
        if not paths:
            return
        mime = QMimeData()
        mime.setData(REMOTE_MIME, QByteArray("\n".join(paths).encode("utf-8")))
        mime.setText("\n".join(paths))
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.CopyAction)


class RemotePane(QFrame):
    navigated = Signal(str)
    downloadRequested = Signal(list, str)  # percorsi, cartella locale ("" = quella aperta a destra)
    sizeRequested = Signal(list)

    def __init__(self, win: MainWindow):
        super().__init__()
        self.setObjectName("card")
        self.win = win
        self.cwd = "/"
        self.entries: dict[str, RemoteEntry] = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)
        head = QHBoxLayout()
        self._head_icon = QLabel()
        self._head_icon.setPixmap(ICONS.get("server", "accent").pixmap(22, 22))
        head.addWidget(self._head_icon)
        head.addWidget(title_label(_("Server")))
        self.badge = QLabel(_("non connesso"))
        self.badge.setObjectName("badge")
        head.addWidget(self.badge)
        head.addStretch(1)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setMaximumWidth(90)
        self.busy.setMaximumHeight(8)
        self.busy.setTextVisible(False)
        a11y(self.busy, _("Caricamento in corso"))
        self.busy.hide()
        head.addWidget(self.busy)
        lay.addLayout(head)

        bar = QHBoxLayout()
        bar.setSpacing(4)
        self.btn_up = tool_button("up", _("Cartella superiore"), _("Cartella superiore (Backspace)"), self.go_up)
        self.btn_home = tool_button("home", _("Home remota"), _("Cartella iniziale dell'utente SSH"), self.go_home)
        self.btn_refresh = tool_button("refresh", _("Aggiorna"), _("Aggiorna l'elenco (F5)"), self.refresh)
        self.path = QLineEdit()
        self.path.setPlaceholderText(_("/percorso/sulla/vm"))
        a11y(self.path, _("Percorso remoto"),
             _("Percorso remoto: scrivilo e premi Invio (Ctrl+L per arrivarci dalla tastiera)"))
        self.path.returnPressed.connect(lambda: self.navigate(self.path.text()))
        self.btn_nc = tool_button("cloud", _("Data directory Nextcloud"),
                                  _("Vai alla data directory di Nextcloud (rilevala nella scheda Nextcloud)"),
                                  self.go_nc)
        for w in (self.btn_up, self.btn_home, self.btn_refresh):
            bar.addWidget(w)
        bar.addWidget(self.path, 1)
        bar.addWidget(self.btn_nc)
        lay.addLayout(bar)

        # avviso con azioni (es. «Nextcloud trovato»): compare solo quando il programma ha qualcosa da proporre
        self.banner = QFrame()
        self.banner.setObjectName("banner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(10, 6, 6, 6)
        bl.setSpacing(6)
        self.banner_text = QLabel()
        self.banner_text.setWordWrap(True)
        self.banner_text.setTextFormat(Qt.TextFormat.RichText)
        bl.addWidget(self.banner_text, 1)
        self._banner_buttons = QHBoxLayout()
        self._banner_buttons.setSpacing(6)
        bl.addLayout(self._banner_buttons)
        bl.addWidget(tool_button("cancel", _("Chiudi l'avviso"), _("Nasconde questo avviso"), self.hide_banner))
        self.banner.hide()
        lay.addWidget(self.banner)

        self.model = QStandardItemModel(0, 4)
        self.model.setHorizontalHeaderLabels([_("Nome"), _("Dimensione"), _("Modificato"), _("Permessi")])
        self.proxy = RemoteProxy()
        self.proxy.setSourceModel(self.model)
        self.view = RemoteView(self)
        self.view.setModel(self.proxy)
        self.view.setRootIsDecorated(False)
        self.view.setSortingEnabled(True)
        self.view.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.view.setAlternatingRowColors(True)
        self.view.setUniformRowHeights(True)
        self.view.setIconSize(QSize(18, 18))
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.view.setDragEnabled(True)
        self.view.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.view.activated.connect(self._activated)  # doppio clic o Invio
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._menu)
        self.view.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.view.header().setStretchLastSection(False)
        a11y(self.view, _("File remoti"),
             _("Invio o doppio clic per aprire una cartella. Trascina a destra, premi Ctrl+D o "
               "«Scarica» per scaricare. Menu contestuale: tasto destro o Maiusc+F10."))
        self.empty = QLabel(_(
            "<h3>Nessun server collegato</h3>"
            "<p>Scrivi l'indirizzo nella barra in alto, per esempio <b>utente@192.168.1.10</b>,<br>"
            "e premi <b>Invio</b>. I server già usati li trovi nell'elenco dello stesso campo.</p>"
            "<p>Al resto pensa il programma: chiede la password solo se serve, propone sudo<br>"
            "se una cartella è protetta e riconosce da solo Nextcloud.</p>"
            "<p>Poi trascina file e cartelle verso destra per scaricarli.</p>"))
        self.empty.setObjectName("empty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.empty.setTextFormat(Qt.TextFormat.RichText)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.view)
        lay.addWidget(self.stack, 1)
        self.info = muted_label()
        lay.addWidget(self.info)
        self.set_connected(False)

    def recolor(self) -> None:
        self._head_icon.setPixmap(ICONS.get("server", "accent").pixmap(22, 22))
        if self.entries:
            self._fill(list(self.entries.values()))

    def set_connected(self, on: bool, label: str = "") -> None:
        self.stack.setCurrentIndex(1 if on else 0)
        self.badge.setText(label if on else _("non connesso"))
        for w in (self.btn_up, self.btn_home, self.btn_refresh, self.path):
            w.setEnabled(on)
        self.btn_nc.setEnabled(on and bool(self.win.ctx and self.win.ctx.profile.nc_datadir))
        if not on:
            self.model.removeRows(0, self.model.rowCount())
            self.entries = {}
            self.info.setText("")
            self.hide_banner()

    def show_banner(self, html: str, actions: Sequence[tuple[str, str, Callable[[], Any]]] = ()) -> None:
        """Mostra un avviso sopra l'elenco, con pulsanti (testo, descrizione, azione)."""
        while self._banner_buttons.count():
            item = self._banner_buttons.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.banner_text.setText(html)
        self.banner.setAccessibleName(self.banner_text.text())
        for text, desc, fn in actions:
            self._banner_buttons.addWidget(push_button(text, desc, fn))
        self.banner.show()
        announce(self.banner, QTextDocumentFragment.fromHtml(html).toPlainText())

    def hide_banner(self) -> None:
        self.banner.hide()

    def selected_entries(self) -> list[RemoteEntry]:
        rows = {self.proxy.mapToSource(i).row() for i in self.view.selectionModel().selectedRows(0)}
        out = []
        for r in sorted(rows):
            e = self.model.item(r, 0).data(ENTRY_ROLE)
            if e is not None:
                out.append(e)
        return out

    def selected_paths(self) -> list[str]:
        return [e.path for e in self.selected_entries()]

    def navigate(self, path: str) -> None:
        ctx = self.win.ctx
        if ctx is None:
            return
        path = path.strip() or "/"
        if path.startswith("~"):
            path = (self.win.remote_home or "/") + path[1:]
        path = core.norm_remote_dir(path)
        self.busy.show()
        self.path.setEnabled(False)

        def work() -> list[RemoteEntry] | core.PermissionDenied:
            try:
                return core.list_dir(ctx, path)
            except core.PermissionDenied as exc:
                return exc  # non è un errore qualsiasi: si può proporre sudo

        def done(res: list[RemoteEntry] | core.PermissionDenied) -> None:
            if isinstance(res, core.PermissionDenied):
                self.busy.hide()
                self.path.setEnabled(True)
                self.path.setText(self.cwd)
                self.win.offer_sudo(str(res), lambda: self.navigate(path))
            else:
                self._loaded(path, res)

        run_bg(work, done, self._failed)

    def _fill(self, entries: list[RemoteEntry]) -> None:
        self.model.removeRows(0, self.model.rowCount())
        dir_icon = ICONS.get("folder", "accent")
        file_icon = ICONS.get("file", "muted")
        link_icon = ICONS.get("link", "muted")
        for e in sorted(entries, key=lambda x: (not x.is_dir, x.name.lower())):
            ic = dir_icon if e.is_dir else link_icon if e.kind == "l" else file_icon
            name = QStandardItem(ic, e.name)
            name.setData(e, ENTRY_ROLE)
            kind = _("cartella") if e.is_dir else _("collegamento") if e.kind == "l" else _("file")
            name.setToolTip(f"{e.path}\n{kind}")
            name.setData(f"{e.name}, {kind}", Qt.ItemDataRole.AccessibleTextRole)
            size = QStandardItem("" if e.is_dir else human_size(e.size))
            size.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.model.appendRow([name, size, QStandardItem(e.mtime), QStandardItem(e.mode)])

    def _loaded(self, path: str, entries: list[RemoteEntry]) -> None:
        self.busy.hide()
        self.path.setEnabled(True)
        self.cwd = path
        self.path.setText(path)
        self.entries = {e.path: e for e in entries}
        self._fill(entries)
        self.view.resizeColumnToContents(1)
        self.view.resizeColumnToContents(2)
        n_dirs = sum(1 for e in entries if e.is_dir)
        total = sum(e.size for e in entries if not e.is_dir)
        self.info.setText(_("{dirs} cartelle, {files} file ({size} in questa cartella)",
                            dirs=n_dirs, files=len(entries) - n_dirs, size=human_size(total)))
        if self.proxy.rowCount():
            self.view.setCurrentIndex(self.proxy.index(0, 0))
        self.win.fade(self.view)
        self.navigated.emit(path)

    def _failed(self, msg: str) -> None:
        self.busy.hide()
        self.path.setEnabled(True)
        self.path.setText(self.cwd)
        self.win.error(_("Impossibile aprire la cartella remota"), msg)

    def refresh(self) -> None:
        self.navigate(self.cwd)

    def go_up(self) -> None:
        if self.cwd != "/":
            self.navigate(posixpath.dirname(self.cwd.rstrip("/")) or "/")

    def go_home(self) -> None:
        self.navigate(self.win.remote_home or "/")

    def go_nc(self) -> None:
        if self.win.ctx and self.win.ctx.profile.nc_datadir:
            self.navigate(self.win.ctx.profile.nc_datadir)

    def _activated(self, idx: QModelIndex) -> None:
        e = self.model.item(self.proxy.mapToSource(idx).row(), 0).data(ENTRY_ROLE)
        if e is None:
            return
        if e.is_dir or e.kind == "l":
            self.navigate(e.path)
        else:
            self.downloadRequested.emit([e.path], "")

    def _menu(self, pos) -> None:
        paths = self.selected_paths()
        m = QMenu(self)
        a = m.addAction(ICONS.get("download"), _("Scarica nella cartella locale aperta") + "\tCtrl+D")
        a.setEnabled(bool(paths))
        a.triggered.connect(lambda: self.downloadRequested.emit(paths, ""))
        a = m.addAction(ICONS.get("folder-open"), _("Scarica in…"))
        a.setEnabled(bool(paths))
        a.triggered.connect(self._download_to)
        m.addSeparator()
        a = m.addAction(ICONS.get("size"), _("Calcola dimensione (con esclusioni attive)"))
        a.triggered.connect(lambda: self.sizeRequested.emit(paths or [self.cwd]))
        a = m.addAction(ICONS.get("copy"), _("Copia percorso"))
        a.triggered.connect(lambda: QGuiApplication.clipboard().setText("\n".join(paths or [self.cwd])))
        m.addSeparator()
        a = m.addAction(ICONS.get("refresh"), _("Aggiorna") + "\tF5")
        a.triggered.connect(self.refresh)
        m.exec(self.view.viewport().mapToGlobal(pos))

    def _download_to(self) -> None:
        paths = self.selected_paths()
        d = QFileDialog.getExistingDirectory(self, _("Scarica in…"), self.win.local_pane.cwd())
        if d and paths:
            self.downloadRequested.emit(paths, d)


# --------------------------------------------------------------------------- #
# Pannello locale (a destra)                                                    #
# --------------------------------------------------------------------------- #
class LocalView(QTreeView):
    remoteDropped = Signal(list, str)

    def __init__(self, model: QFileSystemModel):
        super().__init__()
        self.fs = model
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDropIndicatorShown(True)

    def _target_dir(self, pos) -> str:
        idx = self.indexAt(pos)
        if idx.isValid() and self.fs.isDir(idx):
            return self.fs.filePath(idx)
        return self.fs.filePath(self.rootIndex())

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasFormat(REMOTE_MIME):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e) -> None:
        self.dragEnterEvent(e)

    def dropEvent(self, e) -> None:
        if not e.mimeData().hasFormat(REMOTE_MIME):
            e.ignore()
            return
        paths = [p for p in bytes(e.mimeData().data(REMOTE_MIME)).decode("utf-8").split("\n") if p]
        e.acceptProposedAction()
        self.remoteDropped.emit(paths, self._target_dir(e.position().toPoint()))


class DropFrame(QFrame):
    """Area che accetta gli elementi trascinati dal pannello remoto."""

    remoteDropped = Signal(list, str)

    def __init__(self) -> None:
        super().__init__()
        self.setAcceptDrops(True)

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasFormat(REMOTE_MIME):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e) -> None:
        self.dragEnterEvent(e)

    def dropEvent(self, e) -> None:
        if not e.mimeData().hasFormat(REMOTE_MIME):
            e.ignore()
            return
        paths = [p for p in bytes(e.mimeData().data(REMOTE_MIME)).decode("utf-8").split("\n") if p]
        e.acceptProposedAction()
        self.remoteDropped.emit(paths, "")


S3_PROVIDERS = ["Other", "AWS", "Cloudflare", "Wasabi", "Minio", "Ceph", "DigitalOcean", "IDrive", "Scaleway",
                "Storj", "Synology", "Outscale"]


class DestForm(DropFrame):
    """Modulo per le destinazioni remote (SSH, SMB, NFS, SFTP, FTP, WebDAV, S3, rclone)."""

    # campi visibili per ciascun tipo
    FIELDS: ClassVar[dict[str, set[str]]] = {
        "ssh": {"host", "port", "user", "password", "identity", "path", "ssh_mode", "src_host", "src_key",
                "rsync_program"},
        "smb": {"host", "user", "password", "domain", "path"},
        "nfs": {"host", "path"},
        "sftp": {"host", "port", "user", "password", "identity", "path"},
        "ftp": {"host", "port", "user", "password", "path", "ftp_tls", "insecure"},
        "webdav": {"url", "vendor", "user", "password", "path"},
        "s3": {"s3_provider", "s3_endpoint", "s3_region", "access_key", "secret_key", "path"},
        "rclone": {"rclone_remote", "path"},
    }

    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        self.kind = "ssh"
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, 4, 0)
        # destinazioni salvate
        saved_row = QHBoxLayout()
        self.saved = QComboBox()
        self.saved.setMinimumWidth(160)
        a11y(self.saved, _("Destinazioni salvate"), _("Scegli una destinazione salvata"))
        self.saved.activated.connect(self._saved_chosen)
        saved_row.addWidget(self.saved, 1)
        saved_row.addWidget(push_button(_("Salva"), _("Salva questa destinazione (le password non vengono salvate)"),
                                        self._save))
        saved_row.addWidget(push_button(_("Elimina"), _("Elimina la destinazione salvata scelta"), self._delete))
        v.addLayout(saved_row)
        # indirizzo rapido
        url_row = QHBoxLayout()
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("smb://nas/share/dir · sftp://user@host/dir · user@host:/dir · s3://bucket/dir")
        a11y(self.url_edit, _("Indirizzo rapido"),
             _("Scrivi la destinazione come indirizzo e premi Invio: compila i campi da solo. Esempi: "
               "utente@server:/srv/backup, smb://nas/share/cartella, sftp://, ftpes://, webdavs://, s3://, "
               "rclone:remote:percorso"))
        self.url_edit.returnPressed.connect(self._apply_url)
        url_row.addWidget(self.url_edit, 1)
        url_row.addWidget(push_button(_("Compila"), _("Compila i campi dall'indirizzo"), self._apply_url))
        v.addLayout(url_row)
        self.formlay = QFormLayout()
        self.formlay.setVerticalSpacing(8)
        v.addLayout(self.formlay)
        self.w: dict[str, QWidget] = {}

        def line(key: str, label: str, desc: str, placeholder: str = "", password: bool = False) -> QLineEdit:
            e = QLineEdit()
            e.setPlaceholderText(placeholder)
            if password:
                e.setEchoMode(QLineEdit.EchoMode.Password)
            form_row(self.formlay, label, e, desc)
            self.w[key] = e
            return e

        line("host", _("&Server"), _("Nome o indirizzo IP del server di destinazione"), "nas.example.lan")
        port = QSpinBox()
        port.setRange(0, 65535)
        port.setSpecialValueText(_("predefinita"))
        port.setMaximumWidth(150)
        form_row(self.formlay, _("P&orta"), port, _("Porta del servizio; «predefinita» usa quella standard"))
        self.w["port"] = port
        line("url", _("&URL WebDAV"), _("Indirizzo del server WebDAV, es. https://cloud.example.com"),
             "https://cloud.example.com")
        vendor = QComboBox()
        for v_ in dest_mod.WEBDAV_VENDORS:
            vendor.addItem(v_, v_)
        form_row(self.formlay, _("&Tipo di server"), vendor, _("Tipo di server WebDAV: con nextcloud/owncloud "
                                                                "si conservano date e checksum"))
        self.w["vendor"] = vendor
        line("user", _("U&tente"), _("Utente sul server di destinazione"))
        line("password", _("Pass&word"), _("Password: resta solo in memoria, non viene mai salvata"), "",
             password=True)
        key_row = QWidget()
        kl = QHBoxLayout(key_row)
        kl.setContentsMargins(0, 0, 0, 0)
        self.key_edit = QLineEdit()
        self.key_edit.setPlaceholderText(_("chiave privata (opzionale)"))
        kl.addWidget(self.key_edit, 1)
        kl.addWidget(push_button(_("Sfoglia…"), _("Scegli il file della chiave privata"), self._browse_key))
        lab = QLabel(_("C&hiave"))
        lab.setBuddy(self.key_edit)
        a11y(self.key_edit, _("Chiave privata"), _("Chiave privata per entrare nella destinazione"))
        self.formlay.addRow(lab, key_row)
        self.w["identity"] = key_row
        line("domain", _("&Dominio"), _("Dominio Windows/Active Directory (opzionale)"), "WORKGROUP")
        tls = QComboBox()
        for k, t in (("explicit", _("FTPS esplicito (consigliato)")), ("implicit", _("FTPS implicito")),
                     ("none", _("Nessuna cifratura (sconsigliato)"))):
            tls.addItem(t, k)
        form_row(self.formlay, _("Ci&fratura"), tls, _("Cifratura della connessione FTP"))
        self.w["ftp_tls"] = tls
        insecure = QCheckBox(_("Accetta certificati non verificati (self-signed)"))
        a11y(insecure, insecure.text(), _("Solo per server interni con certificato autofirmato"))
        self.formlay.addRow("", insecure)
        self.w["insecure"] = insecure
        prov = QComboBox()
        prov.setEditable(True)
        prov.addItems(S3_PROVIDERS)
        form_row(self.formlay, _("&Provider S3"), prov, _("Fornitore S3 (Other per MinIO, Ceph, Garage e altri "
                                                          "compatibili)"))
        self.w["s3_provider"] = prov
        line("s3_endpoint", _("&Endpoint"), _("Endpoint S3, es. https://s3.example.com (vuoto per AWS)"))
        line("s3_region", _("Re&gione"), _("Regione S3, es. eu-south-1 (opzionale)"))
        line("access_key", _("Access &key"), _("Access key ID; vuoto = credenziali dall'ambiente (AWS_*)"))
        line("secret_key", _("Secret ke&y"), _("Secret access key: resta solo in memoria"), "", password=True)
        line("rclone_remote", _("&Remote rclone"), _("Nome di un remote configurato con «rclone config», "
                                                     "es. backup:"), "backup:")
        line("path", _("&Percorso"), _("Cartella sulla destinazione. SMB: share/cartella; S3: bucket/cartella; "
                                       "SSH/NFS: percorso assoluto"), "/srv/backup")
        mode = QComboBox()
        for k, t in (("auto", _("Automatica: diretta se possibile, altrimenti ponte")),
                     ("direct", _("Diretta: la destinazione si collega alla VM")),
                     ("bridge", _("Ponte: tunnel SSH attraverso questo computer"))):
            mode.addItem(t, k)
        form_row(self.formlay, _("&Modalità"), mode, _("Come la destinazione raggiunge la VM. In entrambi i casi "
                                                       "i dati non vengono scritti sul disco di questo computer"))
        self.w["ssh_mode"] = mode
        line("src_host", _("VM vista dalla destinazione"), _("Nome o IP della VM come lo raggiunge la destinazione "
                                                             "(vuoto = lo stesso usato da qui)"))
        line("src_key", _("Chiave sulla destinazione"), _("Percorso di una chiave privata SULLA destinazione per "
                                                          "entrare nella VM. Vuoto = si inoltra il tuo agente SSH "
                                                          "(ssh-add)"))
        line("rsync_program", _("rsync sulla destinazione"), _("Comando rsync sul server di destinazione"), "rsync")
        btn_row = QHBoxLayout()
        btn_row.addWidget(push_button(_("Prova destinazione"), _("Controlla che la destinazione sia raggiungibile e "
                                                                 "scrivibile, e quale metodo verrà usato"),
                                      self.win.test_destination, "plug"))
        btn_row.addStretch(1)
        v.addLayout(btn_row)
        self.info = muted_label(_("Trascina qui gli elementi dal pannello remoto, oppure premi Ctrl+D."))
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.info)
        v.addStretch(1)
        self.reload_saved()

    # -- campi ---------------------------------------------------------------- #
    def set_kind(self, kind: str) -> None:
        self.kind = kind
        visible = self.FIELDS.get(kind, set())
        for key, widget in self.w.items():
            self.formlay.setRowVisible(widget, key in visible)
        port: QSpinBox = self.w["port"]  # type: ignore[assignment]
        port.setSpecialValueText(_("predefinita"))
        self.reload_saved()

    def _text(self, key: str) -> str:
        w = self.w[key]
        return w.text().strip() if isinstance(w, QLineEdit) else ""

    def dump(self) -> dest_mod.Destination:
        mode: QComboBox = self.w["ssh_mode"]  # type: ignore[assignment]
        tls: QComboBox = self.w["ftp_tls"]  # type: ignore[assignment]
        vendor: QComboBox = self.w["vendor"]  # type: ignore[assignment]
        prov: QComboBox = self.w["s3_provider"]  # type: ignore[assignment]
        port: QSpinBox = self.w["port"]  # type: ignore[assignment]
        insecure: QCheckBox = self.w["insecure"]  # type: ignore[assignment]
        pw: QLineEdit = self.w["password"]  # type: ignore[assignment]
        sk: QLineEdit = self.w["secret_key"]  # type: ignore[assignment]
        d = dest_mod.Destination(
            kind=self.kind, name=self.saved.currentText() if self.saved.currentIndex() > 0 else "",
            path=self._text("path"), host=self._text("host"), port=port.value(), user=self._text("user"),
            identity=self.key_edit.text().strip(), domain=self._text("domain"), ssh_mode=mode.currentData(),
            src_host=self._text("src_host"), src_key=self._text("src_key"),
            rsync_program=self._text("rsync_program") or "rsync", ftp_tls=tls.currentData(),
            insecure_tls=insecure.isChecked(), url=self._text("url"), vendor=vendor.currentData(),
            s3_provider=prov.currentText().strip() or "Other", s3_endpoint=self._text("s3_endpoint"),
            s3_region=self._text("s3_region"), access_key=self._text("access_key"),
            rclone_remote=self._text("rclone_remote"), password=pw.text(), secret_key=sk.text(),
        )
        if d.kind == "rclone" and d.rclone_remote and not d.rclone_remote.endswith(":"):
            d.rclone_remote += ":"
        return d

    def load(self, d: dest_mod.Destination) -> None:
        for key in ("path", "host", "user", "domain", "src_host", "src_key", "rsync_program", "url", "s3_endpoint",
                    "s3_region", "access_key", "rclone_remote"):
            w = self.w[key]
            if isinstance(w, QLineEdit):
                w.setText(str(getattr(d, key) or ""))
        if d.password:
            self.w["password"].setText(d.password)  # type: ignore[attr-defined]
        self.key_edit.setText(d.identity)
        self.w["port"].setValue(int(d.port or 0))  # type: ignore[attr-defined]
        for key, value in (("ssh_mode", d.ssh_mode), ("ftp_tls", d.ftp_tls), ("vendor", d.vendor)):
            combo: QComboBox = self.w[key]  # type: ignore[assignment]
            combo.setCurrentIndex(max(0, combo.findData(value)))
        self.w["s3_provider"].setCurrentText(d.s3_provider)  # type: ignore[attr-defined]
        self.w["insecure"].setChecked(d.insecure_tls)  # type: ignore[attr-defined]

    def _apply_url(self) -> None:
        try:
            d = dest_mod.parse_dest_url(self.url_edit.text())
        except RsyncDlError as exc:
            self.win.error(_("Indirizzo non valido"), str(exc))
            return
        if d.kind == "local":
            self.win.local_pane.set_kind("local")
            self.win.local_pane.navigate(d.path)
            return
        self.win.local_pane.set_kind(d.kind)
        self.load(d)

    def _browse_key(self) -> None:
        fn, _filter = QFileDialog.getOpenFileName(self, _("Chiave privata SSH"), str(Path.home() / ".ssh"))
        if fn:
            self.key_edit.setText(fn)

    # -- destinazioni salvate --------------------------------------------------- #
    def reload_saved(self) -> None:
        self.saved.blockSignals(True)
        cur = self.saved.currentText()
        self.saved.clear()
        self.saved.addItem(_("(nuova destinazione)"))
        for d in self.win.cfg.destinations:
            if d.get("kind") == self.kind:
                self.saved.addItem(ICONS.get("server"), str(d.get("name", "")))
        idx = self.saved.findText(cur)
        self.saved.setCurrentIndex(max(0, idx))
        self.saved.blockSignals(False)

    def _saved_chosen(self, idx: int) -> None:
        if idx <= 0:
            return
        name = self.saved.itemText(idx)
        for d in self.win.cfg.destinations:
            if d.get("name") == name and d.get("kind") == self.kind:
                self.load(dest_mod.Destination.from_dict(d))
                self.win.cfg.last_destination = name

    def _save(self) -> None:
        d = self.dump()
        default = d.name or d.label()
        name, ok = QInputDialog.getText(self, _("Salva destinazione"), _("Nome:"), text=default)
        if not ok or not name.strip():
            return
        d.name = name.strip()
        self.win.cfg.destinations = [x for x in self.win.cfg.destinations
                                     if not (x.get("name") == d.name and x.get("kind") == d.kind)]
        self.win.cfg.destinations.append(d.to_dict())
        self.win.cfg.last_destination = d.name
        self.win.save_config()
        self.reload_saved()
        self.saved.setCurrentIndex(max(0, self.saved.findText(d.name)))
        self.win.status(_("Destinazione «{name}» salvata (senza password).", name=d.name))

    def _delete(self) -> None:
        if self.saved.currentIndex() <= 0:
            return
        name = self.saved.currentText()
        self.win.cfg.destinations = [x for x in self.win.cfg.destinations
                                     if not (x.get("name") == name and x.get("kind") == self.kind)]
        self.win.save_config()
        self.reload_saved()


class LocalPane(QFrame):
    def __init__(self, win: MainWindow, start: str):
        super().__init__()
        self.setObjectName("card")
        self.win = win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)
        head = QHBoxLayout()
        self._head_icon = QLabel()
        self._head_icon.setPixmap(ICONS.get("laptop", "accent").pixmap(22, 22))
        head.addWidget(self._head_icon)
        head.addWidget(title_label(_("Destinazione")))
        self.kind_combo = QComboBox()
        for k in dest_mod.KINDS:
            self.kind_combo.addItem(_(dest_mod.KIND_LABELS[k]), k)
        a11y(self.kind_combo, _("Tipo di destinazione"),
             _("Dove finiscono i file: questo computer, una share di rete o un altro server. I dati vanno "
               "direttamente a destinazione, senza essere salvati qui e poi ricopiati."))
        head.addWidget(self.kind_combo)
        self.badge = QLabel("")
        self.badge.setObjectName("badge")
        head.addWidget(self.badge)
        head.addStretch(1)
        lay.addLayout(head)
        bar = QHBoxLayout()
        bar.setSpacing(4)
        self.btn_up = tool_button("up", _("Cartella superiore"), _("Cartella locale superiore"), self.go_up)
        bar.addWidget(self.btn_up)
        bar.addWidget(tool_button("home", _("Home locale"), _("La tua cartella home"),
                                  lambda: self.navigate(str(Path.home()))))
        bar.addWidget(tool_button("folder-plus", _("Nuova cartella"), _("Crea una nuova cartella qui"),
                                  self.new_folder))
        self.path = QLineEdit()
        a11y(self.path, _("Cartella locale di destinazione"),
             _("Cartella locale di destinazione: i download finiscono qui. Scrivi un percorso e premi Invio."))
        self.path.returnPressed.connect(lambda: self.navigate(self.path.text()))
        bar.addWidget(self.path, 1)
        bar.addWidget(tool_button("folder-open", _("Scegli cartella"), _("Scegli la cartella di destinazione"),
                                  self.browse))
        bar.addWidget(tool_button("external", _("Apri nel file manager"),
                                  _("Apri la cartella nel file manager del sistema"), self.open_external))
        local_page = QWidget()
        lp = QVBoxLayout(local_page)
        lp.setContentsMargins(0, 0, 0, 0)
        lp.setSpacing(8)
        lp.addLayout(bar)
        self.fs = QFileSystemModel()
        self._provider = ThemedIconProvider()
        self.fs.setIconProvider(self._provider)
        self.fs.setRootPath("")
        self.fs.setReadOnly(True)
        self.view = LocalView(self.fs)
        self.view.setModel(self.fs)
        self.view.setRootIsDecorated(False)
        self.view.setSortingEnabled(True)
        self.view.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.view.setAlternatingRowColors(True)
        self.view.setUniformRowHeights(True)
        self.view.setIconSize(QSize(18, 18))
        self.view.hideColumn(2)
        self.view.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.view.header().setStretchLastSection(False)
        self.view.activated.connect(self._activated)
        a11y(self.view, _("File locali"),
             _("Invio o doppio clic per aprire una cartella. Rilascia qui gli elementi trascinati dal "
               "pannello remoto: finiscono nella cartella sotto il mouse o in quella aperta."))
        lp.addWidget(self.view, 1)
        self.free = muted_label()
        lp.addWidget(self.free)
        self.form = DestForm(win)
        self.stack = QStackedWidget()
        self.stack.addWidget(local_page)
        self.stack.addWidget(self.form)
        lay.addWidget(self.stack, 1)
        self.kind_combo.currentIndexChanged.connect(self._kind_changed)
        self.navigate(start if start and os.path.isdir(start) else str(Path.home()))

    def dest_kind(self) -> str:
        return self.kind_combo.currentData() or "local"

    def set_kind(self, kind: str) -> None:
        idx = self.kind_combo.findData(kind)
        if idx >= 0:
            self.kind_combo.setCurrentIndex(idx)

    def _kind_changed(self, _idx: int) -> None:
        kind = self.dest_kind()
        self.stack.setCurrentIndex(0 if kind == "local" else 1)
        if kind != "local":
            self.form.set_kind(kind)
            self.badge.hide()
        else:
            self.update_free()
        self.win.fade(self.stack.currentWidget())

    def recolor(self) -> None:
        self._head_icon.setPixmap(ICONS.get("laptop", "accent").pixmap(22, 22))
        self.view.viewport().update()

    def cwd(self) -> str:
        return self.fs.filePath(self.view.rootIndex()) or str(Path.home())

    def navigate(self, path: str) -> None:
        path = os.path.expanduser(path.strip())
        if not os.path.isdir(path):
            self.win.error(_("Cartella locale"), _("La cartella non esiste: {path}", path=path))
            self.path.setText(self.cwd())
            return
        self.view.setRootIndex(self.fs.index(path))
        self.path.setText(os.path.normpath(path))
        self.win.cfg.last_local_dir = path
        self.update_free()

    def update_free(self) -> None:
        try:
            u = shutil.disk_usage(self.cwd())
        except OSError:
            self.free.setText("")
            self.badge.setText("")
            return
        self.free.setText(_("Spazio libero: {free} su {total}", free=human_size(u.free), total=human_size(u.total)))
        self.badge.setText(_("{free} liberi", free=human_size(u.free)))
        self.badge.setVisible(self.dest_kind() == "local")

    def go_up(self) -> None:
        parent = os.path.dirname(os.path.normpath(self.cwd()))
        if parent and parent != self.cwd():
            self.navigate(parent)

    def browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, _("Cartella di destinazione"), self.cwd())
        if d:
            self.navigate(d)

    def open_external(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.cwd()))

    def new_folder(self) -> None:
        name, ok = QInputDialog.getText(self, _("Nuova cartella"), _("Nome:"))
        if ok and name.strip():
            try:
                os.makedirs(os.path.join(self.cwd(), name.strip()), exist_ok=False)
            except OSError as exc:
                self.win.error(_("Nuova cartella"), str(exc))

    def _activated(self, idx: QModelIndex) -> None:
        if self.fs.isDir(idx):
            self.navigate(self.fs.filePath(idx))
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.fs.filePath(idx)))


# --------------------------------------------------------------------------- #
# Coda dei trasferimenti                                                        #
# --------------------------------------------------------------------------- #
STATUS_TEXT = {
    "queued": N_("In coda"), "running": N_("In corso"), "retrying": N_("Riprovo…"), "paused": N_("In pausa"),
    "done": N_("✔ Completato"), "warning": N_("⚠ Con avvisi"), "failed": N_("✖ Fallito"),
    "cancelled": N_("Annullato"),
}
COLUMNS = [N_("Elemento"), N_("Destinazione"), N_("Dimensione"), N_("Avanzamento"), N_("Velocità"),
           N_("Tempo rimasto"), N_("Stato"), N_("File corrente")]


class JobsModel(QAbstractTableModel):
    def __init__(self, colors: Callable[[], dict[str, str]]):
        super().__init__()
        self.jobs: list[TransferJob] = []
        self.colors = colors

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.jobs)

    def columnCount(self, parent=QModelIndex()) -> int:
        return len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return _(COLUMNS[section])
        return None

    def status_text(self, j: TransferJob) -> str:
        txt = _(STATUS_TEXT.get(j.status, j.status))
        if j.result and j.status in ("failed", "warning", "paused"):
            txt += f" - {j.result.message}"
        return txt

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        j = self.jobs[index.row()]
        col = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            running = j.status == "running"
            values = [
                j.label, j.dest_label, human_size(j.size_hint) if j.size_hint is not None else "…",
                j.progress.percent, j.progress.speed if running else "", j.progress.eta if running else "",
                self.status_text(j), j.progress.current_file if j.status in ("running", "retrying") else "",
            ]
            return values[col]
        if role == Qt.ItemDataRole.AccessibleTextRole and col == 3:
            return _("{pct} per cento", pct=j.progress.percent)
        if role == Qt.ItemDataRole.ToolTipRole:
            lines = [_("Sorgente: {src}", src=", ".join(j.sources)), _("Destinazione: {dst}", dst=j.dest_label)]
            if j.result:
                lines.append(_("Esito: {msg} (tentativi: {n})", msg=j.result.message, n=j.result.attempts))
                lines.append(_("Log: {path}", path=j.result.log_path))
            return "\n".join(lines)
        if role == Qt.ItemDataRole.ForegroundRole and col == 6:
            key = {"done": "ok", "warning": "warn", "failed": "err", "retrying": "warn"}.get(j.status)
            return QColor(self.colors()[key]) if key else None
        return None

    def add(self, jobs: list[TransferJob]) -> None:
        if jobs:
            self.beginInsertRows(QModelIndex(), len(self.jobs), len(self.jobs) + len(jobs) - 1)
            self.jobs.extend(jobs)
            self.endInsertRows()

    def refresh(self, job_id: int) -> None:
        for r, j in enumerate(self.jobs):
            if j.id == job_id:
                self.dataChanged.emit(self.index(r, 0), self.index(r, len(COLUMNS) - 1))
                return

    def remove_where(self, pred: Callable[[TransferJob], bool]) -> None:
        for r in range(len(self.jobs) - 1, -1, -1):
            if pred(self.jobs[r]):
                self.beginRemoveRows(QModelIndex(), r, r)
                del self.jobs[r]
                self.endRemoveRows()


class ProgressDelegate(QStyledItemDelegate):
    def __init__(self, parent: QWidget, colors: Callable[[], dict[str, str]]):
        super().__init__(parent)
        self.colors = colors

    def paint(self, painter, option, index) -> None:
        opt = QStyleOptionProgressBar()
        opt.rect = option.rect.adjusted(4, 6, -4, -6)
        opt.minimum, opt.maximum = 0, 100
        opt.progress = int(index.data() or 0)
        opt.text = f"{opt.progress}%"
        opt.textVisible = True
        # testo sopra la parte piena: colore del testo dei pulsanti primari (contrasto >= 4.5:1)
        pal = QPalette(option.palette)
        c = self.colors()
        pal.setColor(QPalette.ColorRole.Highlight, QColor(c["accent"]))
        pal.setColor(QPalette.ColorRole.HighlightedText, QColor(c["accent_text"]))
        pal.setColor(QPalette.ColorRole.Text, QColor(c["text"]))
        pal.setColor(QPalette.ColorRole.Base, QColor(c["alt"]))
        opt.palette = pal
        opt.state = option.state | QStyle.StateFlag.State_Horizontal
        QApplication.style().drawControl(QStyle.ControlElement.CE_ProgressBar, opt, painter)

    def sizeHint(self, option, index) -> QSize:
        return QSize(120, 30)


def _is_interesting(line: str) -> bool:
    """Righe da mostrare nel log della GUI (i nomi dei file vanno solo nel log di rsync)."""
    starts = ("rsync", "!!", "$ ", "≠", "Number of", "Total ", "sent ", "total size", "Literal data",
              "Matched data", "File list", "ssh:", "sudo:", "Warning", "WARNING", "ERROR")
    low = line.lower()
    return line.startswith(starts) or any(w in low for w in ("error", "denied", "vanished", "failed"))


class QueueManager(QObject):
    """Avvia i lavori in coda rispettando il numero di trasferimenti simultanei."""

    jobChanged = Signal(int)
    logLine = Signal(str)
    finished = Signal()

    def __init__(self, win: MainWindow):
        super().__init__()
        self.win = win
        self.model = JobsModel(lambda: win.colors)
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(32)
        self.active = False
        self._enabling = False
        self.running: set[int] = set()
        self.jobChanged.connect(self.model.refresh)
        # la coda si salva su disco poco dopo ogni cambiamento, per ritrovarla al prossimo avvio
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(3000)
        self._save_timer.timeout.connect(self.persist)
        self.jobChanged.connect(lambda _i: self._save_soon())
        self.model.rowsInserted.connect(lambda *_a: self._save_soon())
        self.model.rowsRemoved.connect(lambda *_a: self._save_soon())

    def _save_soon(self) -> None:
        if not self._save_timer.isActive():
            self._save_timer.start()

    def persist(self) -> None:
        core.save_queue(self.model.jobs)

    def restore(self) -> int:
        """Rimette in coda, in pausa, i download rimasti a metà alla chiusura precedente."""
        jobs = core.load_queue()
        if jobs:
            self.model.add(jobs)
        return len(jobs)

    def mine(self, job: TransferJob) -> bool:
        """True se il lavoro appartiene al server collegato adesso (o non si sa di chi sia)."""
        ctx = self.win.ctx
        return bool(ctx) and job.site in ("", ctx.profile.name)

    def add(self, jobs: list[TransferJob]) -> None:
        self.model.add(jobs)
        if self.win.cfg.auto_start:
            self.start()

    def start(self) -> None:
        win = self.win
        if not win.ctx:
            win.error(_("Coda"), _("Collegati prima alla VM."))
            return
        if not any(j.status == "queued" for j in self.model.jobs):
            return
        if win.cfg.nc_maintenance_during_queue and not win.maintenance_on:
            if not (win.ctx.profile.nc_occ or win.nc_occ.text().strip()):
                win.log(_("Manutenzione automatica richiesta ma il comando occ è vuoto: proseguo senza."))
            elif not self._enabling:
                self._enabling = True
                win.log(_("Attivo la modalità manutenzione prima di iniziare…"))
                win.nc_set_maintenance(True, then=self._after_maintenance, on_fail=self._after_maintenance)
                return
            else:
                return
        self.active = True
        self._schedule()

    def _after_maintenance(self) -> None:
        self._enabling = False
        self.active = True
        self._schedule()

    def _schedule(self) -> None:
        if not self.active or not self.win.ctx:
            return
        limit = max(1, self.win.effective_options().parallel)
        for j in self.model.jobs:
            if len(self.running) >= limit:
                break
            if j.status == "queued" and j.id not in self.running and self.mine(j):
                self._launch(j)
        if not self.running and not any(j.status == "queued" and self.mine(j) for j in self.model.jobs):
            self.active = False
            self.finished.emit()

    def _launch(self, job: TransferJob) -> None:
        ctx = self.win.ctx
        assert ctx is not None
        opts = self.win.effective_options()  # istantanea
        self.running.add(job.id)
        job.status = "running"
        self.jobChanged.emit(job.id)

        def on_line(j: TransferJob, s: str) -> None:
            if _is_interesting(s):
                self.logLine.emit(f"[{j.label}] {s}")

        def work() -> core.JobResult:
            return job.run(ctx, opts, on_progress=lambda j: self.jobChanged.emit(j.id), on_line=on_line,
                           on_status=lambda j: self.jobChanged.emit(j.id))

        def done(res: core.JobResult) -> None:
            self.running.discard(job.id)
            self.logLine.emit(_("[{label}] {msg} - tentativi {n}, durata {dur}. Log rsync: {path}",
                                label=job.label, msg=res.message, n=res.attempts,
                                dur=core.human_duration(res.elapsed), path=res.log_path))
            self.jobChanged.emit(job.id)
            self._schedule()

        def failed(msg: str) -> None:
            self.running.discard(job.id)
            job.status = "failed"
            job.result = core.JobResult("failed", -1, msg.splitlines()[0], 0, 0.0)
            self.logLine.emit(_("[{label}] ERRORE: {msg}", label=job.label, msg=msg))
            self.jobChanged.emit(job.id)
            self._schedule()

        run_bg(work, done, failed, pool=self.pool)

    def pause(self, jobs: list[TransferJob]) -> None:
        for j in jobs:
            if j.status in ("running", "retrying"):
                j.stop(pause=True)
            elif j.status == "queued":
                j.status = "paused"
                self.jobChanged.emit(j.id)

    def resume(self, jobs: list[TransferJob]) -> None:
        other = sorted({j.site for j in jobs if not self.mine(j) and j.site})
        if other:
            self.win.status(_("Per riprendere questi download collegati a: {sites}", sites=", ".join(other)), 10000)
        for j in jobs:
            if j.status in ("paused", "failed", "cancelled", "warning") and self.mine(j):
                j.reset_for_resume()
                self.jobChanged.emit(j.id)
        self.start()

    def cancel(self, jobs: list[TransferJob]) -> None:
        for j in jobs:
            if j.status in ("running", "retrying"):
                j.stop(pause=False)
            elif j.status in ("queued", "paused"):
                j.status = "cancelled"
                self.jobChanged.emit(j.id)

    def stop_all(self) -> None:
        self.active = False
        self.pause(list(self.model.jobs))

    def busy(self) -> bool:
        return bool(self.running)


# --------------------------------------------------------------------------- #
# Dialoghi                                                                      #
# --------------------------------------------------------------------------- #
CIPHERS = ["", "aes128-gcm@openssh.com", "aes256-gcm@openssh.com", "chacha20-poly1305@openssh.com", "aes128-ctr"]


def form_row(form: QFormLayout, label: str, widget: QWidget, description: str = "") -> None:
    """Riga di form con etichetta collegata (Alt+lettera porta al campo) e nome accessibile."""
    lab = QLabel(label)
    lab.setBuddy(widget)
    a11y(widget, label.replace("&", ""), description)
    form.addRow(lab, widget)


class ProfileForm(QWidget):
    def __init__(self, supports_password: bool):
        super().__init__()
        f = QFormLayout(self)
        f.setVerticalSpacing(10)
        self.name = QLineEdit()
        self.host = QLineEdit()
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(22)
        self.user = QLineEdit()
        self.key = QLineEdit()
        key_row = QWidget()
        kl = QHBoxLayout(key_row)
        kl.setContentsMargins(0, 0, 0, 0)
        kl.addWidget(self.key, 1)
        kl.addWidget(push_button(_("Sfoglia…"), _("Scegli il file della chiave privata"), self._browse_key))
        self.sudo = QCheckBox(_("Leggi i file con &sudo (necessario per i dati di Nextcloud di www-data)"))
        a11y(self.sudo, _("Usa sudo"), _("Avvia rsync sulla VM con 'sudo -n rsync': serve una regola NOPASSWD "
                                         "in sudoers (vedi README)"))
        self.sudo_cmd = QLineEdit()
        self.sudo_cmd.setPlaceholderText("sudo -n rsync")
        self.cipher = QComboBox()
        self.cipher.setEditable(True)
        self.cipher.addItems(CIPHERS)
        self.extra = QLineEdit()
        self.start = QLineEdit()
        self.datadir = QLineEdit()
        self.occ = QLineEdit()
        self.occ.setPlaceholderText("sudo -n -u www-data php /var/www/nextcloud/occ")
        form_row(f, _("&Nome"), self.name, _("Nome del sito, come nel Site Manager di FileZilla"))
        form_row(f, _("&Host"), self.host, _("Nome o indirizzo IP della VM (anche un alias di ~/.ssh/config)"))
        form_row(f, _("&Porta"), self.port, _("Porta SSH, di solito 22"))
        form_row(f, _("&Utente"), self.user, _("Utente SSH. Vuoto = quello di ~/.ssh/config o l'utente locale"))
        lab = QLabel(_("&Chiave privata"))
        lab.setBuddy(self.key)
        a11y(self.key, _("Chiave privata"), _("Chiave privata (es. ~/.ssh/id_ed25519). Vuoto = chiavi predefinite "
                                              "o ssh-agent"))
        f.addRow(lab, key_row)
        f.addRow("", self.sudo)
        form_row(f, _("Comando s&udo"), self.sudo_cmd, _("Comando rsync remoto quando sudo è attivo"))
        form_row(f, _("C&ifrario SSH"), self.cipher, _("Cifrario SSH. aes128-gcm è il più veloce su CPU con AES-NI; "
                                                      "vuoto = predefinito"))
        form_row(f, _("&Opzioni ssh"), self.extra, _("Opzioni ssh aggiuntive, es. -o ProxyJump=bastione"))
        form_row(f, _("Cartella i&niziale"), self.start, _("Cartella remota aperta dopo la connessione (vuoto = home)"))
        form_row(f, _("&Data dir Nextcloud"), self.datadir,
                 _("Data directory di Nextcloud: attiva il preset di esclusioni (si può rilevare)"))
        form_row(f, _("Comando o&cc"), self.occ, _("Comando occ, es. sudo -n -u www-data php /var/www/nextcloud/occ"))
        if not supports_password:
            note = _("Con questo rsync (Windows) si usano solo chiavi SSH: password non supportata.")
            f.addRow("", muted_label(note))

    def _browse_key(self) -> None:
        fn, _filter = QFileDialog.getOpenFileName(self, _("Chiave privata SSH"), str(Path.home() / ".ssh"))
        if fn:
            self.key.setText(fn)

    def load(self, p: Profile) -> None:
        self.name.setText(p.name)
        self.host.setText(p.host)
        self.port.setValue(int(p.port or 22))
        self.user.setText(p.user)
        self.key.setText(p.identity)
        self.sudo.setChecked(p.use_sudo)
        self.sudo_cmd.setText("" if p.sudo_rsync == "sudo -n rsync" else p.sudo_rsync)
        self.cipher.setCurrentText(p.cipher)
        self.extra.setText(p.extra_ssh)
        self.start.setText(p.remote_start)
        self.datadir.setText(p.nc_datadir)
        self.occ.setText(p.nc_occ)

    def dump(self) -> Profile:
        return Profile(
            name=self.name.text().strip() or self.host.text().strip(), host=self.host.text().strip(),
            port=self.port.value(), user=self.user.text().strip(), identity=self.key.text().strip(),
            use_sudo=self.sudo.isChecked(), sudo_rsync=self.sudo_cmd.text().strip() or "sudo -n rsync",
            cipher=self.cipher.currentText().strip(), extra_ssh=self.extra.text().strip(),
            remote_start=self.start.text().strip(), nc_datadir=self.datadir.text().strip(),
            nc_occ=self.occ.text().strip(),
        )


class SiteManager(QDialog):
    """Gestione siti, come in FileZilla."""

    def __init__(self, parent: MainWindow):
        super().__init__(parent)
        self.setWindowTitle(_("Gestione siti"))
        self.resize(860, 560)
        self.win = parent
        self.profiles = [Profile.from_dict(p.to_dict()) for p in parent.cfg.profiles]
        self.chosen: Profile | None = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(12)
        left_card, left = card(lay)
        left.addWidget(title_label(_("Siti salvati")))
        self.list = QListWidget()
        a11y(self.list, _("Siti salvati"), _("Siti salvati. Invio o doppio clic per connettersi."))
        self.list.currentRowChanged.connect(self._select)
        self.list.itemActivated.connect(lambda _i: self._connect())
        left.addWidget(self.list, 1)
        row = QHBoxLayout()
        row.addWidget(push_button(_("Nuovo"), _("Crea un nuovo sito"), self._new))
        row.addWidget(push_button(_("Duplica"), _("Copia il sito selezionato"), self._dup))
        row.addWidget(push_button(_("Elimina"), _("Elimina il sito selezionato"), self._del))
        left.addLayout(row)
        left_card.setMaximumWidth(320)
        _right_card, right = card(lay)
        self.form = ProfileForm(parent.backend.supports_password if parent.backend else True)
        right.addWidget(self.form, 1)
        bb = QHBoxLayout()
        bb.addStretch(1)
        bb.addWidget(push_button(_("Chiudi"), _("Chiudi senza connettersi"), self.reject))
        bb.addWidget(push_button(_("Salva"), _("Salva i siti"), self._save))
        bb.addWidget(push_button(_("Salva e connetti"), _("Salva e connettiti al sito selezionato"), self._connect,
                                 "plug", primary=True))
        right.addLayout(bb)
        self._cur = -1
        self._fill()
        if not self.profiles:
            self._new()

    def _fill(self) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for p in self.profiles:
            self.list.addItem(QListWidgetItem(ICONS.get("server"), p.name or p.host or _("(senza nome)")))
        self.list.blockSignals(False)
        if self.profiles:
            row = max(0, min(self._cur, len(self.profiles) - 1))
            self._cur = -1
            self.list.setCurrentRow(row)

    def _store_current(self) -> None:
        if 0 <= self._cur < len(self.profiles):
            self.profiles[self._cur] = self.form.dump()
            item = self.list.item(self._cur)
            if item:
                item.setText(self.profiles[self._cur].name or _("(senza nome)"))

    def _select(self, row: int) -> None:
        if row == self._cur:
            return
        self._store_current()
        self._cur = row
        if 0 <= row < len(self.profiles):
            self.form.load(self.profiles[row])

    def _new(self) -> None:
        self._store_current()
        self.profiles.append(Profile(name=_("Nuovo sito {n}", n=len(self.profiles) + 1)))
        self._cur = len(self.profiles) - 1
        self._fill()
        self.form.host.setFocus()

    def _dup(self) -> None:
        self._store_current()
        if 0 <= self._cur < len(self.profiles):
            p = Profile.from_dict(self.profiles[self._cur].to_dict())
            p.name += _(" (copia)")
            self.profiles.append(p)
            self._cur = len(self.profiles) - 1
            self._fill()

    def _del(self) -> None:
        if 0 <= self._cur < len(self.profiles):
            name = self.profiles[self._cur].name
            if QMessageBox.question(self, _("Elimina sito"), _("Eliminare il sito «{name}»?", name=name)) \
                    == QMessageBox.StandardButton.Yes:
                del self.profiles[self._cur]
                self._cur = max(0, self._cur - 1)
                self._fill()

    def _save(self) -> bool:
        self._store_current()
        names = [p.name for p in self.profiles]
        if len(set(names)) != len(names):
            QMessageBox.warning(self, _("Gestione siti"), _("Due siti hanno lo stesso nome: rinominane uno."))
            return False
        self.win.cfg.profiles = self.profiles
        self.win.save_config()
        self.win.reload_profiles()
        return True

    def _connect(self) -> None:
        if self._save() and 0 <= self._cur < len(self.profiles):
            self.chosen = self.profiles[self._cur]
            self.accept()


class BackendDialog(QDialog):
    def __init__(self, parent: MainWindow):
        super().__init__(parent)
        self.win = parent
        self.setWindowTitle(_("rsync locale"))
        self.resize(680, 420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        _c, cl = card(lay)
        cl.addWidget(title_label(_("rsync trovati su questo computer")))
        cl.addWidget(muted_label(_("Il primo dell'elenco è quello usato in automatico.")))
        self.found = QTextBrowser()
        a11y(self.found, _("rsync trovati"))
        cl.addWidget(self.found, 1)
        f = QFormLayout()
        self.kind = QComboBox()
        for k, t in (("", _("Automatico")), ("native", _("Nativo (Linux/macOS)")), ("cwrsync", "cwRsync (Windows)"),
                     ("msys2", "MSYS2 (Windows)"), ("wsl", "WSL (Windows)")):
            self.kind.addItem(t, k)
        self.kind.setCurrentIndex(max(0, self.kind.findData(parent.cfg.backend_kind)))
        self.rsync = QLineEdit(parent.cfg.custom_rsync)
        self.rsync.setPlaceholderText(_("vuoto = ricerca automatica"))
        self.ssh = QLineEdit(parent.cfg.custom_ssh)
        self.ssh.setPlaceholderText(_("vuoto = ssh dello stesso pacchetto di rsync"))
        form_row(f, _("&Preferenza"), self.kind, _("Preferenza di backend. Su Windows: cwRsync o MSYS2 usano il "
                                                   "loro ssh.exe, WSL usa ssh e chiavi della distro Linux"))
        form_row(f, _("&rsync personalizzato"), self.rsync,
                 _("Percorso di rsync da usare al posto di quello trovato (es. /opt/homebrew/bin/rsync)"))
        form_row(f, _("&ssh personalizzato"), self.ssh, _("Percorso del client ssh da usare"))
        self.rclone = QLineEdit(parent.cfg.rclone_path)
        self.rclone.setPlaceholderText(_("vuoto = rclone dal PATH"))
        form_row(f, _("r&clone"), self.rclone, _("Percorso di rclone, usato per FTP, SFTP, WebDAV, S3 e SMB non "
                                                 "montate"))
        cl.addLayout(f)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.found.setPlainText(_("Ricerca in corso…"))
        run_bg(core.detect_backends, self._show, self.found.setPlainText)

    def _show(self, backends: list[core.Backend]) -> None:
        if not backends:
            self.found.setPlainText(core.backend_help())
            return
        self.found.setPlainText("\n".join(f"[{b.kind}] {b.label}\n    {b.version_text}" for b in backends))


class AboutDialog(QDialog):
    def __init__(self, parent: MainWindow):
        super().__init__(parent)
        self.setWindowTitle(_("Informazioni su {app}", app=APP_NAME))
        self.resize(640, 500)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        _c, cl = card(lay)
        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(app_icon().pixmap(72, 72))
        icon.setAccessibleName(_("Icona del programma"))
        head.addWidget(icon)
        b = parent.backend
        info = QLabel(
            f"<h2>{APP_NAME} {__version__}</h2>"
            + _("Build {date}", date=__build_date__) + "<br>"
            + f"Python {sys.version.split()[0]}, Qt {__import__('PySide6').__version__}<br>"
            + f"rsync: {b.version_text if b else '-'} [{b.kind if b else '-'}]<br>"
            + _("Log: {path}", path=core.log_dir()))
        info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        head.addWidget(info, 1)
        cl.addLayout(head)
        text = QTextBrowser()
        doc = core.__doc__ or ""
        text.setPlainText(doc[doc.find("Changelog"):] if "Changelog" in doc else doc)
        a11y(text, _("Changelog"))
        cl.addWidget(text, 1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


# --------------------------------------------------------------------------- #
# Finestra principale                                                           #
# --------------------------------------------------------------------------- #
class MainWindow(QMainWindow):
    def __init__(self, cfg: AppConfig):
        super().__init__()
        self.cfg = cfg
        self.ctx: SshContext | None = None
        self.backend: core.Backend | None = None
        self.remote_home = ""
        self.maintenance_on = False
        self._space_warned: set[str] = set()
        self.network = ""            # lan | wan | "": tipo di rete del server collegato
        self._details_for = ""       # indirizzo a cui si riferiscono i campi dei dettagli
        self._sudo_refused = False   # l'utente ha detto di no a sudo per questa connessione
        self._plans: list[dest_mod.DestinationPlan] = []
        self._anims: list[QPropertyAnimation] = []
        self.colors = theme.apply(QApplication.instance(), cfg.theme)  # type: ignore[arg-type]
        ICONS.recolor(self.colors)
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.setWindowIcon(app_icon())
        self.resize(1360, 880)
        self._build_menu()
        top = self._build_topbar()
        self.remote_pane = RemotePane(self)
        self.local_pane = LocalPane(self, cfg.last_local_dir)
        self.queue = QueueManager(self)
        self.queue.logLine.connect(self.log)
        self.queue.finished.connect(self._queue_finished)
        self.queue.jobChanged.connect(lambda _i: self._update_global_progress())
        self.remote_pane.downloadRequested.connect(self.download)
        self.remote_pane.sizeRequested.connect(self.compute_size)
        self.local_pane.view.remoteDropped.connect(self.download)
        self.local_pane.form.remoteDropped.connect(self.download)

        panes = QSplitter(Qt.Orientation.Horizontal)
        panes.setChildrenCollapsible(False)
        panes.setHandleWidth(10)
        panes.addWidget(self.remote_pane)
        mid = QWidget()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(4, 0, 4, 0)
        ml.addStretch(1)
        self.btn_dl = push_button(_("Scarica"), _("Scarica gli elementi selezionati a sinistra nella cartella locale "
                                                  "aperta a destra (Ctrl+D)"),
                                  lambda: self.download(self.remote_pane.selected_paths(), ""), "arrow-right",
                                  primary=True)
        self.btn_dl.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # freccia dopo il testo: «Scarica ▶»
        ml.addWidget(self.btn_dl)
        ml.addStretch(1)
        panes.addWidget(mid)
        panes.addWidget(self.local_pane)
        panes.setStretchFactor(0, 1)
        panes.setStretchFactor(2, 1)
        panes.setSizes([4000, mid.sizeHint().width(), 4000])  # i due pannelli partono larghi uguali

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._build_queue_tab(), _("Coda trasferimenti"))
        self.tabs.addTab(self._build_options_tab(), _("Opzioni"))
        self.tabs.addTab(self._build_nc_tab(), "Nextcloud")
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(5000)
        a11y(self.log_view, _("Log"), _("Messaggi del programma e riepiloghi di rsync"))
        self.tabs.addTab(self.log_view, _("Log"))
        bottom, bl = card()
        bl.setContentsMargins(8, 4, 8, 8)
        bl.addWidget(self.tabs)

        vsplit = QSplitter(Qt.Orientation.Vertical)
        vsplit.setChildrenCollapsible(False)
        vsplit.setHandleWidth(10)
        vsplit.addWidget(panes)
        vsplit.addWidget(bottom)
        vsplit.setStretchFactor(0, 3)
        vsplit.setStretchFactor(1, 2)
        central = QWidget()
        cl = QVBoxLayout(central)
        cl.setContentsMargins(12, 8, 12, 6)
        cl.setSpacing(10)
        cl.addWidget(top)
        cl.addWidget(vsplit, 1)
        self.setCentralWidget(central)

        self.conn_label = QLabel("○ " + _("Non connesso"))
        self.conn_label.setAccessibleName(_("Stato della connessione"))
        self.global_label = QLabel("")
        self.global_bar = QProgressBar()
        self.global_bar.setMaximumWidth(220)
        self.global_bar.setMaximumHeight(12)
        self.global_bar.setTextVisible(False)  # la percentuale è nell'etichetta: sempre leggibile
        a11y(self.global_bar, _("Avanzamento complessivo della coda"))
        self.global_bar.hide()
        self.statusBar().addPermanentWidget(self.global_label)
        self.statusBar().addPermanentWidget(self.global_bar)
        self.statusBar().addPermanentWidget(self.conn_label)
        self._shortcuts()
        self._tab_order()
        self.reload_profiles()
        restored = self.queue.restore()
        if restored:
            sites = sorted({j.site for j in self.queue.model.jobs if j.site})
            self.log(_("Ritrovati {n} download non conclusi ({sites}): collegati e riprenderanno da dove erano.",
                       n=restored, sites=", ".join(sites)))
        QTimer.singleShot(0, self._init_backend)
        self.log(_("{app} {ver} avviato. Log dei trasferimenti in {path}", app=APP_NAME, ver=__version__,
                   path=core.log_dir()))

    # -- costruzione ------------------------------------------------------- #
    def _act(self, menu: QMenu, text: str, slot: Callable[[], Any], shortcut: str = "",
             icon_name: str = "") -> QAction:
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        if icon_name:
            ICONS.set(a, icon_name)
        a.triggered.connect(lambda _c=False: slot())
        menu.addAction(a)
        return a

    def _build_menu(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu(_("&File"))
        self._act(m, _("Gestione siti…"), self.open_site_manager, "Ctrl+S", "sites")
        m.addSeparator()
        self._act(m, _("Esci"), self.close, "Ctrl+Q")
        v = mb.addMenu(_("&Visualizza"))
        tm = v.addMenu(_("Tema"))
        group = QActionGroup(self)
        for key, label in theme.THEME_LABELS.items():
            a = QAction(_(label), self, checkable=True)
            a.setChecked(self.cfg.theme == key)
            a.triggered.connect(lambda _c=False, k=key: self.set_theme(k))
            group.addAction(a)
            tm.addAction(a)
        lm = v.addMenu(_("Lingua / Language"))
        lgroup = QActionGroup(self)
        for key, label in (("auto", _("Automatica (lingua del sistema)")), ("it", "Italiano"), ("en", "English")):
            a = QAction(label, self, checkable=True)
            a.setChecked(self.cfg.language == key)
            a.triggered.connect(lambda _c=False, k=key: self.set_language(k))
            lgroup.addAction(a)
            lm.addAction(a)
        anim = QAction(_("Animazioni"), self, checkable=True)
        anim.setChecked(self.cfg.animations)
        anim.setToolTip(_("Brevi dissolvenze quando cambia il contenuto dei pannelli"))
        anim.toggled.connect(self._toggle_anim)
        v.addAction(anim)
        t = mb.addMenu(_("&Strumenti"))
        self._act(t, _("rsync locale…"), self.open_backend_dialog)
        self._act(t, _("Apri cartella dei log"),
                  lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(core.log_dir()))), icon_name="log")
        h = mb.addMenu(_("&Aiuto"))
        self._act(h, _("Guida rapida"), self.show_help, "F1", "info")
        self._act(h, _("Informazioni…"), lambda: AboutDialog(self).exec())

    def _build_topbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("topbar")
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(12, 8, 12, 8)
        outer.setSpacing(8)
        lay = QHBoxLayout()
        lay.setSpacing(8)
        outer.addLayout(lay)
        # un solo campo: si scrive l'indirizzo oppure si sceglie un server già usato
        self.q_profile = QComboBox()
        self.q_profile.setEditable(True)
        self.q_profile.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.q_profile.setMinimumWidth(280)
        self.q_profile.activated.connect(self._profile_chosen)
        self.q_host = self.q_profile.lineEdit()
        self.q_host.setPlaceholderText(_("utente@server, oppure scegli dall'elenco un server già usato"))
        self.q_host.textEdited.connect(self._addr_edited)
        self.q_user = QLineEdit()
        self.q_user.setPlaceholderText(_("utente"))
        self.q_user.setMaximumWidth(160)
        self.q_port = QSpinBox()
        self.q_port.setRange(1, 65535)
        self.q_port.setValue(22)
        self.q_port.setMaximumWidth(100)
        self.q_key = QLineEdit()
        self.q_key.setPlaceholderText(_("chiave privata (opzionale)"))
        self.q_pass = QLineEdit()
        self.q_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.q_pass.setPlaceholderText(_("password (vuoto = chiave SSH)"))
        self.q_pass.setMinimumWidth(200)
        self.q_pass.setMaximumWidth(260)
        self.q_sudo = QCheckBox(_("Usa s&udo"))
        a11y(self.q_sudo, _("Usa sudo"), _("Legge i file con 'sudo -n rsync' (serve per i dati Nextcloud di www-data)"))
        self.btn_sites = tool_button("sites", _("Gestione siti"), _("Gestione siti (Ctrl+S)"), self.open_site_manager)
        self.btn_details = QPushButton(_("&Dettagli"))
        self.btn_details.setCheckable(True)
        self.btn_details.setMinimumHeight(36)
        ICONS.set(self.btn_details, "chevron-down")
        a11y(self.btn_details, _("Dettagli"), _("Mostra o nasconde utente, porta, chiave e sudo. Di solito non "
                                                "servono: bastano l'indirizzo e Invio."))
        self.btn_details.toggled.connect(self._toggle_details)
        self.btn_connect = push_button(_("Connetti"), _("Collegati al server (Invio nel campo dell'indirizzo)"),
                                       self.toggle_connection, "plug", primary=True)
        for e in (self.q_host, self.q_user, self.q_key, self.q_pass):
            e.returnPressed.connect(self.toggle_connection)
        lab = QLabel(_("Se&rver"))
        lab.setBuddy(self.q_profile)
        a11y(self.q_profile, _("Server"),
             _("Indirizzo del server: utente@server, utente@server:porta, oppure il comando ssh incollato. "
               "Nell'elenco trovi i server già usati e quelli di ~/.ssh/config. Invio per collegarti."))
        lay.addWidget(self.btn_sites)
        lay.addWidget(lab)
        lay.addWidget(self.q_profile, 1)
        plab = QLabel(_("Pass&word"))
        plab.setBuddy(self.q_pass)
        a11y(self.q_pass, _("Password"), _("Password SSH, per chi non usa le chiavi: resta solo in memoria e non "
                                           "viene mai salvata. Lasciala vuota se entri con una chiave; se serve e "
                                           "non l'hai scritta, il programma la chiede da solo."))
        lay.addWidget(plab)
        lay.addWidget(self.q_pass)
        lay.addWidget(self.btn_details)
        lay.addWidget(self.btn_connect)
        # dettagli: nascosti finché non servono
        self.details = QWidget()
        dl = QHBoxLayout(self.details)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(8)
        fields = (
            (_("U&tente"), self.q_user, _("Utente SSH. Vuoto = quello scritto nell'indirizzo o in ~/.ssh/config"), 1),
            (_("P&orta"), self.q_port, _("Porta SSH"), 0),
            (_("C&hiave"), self.q_key, _("Chiave privata SSH. Vuoto = chiavi predefinite o ssh-agent"), 2),
        )
        for label, w, desc, stretch in fields:
            flab = QLabel(label)
            flab.setBuddy(w)
            a11y(w, label.replace("&", ""), desc)
            dl.addWidget(flab)
            dl.addWidget(w, stretch)
        dl.addWidget(tool_button("folder-open", _("Scegli la chiave"), _("Scegli il file della chiave privata"),
                                 self._browse_key))
        dl.addWidget(self.q_sudo)
        self.details.hide()
        outer.addWidget(self.details)
        return bar

    def _toggle_details(self, on: bool) -> None:
        self.details.setVisible(on)
        ICONS.set(self.btn_details, "chevron-up" if on else "chevron-down")

    def _browse_key(self) -> None:
        fn, _filter = QFileDialog.getOpenFileName(self, _("Chiave privata SSH"), str(Path.home() / ".ssh"))
        if fn:
            self.q_key.setText(fn)

    def _build_queue_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 8, 4, 4)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        bar.addWidget(push_button(_("Avvia coda"), _("Avvia i trasferimenti in coda"), self.queue.start, "play"))
        for text, desc, fn, ic in (
            (_("Pausa"), _("Ferma i trasferimenti selezionati, o tutti se non ne hai selezionato nessuno: "
                           "riprendendo si continua dai file parziali"), self.queue.pause, "pause"),
            (_("Riprendi"), _("Riprende o ritenta i selezionati; senza selezione, tutti quelli in pausa o falliti"),
             self.queue.resume, "resume"),
            (_("Annulla"), _("Annulla i selezionati, o tutti se non ne hai selezionato nessuno (i file già "
                             "scaricati restano)"), self.queue.cancel, "cancel"),
        ):
            bar.addWidget(push_button(text, desc, lambda f=fn: f(self._target_jobs(f)), ic))
        bar.addWidget(push_button(_("Rimuovi conclusi"), _("Toglie dalla lista i trasferimenti completati o annullati"),
                                  lambda: self.queue.model.remove_where(lambda j: j.status in ("done", "cancelled")),
                                  "clear"))
        bar.addWidget(push_button(_("Apri cartella"), _("Apre la cartella in cui sono arrivati i file dell'elemento "
                                                        "selezionato (o dell'ultimo scaricato)"),
                                  self._open_job_folder, "folder-open"))
        bar.addWidget(push_button(_("Apri log"), _("Apre il log rsync dell'elemento selezionato (elenco completo dei "
                                                   "file copiati)"), self._open_job_log, "log"))
        bar.addStretch(1)
        self.auto_start = QCheckBox(_("Avvia subito"))
        self.auto_start.setChecked(self.cfg.auto_start)
        a11y(self.auto_start, _("Avvia subito"), _("Avvia la coda appena aggiungi un download"))
        self.auto_start.toggled.connect(lambda v: setattr(self.cfg, "auto_start", v))
        bar.addWidget(self.auto_start)
        lay.addLayout(bar)
        self.queue_view = QTableView()
        self.queue_view.setModel(self.queue.model)
        self.queue_view.setItemDelegateForColumn(3, ProgressDelegate(self.queue_view, lambda: self.colors))
        self.queue_view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.queue_view.setAlternatingRowColors(True)
        self.queue_view.setShowGrid(False)
        self.queue_view.verticalHeader().hide()
        self.queue_view.verticalHeader().setDefaultSectionSize(34)
        hh = self.queue_view.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hh.setStretchLastSection(True)
        for col, width in enumerate((220, 230, 100, 150, 105, 125, 240)):
            self.queue_view.setColumnWidth(col, width)
        for col in (0, 1):  # nome e destinazione si adattano: l'ultima colonna resta visibile anche a finestra stretta
            hh.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
        hh.setMinimumSectionSize(70)
        self.queue_view.activated.connect(lambda _i: self._open_job_log())
        a11y(self.queue_view, _("Coda trasferimenti"),
             _("Elenco dei download. Pausa, Riprendi e Annulla agiscono sulle righe selezionate, o su tutte se "
               "non ce n'è nessuna selezionata; Invio apre il log."))
        self.queue_empty = QLabel(_("La coda è vuota.\nSeleziona file o cartelle nel pannello remoto a sinistra e "
                                    "trascinali a destra, oppure premi Ctrl+D."))
        self.queue_empty.setObjectName("empty")
        self.queue_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.queue_stack = QStackedWidget()
        self.queue_stack.addWidget(self.queue_empty)
        self.queue_stack.addWidget(self.queue_view)
        self.queue.model.rowsInserted.connect(lambda *_a: self.queue_stack.setCurrentIndex(1))
        self.queue.model.rowsRemoved.connect(
            lambda *_a: self.queue_stack.setCurrentIndex(1 if self.queue.model.jobs else 0))
        lay.addWidget(self.queue_stack, 1)
        return w

    # opzioni che stanno sotto «Opzioni avanzate»: se una è stata cambiata, la sezione si apre da sola
    ADVANCED_OPTS = ("parallel", "split_dirs", "compress", "full_scan", "append_verify", "whole_file", "preallocate",
                     "resume_large", "resume_threshold_mb", "checksum", "preserve", "acls_xattrs", "retries",
                     "retry_wait", "timeout", "excludes", "extra_args")

    def _build_options_tab(self) -> QWidget:
        o = self.cfg.options
        inner = QWidget()
        page = QVBoxLayout(inner)
        page.setContentsMargins(4, 8, 4, 4)
        page.setSpacing(10)
        basic = QFormLayout()
        basic.setVerticalSpacing(8)
        page.addLayout(basic)
        adv = QWidget()
        grid = QGridLayout(adv)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(28)
        col1, col2 = QFormLayout(), QFormLayout()
        for f in (col1, col2, basic):
            f.setVerticalSpacing(8)
            f.setHorizontalSpacing(12)
        grid.addLayout(col1, 0, 0)
        grid.addLayout(col2, 0, 1)

        def check(text: str, attr: str, desc: str, form: QFormLayout) -> QCheckBox:
            cb = QCheckBox(text)
            cb.setChecked(bool(getattr(o, attr)))
            a11y(cb, text.replace("&", ""), desc)
            cb.toggled.connect(lambda v: self._set_opt(attr, v))
            form.addRow(cb)
            return cb

        def spin(label: str, attr: str, lo: int, hi: int, desc: str, form: QFormLayout,
                 suffix: str = "") -> QSpinBox:
            sb = QSpinBox()
            sb.setRange(lo, hi)
            sb.setValue(int(getattr(o, attr)))
            sb.setSuffix(suffix)
            sb.setMaximumWidth(150)
            sb.valueChanged.connect(lambda v: self._set_opt(attr, v))
            form_row(form, label, sb, desc)
            return sb

        # -- l'essenziale ------------------------------------------------------ #
        self.opt_auto = check(_("Scegli da solo &compressione e trasferimenti simultanei (consigliato)"), "auto_tune",
                              _("Il programma guarda se il server è in rete locale o oltre Internet/VPN e regola "
                                "da solo compressione e numero di trasferimenti simultanei. Togli la spunta per "
                                "deciderli a mano nelle opzioni avanzate."), basic)
        self.auto_note = muted_label(_("Dopo la connessione qui leggi cosa è stato scelto."))
        basic.addRow(self.auto_note)
        bw = QLineEdit(o.bwlimit)
        bw.setPlaceholderText(_("nessun limite"))
        bw.setMaximumWidth(220)
        bw.editingFinished.connect(lambda: self._set_bw(bw))
        form_row(basic, _("&Limite di banda"), bw,
                 _("Limite di banda per ogni rsync: numero in KiB/s o con suffisso K/M/G (es. 20M). Utile per non "
                   "saturare la rete o il disco della VM in produzione"))
        check(_("&Verifica a checksum al termine"), "verify_after",
              _("Dopo la copia rilegge tutto su entrambi i lati e segnala i file diversi (sola lettura)"), basic)
        check(_("P&rova (non scrive nulla)"), "dry_run", _("--dry-run: mostra cosa verrebbe copiato"), basic)
        defaults = TransferOptions()
        changed = any(getattr(o, k) != getattr(defaults, k) for k in self.ADVANCED_OPTS)
        self.btn_advanced = QPushButton(_("Opzioni &avanzate"))
        self.btn_advanced.setCheckable(True)
        self.btn_advanced.setMinimumHeight(36)
        ICONS.set(self.btn_advanced, "chevron-down")
        a11y(self.btn_advanced, _("Opzioni avanzate"),
             _("Mostra o nasconde le opzioni tecniche di rsync. I valori predefiniti vanno bene quasi sempre."))

        def toggle_advanced(on: bool) -> None:
            adv.setVisible(on)
            ICONS.set(self.btn_advanced, "chevron-up" if on else "chevron-down")

        self.btn_advanced.toggled.connect(toggle_advanced)
        row = QHBoxLayout()
        row.addWidget(self.btn_advanced)
        row.addStretch(1)
        page.addLayout(row)
        page.addWidget(adv)
        page.addStretch(1)

        # -- avanzate ---------------------------------------------------------- #
        self.opt_parallel = spin(
            _("&Trasferimenti simultanei"), "parallel", 1, 16,
            _("Quanti rsync insieme. Su LAN veloce 3-4 sfruttano più core per la cifratura SSH. Con una sola "
              "cartella grande attiva anche «Dividi le cartelle»."), col1)
        check(_("&Dividi le cartelle in sottocartelle parallele"), "split_dirs",
              _("Ogni sottocartella diventa un trasferimento a sé (più grandi prima), così i rsync simultanei "
                "lavorano davvero in parallelo"), col1)
        self.opt_compress = check(
            _("&Compressione (zstd/lz4 se disponibili)"), "compress",
            _("Utile solo su linee lente (VPN, Internet). In LAN rallenta; foto e video non si comprimono"), col1)
        check(_("Scansione completa prima di copiare (% &precisa)"), "full_scan",
              _("--no-inc-recursive: la percentuale è precisa ma l'avvio è più lento con milioni di file"), col1)
        check(_("Ripresa &accodando ai file parziali"), "append_verify",
              _("--append-verify: per file enormi (VM, video) riprende in coda e verifica alla fine"), col1)
        check(_("Copia senza delta (LAN &veloce)"), "whole_file",
              _("--whole-file: non calcola le differenze, conviene in LAN gigabit o più veloce"), col1)
        check(_("Pre-alloca lo spazio dei file"), "preallocate",
              _("--preallocate: meno frammentazione sul disco locale"), col1)
        check(_("Ripresa dei file grandi anche con rclone"), "resume_large",
              _("FTP/FTPS, SFTP con shell, WebDAV (Nextcloud, TUS, SabreDAV, Apache) e S3: un file grande "
                "interrotto riparte dal punto raggiunto invece che da capo"), col1)
        spin(_("Soglia dei file grandi"), "resume_threshold_mb", 1, 102400,
             _("Da questa dimensione un file usa la ripresa; i più piccoli li copia rclone"), col1, " MiB")
        check(_("Decidi cosa copiare con c&hecksum"), "checksum",
              _("--checksum: confronta il contenuto invece di data+dimensione. Molto più lento"), col2)
        check(_("Conserva permessi e proprietari (-a)"), "preserve",
              _("Di solito non serve per un recupero: i file diventano tuoi con permessi standard"), col2)
        check(_("Conserva ACL e attributi estesi"), "acls_xattrs",
              _("-A -X: solo tra filesystem Linux che li supportano"), col2)
        spin(_("Tentati&vi in caso di errore"), "retries", 0, 100,
             _("Quante volte riprovare dopo rete caduta, timeout o SSH interrotto"), col2)
        spin(_("Attesa iniziale tra i tentativi"), "retry_wait", 1, 600,
             _("Raddoppia a ogni tentativo, fino a 5 minuti"), col2, " s")
        spin(_("Timeout di I/&O"), "timeout", 0, 3600,
             _("--timeout: dopo quanti secondi senza dati la connessione si considera persa (0 = mai)"), col2, " s")
        ex = QPlainTextEdit("\n".join(o.excludes))
        ex.setMaximumHeight(80)
        ex.setPlaceholderText(_("un pattern per riga, es. *.tmp"))
        ex.setTabChangesFocus(True)
        ex.textChanged.connect(lambda: self._set_opt("excludes", [x for x in ex.toPlainText().splitlines()
                                                                   if x.strip()]))
        lab = QLabel(_("&Esclusioni personalizzate"))
        lab.setBuddy(ex)
        a11y(ex, _("Esclusioni personalizzate"), _("Pattern da escludere (sintassi --exclude di rsync), uno per riga"))
        grid.addWidget(lab, 1, 0)
        grid.addWidget(ex, 2, 0)
        extra = QLineEdit(o.extra_args)
        extra.setPlaceholderText(_("opzioni rsync aggiuntive (esperti)"))
        extra.editingFinished.connect(lambda: self._set_opt("extra_args", extra.text()))
        lab2 = QLabel(_("Opzioni a&ggiuntive"))
        lab2.setBuddy(extra)
        a11y(extra, _("Opzioni aggiuntive"), _("Aggiunte in fondo al comando rsync, es. --max-size=10G"))
        grid.addWidget(lab2, 1, 1)
        grid.addWidget(extra, 2, 1, Qt.AlignmentFlag.AlignTop)
        adv.setVisible(changed)
        self.btn_advanced.setChecked(changed)
        self.opt_auto.toggled.connect(lambda _v: self._update_auto_note())
        self._update_auto_note()
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(inner)
        sa.setFrameShape(QFrame.Shape.NoFrame)
        return sa

    def _update_auto_note(self) -> None:
        """Dice cosa ha scelto la regolazione automatica e blocca i due controlli che governa."""
        auto = self.cfg.options.auto_tune
        for w in (self.opt_parallel, self.opt_compress):
            w.setEnabled(not auto)
        if not auto:
            self.auto_note.setText(_("Compressione e trasferimenti simultanei si decidono nelle opzioni avanzate."))
        elif self.ctx:
            self.auto_note.setText(core.describe_auto(self.network))
        else:
            self.auto_note.setText(_("Dopo la connessione qui leggi cosa è stato scelto."))

    def effective_options(self) -> TransferOptions:
        """Le opzioni davvero usate per i trasferimenti (con la regolazione automatica applicata)."""
        return core.effective_options(self.cfg.options, self.network)

    def _build_nc_tab(self) -> QWidget:
        o = self.cfg.options
        w = QWidget()
        lay = QGridLayout(w)
        lay.setContentsMargins(4, 8, 4, 4)
        lay.setHorizontalSpacing(16)
        left = QVBoxLayout()
        row = QHBoxLayout()
        self.nc_dir = QLineEdit()
        self.nc_dir.setPlaceholderText(_("data directory (vuoto = rileva da config.php)"))
        lab = QLabel(_("&Data directory"))
        lab.setBuddy(self.nc_dir)
        a11y(self.nc_dir, _("Data directory"), _("Data directory di Nextcloud. Vuoto: la cerco leggendo "
                                                 "config/config.php nei percorsi più comuni"))
        row.addWidget(lab)
        row.addWidget(self.nc_dir, 1)
        row.addWidget(push_button(_("Rileva"), _("Trova data directory e utenti, e controlla se è attiva la "
                                                 "cifratura lato server"), self.nc_detect, "cloud", primary=True))
        left.addLayout(row)
        self.nc_users = QListWidget()
        a11y(self.nc_users, _("Utenti Nextcloud"), _("Spunta gli utenti da scaricare (barra spaziatrice)"))
        left.addWidget(self.nc_users, 1)
        self.nc_notes = muted_label(_("Collegati e premi «Rileva»."))
        self.nc_notes.setTextFormat(Qt.TextFormat.RichText)
        left.addWidget(self.nc_notes)
        lay.addLayout(left, 0, 0)
        right = QVBoxLayout()
        self.nc_preset = QCheckBox(_("Escludi anteprime, cache e upload incompleti"))
        self.nc_preset.setChecked(o.nc_preset)
        a11y(self.nc_preset, self.nc_preset.text(), _("Salta appdata_*, <utente>/cache, <utente>/uploads e i file "
                                                      "*.part: sono rigenerabili o temporanei e spesso pesano "
                                                      "decine di GB"))
        self.nc_preset.toggled.connect(lambda v: self._set_opt("nc_preset", v))
        self.nc_versions = QCheckBox(_("Includi le versioni precedenti (files_versions)"))
        self.nc_versions.setChecked(not o.nc_skip_versions)
        self.nc_versions.toggled.connect(lambda v: self._set_opt("nc_skip_versions", not v))
        self.nc_trash = QCheckBox(_("Includi il cestino (files_trashbin)"))
        self.nc_trash.setChecked(not o.nc_skip_trash)
        self.nc_trash.toggled.connect(lambda v: self._set_opt("nc_skip_trash", not v))
        self.nc_group = QCheckBox(_("Includi le Group folders"))
        self.nc_group.setChecked(True)
        for cb in (self.nc_preset, self.nc_versions, self.nc_trash, self.nc_group):
            cb.setAccessibleName(cb.text())
            right.addWidget(cb)
        right.addWidget(push_button(_("Scarica gli utenti spuntati"),
                                    _("Scarica gli utenti spuntati in <cartella locale>/nextcloud-<host>/<utente>"),
                                    self.nc_download_users, "download", primary=True))
        right.addSpacing(8)
        _mc, ml = card(right)
        ml.addWidget(QLabel(_("<b>Modalità manutenzione</b> (blocca gli utenti: copia coerente)")))
        self.nc_occ = QLineEdit()
        self.nc_occ.setPlaceholderText("sudo -n -u www-data php /var/www/nextcloud/occ")
        a11y(self.nc_occ, _("Comando occ"), _("Comando occ sulla VM. Docker: docker exec -u www-data nextcloud php "
                                              "occ ; Snap: sudo -n nextcloud.occ"))
        self.nc_occ.editingFinished.connect(self._nc_occ_changed)
        ml.addWidget(self.nc_occ)
        mrow = QHBoxLayout()
        mrow.addWidget(push_button(_("Attiva"), _("occ maintenance:mode --on"),
                                   lambda: self.nc_set_maintenance(True), "shield"))
        mrow.addWidget(push_button(_("Disattiva"), _("occ maintenance:mode --off"),
                                   lambda: self.nc_set_maintenance(False), "power"))
        ml.addLayout(mrow)
        self.nc_auto_maint = QCheckBox(_("Attivala all'avvio della coda e disattivala alla fine"))
        self.nc_auto_maint.setChecked(self.cfg.nc_maintenance_during_queue)
        self.nc_auto_maint.setAccessibleName(self.nc_auto_maint.text())
        self.nc_auto_maint.toggled.connect(lambda v: setattr(self.cfg, "nc_maintenance_during_queue", v))
        ml.addWidget(self.nc_auto_maint)
        right.addStretch(1)
        lay.addLayout(right, 0, 1)
        lay.setColumnStretch(0, 3)
        lay.setColumnStretch(1, 2)
        return w

    def _shortcuts(self) -> None:
        def sc(seq: QKeySequence | str, fn: Callable[[], Any], widget: QWidget | None = None) -> None:
            a = QAction(widget or self)
            a.setShortcut(QKeySequence(seq))
            a.setShortcutContext(Qt.ShortcutContext.WidgetShortcut if widget else Qt.ShortcutContext.WindowShortcut)
            a.triggered.connect(lambda _c=False: fn())
            (widget or self).addAction(a)

        sc("Ctrl+D", lambda: self.download(self.remote_pane.selected_paths(), ""))
        sc("F5", self.remote_pane.refresh)
        sc("Ctrl+L", lambda: (self.remote_pane.path.setFocus(), self.remote_pane.path.selectAll()))
        sc(QKeySequence(Qt.Key.Key_Backspace), self.remote_pane.go_up, self.remote_pane.view)
        sc(QKeySequence(Qt.Key.Key_Backspace), self.local_pane.go_up, self.local_pane.view)
        sc("Alt+1", self.remote_pane.view.setFocus)
        sc("Alt+2", self.local_pane.view.setFocus)
        sc("Alt+3", self.queue_view.setFocus)

    def _tab_order(self) -> None:
        order = [self.btn_sites, self.q_profile, self.q_pass, self.btn_details, self.btn_connect, self.q_user,
                 self.q_port, self.q_key, self.q_sudo, self.remote_pane.btn_up, self.remote_pane.btn_home,
                 self.remote_pane.btn_refresh, self.remote_pane.path, self.remote_pane.btn_nc,
                 self.remote_pane.view, self.btn_dl, self.local_pane.btn_up, self.local_pane.path,
                 self.local_pane.view, self.tabs]
        for a, b in zip(order, order[1:]):
            QWidget.setTabOrder(a, b)

    # -- utilità ----------------------------------------------------------- #
    def log(self, text: str) -> None:
        self.log_view.appendPlainText(f"{time.strftime('%H:%M:%S')}  {text}")

    def error(self, title: str, msg: str) -> None:
        sep = "\n\n" + _("Dettagli:")
        self.log(_("ERRORE - {title}: {msg}", title=title, msg=msg.splitlines()[0] if msg else ""))
        box = QMessageBox(QMessageBox.Icon.Warning, title, msg.split(sep)[0], parent=self)
        if sep in msg:
            box.setDetailedText(msg.split(sep, 1)[1].strip())
        box.exec()

    def status(self, text: str, ms: int = 6000) -> None:
        self.statusBar().showMessage(text, ms)
        announce(self.statusBar(), text)

    def fade(self, widget: QWidget) -> None:
        if not self.cfg.animations:
            return
        eff = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(eff)
        an = QPropertyAnimation(eff, b"opacity", self)
        an.setDuration(180)
        an.setStartValue(0.35)
        an.setEndValue(1.0)
        an.setEasingCurve(QEasingCurve.Type.OutCubic)

        def cleanup() -> None:
            widget.setGraphicsEffect(None)
            if an in self._anims:
                self._anims.remove(an)

        an.finished.connect(cleanup)
        self._anims.append(an)
        an.start()

    def save_config(self) -> None:
        try:
            self.cfg.save()
        except OSError as exc:
            self.log(_("Impossibile salvare la configurazione: {err}", err=exc))

    def _set_opt(self, attr: str, value: Any) -> None:
        setattr(self.cfg.options, attr, value)
        self.save_config()

    def _set_bw(self, edit: QLineEdit) -> None:
        try:
            self._set_opt("bwlimit", core.check_bwlimit(edit.text()))
        except RsyncDlError as exc:
            self.error(_("Limite di banda"), str(exc))
            edit.setText(self.cfg.options.bwlimit)

    def set_theme(self, key: str) -> None:
        self.cfg.theme = key
        self.colors = theme.apply(QApplication.instance(), key)  # type: ignore[arg-type]
        ICONS.recolor(self.colors)
        self.remote_pane.recolor()
        self.local_pane.recolor()
        self.save_config()

    def set_language(self, key: str) -> None:
        self.cfg.language = key
        self.save_config()
        if self.queue.busy():
            QMessageBox.information(self, APP_NAME, _("La lingua cambierà al prossimo avvio."))
            return
        ans = QMessageBox.question(self, APP_NAME, _("La lingua cambierà al prossimo avvio. Riavviare ora?"))
        if ans == QMessageBox.StandardButton.Yes:
            self.restart()

    def restart(self) -> None:
        if getattr(sys, "frozen", False):
            prog, args = sys.executable, ["--restarted"]
        else:
            prog, args = sys.executable, ["-m", "rsyncdl.gui", "--restarted"]
        self.close()
        if self.isVisible():  # chiusura annullata dall'utente
            return
        QProcess.startDetached(prog, args)
        QApplication.quit()

    def _toggle_anim(self, on: bool) -> None:
        self.cfg.animations = on
        self.save_config()

    def reload_profiles(self, load: bool = True) -> None:
        cur = self.q_host.text().strip() or self.cfg.last_profile
        self.q_profile.blockSignals(True)
        self.q_profile.clear()
        known = set()
        for p in self.cfg.profiles:
            self.q_profile.addItem(ICONS.get("server"), p.name)
            known |= {p.name, p.host}
        for alias in core.ssh_config_hosts():
            if alias not in known:
                self.q_profile.addItem(ICONS.get("link", "muted"), alias)
                self.q_profile.setItemData(self.q_profile.count() - 1, _("Da ~/.ssh/config"),
                                           Qt.ItemDataRole.ToolTipRole)
        self.q_profile.setCurrentIndex(-1)
        self.q_profile.setEditText(cur)
        self.q_profile.blockSignals(False)
        p = self.cfg.find_profile(cur)
        if p and load:
            self._load_profile(p)

    def _profile_chosen(self, idx: int) -> None:
        if idx < 0:
            return
        name = self.q_profile.itemText(idx)
        p = self.cfg.find_profile(name)
        if p:
            self._load_profile(p)
        elif self._details_for != name:
            self._reset_details()
            self._details_for = name

    def _load_profile(self, p: Profile) -> None:
        self.q_user.setText(p.user)
        self.q_port.setValue(int(p.port or 22))
        self.q_key.setText(p.identity)
        self.q_sudo.setChecked(p.use_sudo)
        self.q_pass.clear()
        self.nc_dir.setText(p.nc_datadir)
        self.nc_occ.setText(p.nc_occ)
        self._details_for = p.name

    def _reset_details(self) -> None:
        """Toglie dai dettagli ciò che apparteneva a un altro server."""
        self.q_user.clear()
        self.q_port.setValue(22)
        self.q_key.clear()
        self.q_pass.clear()
        self.q_sudo.setChecked(False)
        self.nc_dir.clear()
        self.nc_occ.clear()
        self.nc_users.clear()

    def _addr_edited(self, text: str) -> None:
        if self._details_for and text.strip() != self._details_for:
            self._details_for = ""
            self._reset_details()

    def _current_profile(self) -> Profile:
        text = self.q_host.text().strip()
        base = self.cfg.find_profile(text)
        start = ""
        if not base:
            a = core.parse_address(text)
            if a.user:
                self.q_user.setText(a.user)
            if a.port:
                self.q_port.setValue(a.port)
            if a.identity:
                self.q_key.setText(a.identity)
            start = a.path
            # lo stesso server scritto in un altro modo (es. il comando ssh incollato) è già noto?
            base = self.cfg.find_profile(core.address_label(self.q_user.text(), a.host, self.q_port.value()))
            host = a.host
        if base and self._details_for != base.name:
            self._load_profile(base)
        p = Profile.from_dict(base.to_dict()) if base else Profile(host=host)
        p.user = self.q_user.text().strip()
        p.port = self.q_port.value()
        p.identity = self.q_key.text().strip()
        p.use_sudo = self.q_sudo.isChecked()
        p.password = self.q_pass.text()
        if start:
            p.remote_start = start
        if self.nc_dir.text().strip():
            p.nc_datadir = self.nc_dir.text().strip()
        if self.nc_occ.text().strip():
            p.nc_occ = self.nc_occ.text().strip()
        p.name = p.name or core.address_label(p.user, p.host, p.port)
        return p

    def _selected_jobs(self) -> list[TransferJob]:
        rows = sorted({i.row() for i in self.queue_view.selectionModel().selectedRows()})
        return [self.queue.model.jobs[r] for r in rows if r < len(self.queue.model.jobs)]

    def _target_jobs(self, action: Callable[..., Any] | None = None) -> list[TransferJob]:
        """I lavori su cui agisce un pulsante della coda: i selezionati, altrimenti tutti."""
        jobs = self._selected_jobs()
        if jobs:
            return jobs
        jobs = list(self.queue.model.jobs)
        if action == self.queue.resume:  # senza selezione non si fa ripartire ciò che è stato annullato
            jobs = [j for j in jobs if j.status in ("paused", "failed")]
        return jobs

    def _open_job_folder(self) -> None:
        jobs = self._selected_jobs() or list(reversed(self.queue.model.jobs))
        for j in jobs:
            if j.engine == "rsync" and os.path.isdir(j.dest_dir):
                QDesktopServices.openUrl(QUrl.fromLocalFile(j.dest_dir))
                return
        self.status(_("Nessuna cartella locale da aprire per questo elemento."))

    def _open_job_log(self) -> None:
        jobs = self._selected_jobs()
        if jobs and jobs[0].result and jobs[0].result.log_path and os.path.exists(jobs[0].result.log_path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(jobs[0].result.log_path))
        else:
            self.status(_("Nessun log per l'elemento selezionato (non ancora avviato?)"))

    def _update_global_progress(self) -> None:
        jobs = [j for j in self.queue.model.jobs if j.status != "cancelled"]
        if not any(j.status in ("running", "retrying", "queued") for j in jobs):
            self.global_bar.hide()
            self.global_label.setText("")
            return
        weights = [(j.size_hint or 1) for j in jobs]
        done = sum(w * (100 if j.status in ("done", "warning") else j.progress.percent) for w, j in zip(weights, jobs))
        pct = int(done / max(1, sum(weights)))
        self.global_bar.setValue(pct)
        self.global_label.setText(_("Coda: {pct}%", pct=pct))
        self.global_bar.show()

    # -- backend e connessione --------------------------------------------- #
    def _init_backend(self) -> None:
        def found(b: core.Backend) -> None:
            self.backend = b
            self.log(_("rsync locale: {ver} [{kind}] {label}", ver=b.version_text, kind=b.kind, label=b.label))
            self.q_pass.setEnabled(b.supports_password)
            self.q_pass.setPlaceholderText(_("password (vuoto = chiave SSH)") if b.supports_password
                                           else _("solo chiavi SSH"))

        def missing(msg: str) -> None:
            self.backend = None
            self.error(_("rsync non disponibile"), msg)

        run_bg(lambda: core.pick_backend(self.cfg), found, missing)

    def open_backend_dialog(self) -> None:
        d = BackendDialog(self)
        if d.exec() == QDialog.DialogCode.Accepted:
            self.cfg.backend_kind = d.kind.currentData() or ""
            self.cfg.custom_rsync = d.rsync.text().strip()
            self.cfg.custom_ssh = d.ssh.text().strip()
            self.cfg.rclone_path = d.rclone.text().strip()
            self.save_config()
            self._init_backend()

    def open_site_manager(self) -> None:
        d = SiteManager(self)
        if d.exec() == QDialog.DialogCode.Accepted and d.chosen:
            idx = self.q_profile.findText(d.chosen.name)
            if idx >= 0:
                self.q_profile.setCurrentIndex(idx)
                self._profile_chosen(idx)
            if self.ctx:
                self.disconnect_vm()
            self.connect_vm()

    def toggle_connection(self) -> None:
        if self.ctx:
            self.disconnect_vm()
        else:
            self.connect_vm()

    def _set_connect_button(self, connected: bool) -> None:
        self.btn_connect.setText(_("Disconnetti") if connected else _("Connetti"))
        self.btn_connect.setAccessibleName(self.btn_connect.text())
        ICONS.set(self.btn_connect, "power" if connected else "plug", "accent_text")

    def ask_password(self, prompt: str) -> str | None:
        """Chiede la password SSH; None se l'utente rinuncia."""
        text, ok = QInputDialog.getText(self, _("Password"), prompt, QLineEdit.EchoMode.Password)
        return text if ok and text else None

    def confirm(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.StandardButton.Yes

    def connect_vm(self) -> None:
        if self.backend is None:
            self.error(_("rsync non disponibile"), core.backend_help())
            return
        try:
            prof = self._current_profile()
            prof.validate()
            ctx = SshContext(prof, self.backend)
        except RsyncDlError as exc:
            self.error(_("Connessione"), str(exc))
            return
        self._details_for = self.q_host.text().strip()
        self._sudo_refused = False
        self.btn_connect.setEnabled(False)
        self.btn_connect.setText(_("Connessione…"))
        self.conn_label.setText("… " + prof.host)
        self.remote_pane.busy.show()

        def reset() -> None:
            ctx.close()
            self.btn_connect.setEnabled(True)
            self._set_connect_button(False)
            self.conn_label.setText("○ " + _("Non connesso"))
            self.remote_pane.busy.hide()

        def work() -> core.ConnectionInfo | core.AuthError:
            try:
                return core.test_connection(ctx)
            except core.AuthError as exc:
                return exc  # chiave o password rifiutate: si può chiedere la password e riprovare

        def ok(info: core.ConnectionInfo | core.AuthError) -> None:
            if isinstance(info, core.AuthError):
                reset()
                if self.backend and self.backend.supports_password:
                    prompt = _("Il server non ha accettato la chiave SSH.") if not prof.password \
                        else _("Password non accettata.")
                    pw = self.ask_password(prompt + " " + _("Password di {user}:", user=prof.userhost))
                    if pw:
                        self.q_pass.setText(pw)
                        self.connect_vm()
                        return
                self.error(_("Connessione non riuscita"), str(info))
                return
            self.ctx = ctx
            self.network = info.network
            self.remote_home = info.home or "/"
            self.btn_connect.setEnabled(True)
            self._set_connect_button(True)
            self.log(_("Connesso a {host}. rsync remoto: {ver}", host=prof.userhost, ver=info.remote_rsync))
            self.status(_("Connesso a {host}", host=prof.userhost))
            if self.cfg.options.auto_tune:
                self.log(core.describe_auto(self.network))
            self._update_auto_note()
            if self.cfg.remember_sites and not self.cfg.find_profile(prof.name):
                self.cfg.profiles.append(Profile.from_dict(prof.to_dict()))  # mai la password
                self.log(_("Server ricordato come «{name}»: la prossima volta lo trovi nell'elenco.",
                           name=prof.name))
            if self.cfg.find_profile(prof.name):
                self.cfg.last_profile = prof.name
                self.q_host.setText(prof.name)
                self._details_for = prof.name
                self.reload_profiles(load=False)
            else:
                self.cfg.last_profile = ""
            self.save_config()
            for w in (self.q_profile, self.q_user, self.q_port, self.q_key, self.q_pass, self.q_sudo):
                w.setEnabled(False)
            self._show_connected()
            self.remote_pane.navigate(prof.remote_start or prof.nc_datadir or self.remote_home)
            self.remote_pane.view.setFocus()
            self._nc_autodetect()
            self._offer_resume()

        def fail(msg: str) -> None:
            reset()
            self.error(_("Connessione non riuscita"), msg)

        run_bg(work, ok, fail)

    def _offer_resume(self) -> None:
        """Dopo la connessione: se ci sono download di questo server rimasti a metà, propone di riprenderli."""
        ctx = self.ctx
        if not ctx:
            return
        pending = [j for j in self.queue.model.jobs if j.status == "paused" and j.site == ctx.profile.name]
        if not pending:
            return
        self.tabs.setCurrentIndex(0)
        if self.confirm(_("Download da riprendere"), _(
                "Ci sono {n} download di questo server rimasti a metà. Li riprendo? I file già arrivati non "
                "vengono riscaricati.", n=len(pending))):
            self.queue.resume(pending)
        else:
            self.status(_("Restano in pausa nella coda: per riprenderli premi Riprendi."))

    def _show_connected(self) -> None:
        if not self.ctx:
            return
        prof = self.ctx.profile
        label = prof.userhost + (" (sudo)" if prof.use_sudo else "")
        self.conn_label.setText("● " + label)
        self.remote_pane.set_connected(True, label)

    # -- sudo proposto quando serve ------------------------------------------ #
    def offer_sudo(self, msg: str, retry: Callable[[], Any]) -> None:
        """Una cartella non è leggibile: se sul server sudo funziona, propone di usarlo e riprova."""
        ctx = self.ctx
        title = _("Impossibile aprire la cartella remota")
        if not ctx or ctx.profile.use_sudo or self._sudo_refused:
            self.error(title, msg)
            return
        self.status(_("Cartella protetta: controllo se sul server si può usare sudo…"), 0)

        def done(ok: bool) -> None:
            if self.ctx is not ctx:
                return
            self.statusBar().clearMessage()
            if not ok:
                self.error(title, msg.split("\n\n" + _("Dettagli:"))[0] + "\n\n" + _(
                    "Ho provato anche con sudo, ma sul server «sudo -n rsync» chiede la password. Per "
                    "permetterlo, sul server esegui «sudo visudo -f /etc/sudoers.d/rsyncdl» e aggiungi la riga:\n"
                    "{user} ALL=(root) NOPASSWD: /usr/bin/rsync", user=ctx.profile.user or _("tuoutente")))
                return
            if not self.confirm(_("Cartella protetta"), _(
                    "Questa cartella si può leggere solo come amministratore, e su questo server sudo funziona "
                    "senza password.\n\nVuoi che il programma legga i file con sudo? La scelta viene ricordata "
                    "per questo server; il programma non modifica e non cancella mai nulla sul server.")):
                self._sudo_refused = True
                self.status(_("Va bene: niente sudo per questa connessione."))
                return
            self.enable_sudo()
            retry()
            if not ctx.profile.nc_datadir:
                self._nc_autodetect()  # con sudo si può finalmente leggere config.php

        run_bg(lambda: core.sudo_available(ctx), done, lambda m: self.error(title, msg))

    def enable_sudo(self) -> None:
        ctx = self.ctx
        if not ctx:
            return
        ctx.profile.use_sudo = True
        self.q_sudo.setChecked(True)
        saved = self.cfg.find_profile(ctx.profile.name)
        if saved:
            saved.use_sudo = True
            self.save_config()
        label = ctx.profile.userhost + " (sudo)"
        self.conn_label.setText("● " + label)
        self.remote_pane.badge.setText(label)
        self.log(_("Da ora i file di questo server si leggono con sudo."))
        self.status(_("Da ora i file di questo server si leggono con sudo."))

    def disconnect_vm(self) -> None:
        if self.queue.busy():
            if QMessageBox.question(self, _("Disconnetti"), _("Ci sono trasferimenti in corso: metterli in pausa e "
                                                              "disconnettersi?")) != QMessageBox.StandardButton.Yes:
                return
            self.queue.stop_all()
        self._maintenance_off_sync()
        if self.ctx:
            ctx = self.ctx
            self.ctx = None
            threading.Thread(target=ctx.close, daemon=True).start()
        self.remote_pane.set_connected(False)
        self._set_connect_button(False)
        self.conn_label.setText("○ " + _("Non connesso"))
        self.network = ""
        self._update_auto_note()
        for w in (self.q_profile, self.q_user, self.q_port, self.q_key, self.q_sudo):
            w.setEnabled(True)
        self.q_pass.setEnabled(bool(self.backend and self.backend.supports_password))
        self.log(_("Disconnesso."))
        self.status(_("Disconnesso."))

    # -- download ---------------------------------------------------------- #
    def download(self, paths: list[str], dest: str) -> None:
        ctx = self.ctx
        if not ctx:
            self.error(_("Download"), _("Collegati prima alla VM."))
            return
        if not paths:
            self.status(_("Seleziona prima file o cartelle nel pannello remoto."))
            return
        known = dict(self.remote_pane.entries)
        items = [(p, known[p].is_dir if p in known else True, known[p].size if p in known else None) for p in paths]
        self.tabs.setCurrentIndex(0)
        kind = self.local_pane.dest_kind()
        if kind == "local" or dest:
            self._download_local(items, dest or self.local_pane.cwd())
        else:
            self._download_to_destination(items, self.local_pane.form.dump())
        self.status(_("1 elemento aggiunto alla coda") if len(paths) == 1
                    else _("{n} elementi aggiunti alla coda", n=len(paths)))

    def _download_local(self, items: list[tuple[str, bool, int | None]], dest: str) -> None:
        ctx = self.ctx
        assert ctx is not None
        opts = self.effective_options()
        dest = os.path.normpath(dest)  # su Windows niente barre miste (C:/a\\b) nei messaggi e nella coda
        for p, is_dir, size in items:
            if is_dir and opts.split_dirs and opts.parallel > 1:
                self.log(_("Divido {path} in sottocartelle…", path=p))
                snap = TransferOptions.from_dict(opts.to_dict())
                run_bg(lambda p=p, snap=snap: core.split_job(ctx, p, dest,
                                                             core.scan_tree(ctx, p, self._filters_for(p)), snap),
                       self._enqueue, lambda m: self.error(_("Divisione cartella"), m))
            elif is_dir and opts.auto_tune and opts.parallel > 1 and not opts.dry_run:
                # regolazione automatica: prima si misura la cartella, poi si decide se dividerla
                self.status(_("Misuro {path} per decidere come scaricarla…", path=p), 0)
                snap = TransferOptions.from_dict(opts.to_dict())

                def plan(p: str = p, snap: TransferOptions = snap) -> list[TransferJob]:
                    scan = core.scan_tree(ctx, p, self._filters_for(p))
                    if core.should_auto_split(scan, snap.parallel):
                        return core.split_job(ctx, p, dest, scan, snap, max_jobs=snap.parallel * 2)
                    return [TransferJob([p], dest, size_hint=scan.total_bytes)]

                def planned(jobs: list[TransferJob], p: str = p) -> None:
                    if len(jobs) > 1:
                        self.log(_("{path} è grande: divisa in {n} trasferimenti paralleli.", path=p, n=len(jobs)))
                    self.statusBar().clearMessage()
                    self._enqueue(jobs)

                run_bg(plan, planned, lambda m: self.error(_("Divisione cartella"), m))
            else:
                self._enqueue([TransferJob([p], dest, size_hint=None if is_dir else size, src_is_dir=is_dir)],
                              scan=is_dir)

    def _download_to_destination(self, items: list[tuple[str, bool, int | None]], d: dest_mod.Destination) -> None:
        ctx = self.ctx
        assert ctx is not None
        opts = self.effective_options()
        self.log(_("Preparo la destinazione {dest}…", dest=d.label()))

        def work() -> tuple[dest_mod.DestinationPlan, list[tuple[list[TransferJob], bool]]]:
            plan = dest_mod.plan_destination(d, ctx, self.cfg.rclone_path)
            batches = []
            for p, is_dir, size in items:
                if is_dir and plan.can_split and opts.split_dirs and opts.parallel > 1:
                    scan = core.scan_tree(ctx, p, self._filters_for(p))
                    batches.append((core.split_job(ctx, p, plan.base_dir, scan, opts, plan.factory,
                                                   remote_dest=plan.remote_dest), False))
                else:
                    job = plan.factory([p], plan.base_dir, size_hint=None if is_dir else size, src_is_dir=is_dir)
                    batches.append(([job], is_dir))
            return plan, batches

        def done(res: tuple[dest_mod.DestinationPlan, list[tuple[list[TransferJob], bool]]]) -> None:
            plan, batches = res
            self._plans.append(plan)
            for note in plan.notes:
                self.log("i " + note)
            for jobs, scan in batches:
                self._enqueue(jobs, scan=scan)

        run_bg(work, done, lambda m: self.error(_("Destinazione"), m))

    def test_destination(self) -> None:
        ctx = self.ctx
        if not ctx:
            self.error(_("Destinazione"), _("Collegati prima alla VM: la prova controlla anche il percorso tra la VM "
                                           "e la destinazione."))
            return
        d = self.local_pane.form.dump()
        self.local_pane.form.info.setText(_("Prova in corso…"))

        def work() -> list[str]:
            plan = dest_mod.plan_destination(d, ctx, self.cfg.rclone_path)
            try:
                return dest_mod.test_destination(plan, ctx, self.cfg.rclone_path)
            finally:
                plan.close()

        def done(lines: list[str]) -> None:
            text = "✔ " + "\n".join(lines)
            self.local_pane.form.info.setText(text)
            self.log(_("Prova destinazione: ") + " | ".join(lines))
            self.status(_("Destinazione pronta ✔"))

        def fail(msg: str) -> None:
            self.local_pane.form.info.setText("✖ " + msg)
            self.error(_("Destinazione"), msg)

        run_bg(work, done, fail)

    def _filters_for(self, path: str) -> list[str]:
        ctx = self.ctx
        if not ctx:
            return []
        rules = core.nc_excludes_for(path, ctx.profile.nc_datadir, self.cfg.options, contents=True)
        return [f"--exclude={r}" for r in rules] + [f"--exclude={x}" for x in self.cfg.options.excludes]

    def _enqueue(self, jobs: list[TransferJob], scan: bool = False) -> None:
        if not jobs:
            return
        if self.ctx:
            for j in jobs:
                j.site = self.ctx.profile.name
        self.queue.add(jobs)
        for j in jobs:
            self.log(_("In coda: {src} -> {dst}", src=", ".join(j.sources), dst=j.dest_dir))
        ctx = self.ctx
        if scan and ctx:
            for j in jobs:
                src = j.sources[0]
                run_bg(lambda src=src: core.scan_tree(ctx, src, self._filters_for(src)),
                       lambda res, j=j: self._sized(j, res.total_bytes),
                       lambda m, j=j: self.log(_("[{label}] dimensione non calcolata: {err}", label=j.label,
                                                 err=m.splitlines()[0])))
        else:
            self._check_space()

    def _sized(self, job: TransferJob, size: int) -> None:
        job.size_hint = size
        self.queue.model.refresh(job.id)
        self._check_space()

    def _check_space(self) -> None:
        pending: dict[str, int] = {}
        for j in self.queue.model.jobs:
            if j.status in ("queued", "running", "retrying", "paused") and j.size_hint and j.engine == "rsync":
                pending[j.dest_dir] = pending.get(j.dest_dir, 0) + int(j.size_hint * (100 - j.progress.percent) / 100)
        for d, need in pending.items():
            msg = core.check_free_space(d, need)
            if msg and d not in self._space_warned:
                self._space_warned.add(d)
                self.error(_("Spazio su disco"), msg)

    def compute_size(self, paths: list[str]) -> None:
        ctx = self.ctx
        if not ctx:
            return
        self.status(_("Calcolo della dimensione in corso…"), 0)

        def work() -> list[tuple[str, core.ScanResult]]:
            return [(p, core.scan_tree(ctx, p, self._filters_for(p))) for p in paths]

        def done(results: list[tuple[str, core.ScanResult]]) -> None:
            total = sum(r.total_bytes for _p, r in results)
            files = sum(r.files for _p, r in results)
            lines = [_("{path}: {size} in {files} file", path=p, size=human_size(r.total_bytes), files=r.files)
                     for p, r in results]
            self.log(_("Dimensione: ") + "; ".join(lines))
            self.status(_("Totale: {size} in {files} file (esclusioni attive applicate)", size=human_size(total),
                          files=files), 15000)
            QMessageBox.information(self, _("Dimensione"), "\n".join(lines) + "\n\n"
                                    + _("Totale: {size}", size=human_size(total)))

        run_bg(work, done, lambda m: self.error(_("Dimensione"), m))

    def _queue_finished(self) -> None:
        self._update_global_progress()
        jobs = [j for j in self.queue.model.jobs
                if j.status in ("done", "warning") and not j.verified and self.queue.mine(j)]

        def maint_off() -> None:
            if self.maintenance_on and self.ctx:
                self.nc_set_maintenance(False)

        failed = [j for j in self.queue.model.jobs if j.status == "failed"]
        if failed:
            self.log(_("Coda terminata: {n} trasferimenti falliti. Seleziona e premi Riprendi per ritentare.",
                       n=len(failed)))
        opts = self.cfg.options
        if jobs and opts.verify_after and not opts.dry_run and self.ctx:
            ctx = self.ctx
            snap = TransferOptions.from_dict(opts.to_dict())
            self.log(_("Verifica a checksum di {n} trasferimenti (rilegge i dati, può richiedere tempo)…",
                       n=len(jobs)))
            self.status(_("Verifica a checksum in corso…"), 0)

            def work() -> list[tuple[TransferJob, int]]:
                return [(j, j.verify(ctx, snap, on_line=lambda jj, s: self.queue.logLine.emit(f"[{jj.label}] {s}"))[0])
                        for j in jobs]

            def done(res: list[tuple[TransferJob, int]]) -> None:
                bad = [(j, n) for j, n in res if n]
                maint_off()
                if bad:
                    msg = "\n".join(_("{label}: {n} file diversi o mancanti", label=j.label, n=n) for j, n in bad)
                    self.error(_("Verifica"), msg + "\n\n" + _("Seleziona gli elementi e premi Riprendi per "
                                                               "riallinearli."))
                else:
                    self.log(_("Verifica completata: tutti i file coincidono ✔"))
                    self.status(_("Tutto scaricato e verificato ✔"), 0)
                QApplication.alert(self)

            def vfail(m: str) -> None:
                maint_off()
                self.error(_("Verifica"), m)

            run_bg(work, done, vfail)
        else:
            maint_off()
            if jobs:
                self.status(_("Coda completata ✔"), 0)
                QApplication.alert(self)

    # -- Nextcloud --------------------------------------------------------- #
    def _nc_apply(self, ctx: SshContext, info: core.NextcloudInfo, quiet: bool = False) -> None:
        """Riporta nell'interfaccia ciò che si è scoperto di Nextcloud (quiet = trovato da solo)."""
        ctx.profile.nc_datadir = info.datadir
        self.nc_dir.setText(info.datadir)
        self.nc_users.clear()
        for u in info.users:
            it = QListWidgetItem(ICONS.get("folder", "accent"), u)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked)
            self.nc_users.addItem(it)
        self.nc_group.setEnabled(info.has_groupfolders)
        self.nc_group.setChecked(info.has_groupfolders)
        warn_prefix = _("ATTENZIONE")
        notes = "<br>".join(f"<span style='color:{self.colors['err']}'><b>⚠ {n}</b></span>"
                            if n.startswith(warn_prefix) else n for n in info.notes)
        self.nc_notes.setText(_("Data directory: <b>{path}</b> - {n} utenti", path=info.datadir,
                                n=len(info.users)) + "<br>" + notes)
        self.remote_pane.btn_nc.setEnabled(True)
        self.status(_("Nextcloud: {n} utenti trovati", n=len(info.users)))
        prof = self.cfg.find_profile(ctx.profile.name)
        if prof and prof.nc_datadir != info.datadir:
            prof.nc_datadir = info.datadir
            self.save_config()
        warning = next((n for n in info.notes if n.startswith(warn_prefix)), "")
        if quiet:
            self.log(_("Nextcloud trovato: {n} utenti in {path}", n=len(info.users), path=info.datadir))
            html = _("<b>Nextcloud trovato</b>: {n} utenti in {path}. Anteprime e cache verranno saltate.",
                     n=len(info.users), path=info.datadir)
            if warning:
                html += f"<br><span style='color:{self.colors['err']}'><b>⚠ {warning}</b></span>"
            self.remote_pane.show_banner(html, (
                (_("Apri i dati"), _("Apre la data directory di Nextcloud nel pannello del server"),
                 self.remote_pane.go_nc),
                (_("Scegli gli utenti…"), _("Apre la scheda Nextcloud per scegliere quali utenti scaricare"),
                 lambda: self.tabs.setCurrentIndex(2)),
            ))
        elif info.encryption_suspected:
            self.error(_("Nextcloud: cifratura lato server"), warning)

    def _nc_autodetect(self) -> None:
        """Dopo la connessione cerca Nextcloud da solo, senza finestre e senza errori."""
        ctx = self.ctx
        if not ctx:
            return

        def done(res: tuple[core.NextcloudInfo | None, bool]) -> None:
            if self.ctx is not ctx:
                return
            info, needs_sudo = res
            if info:
                # se nel frattempo la data directory è stata indicata o rilevata a mano, vince quella
                if ctx.profile.nc_datadir in ("", info.datadir):
                    self._nc_apply(ctx, info, quiet=True)
            elif needs_sudo and not self._sudo_refused:
                self.remote_pane.show_banner(
                    _("Su questo server sembra esserci <b>Nextcloud</b>, ma i suoi dati si leggono solo con sudo."),
                    ((_("Usa sudo"), _("Controlla che sudo funzioni senza password e lo usa per leggere i file"),
                      self._nc_use_sudo),))

        run_bg(lambda: core.nc_autodetect(ctx), done, lambda _m: None)

    def _nc_use_sudo(self) -> None:
        ctx = self.ctx
        if not ctx:
            return
        self.status(_("Cartella protetta: controllo se sul server si può usare sudo…"), 0)

        def done(ok: bool) -> None:
            if self.ctx is not ctx:
                return
            self.statusBar().clearMessage()
            if not ok:
                self.error("Nextcloud", _(
                    "Ho provato anche con sudo, ma sul server «sudo -n rsync» chiede la password. Per "
                    "permetterlo, sul server esegui «sudo visudo -f /etc/sudoers.d/rsyncdl» e aggiungi la riga:\n"
                    "{user} ALL=(root) NOPASSWD: /usr/bin/rsync", user=ctx.profile.user or _("tuoutente")))
                return
            self.remote_pane.hide_banner()
            self.enable_sudo()
            self._nc_autodetect()

        run_bg(lambda: core.sudo_available(ctx), done, lambda m: self.error("Nextcloud", m))

    def nc_detect(self) -> None:
        ctx = self.ctx
        if not ctx:
            self.error("Nextcloud", _("Collegati prima alla VM."))
            return
        self.nc_notes.setText(_("Ricerca in corso…"))

        def fail(msg: str) -> None:
            self.nc_notes.setText(msg.replace("\n", "<br>"))
            self.error("Nextcloud", msg)

        hint = self.nc_dir.text().strip()
        run_bg(lambda: core.nc_discover(ctx, hint), lambda info: self._nc_apply(ctx, info), fail)

    def nc_download_users(self) -> None:
        ctx = self.ctx
        if not ctx or not ctx.profile.nc_datadir:
            self.error("Nextcloud", _("Collegati e premi prima «Rileva»."))
            return
        users = [self.nc_users.item(i).text() for i in range(self.nc_users.count())
                 if self.nc_users.item(i).checkState() == Qt.CheckState.Checked]
        paths = [posixpath.join(ctx.profile.nc_datadir, u) for u in users]
        if self.nc_group.isChecked() and self.nc_group.isEnabled():
            paths.append(posixpath.join(ctx.profile.nc_datadir, "__groupfolders"))
        if not paths:
            self.status(_("Nessun utente spuntato."))
            return
        safe_host = "".join(ch if ch.isalnum() or ch in "-._" else "_" for ch in ctx.profile.host)
        self.download(paths, os.path.join(self.local_pane.cwd(), f"nextcloud-{safe_host}"))

    def _nc_occ_changed(self) -> None:
        if self.ctx:
            self.ctx.profile.nc_occ = self.nc_occ.text().strip()
        prof = self.cfg.find_profile(self.q_profile.currentText())
        if prof:
            prof.nc_occ = self.nc_occ.text().strip()
            self.save_config()

    def nc_set_maintenance(self, on: bool, then: Callable[[], None] | None = None,
                           on_fail: Callable[[], None] | None = None) -> None:
        ctx = self.ctx
        if not ctx:
            self.error("Nextcloud", _("Collegati prima alla VM."))
            return
        ctx.profile.nc_occ = self.nc_occ.text().strip() or ctx.profile.nc_occ

        def done(out: str) -> None:
            self.maintenance_on = on
            self.log(_("Manutenzione attivata: {out}", out=out) if on
                     else _("Manutenzione disattivata: {out}", out=out))
            self.status(_("Nextcloud: manutenzione ATTIVA") if on else _("Nextcloud: manutenzione disattivata"), 0)
            if then:
                then()

        def fail(m: str) -> None:
            self.error(_("Manutenzione"), m)
            if on_fail:
                on_fail()

        run_bg(lambda: core.nc_maintenance(ctx, on), done, fail)

    def _maintenance_off_sync(self) -> None:
        if self.maintenance_on and self.ctx:
            try:
                self.log(_("Disattivo la manutenzione: {out}", out=core.nc_maintenance(self.ctx, False)))
                self.maintenance_on = False
            except RsyncDlError as exc:
                self.error(_("Manutenzione"), _("Impossibile disattivarla: {err}", err=exc))

    # -- aiuto e chiusura ---------------------------------------------------- #
    def show_help(self) -> None:
        d = QDialog(self)
        d.setWindowTitle(_("Guida rapida"))
        d.resize(720, 600)
        lay = QVBoxLayout(d)
        lay.setContentsMargins(14, 14, 14, 14)
        t = QTextBrowser()
        t.setOpenExternalLinks(True)
        t.setHtml(HELP_HTML_EN if i18n.get_language() == "en" else HELP_HTML_IT)
        a11y(t, _("Guida rapida"))
        lay.addWidget(t)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(d.reject)
        lay.addWidget(bb)
        d.exec()

    def closeEvent(self, e) -> None:
        if self.queue.busy():
            ans = QMessageBox.question(self, _("Uscire?"), _("Ci sono trasferimenti in corso. Metterli in pausa e "
                                                             "uscire? Al prossimo avvio li ritrovi nella coda e "
                                                             "riprendono dai file parziali."))
            if ans != QMessageBox.StandardButton.Yes:
                e.ignore()
                return
            self.queue.stop_all()
            self.queue.pool.waitForDone(20000)
        self._maintenance_off_sync()
        self.queue.persist()
        if self.ctx:
            self.ctx.close()
        for plan in self._plans:
            plan.close()
        self.save_config()
        e.accept()


HELP_HTML_IT = """
<h2>Come si usa</h2>
<ol>
<li><b>Connetti</b>: scrivi l'indirizzo nella barra in alto (<code>utente@server</code>, anche con
<code>:porta</code>) e premi Invio. I server già usati vengono ricordati e li ritrovi nell'elenco dello stesso
campo. La password viene chiesta solo se serve; se una cartella è protetta, il programma propone di usare
sudo. Porta, chiave e il resto stanno sotto <b>Dettagli</b>.</li>
<li>A <b>sinistra</b> c'è la VM: naviga con Invio o doppio clic, Backspace per salire, Ctrl+L per scrivere un
percorso.</li>
<li>A <b>destra</b> scegli la cartella locale di destinazione.</li>
<li>Trascina file e cartelle da sinistra a destra, oppure premi <b>Ctrl+D</b> o il pulsante «Scarica ▶».</li>
</ol>
<h3>Tastiera</h3>
<p>Alt+1 pannello remoto, Alt+2 pannello locale, Alt+3 coda; F5 aggiorna; Maiusc+F10 menu contestuale;
Alt+lettera sottolineata per andare a un campo; F1 questa guida.</p>
<h3>Ripresa e affidabilità</h3>
<p>I download interrotti (rete, VM riavviata, pausa, chiusura del programma) riprendono dal punto in cui
erano: i file parziali restano in <code>.rsync-partial</code> nella destinazione. In caso di errore di rete
si ritenta da soli, con attesa crescente. Alla fine una verifica a checksum controlla ogni file.</p>
<h3>Velocità</h3>
<ul>
<li>Di suo il programma sceglie compressione e trasferimenti simultanei guardando se il server è in rete
locale o oltre Internet/VPN (scheda Opzioni).</li>
<li>Per spingere di più in LAN gigabit: nelle opzioni avanzate «Dividi le cartelle», e nel sito il cifrario
<code>aes128-gcm@openssh.com</code>.</li>
<li>Se la VM è in produzione, imposta un limite di banda.</li>
</ul>
<h3>Nextcloud</h3>
<p>Dopo la connessione il programma cerca Nextcloud da solo e, se lo trova, lo dice nel pannello del server.
Si può sempre rifare a mano: nella scheda Nextcloud premi «Rileva»: trova la data directory leggendo
<code>config.php</code>, elenca
gli utenti e avvisa se è attiva la cifratura lato server (in quel caso i file sul disco sono cifrati).
Il preset salta anteprime (<code>appdata_*</code>), cache e upload incompleti. Per una copia coerente
attiva la modalità manutenzione durante la coda.</p>
<h3>sudo senza password (sulla VM)</h3>
<p>Crea la regola con <code>sudo visudo -f /etc/sudoers.d/rsyncdl</code>:<br>
<code>tuoutente ALL=(root) NOPASSWD: /usr/bin/rsync</code><br>
Toglila quando hai finito il recupero.</p>
"""

HELP_HTML_EN = """
<h2>How to use it</h2>
<ol>
<li><b>Connect</b>: type the address in the top bar (<code>user@server</code>, optionally with
<code>:port</code>) and press Enter. Servers you have used are remembered and listed in the same field.
The password is asked only when needed; if a folder is protected, the program offers to use sudo.
Port, key and the rest are under <b>Details</b>.</li>
<li>The VM is on the <b>left</b>: browse with Enter or double-click, Backspace to go up, Ctrl+L to type a
path.</li>
<li>On the <b>right</b> pick the local destination folder.</li>
<li>Drag files and folders from left to right, or press <b>Ctrl+D</b> or the «Download ▶» button.</li>
</ol>
<h3>Keyboard</h3>
<p>Alt+1 remote pane, Alt+2 local pane, Alt+3 queue; F5 refresh; Shift+F10 context menu;
Alt+underlined letter to jump to a field; F1 this guide.</p>
<h3>Resume and reliability</h3>
<p>Interrupted downloads (network, VM reboot, pause, app closed) resume where they stopped: partial files
are kept in <code>.rsync-partial</code> inside the destination. Network errors are retried automatically
with growing waits. At the end a checksum pass verifies every file.</p>
<h3>Speed</h3>
<ul>
<li>By default the program picks compression and simultaneous transfers by checking whether the server is
on the local network or across the Internet/VPN (Options tab).</li>
<li>To push harder on a gigabit LAN: «Split folders» in the advanced options, and the cipher
<code>aes128-gcm@openssh.com</code> in the site.</li>
<li>If the VM is in production, set a bandwidth limit.</li>
</ul>
<h3>Nextcloud</h3>
<p>After connecting, the program looks for Nextcloud by itself and, if found, says so in the server pane.
You can always redo it by hand: in the Nextcloud tab press «Detect»: it finds the data directory by reading
<code>config.php</code>, lists
the users and warns if server-side encryption is enabled (files on disk are then encrypted).
The preset skips previews (<code>appdata_*</code>), caches and incomplete uploads. For a consistent copy
enable maintenance mode while the queue runs.</p>
<h3>Passwordless sudo (on the VM)</h3>
<p>Create the rule with <code>sudo visudo -f /etc/sudoers.d/rsyncdl</code>:<br>
<code>youruser ALL=(root) NOPASSWD: /usr/bin/rsync</code><br>
Remove it when the recovery is done.</p>
"""


# --------------------------------------------------------------------------- #
# Avvio                                                                         #
# --------------------------------------------------------------------------- #
def _single_instance(app: QApplication, restarted: bool) -> QLocalServer | None:
    """Restituisce None se un'altra istanza è già aperta (e la porta in primo piano)."""
    name = f"{core.APP_ID}-{os.environ.get('USER') or os.environ.get('USERNAME') or 'user'}"
    if not restarted:
        sock = QLocalSocket()
        sock.connectToServer(name)
        if sock.waitForConnected(300):
            sock.write(b"show")
            sock.flush()
            sock.waitForBytesWritten(300)
            sock.disconnectFromServer()
            return None
    QLocalServer.removeServer(name)  # socket orfano dopo un crash o un riavvio
    server = QLocalServer(app)
    server.listen(name)
    return server


def export_icons(out_dir: str) -> int:
    """Genera icon.png (256), icon.ico e icon.icns per le build. Usato da build.ps1/build.sh."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _app = QApplication.instance() or QApplication([])
    ic = app_icon()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    pm = ic.pixmap(256, 256)
    ok = pm.save(str(out / "icon.png"), "PNG") and pm.save(str(out / "icon.ico"), "ICO")
    pm.toImage().save(str(out / "icon.icns"), "ICNS")
    for s in (16, 24, 32, 48, 64, 128):
        ic.pixmap(s, s).save(str(out / f"icon-{s}.png"), "PNG")
    return 0 if ok else 1


def selftest() -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    if app_icon().isNull() or app_icon().pixmap(32, 32).isNull():
        print("selftest: icon missing", file=sys.stderr)
        return 1
    for lang in ("it", "en"):
        i18n.set_language(lang)
        install_translator(app)  # type: ignore[arg-type]
        w = MainWindow(AppConfig())
        w.close()
    print(f"selftest ok: {APP_NAME} {__version__}")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--version" in argv:
        print(f"{APP_NAME} {__version__} ({__build_date__})")
        return 0
    if "--selftest" in argv:
        return selftest()
    if "--export-icons" in argv:
        i = argv.index("--export-icons")
        return export_icons(argv[i + 1] if i + 1 < len(argv) else "build/icons")
    set_windows_app_id()
    install_excepthooks()
    cfg = AppConfig.load()
    i18n.set_language(cfg.language)
    QApplication.setApplicationName(APP_NAME)
    QApplication.setApplicationVersion(__version__)
    QApplication.setOrganizationName(APP_NAME)
    app = QApplication(sys.argv[:1])
    app.setWindowIcon(app_icon())
    install_translator(app)
    server = _single_instance(app, "--restarted" in argv)
    if server is None:
        return 0
    win = MainWindow(cfg)

    def bring_front() -> None:
        conn = server.nextPendingConnection()
        if conn is not None:
            conn.close()
        win.showNormal()
        win.raise_()
        win.activateWindow()

    server.newConnection.connect(bring_front)
    app.styleHints().colorSchemeChanged.connect(
        lambda _s: win.set_theme("system") if win.cfg.theme == "system" else None)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
