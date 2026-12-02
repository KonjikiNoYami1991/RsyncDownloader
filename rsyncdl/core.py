"""RsyncDownloader - motore (solo libreria standard, Python 3.9+).

Sinossi
-------
Scarica file e cartelle da una macchina remota raggiungibile via SSH (pensato per
una VM Nextcloud senza FTP) usando rsync locale. Il motore:

* naviga le cartelle remote con ``rsync --list-only``: non servono SFTP, ``find`` o
  ``du`` sul server, e funziona anche quando la lettura richiede ``sudo rsync``;
* scarica con ripresa automatica (``--partial-dir``), retry con attesa crescente,
  avanzamento in tempo reale (``--info=progress2``), limite di banda, compressione
  negoziata (zstd/lz4/zlib), cifrario SSH a scelta e verifica finale a checksum;
* sa dividere una cartella grande in più rsync paralleli (più core CPU per la
  cifratura SSH, più flussi TCP);
* ha aiuti per Nextcloud: ricerca della data directory leggendo ``config.php``,
  elenco degli utenti, preset di esclusioni (anteprime, cache, upload a pezzi),
  rilevamento della cifratura lato server, modalità manutenzione via ``occ``;
* gira su Linux (qualsiasi distro), macOS (rsync 3.x di Homebrew) e Windows
  (cwRsync, MSYS2 o WSL, con conversione automatica dei percorsi).

Non cancella mai nulla in locale né sul server: non usa ``--delete``.

Dipendenze: Python 3.9+, rsync >= 3.1 in locale, OpenSSH client, rsync sul server.

Changelog
---------
1.0.0 - 2026-12-02
    Aggiunto: prima versione. Backend Linux/macOS/cwRsync/MSYS2/WSL, navigazione
    remota via rsync --list-only, coda di download con retry e ripresa, divisione
    parallela, preset e strumenti Nextcloud, verifica a checksum, profili salvati.
"""

from __future__ import annotations

import dataclasses
import fnmatch
import json
import os
import posixpath
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from collections.abc import Iterable, Sequence

APP_NAME = "RsyncDownloader"
APP_ID = "rsyncdl"
__version__ = "1.0.0"
__build_date__ = "2026-12-02"

IS_WINDOWS = os.name == "nt"
IS_MACOS = sys.platform == "darwin"

# Significato dei codici di uscita di rsync (man rsync, sezione EXIT VALUES).
# 255 non è di rsync: è ssh che non riesce a collegarsi o a autenticarsi.
RSYNC_EXIT = {
    0: "completato",
    1: "errore di sintassi o di utilizzo",
    2: "protocollo incompatibile",
    3: "errore nella selezione di file o cartelle in ingresso/uscita",
    4: "azione non supportata (opzione non disponibile su uno dei due lati?)",
    5: "errore all'avvio del protocollo client-server",
    10: "errore di I/O sul socket (rete caduta?)",
    11: "errore di I/O su file (disco pieno o permessi?)",
    12: "errore nel flusso dati del protocollo (connessione interrotta?)",
    13: "errore nella diagnostica del programma",
    14: "errore nel codice IPC",
    20: "interrotto da segnale (annullato)",
    21: "errore restituito da waitpid()",
    22: "errore di allocazione memoria",
    23: "trasferimento parziale: alcuni file non sono stati letti (permessi?)",
    24: "trasferimento parziale: alcuni file sono spariti durante la copia",
    25: "raggiunto il limite --max-delete",
    30: "timeout durante l'invio/ricezione dati",
    35: "timeout in attesa della connessione",
    127: "comando non trovato (rsync assente sul server o nel PATH?)",
    255: "errore SSH (host irraggiungibile, autenticazione o chiave host)",
}
# Codici per cui ha senso riprovare: rete, timeout, SSH caduto.
RETRYABLE_EXIT = {5, 10, 11, 12, 14, 30, 35, 255}
# 23 si riprova una volta sola: spesso sono permessi, ma può essere un file bloccato.
RETRY_ONCE_EXIT = {23}
# 24 (file spariti durante la copia) è normale su un Nextcloud in uso: esito con avviso.
WARNING_EXIT = {24}

NC_CONFIG_CANDIDATES = (
    "/var/www/nextcloud/config/config.php",
    "/var/www/html/nextcloud/config/config.php",
    "/var/www/html/config/config.php",
    "/usr/share/nginx/nextcloud/config/config.php",
    "/srv/www/htdocs/nextcloud/config/config.php",
    "/srv/nextcloud/config/config.php",
    "/var/snap/nextcloud/current/nextcloud/config/config.php",
    "/usr/local/www/nextcloud/config/config.php",
)
NC_DATADIR_CANDIDATES = (
    "/var/www/nextcloud/data",
    "/var/www/html/data",
    "/var/www/html/nextcloud/data",
    "/var/snap/nextcloud/common/nextcloud/data",
    "/mnt/ncdata",
    "/srv/nextcloud/data",
    "/srv/nextcloud-data",
    "/var/nc-data",
    "/var/lib/nextcloud/data",
)
# Esclusioni Nextcloud, relative alla data directory. "*" = qualsiasi utente.
NC_EXCLUDES_BASE = (
    "appdata_*/",          # anteprime, cache delle app: rigenerabili e spesso enormi
    "*/cache/",            # cache per utente
    "*/uploads/",          # pezzi di upload a blocchi non completati
    "updater-*/",          # backup dell'updater
)
NC_EXCLUDES_TRASH = ("*/files_trashbin/",)
NC_EXCLUDES_VERSIONS = ("*/files_versions/",)
NC_EXCLUDES_ANYWHERE = ("*.ocTransferId*.part",)  # upload in corso


class RsyncDlError(Exception):
    """Errore con messaggio già comprensibile per l'utente."""


# --------------------------------------------------------------------------- #
# Percorsi dell'applicazione (config, log)                                      #
# --------------------------------------------------------------------------- #
def config_dir() -> Path:
    if IS_WINDOWS:
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / APP_NAME
    if IS_MACOS:
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / APP_ID


def state_dir() -> Path:
    if IS_WINDOWS or IS_MACOS:
        return config_dir()
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / APP_ID


def log_dir() -> Path:
    d = state_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def atomic_write_text(path: Path, text: str) -> None:
    """Scrive su file temporaneo e poi sostituisce: un crash non corrompe il file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def human_size(n: float | None) -> str:
    if n is None:
        return ""
    n = float(n)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(n) < 1024 or unit == "TiB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.2f} {unit}"
        n /= 1024
    return f"{n:.2f} TiB"


def human_duration(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return ""
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}"


def _popen_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0


def _decode(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


# --------------------------------------------------------------------------- #
# Backend locale: dove sta rsync e come si scrivono i percorsi locali           #
# --------------------------------------------------------------------------- #
_DRIVE_RE = re.compile(r"^([A-Za-z]):[\\/]?(.*)$")


def win_to_cygdrive(p: str) -> str:
    """C:\\Users\\a b -> /cygdrive/c/Users/a b ; \\\\srv\\share\\x -> //srv/share/x"""
    m = _DRIVE_RE.match(p)
    if m:
        rest = m.group(2).replace("\\", "/")
        return f"/cygdrive/{m.group(1).lower()}/{rest}".rstrip("/") or "/"
    if p.startswith(("\\\\", "//")):
        return "//" + p.lstrip("\\/").replace("\\", "/")
    return p.replace("\\", "/")


def win_to_msys(p: str) -> str:
    m = _DRIVE_RE.match(p)
    if m:
        rest = m.group(2).replace("\\", "/")
        return f"/{m.group(1).lower()}/{rest}".rstrip("/") or "/"
    if p.startswith(("\\\\", "//")):
        return "//" + p.lstrip("\\/").replace("\\", "/")
    return p.replace("\\", "/")


def win_to_wsl(p: str) -> str:
    m = _DRIVE_RE.match(p)
    if m:
        rest = m.group(2).replace("\\", "/")
        return f"/mnt/{m.group(1).lower()}/{rest}".rstrip("/") or "/"
    if p.startswith(("\\\\", "//")):
        raise RsyncDlError(
            "Con il backend WSL le cartelle di rete UNC (\\\\server\\share) non sono "
            "raggiungibili direttamente: mappale come lettera di unità (es. Z:) "
            "oppure usa il backend cwRsync."
        )
    return p.replace("\\", "/")


@dataclass
class Backend:
    """Come lanciare rsync/ssh su questa macchina."""

    kind: str  # native | cwrsync | msys2 | wsl
    rsync_argv: list[str]
    ssh_argv: list[str]
    env: dict[str, str] = field(default_factory=dict)
    version: tuple[int, int, int] = (0, 0, 0)
    version_text: str = ""
    label: str = ""

    def local_path(self, p: str) -> str:
        """Percorso locale nativo -> percorso come lo capisce questo rsync."""
        if self.kind == "cwrsync":
            return win_to_cygdrive(p)
        if self.kind == "msys2":
            return win_to_msys(p)
        if self.kind == "wsl":
            return win_to_wsl(p)
        return p

    @property
    def supports_password(self) -> bool:
        # SSH_ASKPASS con script shell: solo con ssh POSIX nativo.
        return self.kind == "native" and not IS_WINDOWS

    @property
    def supports_mux(self) -> bool:
        # ControlMaster usa socket Unix nella cartella temporanea locale: solo con ssh POSIX nativo
        # (non OpenSSH per Windows/cygwin; con WSL la cartella temporanea è lato Windows).
        return self.kind == "native" and not IS_WINDOWS

    def merged_env(self) -> dict[str, str]:
        env = dict(os.environ)
        env.update(self.env)
        # Numeri senza separatori locali nell'output di rsync.
        env["LC_NUMERIC"] = "C"
        return env


_RSYNC_VER_RE = re.compile(r"rsync\s+version\s+v?(\d+)\.(\d+)\.(\d+)")


def probe_rsync(argv: Sequence[str], env: dict[str, str] | None = None) -> tuple[tuple[int, int, int], str]:
    """Restituisce (versione, prima riga) di rsync. Solleva RsyncDlError se inutilizzabile."""
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    try:
        cp = subprocess.run(
            [*argv, "--version"], capture_output=True, timeout=20, env=full_env,
            creationflags=_popen_flags(),
        )
    except FileNotFoundError:
        raise RsyncDlError(f"rsync non trovato: {argv[0]}") from None
    except subprocess.TimeoutExpired:
        raise RsyncDlError(f"rsync non risponde: {' '.join(argv)}") from None
    out = _decode(cp.stdout + cp.stderr)
    first = out.strip().splitlines()[0] if out.strip() else ""
    if "openrsync" in out.lower():
        raise RsyncDlError(
            "Trovato openrsync (il rsync di sistema di macOS 15.4+), che non supporta "
            "--partial-dir, --info=progress2, --log-file e altre opzioni necessarie. "
            "Installa rsync 3.x con Homebrew: brew install rsync"
        )
    m = _RSYNC_VER_RE.search(out)
    if not m:
        raise RsyncDlError(f"Output di 'rsync --version' non riconosciuto: {first!r}")
    ver = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if ver < (3, 1, 0):
        raise RsyncDlError(
            f"rsync {'.'.join(map(str, ver))} è troppo vecchio: serve 3.1.0 o successivo "
            "(su macOS: brew install rsync)."
        )
    return ver, first


def _windows_candidates() -> list[Backend]:
    """Possibili backend su Windows, nell'ordine di preferenza."""
    cands: list[Backend] = []
    pf = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432")]
    cw_dirs = [Path(p) / "cwRsync" / "bin" for p in pf if p]
    cw_dirs += [Path("C:/cwrsync/bin"), Path("C:/cwRsync/bin")]
    # Chocolatey installa cwRsync qui
    choco = os.environ.get("ChocolateyInstall", "C:/ProgramData/chocolatey")
    cw_dirs += [Path(choco) / "lib" / "rsync" / "tools" / "bin"]
    home = os.environ.get("USERPROFILE") or str(Path.home())
    for d in cw_dirs:
        if (d / "rsync.exe").is_file() and (d / "ssh.exe").is_file():
            cands.append(Backend(
                "cwrsync", [str(d / "rsync.exe")], [str(d / "ssh.exe")],
                env={"PATH": str(d) + os.pathsep + os.environ.get("PATH", ""), "HOME": home},
                label=f"cwRsync ({d})",
            ))
    for root in ("C:/msys64", "C:/tools/msys64", os.environ.get("MSYS2_ROOT", "")):
        if not root:
            continue
        d = Path(root) / "usr" / "bin"
        if (d / "rsync.exe").is_file() and (d / "ssh.exe").is_file():
            cands.append(Backend(
                "msys2", [str(d / "rsync.exe")], [str(d / "ssh.exe")],
                env={"PATH": str(d) + os.pathsep + os.environ.get("PATH", ""),
                     "MSYS2_ARG_CONV_EXCL": "*", "MSYS_NO_PATHCONV": "1"},
                label=f"MSYS2 ({d})",
            ))
    wsl = shutil.which("wsl.exe") or shutil.which("wsl")
    if wsl:
        cands.append(Backend("wsl", [wsl, "-e", "rsync"], [wsl, "-e", "ssh"], label="WSL"))
    path_rsync = shutil.which("rsync.exe") or shutil.which("rsync")
    if path_rsync:
        d = Path(path_rsync).parent
        kind = "cwrsync" if (d / "cygwin1.dll").exists() else "msys2" if (d / "msys-2.0.dll").exists() else "cwrsync"
        ssh = d / "ssh.exe"
        cands.append(Backend(
            kind, [path_rsync], [str(ssh) if ssh.is_file() else "ssh"],
            env={"PATH": str(d) + os.pathsep + os.environ.get("PATH", ""), "HOME": home,
                 "MSYS2_ARG_CONV_EXCL": "*"},
            label=f"rsync nel PATH ({d})",
        ))
    return cands


def _posix_candidates() -> list[Backend]:
    cands: list[Backend] = []
    seen = set()
    paths = []
    if IS_MACOS:
        paths += ["/opt/homebrew/bin/rsync", "/usr/local/bin/rsync", "/opt/local/bin/rsync"]
    which = shutil.which("rsync")
    if which:
        paths.append(which)
    paths += ["/usr/bin/rsync", "/bin/rsync", "/usr/local/bin/rsync"]
    for p in paths:
        real = os.path.realpath(p)
        if real in seen or not os.path.isfile(p):
            continue
        seen.add(real)
        cands.append(Backend("native", [p], ["ssh"], label=p))
    return cands


def detect_backends(custom_rsync: str = "", custom_ssh: str = "", kind: str = "") -> list[Backend]:
    """Backend utilizzabili (rsync verificato), il primo è il consigliato."""
    if custom_rsync:
        k = kind or ("cwrsync" if IS_WINDOWS else "native")
        # Un percorso esistente si usa così com'è (anche con spazi); altrimenti è un comando
        # con argomenti, es. "wsl.exe -e rsync".
        if os.path.exists(custom_rsync):
            rsync_argv = [custom_rsync]
        else:
            rsync_argv = shlex.split(custom_rsync, posix=not IS_WINDOWS)
        ssh_argv = [custom_ssh] if custom_ssh and os.path.exists(custom_ssh) else (
            shlex.split(custom_ssh, posix=not IS_WINDOWS) if custom_ssh else ["ssh"])
        cands = [Backend(k, rsync_argv, ssh_argv, label=f"personalizzato ({custom_rsync})")]
        if k in ("cwrsync", "msys2"):
            d = str(Path(cands[0].rsync_argv[0]).parent)
            cands[0].env = {"PATH": d + os.pathsep + os.environ.get("PATH", ""),
                            "HOME": os.environ.get("USERPROFILE") or str(Path.home()),
                            "MSYS2_ARG_CONV_EXCL": "*"}
    else:
        cands = _windows_candidates() if IS_WINDOWS else _posix_candidates()
    ok: list[Backend] = []
    for b in cands:
        try:
            b.version, b.version_text = probe_rsync(b.rsync_argv, b.env)
        except RsyncDlError:
            continue
        ok.append(b)
    return ok


def backend_help() -> str:
    if IS_WINDOWS:
        return ("Nessun rsync utilizzabile trovato. Su Windows installa UNA di queste opzioni:\n"
                " - cwRsync (consigliato, include ssh.exe): https://www.itefix.net/cwrsync\n"
                "   oppure: choco install rsync\n"
                " - MSYS2: pacman -S rsync openssh\n"
                " - WSL: wsl --install, poi nella distro: sudo apt install rsync openssh-client")
    if IS_MACOS:
        return "Nessun rsync 3.x trovato. Installa con Homebrew: brew install rsync"
    return ("Nessun rsync trovato. Installa con il gestore pacchetti della tua distro, es.:\n"
            " Debian/Ubuntu: sudo apt install rsync openssh-client\n"
            " Fedora/RHEL: sudo dnf install rsync openssh-clients\n"
            " Arch: sudo pacman -S rsync openssh\n"
            " openSUSE: sudo zypper install rsync openssh-clients\n"
            " Alpine: sudo apk add rsync openssh-client")


# --------------------------------------------------------------------------- #
# Profili e opzioni                                                             #
# --------------------------------------------------------------------------- #
@dataclass
class Profile:
    """Un "sito" come nel Site Manager di FileZilla (la password non si salva mai)."""

    name: str = ""
    host: str = ""
    user: str = ""
    port: int = 22
    identity: str = ""            # chiave privata (percorso locale nativo)
    use_sudo: bool = False        # legge i file remoti con sudo rsync
    sudo_rsync: str = "sudo -n rsync"
    cipher: str = ""              # es. aes128-gcm@openssh.com
    extra_ssh: str = ""           # opzioni ssh aggiuntive, es. "-o ProxyJump=bastion"
    remote_start: str = ""        # cartella iniziale remota
    nc_datadir: str = ""          # data directory Nextcloud (se nota)
    nc_occ: str = ""              # comando occ, es. "sudo -n -u www-data php /var/www/nextcloud/occ"
    password: str = field(default="", repr=False, compare=False)  # solo in memoria

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d.pop("password", None)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Profile:
        names = {f.name for f in dataclasses.fields(cls)} - {"password"}
        p = cls(**{k: v for k, v in d.items() if k in names})
        try:
            p.port = int(p.port or 22)
        except (TypeError, ValueError):
            p.port = 22
        return p

    @property
    def userhost(self) -> str:
        host = self.host.strip()
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"  # IPv6
        return f"{self.user.strip()}@{host}" if self.user.strip() else host

    def validate(self) -> None:
        if not self.host.strip():
            raise RsyncDlError("Inserisci l'host (nome o indirizzo IP della VM).")
        if any(c.isspace() for c in self.host.strip()) or self.host.strip().startswith("-"):
            raise RsyncDlError("Host non valido.")
        if self.user.strip().startswith("-") or any(c.isspace() for c in self.user.strip()):
            raise RsyncDlError("Nome utente non valido.")
        if not (0 < int(self.port) < 65536):
            raise RsyncDlError("Porta non valida (1-65535).")
        if self.identity and not Path(self.identity).expanduser().is_file():
            raise RsyncDlError(f"La chiave privata non esiste: {self.identity}")


@dataclass
class TransferOptions:
    bwlimit: str = ""            # es. "20M" o "5000" (KiB/s); vuoto = nessun limite
    compress: bool = False       # utile solo su linee lente; foto/video non si comprimono
    parallel: int = 1            # rsync simultanei nella coda
    split_dirs: bool = False     # divide una cartella in sottocartelle (per usare 'parallel')
    full_scan: bool = True       # --no-inc-recursive: percentuale precisa, avvio più lento
    append_verify: bool = False  # riprende i file grandi accodando (verifica a fine file)
    checksum: bool = False       # decide cosa copiare con checksum (lento, rilegge tutto)
    whole_file: bool = False     # niente algoritmo delta: più veloce su LAN veloce
    preserve: bool = False       # -a: permessi, proprietario, gruppo, dispositivi
    acls_xattrs: bool = False    # -A -X
    preallocate: bool = False    # meno frammentazione sul disco locale
    dry_run: bool = False
    verify_after: bool = True    # secondo passaggio a checksum, solo lettura
    nc_preset: bool = True       # esclusioni Nextcloud dove applicabile
    nc_skip_trash: bool = False
    nc_skip_versions: bool = False
    retries: int = 6
    retry_wait: int = 10         # secondi, raddoppia a ogni tentativo (max 5 minuti)
    timeout: int = 300           # --timeout di I/O
    excludes: list[str] = field(default_factory=list)
    partial_dir: str = ".rsync-partial"
    extra_args: str = ""         # opzioni rsync aggiuntive (esperti)

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> TransferOptions:
        names = {f.name for f in dataclasses.fields(cls)}
        o = cls(**{k: v for k, v in d.items() if k in names})
        o.parallel = max(1, min(16, int(o.parallel or 1)))
        o.retries = max(0, int(o.retries))
        o.retry_wait = max(1, int(o.retry_wait))
        o.timeout = max(0, int(o.timeout))
        return o


_BWLIMIT_RE = re.compile(r"^\d+(\.\d+)?[KkMmGg]?$")


def check_bwlimit(v: str) -> str:
    v = (v or "").strip()
    if v and not _BWLIMIT_RE.match(v):
        raise RsyncDlError("Limite di banda non valido: usa un numero in KiB/s o con suffisso K/M/G (es. 20M).")
    return v


# --------------------------------------------------------------------------- #
# SSH                                                                           #
# --------------------------------------------------------------------------- #
def _rsh_quote(arg: str) -> str:
    """Quoting per l'opzione -e di rsync (rispetta apici singoli e doppi, non i backslash)."""
    if arg and not re.search(r"[\s'\"\\]", arg):
        return arg
    if "'" in arg:
        if '"' in arg or "\\" in arg:
            raise RsyncDlError(f"Valore non supportato nelle opzioni ssh (apici misti): {arg}")
        return f'"{arg}"'
    return f"'{arg}'"


def remote_quote(arg: str) -> str:
    """Quoting per un comando eseguito dalla shell POSIX remota."""
    return shlex.quote(arg)


class SshContext:
    """Costruisce i comandi ssh/rsync per un profilo e gestisce multiplexing e password."""

    def __init__(self, profile: Profile, backend: Backend):
        profile.validate()
        self.profile = profile
        self.backend = backend
        self._tmp = tempfile.mkdtemp(prefix="rsdl-", dir="/tmp" if os.path.isdir("/tmp") and not IS_WINDOWS else None)
        self._askpass: str | None = None
        self._lock = threading.Lock()
        if profile.password and backend.supports_password:
            self._askpass = os.path.join(self._tmp, "askpass.sh")
            with open(self._askpass, "w", encoding="utf-8") as fh:
                fh.write('#!/bin/sh\nprintf "%s\\n" "$RSYNCDL_SSH_PASS"\n')
            os.chmod(self._askpass, 0o700)

    # -- argomenti ssh ----------------------------------------------------- #
    def _ssh_opts(self, mux: bool) -> list[str]:
        p = self.profile
        opts = [
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=6",
            "-o", "ConnectTimeout=20",
            "-o", "StrictHostKeyChecking=accept-new",
            "-o", "Compression=no",  # comprime rsync, se richiesto
        ]
        if not self._askpass:
            opts += ["-o", "BatchMode=yes"]
        else:
            opts += ["-o", "NumberOfPasswordPrompts=1"]
        if p.port and int(p.port) != 22:
            opts += ["-p", str(int(p.port))]
        if p.identity:
            opts += ["-i", self.backend.local_path(str(Path(p.identity).expanduser())), "-o", "IdentitiesOnly=yes"]
        if p.cipher.strip():
            opts += ["-c", p.cipher.strip()]
        if mux and self.backend.supports_mux:
            opts += ["-o", "ControlMaster=auto", "-o", f"ControlPath={self._tmp}/cm-%C", "-o", "ControlPersist=120"]
        if p.extra_ssh.strip():
            opts += shlex.split(p.extra_ssh)
        return opts

    def env(self) -> dict[str, str]:
        env = self.backend.merged_env()
        if self._askpass:
            env["SSH_ASKPASS"] = self._askpass
            env["SSH_ASKPASS_REQUIRE"] = "force"  # OpenSSH >= 8.4
            env.setdefault("DISPLAY", ":0")
            env["RSYNCDL_SSH_PASS"] = self.profile.password
        return env

    def ssh_argv(self, remote_cmd: str, mux: bool = True) -> list[str]:
        return [*self.backend.ssh_argv, *self._ssh_opts(mux), "--", self.profile.userhost, remote_cmd]

    def rsh(self) -> str:
        """Valore per rsync -e. Il programma ssh è quello visto da rsync (stesso ambiente)."""
        prog = ["ssh"] if self.backend.kind != "native" else list(self.backend.ssh_argv)
        return " ".join(_rsh_quote(a) for a in [*prog, *self._ssh_opts(mux=False)])

    def rsync_base(self) -> list[str]:
        args = [*self.backend.rsync_argv, "-e", self.rsh()]
        if self.profile.use_sudo:
            args.append(f"--rsync-path={self.profile.sudo_rsync.strip() or 'sudo -n rsync'}")
        if self.backend.version < (3, 2, 4):
            args.append("--protect-args")  # nomi con spazi/simboli senza doppio quoting
        return args

    def remote(self, path: str) -> str:
        return f"{self.profile.userhost}:{path}"

    # -- esecuzione -------------------------------------------------------- #
    def run(self, argv: list[str], timeout: float | None = 60) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(
                argv, capture_output=True, timeout=timeout, env=self.env(),
                stdin=subprocess.DEVNULL, creationflags=_popen_flags(),
            )
        except FileNotFoundError:
            raise RsyncDlError(f"Programma non trovato: {argv[0]}") from None
        except subprocess.TimeoutExpired:
            raise RsyncDlError(f"Nessuna risposta entro {timeout:.0f} s: {self.profile.host}") from None

    def run_remote(self, cmd: str, timeout: float | None = 60) -> subprocess.CompletedProcess:
        return self.run(self.ssh_argv(cmd), timeout=timeout)

    def close(self) -> None:
        if self.backend.supports_mux:
            try:
                subprocess.run(
                    [*self.backend.ssh_argv, "-o", f"ControlPath={self._tmp}/cm-%C", "-O", "exit",
                     self.profile.userhost],
                    capture_output=True, timeout=10, env=self.env(), creationflags=_popen_flags(),
                )
            except (OSError, subprocess.SubprocessError):
                pass
        shutil.rmtree(self._tmp, ignore_errors=True)


def explain_ssh_error(stderr: str, rc: int) -> str:
    s = stderr.strip()
    low = s.lower()
    hints = []
    if "permission denied" in low and ("publickey" in low or "password" in low):
        hints.append("Autenticazione rifiutata: controlla utente, chiave privata o password.")
    if "host key verification failed" in low or "remote host identification has changed" in low:
        hints.append("La chiave dell'host è cambiata rispetto a known_hosts (VM reinstallata?). "
                     "Verifica e poi rimuovi la vecchia voce con: ssh-keygen -R <host>")
    if "could not resolve hostname" in low:
        hints.append("Nome host non risolto: prova con l'indirizzo IP.")
    if "connection refused" in low:
        hints.append("Connessione rifiutata: SSH non è attivo sulla VM o la porta è sbagliata.")
    if "timed out" in low or "no route to host" in low:
        hints.append("Host irraggiungibile: rete, firewall o VM spenta.")
    if "a password is required" in low or "sudo: a terminal is required" in low or "no tty present" in low:
        hints.append("sudo chiede la password: aggiungi sulla VM una regola NOPASSWD per rsync "
                     "(vedi README) oppure collegati come un utente che può leggere i file.")
    if "command not found" in low or rc == 127:
        hints.append("rsync non è installato sulla VM: installalo (es. sudo apt install rsync).")
    if "unprotected private key" in low or "bad permissions" in low:
        hints.append("Permessi della chiave privata troppo larghi: su Linux/macOS chmod 600; "
                     "con WSL/cwRsync copia la chiave nella home dell'ambiente.")
    msg = RSYNC_EXIT.get(rc, f"codice di uscita {rc}")
    out = f"{msg}."
    if hints:
        out += "\n" + "\n".join(hints)
    if s:
        out += "\n\nDettagli:\n" + "\n".join(s.splitlines()[-8:])
    return out


@dataclass
class ConnectionInfo:
    remote_rsync: str = ""
    sudo_ok: bool | None = None
    home: str = ""


def test_connection(ctx: SshContext) -> ConnectionInfo:
    """Verifica ssh, rsync remoto e (se richiesto) sudo. Solleva RsyncDlError con spiegazione."""
    cp = ctx.run_remote('printf "%s\\n" "$HOME"; command -v rsync || echo __NORSYNC__', timeout=45)
    err = _decode(cp.stderr)
    if cp.returncode != 0:
        raise RsyncDlError("Connessione SSH non riuscita: " + explain_ssh_error(err, cp.returncode))
    lines = _decode(cp.stdout).splitlines()
    info = ConnectionInfo(home=lines[0].strip() if lines else "")
    if "__NORSYNC__" in lines:
        raise RsyncDlError("Connessione riuscita, ma rsync non è installato sulla VM.\n"
                           "Installalo sulla VM, es.: sudo apt install rsync  (oppure dnf/zypper/apk)")
    if ctx.profile.use_sudo:
        cmd = (ctx.profile.sudo_rsync.strip() or "sudo -n rsync") + " --version"
    else:
        cmd = "rsync --version"
    cp = ctx.run_remote(cmd, timeout=45)
    out = _decode(cp.stdout)
    if cp.returncode != 0:
        if ctx.profile.use_sudo:
            info.sudo_ok = False
            raise RsyncDlError("SSH funziona ma 'sudo rsync' non parte senza password.\n"
                               + explain_ssh_error(_decode(cp.stderr), cp.returncode))
        raise RsyncDlError("rsync remoto non risponde: " + explain_ssh_error(_decode(cp.stderr), cp.returncode))
    info.sudo_ok = True if ctx.profile.use_sudo else None
    info.remote_rsync = out.splitlines()[0].strip() if out else "?"
    return info


# --------------------------------------------------------------------------- #
# Elenco remoto con rsync --list-only                                           #
# --------------------------------------------------------------------------- #
@dataclass
class RemoteEntry:
    name: str
    path: str            # percorso remoto assoluto
    kind: str            # d (cartella), f (file), l (link), o (altro)
    size: int
    mtime: str           # "YYYY/MM/DD hh:mm:ss" come lo stampa rsync
    mode: str

    @property
    def is_dir(self) -> bool:
        return self.kind == "d"


_LIST_RE = re.compile(r"^([-dlcbps][-rwxsStTl]{9})[+.@]?\s+([\d,.]+)\s+(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d)\s(.*)$")
_ESC_RE = re.compile(rb"\\#([0-7]{3})")


def unescape_rsync_name(name: str) -> str:
    """rsync stampa i caratteri non stampabili come \\#ooo (ottale)."""
    if "\\#" not in name:
        return name
    raw = name.encode("utf-8", errors="surrogateescape")
    raw = _ESC_RE.sub(lambda m: bytes([int(m.group(1), 8)]), raw)
    return raw.decode("utf-8", errors="replace")


def parse_list_line(line: str) -> tuple[str, int, str, str] | None:
    """(modo, dimensione, mtime, nome) oppure None."""
    m = _LIST_RE.match(line.rstrip("\r\n"))
    if not m:
        return None
    mode, size, mtime, name = m.groups()
    try:
        n = int(size.replace(",", "").replace(".", ""))
    except ValueError:
        n = 0
    return mode, n, mtime, unescape_rsync_name(name)


def _kind(mode: str) -> str:
    return {"d": "d", "-": "f", "l": "l"}.get(mode[0], "o")


def norm_remote_dir(path: str) -> str:
    path = (path or "/").strip()
    if not path.startswith("/") and not path.startswith("~"):
        path = "/" + path
    path = posixpath.normpath(path) if path.startswith("/") else path
    return "/" if path in ("", "//") else path


def list_dir(ctx: SshContext, path: str, timeout: float = 120) -> list[RemoteEntry]:
    """Contenuto di una cartella remota (non ricorsivo)."""
    path = norm_remote_dir(path)
    src = path if path.endswith("/") else path + "/"
    argv = [*ctx.rsync_base(), "--list-only", "--no-h", "-8", ctx.remote(src)]
    cp = ctx.run(argv, timeout=timeout)
    if cp.returncode not in (0, 24):
        err = _decode(cp.stderr)
        if "Permission denied" in err and not ctx.profile.use_sudo:
            raise RsyncDlError(f"Permesso negato su {path}. I dati di Nextcloud appartengono di solito a "
                               "www-data: attiva 'Usa sudo' nel profilo.\n\n" + err.strip()[-600:])
        if "No such file or directory" in err:
            raise RsyncDlError(f"La cartella remota non esiste: {path}")
        raise RsyncDlError(f"Impossibile elencare {path}: " + explain_ssh_error(err, cp.returncode))
    out: list[RemoteEntry] = []
    for line in _decode(cp.stdout).splitlines():
        parsed = parse_list_line(line)
        if not parsed:
            continue
        mode, size, mtime, name = parsed
        if name in (".", ""):
            continue
        out.append(RemoteEntry(name, posixpath.join(path, name), _kind(mode), size, mtime, mode))
    out.sort(key=lambda e: (not e.is_dir, e.name.lower()))
    return out


@dataclass
class ScanResult:
    total_bytes: int = 0
    files: int = 0
    dirs: int = 0
    per_child: dict[str, int] = field(default_factory=dict)  # byte per elemento di primo livello
    cancelled: bool = False


def scan_tree(ctx: SshContext, path: str, filter_args: Sequence[str] = (),
              on_progress: Callable[[ScanResult], None] | None = None,
              stop: threading.Event | None = None) -> ScanResult:
    """Dimensione totale (rispettando le esclusioni) con un solo passaggio di rsync."""
    path = norm_remote_dir(path)
    src = path.rstrip("/") + "/"
    argv = [*ctx.rsync_base(), "-r", "--list-only", "--no-h", "-8", *filter_args, ctx.remote(src)]
    res = ScanResult()
    try:
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                                env=ctx.env(), creationflags=_popen_flags())
    except FileNotFoundError:
        raise RsyncDlError(f"Programma non trovato: {argv[0]}") from None
    err_chunks: list[bytes] = []
    t = threading.Thread(target=lambda: err_chunks.append(proc.stderr.read()), daemon=True)  # type: ignore[union-attr]
    t.start()
    last = time.monotonic()
    assert proc.stdout is not None
    for raw in proc.stdout:
        if stop is not None and stop.is_set():
            res.cancelled = True
            _terminate(proc)
            break
        parsed = parse_list_line(_decode(raw))
        if not parsed:
            continue
        mode, size, _mtime, name = parsed
        if name == ".":
            continue
        top = name.split("/", 1)[0]
        if mode[0] == "d":
            res.dirs += 1
            res.per_child.setdefault(top, 0)
        else:
            res.files += 1
            if mode[0] == "-":
                res.total_bytes += size
                res.per_child[top] = res.per_child.get(top, 0) + size
        if on_progress and time.monotonic() - last > 0.5:
            last = time.monotonic()
            on_progress(res)
    rc = proc.wait()
    t.join(timeout=5)
    if not res.cancelled and rc not in (0, 24):
        raise RsyncDlError(f"Scansione di {path} fallita: " + explain_ssh_error(_decode(b"".join(err_chunks)), rc))
    if on_progress:
        on_progress(res)
    return res


# --------------------------------------------------------------------------- #
# Nextcloud                                                                     #
# --------------------------------------------------------------------------- #
_NC_DATADIR_RE = re.compile(r"""['"]datadirectory['"]\s*=>\s*['"]([^'"]+)['"]""")


def fetch_remote_file(ctx: SshContext, remote_path: str, max_bytes: int = 2_000_000) -> bytes | None:
    """Scarica un piccolo file remoto in memoria (via rsync, quindi anche con sudo)."""
    tmpdir = tempfile.mkdtemp(prefix="rsdl-f-")
    try:
        dest = os.path.join(tmpdir, "f")
        argv = [*ctx.rsync_base(), f"--max-size={max_bytes}", "--no-perms", ctx.remote(remote_path),
                ctx.backend.local_path(dest)]
        cp = ctx.run(argv, timeout=60)
        if cp.returncode != 0 or not os.path.isfile(dest):
            return None
        with open(dest, "rb") as fh:
            return fh.read()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


@dataclass
class NextcloudInfo:
    datadir: str = ""
    config_path: str = ""
    users: list[str] = field(default_factory=list)
    has_groupfolders: bool = False
    encryption_suspected: bool = False
    notes: list[str] = field(default_factory=list)


def nc_discover(ctx: SshContext, hint: str = "") -> NextcloudInfo:
    info = NextcloudInfo()
    datadir = hint.strip()
    if not datadir:
        for cfg in NC_CONFIG_CANDIDATES:
            data = fetch_remote_file(ctx, cfg)
            if data:
                m = _NC_DATADIR_RE.search(_decode(data))
                info.config_path = cfg
                if m:
                    datadir = m.group(1).rstrip("/")
                    info.notes.append(f"Data directory letta da {cfg}")
                    if "'encryption_enabled'" in _decode(data) or '"encryption_enabled"' in _decode(data):
                        info.encryption_suspected = True
                else:
                    # data directory predefinita: accanto a config/
                    datadir = posixpath.join(posixpath.dirname(posixpath.dirname(cfg)), "data")
                    info.notes.append(f"config.php trovato in {cfg} senza datadirectory: uso {datadir}")
                break
    candidates = [datadir] if datadir else list(NC_DATADIR_CANDIDATES)
    for cand in candidates:
        try:
            entries = list_dir(ctx, cand, timeout=60)
        except RsyncDlError as exc:
            if datadir:
                raise RsyncDlError(f"Data directory {cand} non leggibile: {exc}") from None
            continue
        names = {e.name for e in entries}
        if ".ocdata" in names or any(n.startswith("appdata_") for n in names):
            info.datadir = cand
            break
    if not info.datadir:
        raise RsyncDlError("Data directory di Nextcloud non trovata. Indicala a mano (vedi "
                           "'datadirectory' in config/config.php). Se è un'installazione Docker o "
                           "Snap, cerca il volume dei dati sull'host.")
    entries = list_dir(ctx, info.datadir)
    for e in entries:
        if not e.is_dir:
            continue
        if e.name == "__groupfolders":
            info.has_groupfolders = True
        elif e.name == "files_encryption":
            info.encryption_suspected = True
        elif not e.name.startswith("appdata_") and e.name not in ("files_external", "__groupfolders"):
            info.users.append(e.name)
    # un utente vero ha la sottocartella files/; controlliamo i primi per scartare cartelle estranee
    checked: list[str] = []
    for u in info.users[:200]:
        try:
            sub = {e.name for e in list_dir(ctx, posixpath.join(info.datadir, u), timeout=60)}
        except RsyncDlError:
            continue
        if "files_encryption" in sub:
            info.encryption_suspected = True
        if "files" in sub:
            checked.append(u)
    info.users = checked + info.users[200:]
    if info.encryption_suspected:
        info.notes.append("ATTENZIONE: sembra attiva la cifratura lato server. I file nella data directory "
                          "sono cifrati: prima di copiarli decifra con 'occ encryption:decrypt-all' "
                          "(serve spazio libero) oppure scaricali dal client Nextcloud.")
    info.notes.append("I file su storage esterni (SMB, S3...) non sono nella data directory.")
    return info


def nc_maintenance(ctx: SshContext, on: bool) -> str:
    occ = ctx.profile.nc_occ.strip()
    if not occ:
        raise RsyncDlError("Imposta nel profilo il comando occ, es.:\n"
                           "sudo -n -u www-data php /var/www/nextcloud/occ\n"
                           "(Docker: docker exec -u www-data nextcloud php occ ; Snap: sudo -n nextcloud.occ)")
    cp = ctx.run_remote(f"{occ} maintenance:mode {'--on' if on else '--off'}", timeout=120)
    out = (_decode(cp.stdout) + _decode(cp.stderr)).strip()
    if cp.returncode != 0:
        raise RsyncDlError("Comando occ fallito: " + explain_ssh_error(out, cp.returncode))
    return out


def nc_excludes_for(source: str, datadir: str, opts: TransferOptions, contents: bool = False) -> list[str]:
    """Regole --exclude ancorate alla radice del trasferimento per una sorgente nella data directory.

    Le regole del preset sono scritte relative alla data directory; qui vengono tradotte rispetto
    alla radice di rsync (la cartella padre della sorgente, oppure la sorgente stessa se 'contents').
    Una regola che colpirebbe la sorgente stessa o un suo antenato viene ignorata.
    """
    if not datadir or not opts.nc_preset:
        return []
    datadir = norm_remote_dir(datadir).rstrip("/")
    source = norm_remote_dir(source).rstrip("/")
    if source != datadir and not source.startswith(datadir + "/"):
        return []
    rel = "" if source == datadir else source[len(datadir) + 1:]
    rel_parts = rel.split("/") if rel else []
    patterns = list(NC_EXCLUDES_BASE)
    if opts.nc_skip_trash:
        patterns += NC_EXCLUDES_TRASH
    if opts.nc_skip_versions:
        patterns += NC_EXCLUDES_VERSIONS
    rules: list[str] = []
    prefix = "/" if contents else "/" + posixpath.basename(source) + "/"
    if not contents and source == datadir and source == "":
        prefix = "/"
    for pat in patterns:
        is_dir = pat.endswith("/")
        parts = pat.strip("/").split("/")
        if len(parts) <= len(rel_parts):
            continue
        if all(fnmatch.fnmatchcase(rel_parts[i], parts[i]) for i in range(len(rel_parts))):
            rest = "/".join(parts[len(rel_parts):])
            rules.append(prefix + rest + ("/" if is_dir else ""))
    rules += list(NC_EXCLUDES_ANYWHERE)
    return rules


def nc_is_excluded(path: str, datadir: str, opts: TransferOptions) -> bool:
    """True se il preset Nextcloud esclude proprio questo percorso (es. alice/cache)."""
    if not datadir or not opts.nc_preset:
        return False
    datadir = norm_remote_dir(datadir).rstrip("/")
    path = norm_remote_dir(path).rstrip("/")
    if not path.startswith(datadir + "/"):
        return False
    parts_r = path[len(datadir) + 1:].split("/")
    patterns = list(NC_EXCLUDES_BASE)
    if opts.nc_skip_trash:
        patterns += NC_EXCLUDES_TRASH
    if opts.nc_skip_versions:
        patterns += NC_EXCLUDES_VERSIONS
    for pat in patterns:
        parts = pat.strip("/").split("/")
        if len(parts) == len(parts_r) and all(fnmatch.fnmatchcase(a, b) for a, b in zip(parts_r, parts)):
            return True
    return any(fnmatch.fnmatchcase(parts_r[-1], p) for p in NC_EXCLUDES_ANYWHERE)


# --------------------------------------------------------------------------- #
# Lavori di trasferimento                                                       #
# --------------------------------------------------------------------------- #
# Esempio: "    557,580,288  21%   26.54MB/s    0:01:10 (xfr#3, to-chk=15/42)"
_PROGRESS_RE = re.compile(
    r"^\s*([\d,.]+)\s+(\d{1,3})%\s+(\S+/s)\s+(\d+:\d\d:\d\d)"
    r"(?:\s+\(xfr#(\d+),\s*(?:ir|to)-chk=(\d+)/(\d+)\))?"
)


@dataclass
class Progress:
    bytes_done: int = 0
    percent: int = 0
    speed: str = ""
    eta: str = ""
    files_done: int = 0
    to_check: int = 0
    total_files: int = 0
    current_file: str = ""


def parse_progress(line: str) -> Progress | None:
    m = _PROGRESS_RE.match(line)
    if not m:
        return None
    b, pct, speed, eta, xfr, chk, tot = m.groups()
    return Progress(
        bytes_done=int(b.replace(",", "").replace(".", "")), percent=int(pct), speed=speed, eta=eta,
        files_done=int(xfr or 0), to_check=int(chk or 0), total_files=int(tot or 0),
    )


@dataclass
class JobResult:
    status: str          # done | warning | failed | cancelled
    rc: int
    message: str
    attempts: int
    elapsed: float
    log_path: str = ""


def _terminate(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        if IS_WINDOWS:
            proc.terminate()
        else:
            proc.send_signal(signal.SIGTERM)  # rsync salva il parziale in --partial-dir
        proc.wait(timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        try:
            proc.kill()
        except OSError:
            pass


class TransferJob:
    """Un download: una o più sorgenti remote verso una cartella locale."""

    _ids = 0
    _ids_lock = threading.Lock()

    def __init__(self, sources: Sequence[str], dest_dir: str, label: str = "", contents: bool = False,
                 extra_filters: Sequence[str] = (), size_hint: int | None = None):
        with TransferJob._ids_lock:
            TransferJob._ids += 1
            self.id = TransferJob._ids
        if not sources:
            raise RsyncDlError("Nessuna sorgente selezionata.")
        self.sources = [norm_remote_dir(s) for s in sources]
        self.dest_dir = str(dest_dir)
        self.contents = contents            # True = copia il contenuto (sorgente con / finale)
        self.extra_filters = list(extra_filters)
        self.label = label or (posixpath.basename(self.sources[0].rstrip("/")) or self.sources[0])
        self.size_hint = size_hint
        self.status = "queued"
        self.progress = Progress()
        self.result: JobResult | None = None
        self._proc: subprocess.Popen | None = None
        self._stop = threading.Event()
        self._pause = False

    # -- costruzione del comando -------------------------------------------- #
    def build_argv(self, ctx: SshContext, opts: TransferOptions, log_file: str | None = None,
                   verify: bool = False) -> list[str]:
        b = ctx.backend
        argv = ctx.rsync_base()
        if opts.preserve:
            argv.append("-a")
        else:
            argv += ["-rlt"]  # ricorsivo, link simbolici, date: i permessi seguono l'umask locale
        if opts.acls_xattrs:
            argv += ["-A", "-X"]
        argv += ["-8", "--outbuf=L"]
        if verify:
            argv += ["--dry-run", "--checksum", "--itemize-changes", "--out-format=%i %n"]
        else:
            argv += [f"--partial-dir={opts.partial_dir}", "--info=progress2,name1,stats2", "--no-h"]
            if opts.full_scan:
                argv.append("--no-inc-recursive")
            if opts.append_verify:
                argv.append("--append-verify")
            if opts.checksum:
                argv.append("--checksum")
            if opts.whole_file:
                argv.append("--whole-file")
            if opts.compress:
                argv.append("--compress")  # rsync >= 3.2 negozia zstd/lz4 da solo
            if opts.preallocate:
                argv.append("--preallocate")
            if opts.bwlimit.strip():
                argv.append(f"--bwlimit={check_bwlimit(opts.bwlimit)}")
            if opts.dry_run:
                argv.append("--dry-run")
            if log_file:
                argv.append(f"--log-file={b.local_path(log_file)}")
        if opts.timeout:
            argv.append(f"--timeout={int(opts.timeout)}")
        for rule in self.extra_filters:
            argv.append(rule)
        datadir = ctx.profile.nc_datadir
        seen = set()
        for src in self.sources:
            for rule in nc_excludes_for(src, datadir, opts, contents=self.contents):
                if rule not in seen:
                    seen.add(rule)
                    argv.append(f"--exclude={rule}")
        for pat in opts.excludes:
            if pat.strip():
                argv.append(f"--exclude={pat.strip()}")
        if opts.extra_args.strip():
            argv += shlex.split(opts.extra_args)
        argv.append("--")
        for i, src in enumerate(self.sources):
            s = src.rstrip("/") + ("/" if self.contents else "")
            if s == "":
                s = "/"
            argv.append(ctx.remote(s) if i == 0 else ":" + s)
        argv.append(b.local_path(self.dest_dir).rstrip("/") + "/")
        return argv

    # -- controllo ---------------------------------------------------------- #
    def stop(self, pause: bool = False) -> None:
        self._pause = pause
        self._stop.set()
        proc = self._proc
        if proc is not None:
            threading.Thread(target=_terminate, args=(proc,), daemon=True).start()

    def reset_for_resume(self) -> None:
        self._stop.clear()
        self._pause = False
        self.status = "queued"
        self.result = None

    # -- esecuzione ---------------------------------------------------------- #
    def _run_once(self, argv: list[str], ctx: SshContext,
                  on_progress: Callable[[TransferJob], None], on_line: Callable[[TransferJob, str], None]) -> int:
        try:
            self._proc = subprocess.Popen(
                argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                env=ctx.env(), bufsize=0, creationflags=_popen_flags(),
            )
        except FileNotFoundError:
            raise RsyncDlError(f"Programma non trovato: {argv[0]}") from None
        proc = self._proc
        assert proc.stdout is not None
        buf = b""
        last_emit = 0.0
        fd = proc.stdout.fileno()
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            buf += chunk
            parts = re.split(rb"[\r\n]", buf)
            buf = parts.pop()
            for raw in parts:
                line = _decode(raw).rstrip()
                if not line:
                    continue
                prog = parse_progress(line)
                if prog:
                    prog.current_file = self.progress.current_file
                    self.progress = prog
                    now = time.monotonic()
                    if now - last_emit > 0.25:
                        last_emit = now
                        on_progress(self)
                else:
                    if not line.startswith(" ") and not line.endswith("/"):
                        self.progress.current_file = line
                    on_line(self, line)
        if buf.strip():
            on_line(self, _decode(buf).rstrip())
        rc = proc.wait()
        self._proc = None
        on_progress(self)
        return rc

    def run(self, ctx: SshContext, opts: TransferOptions,
            on_progress: Callable[[TransferJob], None] = lambda j: None,
            on_line: Callable[[TransferJob, str], None] = lambda j, s: None,
            on_status: Callable[[TransferJob], None] = lambda j: None) -> JobResult:
        t0 = time.monotonic()
        try:
            os.makedirs(self.dest_dir, exist_ok=True)
        except OSError as exc:
            self.status = "failed"
            self.result = JobResult("failed", -1, f"Impossibile creare {self.dest_dir}: {exc}", 0, 0.0)
            on_status(self)
            return self.result
        stamp = time.strftime("%Y%m%d-%H%M%S")
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", self.label)[:60] or "job"
        log_file = str(log_dir() / f"{stamp}-{self.id:03d}-{safe}.log")
        argv = self.build_argv(ctx, opts, log_file=log_file)
        on_line(self, "$ " + " ".join(shlex.quote(a) for a in argv))
        attempts = 0
        rc = -1
        retried_once = False
        wait = opts.retry_wait
        while True:
            attempts += 1
            self.status = "running"
            on_status(self)
            rc = self._run_once(argv, ctx, on_progress, on_line)
            if self._stop.is_set():
                self.status = "paused" if self._pause else "cancelled"
                msg = "In pausa: riprendendo, rsync continua dai file parziali." if self._pause else "Annullato."
                self.result = JobResult(self.status, rc, msg, attempts, time.monotonic() - t0, log_file)
                on_status(self)
                return self.result
            if rc == 0:
                status, msg = "done", "Completato" + (" (prova, nessun file scritto)" if opts.dry_run else "")
                break
            if rc in WARNING_EXIT:
                status, msg = "warning", "Completato con avvisi: " + RSYNC_EXIT[rc]
                break
            retry = rc in RETRYABLE_EXIT or (rc in RETRY_ONCE_EXIT and not retried_once)
            if rc in RETRY_ONCE_EXIT:
                retried_once = True
            if not retry or attempts > opts.retries:
                status = "warning" if rc == 23 else "failed"
                msg = f"Errore rsync {rc}: {RSYNC_EXIT.get(rc, 'sconosciuto')}"
                if rc == 23:
                    msg += " - controlla nel log i file non letti"
                break
            self.status = "retrying"
            on_status(self)
            on_line(self, f"!! rsync uscito con {rc} ({RSYNC_EXIT.get(rc, '?')}). "
                          f"Nuovo tentativo {attempts}/{opts.retries} tra {wait} s...")
            if self._stop.wait(wait):
                continue  # gestito all'inizio del ciclo successivo come annullamento
            wait = min(wait * 2, 300)
        self.status = status
        self.result = JobResult(status, rc, msg, attempts, time.monotonic() - t0, log_file)
        on_status(self)
        return self.result

    def verify(self, ctx: SshContext, opts: TransferOptions,
               on_line: Callable[[TransferJob, str], None] = lambda j, s: None) -> tuple[int, list[str]]:
        """Passaggio a checksum in sola lettura: restituisce (numero differenze, prime righe)."""
        argv = self.build_argv(ctx, opts, verify=True)
        cp = ctx.run(argv, timeout=None)
        if cp.returncode not in (0, 24):
            raise RsyncDlError("Verifica fallita: " + explain_ssh_error(_decode(cp.stderr), cp.returncode))
        diffs = []
        for line in _decode(cp.stdout).splitlines():
            # ">f" = file da trasferire (diverso o mancante); ignora le sole date delle cartelle
            if line.startswith((">f", "cL")):
                diffs.append(line)
        for d in diffs[:50]:
            on_line(self, "≠ " + d)
        return len(diffs), diffs[:50]


def split_job(ctx: SshContext, source: str, dest_dir: str, scan: ScanResult | None = None,
              opts: TransferOptions | None = None) -> list[TransferJob]:
    """Divide una cartella in un lavoro per sottocartella + uno per i file sciolti.

    I lavori sono ordinati dal più grande al più piccolo, così i rsync paralleli finiscono
    insieme. La destinazione è la stessa che avrebbe il download della cartella intera.
    """
    source = norm_remote_dir(source).rstrip("/") or "/"
    entries = list_dir(ctx, source)
    base = posixpath.basename(source) or "root"
    target = os.path.join(dest_dir, base)
    sizes = scan.per_child if scan else {}
    jobs: list[TransferJob] = []
    datadir = ctx.profile.nc_datadir
    if opts is not None:
        # i figli esclusi dal preset (es. alice/cache) non diventano lavori a sé
        entries = [e for e in entries if not nc_is_excluded(e.path, datadir, opts)]
    for e in entries:
        if e.is_dir:
            jobs.append(TransferJob([e.path], target, label=f"{base}/{e.name}", size_hint=sizes.get(e.name)))
    if any(not e.is_dir for e in entries):
        loose = sum(sizes.get(e.name, e.size) for e in entries if not e.is_dir)
        jobs.append(TransferJob([source], target, label=f"{base}/ (file sciolti)", contents=True,
                                extra_filters=["--exclude=/*/"], size_hint=loose))
    if not jobs:
        jobs.append(TransferJob([source], dest_dir, label=base))
    jobs.sort(key=lambda j: -(j.size_hint or 0))
    return jobs


def check_free_space(dest_dir: str, needed: int) -> str | None:
    """Messaggio di avviso se lo spazio libero locale sembra insufficiente."""
    p = Path(dest_dir)
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        free = shutil.disk_usage(str(p)).free
    except OSError:
        return None
    if needed > free:
        return (f"Spazio libero insufficiente in {p}: servono circa {human_size(needed)}, "
                f"disponibili {human_size(free)} (i file già presenti non vengono riscaricati).")
    return None


# --------------------------------------------------------------------------- #
# Configurazione persistente                                                    #
# --------------------------------------------------------------------------- #
@dataclass
class AppConfig:
    profiles: list[Profile] = field(default_factory=list)
    options: TransferOptions = field(default_factory=TransferOptions)
    theme: str = "system"           # system | light | medium | dark
    last_profile: str = ""
    last_local_dir: str = ""
    backend_kind: str = ""          # vuoto = automatico
    custom_rsync: str = ""
    custom_ssh: str = ""
    animations: bool = True

    @staticmethod
    def path() -> Path:
        return config_dir() / "config.json"

    @classmethod
    def load(cls) -> AppConfig:
        p = cls.path()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError):
            # config illeggibile: la mettiamo da parte invece di perderla
            try:
                p.replace(p.with_suffix(".broken.json"))
            except OSError:
                pass
            return cls()
        cfg = cls()
        cfg.profiles = [Profile.from_dict(x) for x in data.get("profiles", []) if isinstance(x, dict)]
        cfg.options = TransferOptions.from_dict(data.get("options", {}) or {})
        for k in ("theme", "last_profile", "last_local_dir", "backend_kind", "custom_rsync", "custom_ssh"):
            if isinstance(data.get(k), str):
                setattr(cfg, k, data[k])
        cfg.animations = bool(data.get("animations", True))
        return cfg

    def save(self) -> None:
        data = {
            "app": APP_NAME, "version": __version__,
            "profiles": [p.to_dict() for p in self.profiles],
            "options": self.options.to_dict(),
            "theme": self.theme, "last_profile": self.last_profile, "last_local_dir": self.last_local_dir,
            "backend_kind": self.backend_kind, "custom_rsync": self.custom_rsync, "custom_ssh": self.custom_ssh,
            "animations": self.animations,
        }
        atomic_write_text(self.path(), json.dumps(data, indent=2, ensure_ascii=False))

    def find_profile(self, name: str) -> Profile | None:
        for p in self.profiles:
            if p.name == name:
                return p
        return None


def pick_backend(cfg: AppConfig) -> Backend:
    backends = detect_backends(cfg.custom_rsync, cfg.custom_ssh, cfg.backend_kind if cfg.custom_rsync else "")
    if cfg.backend_kind and not cfg.custom_rsync:
        preferred = [b for b in backends if b.kind == cfg.backend_kind]
        backends = preferred + [b for b in backends if b.kind != cfg.backend_kind]
    if not backends:
        raise RsyncDlError(backend_help())
    b = backends[0]
    if cfg.custom_ssh and not cfg.custom_rsync:
        b.ssh_argv = [cfg.custom_ssh] if os.path.exists(cfg.custom_ssh) else shlex.split(
            cfg.custom_ssh, posix=not IS_WINDOWS)
    return b


def iter_lines(text: str) -> Iterable[str]:
    for line in text.splitlines():
        if line.strip():
            yield line
