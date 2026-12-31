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
  (cwRsync, MSYS2 o WSL, con conversione automatica dei percorsi);
* scrive anche su altre destinazioni senza passare dal disco locale (vedi dest.py).

Non cancella mai nulla in locale né sul server: non usa ``--delete``.

Dipendenze: Python 3.9+, rsync >= 3.1 in locale, OpenSSH client, rsync sul server.

Changelog
---------
1.5.0 - 2026-12-31
    Aggiunto: connessione da un solo campo (utente@server, utente@server:porta, ssh://..., anche il
    comando «ssh utente@server -p 2222» incollato così com'è) con i server già usati ricordati da
    soli e gli host di ~/.ssh/config proposti nell'elenco; la password viene chiesta solo se serve.
    Aggiunto: sudo proposto dal programma quando una cartella non si può leggere (controlla prima
    che «sudo -n rsync» funzioni) e ricordato per quel server.
    Aggiunto: Nextcloud riconosciuto da solo dopo la connessione, con un avviso nel pannello del
    server per aprire i dati o scegliere gli utenti; la ricerca usa poche chiamate rsync in tutto.
    Aggiunto: regolazione automatica di compressione e trasferimenti simultanei in base alla rete
    (locale o Internet); le opzioni tecniche sono raccolte sotto «Opzioni avanzate».
    Corretto: su Windows con cwRsync e MSYS2 la chiave del server viene salvata in
    %USERPROFILE%/.ssh/known_hosts (prima poteva non essere salvata affatto) e le chiavi
    personali di quella cartella vengono trovate da sole.
    Corretto: su Windows Pausa, Annulla e la chiusura del programma fermano davvero rsync (prima un
    processo figlio continuava a scaricare) e il file a metà viene messo da parte per la ripresa.
    Corretto: su Windows «rsyncdl» non va più in errore quando l'output è rediretto su file o pipe.
    Aggiunto: campo della password accanto all'indirizzo, per chi non usa le chiavi SSH; su Windows
    la password funziona anche con cwRsync e MSYS2 (ssh la chiede all'eseguibile «rsyncdl»).
    Aggiunto: con la regolazione automatica, le cartelle da 1 GiB in su si dividono da sole in pochi
    trasferimenti paralleli di peso simile (sottocartelle raggruppate, coda corta).
    Aggiunto: la coda dei download verso cartelle locali si salva e si ritrova al riavvio; alla
    connessione il programma propone di riprenderli. I download restano legati al loro server.
    Modificato: Pausa, Riprendi e Annulla agiscono su tutta la coda se non c'è una selezione; a
    coda finita un pulsante apre la cartella di destinazione; testi dell'interfaccia semplificati.
    Corretto: se la chiave del server cambia durante un trasferimento, l'errore lo dice; la coda
    mostra tutte le colonne anche a finestra stretta.
    Provato: su Linux (test automatici e un vero server SSH) e su Windows 11 con MSYS2 e cwRsync
    (password anche dal programma compilato, chiave del server, pausa e ripresa, cartella oltre
    1 GiB). Non provato: WSL, il programma compilato per Windows insieme a cwRsync, la versione
    compilata per macOS oltre ai controlli automatici, un server raggiunto via Internet.

1.4.1 - 2026-12-03
    Corretto: avanzamento con rsync 3.5.2 e successivi, che scrivono le unità nei valori
    (es. «782,448B», «113,295B/s»); a trasferimento riuscito l'avanzamento va sempre al 100%.
    Corretto (macOS): build.sh senza «timeout», data dei file con touch BSD, percorsi /private.
    Aggiunto: workflow GitHub Actions con test, build per 5 piattaforme e release sui tag.

1.4.0 - 2026-12-03
    Aggiunto: ripresa dei file grandi verso qualsiasi server WebDAV che la permetta, con il
    metodo scelto interrogando il server: protocollo TUS, SabreDAV PATCH (append) oppure PUT con
    Content-Range (attivato solo se una prova su un file temporaneo dimostra che funziona, come
    con Apache mod_dav). Invio a segmenti da 16 MiB: ogni segmento confermato resta acquisito.

1.3.0 - 2026-12-02
    Aggiunto: ripresa dei file grandi verso S3 e compatibili tramite upload multipart (le parti
    già caricate restano sul server e si riparte dalla prima mancante), firma AWS SigV4 con la
    sola libreria standard, data salvata come X-Amz-Meta-Mtime (come rclone). Annullando un
    trasferimento l'upload multipart viene abortito, per non lasciare parti a pagamento.
    Modificato: dimensione delle parti S3 adattiva (minimo 5 MiB, al massimo 1000 parti per file).

1.2.0 - 2026-12-02
    Aggiunto: ripresa dei file grandi anche con rclone (resume.py). FTP/FTPS con SIZE+APPE,
    SFTP con shell con «cat >>» via SSH, WebDAV Nextcloud con l'upload a blocchi v2; la sorgente
    si legge da un punto preciso con «rclone cat --offset». Soglia configurabile; i file piccoli
    restano a rclone. «Prova destinazione» indica se la ripresa è disponibile.
    Corretto: la cartella radice FTP viene creata prima della copia (alcuni rclone la rifiutano).

1.1.0 - 2026-12-02
    Aggiunto: destinazioni remote senza passare dal disco locale. Server SSH (rsync lanciato
    sulla destinazione, copia diretta o ponte con tunnel SSH), share SMB/NFS montate o UNC con
    opzioni adatte al filesystem, SFTP, FTP/FTPS, WebDAV, S3, SMB non montate e remote rclone
    (rclone in streaming, lettura dalla VM via SFTP anche con sudo). Destinazioni salvate,
    prova della destinazione, indirizzi rapidi (smb://, sftp://, s3://...) anche da CLI.
    Modificato: ciclo di trasferimento comune a tutti i trasporti; rilevamento del filesystem
    di destinazione (SMB, FAT, exFAT, NTFS) con --modify-window e link saltati.

1.0.0 - 2026-12-02
    Aggiunto: prima versione. Backend Linux/macOS/cwRsync/MSYS2/WSL, navigazione
    remota via rsync --list-only, coda di download con retry e ripresa, divisione
    parallela, preset e strumenti Nextcloud, verifica a checksum, profili salvati,
    interfaccia in italiano e inglese, temi Chiaro/Intermedio/Scuro/Alto contrasto.
"""

from __future__ import annotations

import dataclasses
import fnmatch
import ipaddress
import json
import os
import posixpath
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .i18n import N_, _

APP_NAME = "RsyncDownloader"
APP_ID = "rsyncdl"
__version__ = "1.5.0"
__build_date__ = "2026-12-31"

IS_WINDOWS = os.name == "nt"
IS_MACOS = sys.platform == "darwin"

# Significato dei codici di uscita di rsync (man rsync, sezione EXIT VALUES).
# 255 non è di rsync: è ssh che non riesce a collegarsi o ad autenticarsi.
RSYNC_EXIT = {
    0: N_("completato"),
    1: N_("errore di sintassi o di utilizzo"),
    2: N_("protocollo incompatibile"),
    3: N_("errore nella selezione di file o cartelle in ingresso/uscita"),
    4: N_("azione non supportata (opzione non disponibile su uno dei due lati?)"),
    5: N_("errore all'avvio del protocollo client-server"),
    10: N_("errore di I/O sul socket (rete caduta?)"),
    11: N_("errore di I/O su file (disco pieno o permessi?)"),
    12: N_("errore nel flusso dati del protocollo (connessione interrotta?)"),
    13: N_("errore nella diagnostica del programma"),
    14: N_("errore nel codice IPC"),
    20: N_("interrotto da segnale (annullato)"),
    21: N_("errore restituito da waitpid()"),
    22: N_("errore di allocazione memoria"),
    23: N_("trasferimento parziale: alcuni file non sono stati letti (permessi?)"),
    24: N_("trasferimento parziale: alcuni file sono spariti durante la copia"),
    25: N_("raggiunto il limite --max-delete"),
    30: N_("timeout durante l'invio/ricezione dati"),
    35: N_("timeout in attesa della connessione"),
    127: N_("comando non trovato (rsync assente sul server o nel PATH?)"),
    255: N_("errore SSH (host irraggiungibile, autenticazione o chiave host)"),
}
# Codici per cui ha senso riprovare: rete, timeout, SSH caduto.
RETRYABLE_EXIT = {5, 10, 11, 12, 14, 30, 35, 255}
# 23 si riprova una volta sola: spesso sono permessi, ma può essere un file bloccato.
RETRY_ONCE_EXIT = {23}
# 24 (file spariti durante la copia) è normale su un Nextcloud in uso: esito con avviso.
WARNING_EXIT = {24}


def exit_text(rc: int) -> str:
    return _(RSYNC_EXIT[rc]) if rc in RSYNC_EXIT else _("codice di uscita {rc}", rc=rc)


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


class AuthError(RsyncDlError):
    """SSH ha rifiutato chiave o password: l'interfaccia può chiedere la password e riprovare."""


class PermissionDenied(RsyncDlError):
    """La cartella remota non è leggibile da questo utente: l'interfaccia può proporre sudo."""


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


def _win_convert(p: str, drive_prefix: str, allow_unc: bool = True) -> str:
    m = _DRIVE_RE.match(p)
    if m:
        rest = m.group(2).replace("\\", "/")
        return f"{drive_prefix}{m.group(1).lower()}/{rest}".rstrip("/") or "/"
    if p.startswith(("\\\\", "//")):
        if not allow_unc:
            raise RsyncDlError(_(
                "Con il backend WSL le cartelle di rete UNC (\\\\server\\share) non sono "
                "raggiungibili direttamente: mappale come lettera di unità (es. Z:) "
                "oppure usa il backend cwRsync."))
        return "//" + p.lstrip("\\/").replace("\\", "/")
    return p.replace("\\", "/")


def win_to_cygdrive(p: str) -> str:
    """C:\\Users\\a b -> /cygdrive/c/Users/a b ; \\\\srv\\share\\x -> //srv/share/x"""
    return _win_convert(p, "/cygdrive/")


def win_to_msys(p: str) -> str:
    return _win_convert(p, "/")


def win_to_wsl(p: str) -> str:
    return _win_convert(p, "/mnt/", allow_unc=False)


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
        # ssh chiede la password a un programma (SSH_ASKPASS): con ssh POSIX nativo è un piccolo
        # script shell; con cwRsync e MSYS2 su Windows è l'eseguibile «rsyncdl» di questo programma.
        # Con WSL ssh gira dentro Linux e non può lanciare un programma Windows: solo chiavi.
        if self.kind == "native" and not IS_WINDOWS:
            return True
        return self.kind in ("cwrsync", "msys2") and askpass_program() is not None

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


def askpass_program() -> str | None:
    """L'eseguibile «rsyncdl» che ssh può lanciare per farsi dare la password (vedi cli.main).

    Serve dove non c'è una shell per eseguire uno script, cioè su Windows: sta accanto
    all'eseguibile del programma (versione compilata) oppure tra gli script dell'ambiente Python.
    """
    exe = Path(sys.executable).resolve()
    names = ("rsyncdl.exe", "rsyncdl") if IS_WINDOWS else ("rsyncdl",)
    # versione compilata a cartelle: <dist>/RsyncDownloader/RsyncDownloader.exe e <dist>/rsyncdl/rsyncdl.exe
    for folder in (exe.parent, exe.parent / "Scripts", exe.parent / "bin", exe.parent.parent / "rsyncdl"):
        for name in names:
            cand = folder / name
            if cand.is_file() and cand != exe:
                return str(cand)
    if getattr(sys, "frozen", False) and exe.stem.lower() == "rsyncdl":
        return str(exe)
    return shutil.which("rsyncdl")


def askpass_main() -> int | None:
    """Se questo processo è stato lanciato da ssh per avere la password, la stampa ed esce (0)."""
    if os.environ.get("RSYNCDL_ASKPASS") != "1":
        return None
    sys.stdout.write(os.environ.get("RSYNCDL_SSH_PASS", "") + "\n")
    sys.stdout.flush()
    return 0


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
    except (FileNotFoundError, PermissionError):
        raise RsyncDlError(_("rsync non trovato: {path}", path=argv[0])) from None
    except subprocess.TimeoutExpired:
        raise RsyncDlError(_("rsync non risponde: {cmd}", cmd=" ".join(argv))) from None
    out = _decode(cp.stdout + cp.stderr)
    first = out.strip().splitlines()[0] if out.strip() else ""
    if "openrsync" in out.lower():
        raise RsyncDlError(_(
            "Trovato openrsync (il rsync di sistema di macOS 15.4+), che non supporta "
            "--partial-dir, --info=progress2, --log-file e altre opzioni necessarie. "
            "Installa rsync 3.x con Homebrew: brew install rsync"))
    m = _RSYNC_VER_RE.search(out)
    if not m:
        raise RsyncDlError(_("Output di 'rsync --version' non riconosciuto: {text}", text=repr(first)))
    ver = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if ver < (3, 1, 0):
        raise RsyncDlError(_(
            "rsync {ver} è troppo vecchio: serve 3.1.0 o successivo (su macOS: brew install rsync).",
            ver=".".join(map(str, ver))))
    return ver, first


def _windows_candidates() -> list[Backend]:
    """Possibili backend su Windows, nell'ordine di preferenza."""
    cands: list[Backend] = []
    pf = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432")]
    cw_dirs = [Path(p) / "cwRsync" / "bin" for p in pf if p]
    cw_dirs += [Path("C:/cwrsync/bin"), Path("C:/cwRsync/bin")]
    choco = os.environ.get("ChocolateyInstall", "C:/ProgramData/chocolatey")
    cw_dirs += [Path(choco) / "lib" / "rsync" / "tools" / "bin"]  # choco install rsync
    home = os.environ.get("USERPROFILE") or str(Path.home())
    path_env = os.environ.get("PATH", "")
    for d in cw_dirs:
        if (d / "rsync.exe").is_file() and (d / "ssh.exe").is_file():
            cands.append(Backend(
                "cwrsync", [str(d / "rsync.exe")], [str(d / "ssh.exe")],
                env={"PATH": str(d) + os.pathsep + path_env, "HOME": home},
                label=f"cwRsync ({d})",
            ))
    for root in ("C:/msys64", "C:/tools/msys64", os.environ.get("MSYS2_ROOT", "")):
        if not root:
            continue
        d = Path(root) / "usr" / "bin"
        if (d / "rsync.exe").is_file() and (d / "ssh.exe").is_file():
            cands.append(Backend(
                "msys2", [str(d / "rsync.exe")], [str(d / "ssh.exe")],
                env={"PATH": str(d) + os.pathsep + path_env, "MSYS2_ARG_CONV_EXCL": "*", "MSYS_NO_PATHCONV": "1"},
                label=f"MSYS2 ({d})",
            ))
    wsl = shutil.which("wsl.exe") or shutil.which("wsl")
    if wsl:
        cands.append(Backend("wsl", [wsl, "-e", "rsync"], [wsl, "-e", "ssh"], label="WSL"))
    path_rsync = shutil.which("rsync.exe") or shutil.which("rsync")
    if path_rsync:
        d = Path(path_rsync).parent
        kind = "msys2" if (d / "msys-2.0.dll").exists() else "cwrsync"
        ssh = d / "ssh.exe"
        cands.append(Backend(
            kind, [path_rsync], [str(ssh) if ssh.is_file() else "ssh"],
            env={"PATH": str(d) + os.pathsep + path_env, "HOME": home, "MSYS2_ARG_CONV_EXCL": "*"},
            label=f"PATH ({d})",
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


def _split_cmd(value: str) -> list[str]:
    """Un percorso esistente si usa così com'è (anche con spazi); altrimenti è un comando con argomenti."""
    if os.path.exists(value):
        return [value]
    return shlex.split(value, posix=not IS_WINDOWS)


def detect_backends(custom_rsync: str = "", custom_ssh: str = "", kind: str = "") -> list[Backend]:
    """Backend utilizzabili (rsync verificato), il primo è il consigliato."""
    if custom_rsync:
        k = kind or ("cwrsync" if IS_WINDOWS else "native")
        b = Backend(k, _split_cmd(custom_rsync), _split_cmd(custom_ssh) if custom_ssh else ["ssh"],
                    label=f"custom ({custom_rsync})")
        if k in ("cwrsync", "msys2"):
            d = str(Path(b.rsync_argv[0]).parent)
            b.env = {"PATH": d + os.pathsep + os.environ.get("PATH", ""),
                     "HOME": os.environ.get("USERPROFILE") or str(Path.home()),
                     "MSYS2_ARG_CONV_EXCL": "*"}
        cands = [b]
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
        return _("Nessun rsync utilizzabile trovato. Su Windows installa UNA di queste opzioni:\n"
                 " - cwRsync (consigliato, include ssh.exe): https://www.itefix.net/cwrsync\n"
                 "   oppure: choco install rsync\n"
                 " - MSYS2: pacman -S rsync openssh\n"
                 " - WSL: wsl --install, poi nella distro: sudo apt install rsync openssh-client")
    if IS_MACOS:
        return _("Nessun rsync 3.x trovato. Installa con Homebrew: brew install rsync")
    return _("Nessun rsync trovato. Installa con il gestore pacchetti della tua distro, es.:\n"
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
        host = self.host.strip()
        if not host:
            raise RsyncDlError(_("Inserisci l'host (nome o indirizzo IP della VM)."))
        if any(c.isspace() for c in host) or host.startswith("-"):
            raise RsyncDlError(_("Host non valido."))
        if self.user.strip().startswith("-") or any(c.isspace() for c in self.user.strip()):
            raise RsyncDlError(_("Nome utente non valido."))
        if not (0 < int(self.port) < 65536):
            raise RsyncDlError(_("Porta non valida (1-65535)."))
        if self.identity and not Path(self.identity).expanduser().is_file():
            raise RsyncDlError(_("La chiave privata non esiste: {path}", path=self.identity))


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
    resume_large: bool = True    # rclone: ripresa dei file grandi con i comandi del protocollo
    resume_threshold_mb: int = 64  # rclone: da questa dimensione un file usa la ripresa
    partial_dir: str = ".rsync-partial"
    extra_args: str = ""         # opzioni rsync aggiuntive (esperti)
    auto_tune: bool = True       # GUI: compressione e trasferimenti simultanei scelti in base alla rete

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> TransferOptions:
        names = {f.name for f in dataclasses.fields(cls)}
        o = cls(**{k: v for k, v in d.items() if k in names})
        if d and "auto_tune" not in d:
            # configurazione salvata da una versione precedente: la regolazione automatica si attiva
            # solo se le due opzioni che governa erano rimaste ai valori predefiniti
            o.auto_tune = not o.compress and int(o.parallel or 1) == 1
        o.parallel = max(1, min(16, int(o.parallel or 1)))
        o.retries = max(0, int(o.retries))
        o.retry_wait = max(1, int(o.retry_wait))
        o.timeout = max(0, int(o.timeout))
        o.resume_threshold_mb = max(1, int(o.resume_threshold_mb))
        return o


_BWLIMIT_RE = re.compile(r"^\d+(\.\d+)?[KkMmGg]?$")


def check_bwlimit(v: str) -> str:
    v = (v or "").strip()
    if v and not _BWLIMIT_RE.match(v):
        raise RsyncDlError(_("Limite di banda non valido: usa un numero in KiB/s o con suffisso K/M/G (es. 20M)."))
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
            raise RsyncDlError(_("Valore non supportato nelle opzioni ssh (apici misti): {value}", value=arg))
        return f'"{arg}"'
    return f"'{arg}'"


WINDOWS_DEFAULT_KEYS = ("id_ed25519", "id_ecdsa", "id_rsa")


def windows_home_ssh_opts(backend: Backend, has_identity: bool, home: str = "") -> list[str]:
    """Opzioni per far usare a ssh di cwRsync/MSYS2 la cartella .ssh dell'utente Windows.

    Quegli ssh ignorano HOME e cercano known_hosts e chiavi in /home/<utente> dentro la loro
    installazione, che spesso non esiste: la chiave del server non verrebbe mai salvata (quindi
    un server cambiato non verrebbe segnalato) e le chiavi di %USERPROFILE%/.ssh non si
    troverebbero. Vanno in coda: per ssh vale la prima opzione, quindi quelle dell'utente vincono.
    """
    if backend.kind not in ("cwrsync", "msys2"):
        return []
    sshdir = Path(home or os.environ.get("USERPROFILE") or Path.home()) / ".ssh"
    try:
        sshdir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return []
    known = backend.local_path(str(sshdir / "known_hosts"))
    if re.search(r"\s", known):
        known = f'"{known}"'  # ssh separa più file con gli spazi: un percorso con spazi va tra virgolette
    opts = ["-o", "UserKnownHostsFile=" + known]
    if not has_identity:
        for name in WINDOWS_DEFAULT_KEYS:
            if (sshdir / name).is_file():
                opts += ["-i", backend.local_path(str(sshdir / name))]
    return opts


class SshContext:
    """Costruisce i comandi ssh/rsync per un profilo e gestisce multiplexing e password."""

    def __init__(self, profile: Profile, backend: Backend):
        profile.validate()
        self.profile = profile
        self.backend = backend
        tmp_base = "/tmp" if os.path.isdir("/tmp") and not IS_WINDOWS else None  # socket corti (macOS)
        self._tmp = tempfile.mkdtemp(prefix="rsdl-", dir=tmp_base)
        self._askpass: str | None = None
        self._askpass_exe = False
        if profile.password and backend.supports_password:
            helper = askpass_program() if backend.kind != "native" or os.environ.get("RSYNCDL_ASKPASS_EXE") else None
            if helper:
                # Windows (cwRsync/MSYS2): niente shell per uno script, si usa il nostro eseguibile
                self._askpass = backend.local_path(helper)
                self._askpass_exe = True
            else:
                self._askpass = os.path.join(self._tmp, "askpass.sh")
                with open(self._askpass, "w", encoding="utf-8") as fh:
                    fh.write('#!/bin/sh\nprintf "%s\\n" "$RSYNCDL_SSH_PASS"\n')
                os.chmod(self._askpass, 0o700)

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
        if IS_WINDOWS:
            opts += windows_home_ssh_opts(self.backend, bool(p.identity))
        return opts

    def env(self) -> dict[str, str]:
        env = self.backend.merged_env()
        if self._askpass:
            env["SSH_ASKPASS"] = self._askpass
            env["SSH_ASKPASS_REQUIRE"] = "force"  # OpenSSH >= 8.4
            env.setdefault("DISPLAY", ":0")
            env["RSYNCDL_SSH_PASS"] = self.profile.password
            if self._askpass_exe:
                env["RSYNCDL_ASKPASS"] = "1"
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

    def run(self, argv: list[str], timeout: float | None = 60) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(
                argv, capture_output=True, timeout=timeout, env=self.env(),
                stdin=subprocess.DEVNULL, creationflags=_popen_flags(),
            )
        except (FileNotFoundError, PermissionError):
            raise RsyncDlError(_("Programma non trovato: {path}", path=argv[0])) from None
        except subprocess.TimeoutExpired:
            raise RsyncDlError(_("Nessuna risposta entro {secs} s: {host}",
                                 secs=int(timeout or 0), host=self.profile.host)) from None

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


def host_key_changed(text: str) -> bool:
    low = text.lower()
    return "host key verification failed" in low or "remote host identification has changed" in low


def explain_ssh_error(stderr: str, rc: int) -> str:
    s = stderr.strip()
    low = s.lower()
    hints = []
    if "permission denied" in low and ("publickey" in low or "password" in low):
        hints.append(_("Autenticazione rifiutata: controlla utente, chiave privata o password."))
    if host_key_changed(low):
        hints.append(_("La chiave dell'host è cambiata rispetto a known_hosts (VM reinstallata?). "
                       "Verifica e poi rimuovi la vecchia voce con: ssh-keygen -R <host>"))
    if "could not resolve hostname" in low:
        hints.append(_("Nome host non risolto: prova con l'indirizzo IP."))
    if "connection refused" in low:
        hints.append(_("Connessione rifiutata: SSH non è attivo sulla VM o la porta è sbagliata."))
    if "timed out" in low or "no route to host" in low:
        hints.append(_("Host irraggiungibile: rete, firewall o VM spenta."))
    if "a password is required" in low or "a terminal is required" in low or "no tty present" in low:
        hints.append(_("sudo chiede la password: aggiungi sulla VM una regola NOPASSWD per rsync "
                       "(vedi README) oppure collegati come un utente che può leggere i file."))
    if "command not found" in low or rc == 127:
        hints.append(_("rsync non è installato sulla VM: installalo (es. sudo apt install rsync)."))
    if "unprotected private key" in low or "bad permissions" in low:
        hints.append(_("Permessi della chiave privata troppo larghi: su Linux/macOS chmod 600; "
                       "con WSL/cwRsync copia la chiave nella home dell'ambiente."))
    out = exit_text(rc) + "."
    if hints:
        out += "\n" + "\n".join(hints)
    if s:
        out += "\n\n" + _("Dettagli:") + "\n" + "\n".join(s.splitlines()[-8:])
    return out


def is_auth_error(stderr: str) -> bool:
    low = stderr.lower()
    return "permission denied" in low and ("publickey" in low or "password" in low)


@dataclass
class ConnectionInfo:
    remote_rsync: str = ""
    sudo_ok: bool | None = None
    home: str = ""
    network: str = ""  # lan | wan | "" (non determinabile)


def test_connection(ctx: SshContext) -> ConnectionInfo:
    """Verifica ssh, rsync remoto e (se richiesto) sudo. Solleva RsyncDlError con spiegazione."""
    cp = ctx.run_remote('printf "%s\\n" "$HOME"; command -v rsync || echo __NORSYNC__', timeout=45)
    if cp.returncode != 0:
        err = _decode(cp.stderr)
        kind = AuthError if is_auth_error(err) else RsyncDlError
        raise kind(_("Connessione SSH non riuscita: ") + explain_ssh_error(err, cp.returncode))
    lines = _decode(cp.stdout).splitlines()
    info = ConnectionInfo(home=lines[0].strip() if lines else "", network=network_kind(ctx))
    if "__NORSYNC__" in lines:
        raise RsyncDlError(_("Connessione riuscita, ma rsync non è installato sulla VM.\n"
                             "Installalo sulla VM, es.: sudo apt install rsync  (oppure dnf/zypper/apk)"))
    if ctx.profile.use_sudo:
        cmd = (ctx.profile.sudo_rsync.strip() or "sudo -n rsync") + " --version"
    else:
        cmd = "rsync --version"
    cp = ctx.run_remote(cmd, timeout=45)
    out = _decode(cp.stdout)
    if cp.returncode != 0:
        if ctx.profile.use_sudo:
            info.sudo_ok = False
            raise RsyncDlError(_("SSH funziona ma 'sudo rsync' non parte senza password.") + "\n"
                               + explain_ssh_error(_decode(cp.stderr), cp.returncode))
        raise RsyncDlError(_("rsync remoto non risponde: ") + explain_ssh_error(_decode(cp.stderr), cp.returncode))
    info.sudo_ok = True if ctx.profile.use_sudo else None
    info.remote_rsync = out.splitlines()[0].strip() if out else "?"
    return info


def sudo_available(ctx: SshContext) -> bool:
    """True se sul server «sudo -n rsync» parte senza chiedere la password."""
    cmd = (ctx.profile.sudo_rsync.strip() or "sudo -n rsync") + " --version"
    try:
        return ctx.run_remote(cmd, timeout=45).returncode == 0
    except RsyncDlError:
        return False


# --------------------------------------------------------------------------- #
# Indirizzi scritti a mano, ~/.ssh/config, tipo di rete                         #
# --------------------------------------------------------------------------- #
@dataclass
class Address:
    """Quello che si ricava da «utente@server:porta» e simili; i campi vuoti non erano indicati."""

    host: str = ""
    user: str = ""
    port: int = 0
    path: str = ""
    identity: str = ""


def _split_host_port(hostport: str) -> tuple[str, int, str]:
    """«host», «host:22», «[::1]:22», «host:/percorso» -> (host, porta, percorso)."""
    hostport = hostport.strip()
    path = ""
    if hostport.startswith("["):  # IPv6 tra parentesi
        host, _sep, rest = hostport[1:].partition("]")
        rest = rest.lstrip(":") if rest.startswith(":") else rest
    elif hostport.count(":") > 1:  # IPv6 senza parentesi: niente porta né percorso
        return hostport, 0, ""
    else:
        host, _sep, rest = hostport.partition(":")
    port = 0
    if rest:
        digits = rest.split("/", 1)[0]
        if digits.isdigit():
            port = int(digits)
            path = rest[len(digits):]
        else:
            path = rest
    return host, port, path


def parse_address(text: str) -> Address:
    """Capisce i modi più comuni di scrivere un server SSH.

    Accetta «server», «utente@server», «utente@server:2222», «utente@server:/percorso»,
    «ssh://utente@server:2222/percorso» e anche un comando incollato così com'è, come
    «ssh -p 2222 -i ~/.ssh/chiave utente@server». Solleva RsyncDlError se non c'è un host.
    """
    text = (text or "").strip()
    a = Address()
    if not text:
        raise RsyncDlError(_("Scrivi l'indirizzo del server, es. utente@192.168.1.10"))
    words = text.split()
    if words[0] in ("ssh", "sftp", "scp"):
        try:
            words = shlex.split(text)[1:]
        except ValueError:
            words = words[1:]
        target = ""
        i = 0
        while i < len(words):
            w = words[i]
            nxt = words[i + 1] if i + 1 < len(words) else ""
            if w in ("-p", "-P") and nxt.isdigit():
                a.port = int(nxt)
                i += 2
            elif w.startswith("-p") and w[2:].isdigit():
                a.port = int(w[2:])
                i += 1
            elif w == "-l" and nxt:
                a.user = nxt
                i += 2
            elif w == "-i" and nxt:
                a.identity = nxt
                i += 2
            elif w in ("-o", "-J", "-F", "-c", "-L", "-R", "-D", "-b", "-E", "-W"):
                i += 2
            elif w.startswith("-"):
                i += 1
            else:
                target = target or w  # il primo argomento libero è il server; il resto è il comando
                i += 1
        text = target
        if not text:
            raise RsyncDlError(_("Nel comando incollato manca il server (es. ssh utente@server)."))
    low = text.lower()
    for scheme in ("ssh://", "sftp://", "rsync://"):
        if low.startswith(scheme):
            text = text[len(scheme):]
            hostpart, slash, rest = text.partition("/")
            text = hostpart
            a.path = "/" + rest if slash else ""
            break
    if "@" in text:
        user, _sep, text = text.rpartition("@")
        a.user = a.user or user.split(":", 1)[0]  # un'eventuale password nell'URL viene ignorata
    host, port, path = _split_host_port(text)
    a.host = host.strip()
    a.port = a.port or port
    a.path = a.path or path
    if not a.host or any(c.isspace() for c in a.host) or a.host.startswith("-") or "/" in a.host:
        raise RsyncDlError(_("Indirizzo non riconosciuto: {text}. Scrivilo come utente@server oppure "
                             "utente@server:porta.", text=text))
    if a.port and not (0 < a.port < 65536):
        raise RsyncDlError(_("Porta non valida (1-65535)."))
    return a


def address_label(user: str, host: str, port: int = 22) -> str:
    """Il modo breve di scrivere un server: utente@host oppure utente@host:porta."""
    host = host.strip()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    label = f"{user.strip()}@{host}" if user.strip() else host
    return f"{label}:{int(port)}" if port and int(port) != 22 else label


def ssh_config_hosts(path: str | None = None) -> list[str]:
    """Gli alias «Host» di ~/.ssh/config (senza caratteri jolly), nell'ordine del file."""
    cfg = Path(path) if path else Path.home() / ".ssh" / "config"
    out: list[str] = []
    try:
        text = cfg.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        m = re.match(r"(?i)^host[\s=]+(.+)$", line)
        if not m:
            continue
        for name in m.group(1).split():
            name = name.strip('"')
            if name and not any(c in name for c in "*?!") and name not in out:
                out.append(name)
    return out


def classify_ip(addr: str) -> str:
    """«lan» per gli indirizzi privati o locali, «wan» per quelli pubblici, '' se non è un IP."""
    try:
        ip = ipaddress.ip_address(addr.strip().strip("[]").split("%", 1)[0])
    except ValueError:
        return ""
    if ip.is_loopback or ip.is_link_local or ip.is_private:
        return "lan"
    return "wan"


def network_kind(ctx: SshContext) -> str:
    """Capisce se il server è in rete locale («lan») o oltre Internet/VPN («wan»).

    Chiede a ssh il nome vero dell'host («ssh -G» applica ~/.ssh/config, quindi vale anche per
    gli alias), lo risolve e guarda se l'indirizzo è privato. Con un ProxyJump o un ProxyCommand
    il percorso reale non si può sapere: in quel caso, e a ogni dubbio, restituisce ''.
    """
    host = ctx.profile.host.strip().strip("[]")
    try:
        cp = subprocess.run([*ctx.backend.ssh_argv, *ctx._ssh_opts(mux=False), "-G", ctx.profile.userhost],
                            capture_output=True, timeout=10, env=ctx.env(), stdin=subprocess.DEVNULL,
                            creationflags=_popen_flags())
        if cp.returncode == 0:
            conf = dict(line.split(None, 1) for line in _decode(cp.stdout).splitlines() if " " in line.strip())
            if conf.get("proxyjump", "none").strip() != "none" or conf.get("proxycommand", "none").strip() != "none":
                return ""
            host = conf.get("hostname", host).strip() or host
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    kind = classify_ip(host)
    if kind:
        return kind
    result: list[str] = []

    def resolve() -> None:
        try:
            infos = socket.getaddrinfo(host, None)
        except (OSError, UnicodeError):
            return
        kinds = {classify_ip(str(info[4][0])) for info in infos}
        result.append("lan" if kinds == {"lan"} else "wan" if "wan" in kinds else "")

    t = threading.Thread(target=resolve, daemon=True)  # getaddrinfo non ha timeout: non deve bloccare
    t.start()
    t.join(5)
    return result[0] if result else ""


AUTO_PARALLEL = {"lan": 3, "wan": 2}


def effective_options(opts: TransferOptions, network: str = "") -> TransferOptions:
    """Le opzioni davvero usate: con la regolazione automatica attiva, compressione e numero di
    trasferimenti simultanei si decidono in base al tipo di rete; il resto non viene toccato.

    * rete locale: niente compressione (rallenterebbe), 3 trasferimenti insieme, perché il limite
      di solito è la cifratura SSH che usa un solo core per flusso;
    * Internet o VPN: compressione attiva (rsync negozia zstd/lz4 e salta da solo i formati già
      compressi), 2 trasferimenti insieme;
    * rete non determinabile: come indicato a mano.
    """
    out = TransferOptions.from_dict(opts.to_dict())
    if not opts.auto_tune or network not in AUTO_PARALLEL:
        return out
    out.compress = network == "wan"
    out.parallel = max(1, min(16, max(int(opts.parallel or 1), AUTO_PARALLEL[network])))
    return out


def describe_auto(network: str) -> str:
    """Una frase su cosa ha scelto la regolazione automatica."""
    if network == "lan":
        return _("Rete locale: copio senza compressione, fino a {n} trasferimenti insieme.", n=AUTO_PARALLEL["lan"])
    if network == "wan":
        return _("Internet o VPN: copio con compressione, fino a {n} trasferimenti insieme.", n=AUTO_PARALLEL["wan"])
    return _("Tipo di rete non riconosciuto: uso le opzioni indicate a mano.")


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
            raise PermissionDenied(_("Permesso negato su {path}. I dati di Nextcloud appartengono di solito a "
                                     "www-data: attiva 'Usa sudo' nel profilo.", path=path)
                                   + "\n\n" + _("Dettagli:") + "\n" + err.strip()[-600:])
        if "No such file or directory" in err:
            raise RsyncDlError(_("La cartella remota non esiste: {path}", path=path))
        raise RsyncDlError(_("Impossibile elencare {path}: ", path=path) + explain_ssh_error(err, cp.returncode))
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


def probe_existing(ctx: SshContext, paths: Sequence[str], timeout: float = 60) -> set[str]:
    """Quali di questi percorsi remoti esistono e sono visibili, con una sola chiamata a rsync.

    Con più sorgenti rsync elenca quelle che trova e segnala le altre (codice 23) senza fermarsi;
    ``--relative`` fa stampare il percorso intero, così si capisce quale sorgente ha risposto.
    """
    wanted = {norm_remote_dir(p).rstrip("/") or "/": p for p in paths}
    if not wanted:
        return set()
    specs = [ctx.remote(p) if i == 0 else ":" + p for i, p in enumerate(wanted)]
    argv = [*ctx.rsync_base(), "--list-only", "--relative", "--no-h", "-8", *specs]
    cp = ctx.run(argv, timeout=timeout)
    if cp.returncode not in (0, 23, 24):
        raise RsyncDlError(_("Impossibile elencare {path}: ", path=", ".join(list(wanted)[:3]))
                           + explain_ssh_error(_decode(cp.stderr), cp.returncode))
    found: set[str] = set()
    for line in _decode(cp.stdout).splitlines():
        parsed = parse_list_line(line)
        if not parsed:
            continue
        key = "/" + parsed[3].strip("/")
        if key in wanted:
            found.add(wanted[key])
    return found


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
    except (FileNotFoundError, PermissionError):
        raise RsyncDlError(_("Programma non trovato: {path}", path=argv[0])) from None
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
        raise RsyncDlError(_("Scansione di {path} fallita: ", path=path)
                           + explain_ssh_error(_decode(b"".join(err_chunks)), rc))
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
        try:
            present = probe_existing(ctx, NC_CONFIG_CANDIDATES)
            cfg_candidates: Sequence[str] = [c for c in NC_CONFIG_CANDIDATES if c in present]
        except RsyncDlError:
            cfg_candidates = NC_CONFIG_CANDIDATES  # sonda non riuscita: si prova un percorso alla volta
        for cfg in cfg_candidates:
            data = fetch_remote_file(ctx, cfg)
            if not data:
                continue
            text = _decode(data)
            m = _NC_DATADIR_RE.search(text)
            info.config_path = cfg
            if m:
                datadir = m.group(1).rstrip("/")
                info.notes.append(_("Data directory letta da {path}", path=cfg))
            else:
                # data directory predefinita: accanto a config/
                datadir = posixpath.join(posixpath.dirname(posixpath.dirname(cfg)), "data")
                info.notes.append(_("config.php trovato in {cfg} senza datadirectory: uso {data}",
                                    cfg=cfg, data=datadir))
            if re.search(r"""['"]encryption_enabled['"]""", text):
                info.encryption_suspected = True
            break
    candidates = [datadir] if datadir else list(NC_DATADIR_CANDIDATES)
    if not datadir:
        try:  # .ocdata è il file che Nextcloud mette in ogni data directory
            marked = probe_existing(ctx, [posixpath.join(c, ".ocdata") for c in candidates])
            candidates = [c for c in candidates if posixpath.join(c, ".ocdata") in marked]
        except RsyncDlError:
            pass
    for cand in candidates:
        try:
            entries = list_dir(ctx, cand, timeout=60)
        except RsyncDlError as exc:
            if datadir:
                raise RsyncDlError(_("Data directory {path} non leggibile: {err}", path=cand, err=exc)) from None
            continue
        names = {e.name for e in entries}
        if ".ocdata" in names or any(n.startswith("appdata_") for n in names):
            info.datadir = cand
            break
    if not info.datadir:
        raise RsyncDlError(_("Data directory di Nextcloud non trovata. Indicala a mano (vedi "
                             "'datadirectory' in config/config.php). Se è un'installazione Docker o "
                             "Snap, cerca il volume dei dati sull'host."))
    for e in list_dir(ctx, info.datadir):
        if not e.is_dir:
            continue
        if e.name == "__groupfolders":
            info.has_groupfolders = True
        elif e.name == "files_encryption":
            info.encryption_suspected = True
        elif not e.name.startswith("appdata_") and e.name not in ("files_external", "__groupfolders"):
            info.users.append(e.name)
    # un utente vero ha la sottocartella files/: si scartano le cartelle estranee, cento per chiamata
    checked: list[str] = []
    for start in range(0, len(info.users), 100):
        chunk = info.users[start:start + 100]
        wanted = [posixpath.join(info.datadir, u, sub) for u in chunk for sub in ("files", "files_encryption")]
        try:
            present = probe_existing(ctx, wanted, timeout=120)
        except RsyncDlError:
            checked += chunk  # controllo non riuscito: meglio tenerle che nasconderle
            continue
        for u in chunk:
            if posixpath.join(info.datadir, u, "files_encryption") in present:
                info.encryption_suspected = True
            if posixpath.join(info.datadir, u, "files") in present:
                checked.append(u)
    info.users = checked
    if info.encryption_suspected:
        info.notes.append(_("ATTENZIONE: sembra attiva la cifratura lato server. I file nella data directory "
                            "sono cifrati: prima di copiarli decifra con 'occ encryption:decrypt-all' "
                            "(serve spazio libero) oppure scaricali dal client Nextcloud."))
    info.notes.append(_("I file su storage esterni (SMB, S3...) non sono nella data directory."))
    return info


def nc_autodetect(ctx: SshContext) -> tuple[NextcloudInfo | None, bool]:
    """Cerca Nextcloud senza disturbare: (informazioni o None, «c'è ma serve sudo»).

    Usato subito dopo la connessione. Non solleva errori: se non trova nulla restituisce
    (None, False); se vede la cartella di installazione ma non riesce a leggerne i dati con
    questo utente restituisce (None, True), così l'interfaccia può proporre sudo.
    """
    try:
        return nc_discover(ctx, ctx.profile.nc_datadir), False
    except RsyncDlError:
        pass
    if ctx.profile.use_sudo:
        return None, False
    roots = [posixpath.dirname(posixpath.dirname(c)) for c in NC_CONFIG_CANDIDATES]
    try:
        seen = probe_existing(ctx, [posixpath.join(r, name) for r in roots for name in ("occ", "config")])
    except RsyncDlError:
        return None, False
    return None, bool(seen)


def nc_maintenance(ctx: SshContext, on: bool) -> str:
    occ = ctx.profile.nc_occ.strip()
    if not occ:
        raise RsyncDlError(_("Imposta il comando occ, es.:\n"
                             "sudo -n -u www-data php /var/www/nextcloud/occ\n"
                             "(Docker: docker exec -u www-data nextcloud php occ ; Snap: sudo -n nextcloud.occ)"))
    cp = ctx.run_remote(f"{occ} maintenance:mode {'--on' if on else '--off'}", timeout=120)
    out = (_decode(cp.stdout) + _decode(cp.stderr)).strip()
    if cp.returncode != 0:
        raise RsyncDlError(_("Comando occ fallito: ") + explain_ssh_error(out, cp.returncode))
    return out


def _nc_patterns(opts: TransferOptions) -> list[str]:
    patterns = list(NC_EXCLUDES_BASE)
    if opts.nc_skip_trash:
        patterns += NC_EXCLUDES_TRASH
    if opts.nc_skip_versions:
        patterns += NC_EXCLUDES_VERSIONS
    return patterns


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
    rules: list[str] = []
    prefix = "/" if contents else "/" + posixpath.basename(source) + "/"
    for pat in _nc_patterns(opts):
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
    for pat in _nc_patterns(opts):
        parts = pat.strip("/").split("/")
        if len(parts) == len(parts_r) and all(fnmatch.fnmatchcase(a, b) for a, b in zip(parts_r, parts)):
            return True
    return any(fnmatch.fnmatchcase(parts_r[-1], p) for p in NC_EXCLUDES_ANYWHERE)


# --------------------------------------------------------------------------- #
# Lavori di trasferimento                                                       #
# --------------------------------------------------------------------------- #
# Esempi:  rsync <= 3.4: "    557,580,288  21%   26.54MB/s    0:01:10 (xfr#3, to-chk=15/42)"
#          rsync >= 3.5.2: "    782,448B 100%  113,295B/s    0:00:00 (xfr#1, to-chk=0/2)"  (con -h: "46.7Mi")
_PROGRESS_RE = re.compile(
    r"^\s*([\d,.]+)([KMGTPE]?i?B?)\s+(\d{1,3})%\s+(\S+/s)\s+([\d?]+:[\d?]{2}:[\d?]{2})"
    r"(?:\s+\(xfr#(\d+),\s*(?:ir|to)-chk=(\d+)/(\d+)\))?"
)
_UNIT = {"": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4, "P": 1024 ** 5, "E": 1024 ** 6}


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
    b, unit, pct, speed, eta, xfr, chk, tot = m.groups()
    prefix = unit.rstrip("B").rstrip("i")
    if prefix:  # formato leggibile (-h): 46.7Mi -> byte (approssimati)
        try:
            done = int(float(b.replace(",", "")) * _UNIT[prefix])
        except ValueError:
            done = 0
    else:
        done = int(b.replace(",", "").replace(".", ""))
    raw = re.fullmatch(r"([\d.,]+)B/s", speed)
    if raw:  # alcuni rsync con --no-h danno la velocità in byte: 4380444B/s
        try:
            speed = human_size(int(raw.group(1).replace(",", "").replace(".", ""))) + "/s"
        except ValueError:
            pass
    return Progress(
        bytes_done=done, percent=int(pct), speed=speed, eta="" if "?" in eta else eta,
        files_done=int(xfr or 0), to_check=int(chk or 0), total_files=int(tot or 0),
    )


@dataclass
class JobResult:
    status: str          # done | warning | failed | cancelled | paused
    rc: int
    message: str
    attempts: int
    elapsed: float
    log_path: str = ""


def _terminate_windows(proc: subprocess.Popen, kill_tool: str = "") -> None:
    """Ferma rsync su Windows insieme ai suoi figli.

    proc.terminate() chiude un solo processo: il secondo rsync (quello che scrive i file) e ssh
    continuerebbero a scaricare. Prima si prova con il «kill» di cwRsync/MSYS2, che consegna un vero
    SIGTERM (rsync mette da parte il file parziale da solo); se non c'è o non basta, si chiude
    l'intero albero di processi con taskkill.
    """
    flags = _popen_flags()
    if kill_tool and os.path.isfile(kill_tool):
        try:
            subprocess.run([kill_tool, "-W", "-TERM", str(proc.pid)], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, creationflags=flags)
            proc.wait(timeout=6)
            time.sleep(1.5)  # il figlio che scrive i file sta mettendo da parte il parziale: gli si dà un attimo
        except (OSError, subprocess.SubprocessError):
            pass
    if proc.poll() is None:
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, creationflags=flags)
        except (OSError, subprocess.SubprocessError):
            pass
    # un figlio può sopravvivere al processo principale: il «job» di Windows li chiude tutti
    _win_job_close(getattr(proc, "_rsdl_job", None))
    proc._rsdl_job = None  # type: ignore[attr-defined]


def _win_job_attach(proc: subprocess.Popen) -> None:
    """Mette il processo in un «job object» di Windows: i figli che crea ci finiscono dentro anche
    loro, così si possono chiudere tutti insieme, e muoiono se questo programma esce."""
    if not IS_WINDOWS:
        return
    try:
        import ctypes
        from ctypes import wintypes

        class _Basic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class _IoCounters(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ("r", "w", "o", "rt", "wt", "ot")]

        class _Extended(ctypes.Structure):
            _fields_ = [("Basic", _Basic), ("Io", _IoCounters), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        job = k32.CreateJobObjectW(None, None)
        if not job:
            return
        info = _Extended()
        info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))  # 9 = ExtendedLimitInformation
        if k32.AssignProcessToJobObject(job, wintypes.HANDLE(int(proc._handle))):  # type: ignore[attr-defined]
            proc._rsdl_job = job  # type: ignore[attr-defined]
        else:
            k32.CloseHandle(wintypes.HANDLE(job))
    except (OSError, AttributeError, ValueError, TypeError):
        pass


def _win_job_close(job) -> None:
    """Chiude tutti i processi del job e ne rilascia l'handle."""
    if not job:
        return
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.TerminateJobObject(job, 1)
        k32.CloseHandle(job)
    except (OSError, AttributeError, ValueError, TypeError):
        pass


_RSYNC_TEMP_RE = re.compile(r"^\.(.+)\.[A-Za-z0-9]{6}$")


def _file_in_use(path: str) -> bool:
    """True se un altro processo ha il file aperto (solo Windows: apertura esclusiva di prova)."""
    if not IS_WINDOWS:
        return False
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        k32.CreateFileW.restype = wintypes.HANDLE
        k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        # GENERIC_READ, nessuna condivisione, OPEN_EXISTING
        handle = k32.CreateFileW(path, 0x80000000, 0, None, 3, 0x80, None)
        if handle is None or handle == wintypes.HANDLE(-1).value:
            return ctypes.get_last_error() == 32  # ERROR_SHARING_VIOLATION
        k32.CloseHandle(handle)
        return False
    except (OSError, AttributeError, ValueError, TypeError):
        return True  # nel dubbio non si tocca


def rescue_partials(dest_dir: str, since: float, partial_dir: str = ".rsync-partial",
                    names: Sequence[str] | None = None, wait: float = 3.0,
                    in_use: Callable[[str], bool] = _file_in_use, current: str = "") -> int:
    """Sposta in --partial-dir i file temporanei lasciati da un rsync chiuso di forza (Windows).

    rsync scrive ogni file come «.nome.XXXXXX» e, se viene fermato con un segnale, lo sposta in
    --partial-dir per riprenderlo. Chiuso di forza non fa in tempo: lo si fa qui. Per non toccare
    i file di altri trasferimenti nella stessa destinazione si guardano solo:

    * gli elementi ``names`` di dest_dir (le sorgenti di questo trasferimento; None = tutto);
    * i temporanei modificati dopo ``since`` (l'avvio di questo trasferimento);
    * se si sa quale file era in corso (``current``, relativo a dest_dir), solo il suo temporaneo:
      così un file finito che per caso si chiama «.nome.abcdef» non viene scambiato per un temporaneo;
    * i file che nessun processo ha aperto: quelli in uso si riprovano per ``wait`` secondi (il
      processo appena fermato può metterci un attimo a chiuderli) e poi si lasciano dove sono.

    Ritorna quanti ne ha spostati.
    """
    if not partial_dir or os.path.isabs(partial_dir) or "/" in partial_dir or "\\" in partial_dir:
        return 0
    found: list[tuple[str, str, str]] = []  # (cartella, temporaneo, nome finale)

    def look(root: str, files: Iterable[str], only: set[str] | None = None) -> None:
        for name in files:
            m = _RSYNC_TEMP_RE.match(name)
            if m and (only is None or m.group(1) in only):
                found.append((root, name, m.group(1)))

    def walk(top: str) -> None:
        for root, dirs, files in os.walk(top):
            if partial_dir in dirs:
                dirs.remove(partial_dir)
            look(root, files)

    try:
        if names is None:
            walk(dest_dir)
        else:
            wanted = {n for n in names if n}
            look(dest_dir, os.listdir(dest_dir), wanted)  # sorgenti che sono file singoli
            for n in sorted(wanted):
                if os.path.isdir(os.path.join(dest_dir, n)):
                    walk(os.path.join(dest_dir, n))
    except OSError:
        return 0
    if current:
        want = os.path.normcase(os.path.normpath(os.path.join(dest_dir, *current.split("/"))))
        found = [f for f in found if os.path.normcase(os.path.normpath(os.path.join(f[0], f[2]))) == want]
    moved = 0
    deadline = time.monotonic() + max(0.0, wait)
    while found:
        busy = []
        for root, name, final in found:
            tmp = os.path.join(root, name)
            try:
                if os.path.getmtime(tmp) < since - 2 or os.path.getsize(tmp) == 0:
                    continue
                if in_use(tmp):
                    busy.append((root, name, final))
                    continue
                os.makedirs(os.path.join(root, partial_dir), exist_ok=True)
                os.replace(tmp, os.path.join(root, partial_dir, final))
                moved += 1
            except OSError:
                continue
        found = busy
        if not found or time.monotonic() >= deadline:
            break
        time.sleep(0.3)
    return moved


def _terminate(proc: subprocess.Popen, kill_tool: str = "") -> None:
    if proc.poll() is not None and not IS_WINDOWS:
        return
    try:
        if IS_WINDOWS:
            _terminate_windows(proc, kill_tool)
        else:
            proc.send_signal(signal.SIGTERM)  # rsync salva il parziale in --partial-dir
        proc.wait(timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        try:
            proc.kill()
        except OSError:
            pass


# --------------------------------------------------------------------------- #
# Filesystem della destinazione: opzioni rsync adatte                            #
# --------------------------------------------------------------------------- #
# Caratteri e nomi che Windows (e quindi share SMB su Windows, NTFS, FAT, exFAT) non accetta.
_WIN_BAD_CHARS = set('<>:"\\|?*') | {chr(i) for i in range(32)}
_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
FS_SMB = ("cifs", "smb", "smb2", "smb3", "smbfs")
FS_FAT = ("vfat", "msdos", "fat", "fat32", "exfat")
FS_WINDOWS_NAMES = FS_SMB + FS_FAT + ("ntfs", "ntfs3", "fuseblk", "ntfs-3g")


def windows_invalid_name(name: str) -> bool:
    """True se il nome di file non è accettato da Windows/SMB/FAT/NTFS."""
    if not name or name in (".", ".."):
        return False
    if any(c in _WIN_BAD_CHARS for c in name) or name.endswith((" ", ".")):
        return True
    return name.split(".")[0].upper() in _WIN_RESERVED


def _mount_table() -> list[tuple[str, str, str]]:
    """(dispositivo, punto di mount, tipo) dei filesystem montati; vuoto se non ricavabile."""
    rows: list[tuple[str, str, str]] = []
    try:
        with open("/proc/self/mounts", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) >= 3:
                    mnt = parts[1].replace("\\040", " ")
                    rows.append((parts[0].replace("\\040", " "), mnt, parts[2]))
        return rows
    except OSError:
        pass
    if IS_MACOS:
        try:
            out = subprocess.run(["mount"], capture_output=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            return rows
        for line in _decode(out).splitlines():
            m = re.match(r"^(.+?) on (.+?) \(([^,)]+)", line)
            if m:
                rows.append((m.group(1), m.group(2), m.group(3)))
    return rows


def detect_fs(path: str) -> str:
    """Tipo di filesystem della cartella locale (es. ext4, cifs, nfs4, vfat, ntfs); '' se ignoto."""
    p = os.path.abspath(path)
    while not os.path.exists(p) and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    if IS_WINDOWS:
        if p.startswith(("\\\\", "//")):
            return "smb"
        try:
            import ctypes

            root = os.path.splitdrive(p)[0] + "\\"
            name = ctypes.create_unicode_buffer(64)
            if ctypes.windll.kernel32.GetVolumeInformationW(root, None, 0, None, None, None, name, 64):
                drive_type = ctypes.windll.kernel32.GetDriveTypeW(root)
                return "smb" if drive_type == 4 else name.value.lower()  # 4 = DRIVE_REMOTE
        except (AttributeError, OSError):
            pass
        return ""
    best = ("", "", "")
    real = os.path.realpath(p)

    def under(path: str, mnt: str) -> bool:
        return path == mnt or path.startswith(mnt.rstrip("/") + "/")

    for dev, mnt, fstype in _mount_table():
        # confronto sia col percorso scritto sia con quello reale (es. macOS: /var -> /private/var)
        if (under(real, mnt) or under(real, os.path.realpath(mnt)) or under(p, mnt)) and len(mnt) > len(best[1]):
            best = (dev, mnt, fstype)
    fstype = best[2].lower()
    if fstype.startswith("fuse.") and ("gvfs" in fstype or "smb" in best[0].lower()):
        return "smb"
    return fstype


def fs_tuning(fstype: str, opts: TransferOptions) -> tuple[list[str], list[str]]:
    """Opzioni rsync e note per il filesystem di destinazione."""
    args: list[str] = []
    notes: list[str] = []
    fs = fstype.lower()
    if fs in FS_SMB or fs in FS_FAT:
        # date con risoluzione grossolana (FAT: 2 s): senza tolleranza rsync ricopierebbe tutto
        args.append("--modify-window=1")
        # link simbolici non supportati: si saltano invece di generare errori
        args.append("--no-links")
        if opts.preserve:
            args += ["--no-perms", "--no-owner", "--no-group"]
        notes.append(_("Destinazione {fs}: date con tolleranza di 1 s, link simbolici saltati, "
                       "permessi Unix ignorati.", fs=fs))
    if fs in ("vfat", "msdos", "fat", "fat32"):
        args.append("--max-size=4294967295")
        notes.append(_("FAT32: i file da 4 GiB in su non possono essere scritti e vengono saltati."))
    if fs in FS_WINDOWS_NAMES:
        notes.append(_("I nomi con caratteri non ammessi da Windows (< > : \" \\ | ? *) non potranno essere "
                       "scritti: rsync li segnala nel log e il trasferimento termina «con avvisi»."))
    return args, notes


# --------------------------------------------------------------------------- #
# Lavori di trasferimento: ciclo comune + trasporto rsync locale                #
# --------------------------------------------------------------------------- #
class TransferJob:
    """Un download: una o più sorgenti remote verso una destinazione.

    Questa classe è il trasporto «rsync verso cartella locale» (comprese le share SMB/NFS montate)
    e contiene il ciclo comune a tutti i trasporti: tentativi con attesa crescente, pausa,
    annullamento, esito. I trasporti verso altre destinazioni (dest.py) sostituiscono i metodi
    _prepare, _exit_policy, _handle_line, _on_stop e verify.
    """

    engine = "rsync"
    _kill_tool = ""                 # «kill» di cwRsync/MSYS2, per fermare rsync con un vero segnale
    _partial_dir = ".rsync-partial"
    _tail: Sequence[str] = ()       # ultime righe di output, per spiegare un errore
    _ids = 0
    _ids_lock = threading.Lock()

    def __init__(self, sources: Sequence[str], dest_dir: str, label: str = "", contents: bool = False,
                 extra_filters: Sequence[str] = (), size_hint: int | None = None, src_is_dir: bool = True):
        with TransferJob._ids_lock:
            TransferJob._ids += 1
            self.id = TransferJob._ids
        if not sources:
            raise RsyncDlError(_("Nessuna sorgente selezionata."))
        self.sources = [norm_remote_dir(s) for s in sources]
        self.dest_dir = str(dest_dir)
        self.contents = contents            # True = copia il contenuto (sorgente con / finale)
        self.extra_filters = list(extra_filters)
        self.label = label or (posixpath.basename(self.sources[0].rstrip("/")) or self.sources[0])
        self.size_hint = size_hint
        self.src_is_dir = src_is_dir
        self.status = "queued"
        self.progress = Progress()
        self.result: JobResult | None = None
        self.verified = False
        self.site = ""                      # nome del server a cui appartiene (coda salvata, cambio di server)
        self.notes: list[str] = []
        self._proc: subprocess.Popen | None = None
        self._stop = threading.Event()
        self._pause = False

    # -- descrizione ---------------------------------------------------------- #
    @property
    def dest_label(self) -> str:
        return self.dest_dir

    # -- opzioni rsync comuni (anche per rsync lanciato su un server remoto) --- #
    def rsync_options(self, opts: TransferOptions, datadir: str, verify: bool = False,
                      log_file_arg: str | None = None, fs_args: Sequence[str] = ()) -> list[str]:
        # -rlt: ricorsivo, link simbolici, date; i permessi seguono l'umask della destinazione
        args = ["-a"] if opts.preserve else ["-rlt"]
        if opts.acls_xattrs:
            args += ["-A", "-X"]
        args += ["-8", "--outbuf=L"]
        if verify:
            args += ["--dry-run", "--checksum", "--itemize-changes", "--out-format=%i %n"]
        else:
            args += [f"--partial-dir={opts.partial_dir}", "--info=progress2,name1,stats2", "--no-h"]
            if opts.full_scan:
                args.append("--no-inc-recursive")
            if opts.append_verify:
                args.append("--append-verify")
            if opts.checksum:
                args.append("--checksum")
            if opts.whole_file:
                args.append("--whole-file")
            if opts.compress:
                args.append("--compress")  # rsync >= 3.2 negozia zstd/lz4 da solo
            if opts.preallocate:
                args.append("--preallocate")
            if opts.bwlimit.strip():
                args.append(f"--bwlimit={check_bwlimit(opts.bwlimit)}")
            if opts.dry_run:
                args.append("--dry-run")
            if log_file_arg:
                args.append(f"--log-file={log_file_arg}")
        if opts.timeout:
            args.append(f"--timeout={int(opts.timeout)}")
        args += list(fs_args)
        args += self.extra_filters
        seen = set()
        for src in self.sources:
            for rule in nc_excludes_for(src, datadir, opts, contents=self.contents):
                if rule not in seen:
                    seen.add(rule)
                    args.append(f"--exclude={rule}")
        args += [f"--exclude={pat.strip()}" for pat in opts.excludes if pat.strip()]
        if opts.extra_args.strip():
            args += shlex.split(opts.extra_args)
        return args

    def source_specs(self, remote: Callable[[str], str]) -> list[str]:
        specs = []
        for i, src in enumerate(self.sources):
            s = (src.rstrip("/") + ("/" if self.contents else "")) or "/"
            specs.append(remote(s) if i == 0 else ":" + s)
        return specs

    def build_argv(self, ctx: SshContext, opts: TransferOptions, log_file: str | None = None,
                   verify: bool = False) -> list[str]:
        b = ctx.backend
        fs_args, notes = fs_tuning(detect_fs(self.dest_dir), opts)
        self.notes = notes
        argv = ctx.rsync_base()
        argv += self.rsync_options(opts, ctx.profile.nc_datadir, verify=verify,
                                   log_file_arg=b.local_path(log_file) if log_file else None, fs_args=fs_args)
        argv.append("--")
        argv += self.source_specs(ctx.remote)
        argv.append(b.local_path(self.dest_dir).rstrip("/") + "/")
        return argv

    # -- ganci dei trasporti ---------------------------------------------------- #
    writes_own_log = False  # True: il programma scrive il log (il trasporto non ha --log-file locale)

    def _prepare(self, ctx: SshContext, opts: TransferOptions, log_file: str,
                 attempt: int) -> tuple[list[str], dict[str, str]]:
        os.makedirs(self.dest_dir, exist_ok=True)
        return self.build_argv(ctx, opts, log_file=log_file), ctx.env()

    def _exit_policy(self, rc: int, retried_once: bool) -> tuple[str, str]:
        """('done'|'warning'|'failed'|'retry', messaggio)."""
        if rc == 0:
            return "done", ""
        if rc in WARNING_EXIT:
            return "warning", _("Completato con avvisi: ") + exit_text(rc)
        if rc in RETRYABLE_EXIT or (rc in RETRY_ONCE_EXIT and not retried_once):
            return "retry", exit_text(rc)
        msg = _("Errore rsync {rc}: {text}", rc=rc, text=exit_text(rc))
        if rc == 23:
            return "warning", msg + _(" - controlla nel log i file non letti")
        return "failed", msg

    def _handle_line(self, line: str) -> str | None:
        """Interpreta una riga di output: None se era avanzamento, altrimenti il testo da mostrare/loggare."""
        prog = parse_progress(line)
        if prog:
            prog.current_file = self.progress.current_file
            self.progress = prog
            return None
        if not line.startswith(" ") and not line.endswith("/"):
            self.progress.current_file = line
        return line

    def _on_stop(self) -> None:
        """Azioni extra alla pausa/annullamento (es. fermare un processo sul server)."""

    def _paused_message(self) -> str:
        return _("In pausa: riprendendo, rsync continua dai file parziali.")

    # -- controllo ---------------------------------------------------------- #
    def stop(self, pause: bool = False) -> None:
        self._pause = pause
        self._stop.set()
        proc = self._proc
        if proc is not None:
            threading.Thread(target=_terminate, args=(proc, self._kill_tool), daemon=True).start()
        threading.Thread(target=self._on_stop, daemon=True).start()

    def reset_for_resume(self) -> None:
        self._stop.clear()
        self._pause = False
        self.status = "queued"
        self.result = None
        self.verified = False

    # -- esecuzione ---------------------------------------------------------- #
    def _run_once(self, argv: list[str], env: dict[str, str], on_progress: Callable[[TransferJob], None],
                  on_line: Callable[[TransferJob, str], None], log_fh) -> int:
        try:
            self._proc = subprocess.Popen(
                argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                env=env, bufsize=0, creationflags=_popen_flags(),
            )
        except (FileNotFoundError, PermissionError):
            raise RsyncDlError(_("Programma non trovato: {path}", path=argv[0])) from None
        proc = self._proc
        self._tail = []
        _win_job_attach(proc)
        started = time.time()
        assert proc.stdout is not None
        buf = b""
        last_emit = 0.0
        fd = proc.stdout.fileno()

        def handle(line: str) -> None:
            nonlocal last_emit
            text = self._handle_line(line)
            if text is None:
                now = time.monotonic()
                if now - last_emit > 0.25:
                    last_emit = now
                    on_progress(self)
                return
            if not text:
                return
            self._tail = [*self._tail[-29:], text]
            if log_fh is not None:
                log_fh.write(text + "\n")
            on_line(self, text)

        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            buf += chunk
            parts = re.split(rb"[\r\n]", buf)
            buf = parts.pop()
            for raw in parts:
                line = _decode(raw).rstrip()
                if line:
                    handle(line)
        if buf.strip():
            handle(_decode(buf).rstrip())
        rc = proc.wait()
        self._proc = None
        if IS_WINDOWS and not self._stop.is_set():
            _win_job_close(getattr(proc, "_rsdl_job", None))  # finito da solo: si rilascia l'handle
            proc._rsdl_job = None  # type: ignore[attr-defined]
        if IS_WINDOWS and self._stop.is_set() and self.engine == "rsync" and os.path.isdir(self.dest_dir):
            # fermato di forza: i file a metà restano come temporanei, si mettono dove rsync li riprende
            names = None if self.contents else [posixpath.basename(x.rstrip("/")) for x in self.sources]
            rescue_partials(self.dest_dir, started, self._partial_dir, names,
                            current=self.progress.current_file)
        on_progress(self)
        return rc

    def run(self, ctx: SshContext, opts: TransferOptions,
            on_progress: Callable[[TransferJob], None] = lambda j: None,
            on_line: Callable[[TransferJob, str], None] = lambda j, s: None,
            on_status: Callable[[TransferJob], None] = lambda j: None) -> JobResult:
        t0 = time.monotonic()
        stamp = time.strftime("%Y%m%d-%H%M%S")
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", self.label)[:60] or "job"
        log_file = str(log_dir() / f"{stamp}-{self.id:03d}-{safe}.log")
        log_fh = open(log_file, "a", encoding="utf-8") if self.writes_own_log else None
        attempts = 0
        retried_once = False
        self._partial_dir = opts.partial_dir
        if IS_WINDOWS and ctx.backend.kind in ("cwrsync", "msys2"):
            self._kill_tool = str(Path(ctx.backend.rsync_argv[0]).parent / "kill.exe")
        wait = opts.retry_wait
        rc = -1
        try:
            while True:
                attempts += 1
                try:
                    argv, env = self._prepare(ctx, opts, log_file, attempts)
                except (OSError, RsyncDlError) as exc:
                    status, msg = "failed", str(exc)
                    break
                if attempts == 1:
                    for note in self.notes:
                        on_line(self, "i " + note)
                    on_line(self, "$ " + " ".join(shlex.quote(a) for a in argv))
                self.status = "running"
                on_status(self)
                rc = self._run_once(argv, env, on_progress, on_line, log_fh)
                if self._stop.is_set():
                    self.status = "paused" if self._pause else "cancelled"
                    msg = self._paused_message() if self._pause else _("Annullato.")
                    self.result = JobResult(self.status, rc, msg, attempts, time.monotonic() - t0, log_file)
                    on_status(self)
                    return self.result
                status, msg = self._exit_policy(rc, retried_once)
                if rc in RETRY_ONCE_EXIT:
                    retried_once = True
                if status == "done":
                    msg = _("Completato") + (_(" (prova, nessun file scritto)") if opts.dry_run else "")
                    self.progress.percent = 100  # anche se il formato dell'avanzamento cambiasse
                    on_progress(self)
                    break
                if status != "retry":
                    break
                if attempts > opts.retries:
                    status = "failed"
                    msg = _("Errore {rc}: {text}", rc=rc, text=msg)
                    break
                self.status = "retrying"
                on_status(self)
                on_line(self, "!! " + _("Uscito con {rc} ({text}). Nuovo tentativo {n}/{tot} tra {secs} s...",
                                        rc=rc, text=msg, n=attempts, tot=opts.retries, secs=wait))
                self._stop.wait(wait)  # un'eventuale pausa/annullamento si gestisce al giro successivo
                wait = min(wait * 2, 300)
        finally:
            if log_fh is not None:
                log_fh.close()
        if status == "failed" and host_key_changed("\n".join(self._tail)):
            msg += " - " + _("La chiave dell'host è cambiata rispetto a known_hosts (VM reinstallata?). "
                             "Verifica e poi rimuovi la vecchia voce con: ssh-keygen -R <host>")
        self.status = status
        self.result = JobResult(status, rc, msg, attempts, time.monotonic() - t0, log_file)
        on_status(self)
        return self.result

    def verify(self, ctx: SshContext, opts: TransferOptions,
               on_line: Callable[[TransferJob, str], None] = lambda j, s: None) -> tuple[int, list[str]]:
        """Passaggio a checksum in sola lettura: restituisce (numero differenze, prime righe)."""
        argv = self.build_argv(ctx, opts, verify=True)
        cp = ctx.run(argv, timeout=None)
        return self._count_rsync_diffs(cp.returncode, _decode(cp.stdout), _decode(cp.stderr), on_line)

    def _count_rsync_diffs(self, rc: int, out: str, err: str,
                           on_line: Callable[[TransferJob, str], None]) -> tuple[int, list[str]]:
        if rc not in (0, 24):
            raise RsyncDlError(_("Verifica fallita: ") + explain_ssh_error(err, rc))
        # ">f" = file da trasferire (diverso o mancante); "cL" = link mancante
        diffs = [line for line in out.splitlines() if line.startswith((">f", "cL"))]
        for d in diffs[:50]:
            on_line(self, "≠ " + d)
        self.verified = True
        return len(diffs), diffs[:50]


JobFactory = Callable[..., TransferJob]


def split_job(ctx: SshContext, source: str, dest_dir: str, scan: ScanResult | None = None,
              opts: TransferOptions | None = None, factory: JobFactory | None = None,
              remote_dest: bool = False, max_jobs: int = 0) -> list[TransferJob]:
    """Divide una cartella in un lavoro per sottocartella + uno per i file sciolti.

    Con ``max_jobs`` le sottocartelle vengono raggruppate in al più ``max_jobs`` lavori di peso
    simile (ognuno con più sorgenti), così la coda resta corta anche con centinaia di sottocartelle.

    I lavori sono ordinati dal più grande al più piccolo, così i rsync paralleli finiscono
    insieme. La destinazione è la stessa che avrebbe il download della cartella intera.
    ``factory`` crea il lavoro giusto per la destinazione (predefinito: cartella locale).
    """
    make = factory or TransferJob
    source = norm_remote_dir(source).rstrip("/") or "/"
    entries = list_dir(ctx, source)
    if opts is not None:
        # i figli esclusi dal preset (es. alice/cache) non diventano lavori a sé
        entries = [e for e in entries if not nc_is_excluded(e.path, ctx.profile.nc_datadir, opts)]
    base = posixpath.basename(source) or "root"
    target = posixpath.join(dest_dir, base) if remote_dest else os.path.join(dest_dir, base)
    sizes = scan.per_child if scan else {}
    dirs = [e for e in entries if e.is_dir]
    jobs: list[TransferJob]
    if max_jobs and len(dirs) > max_jobs:
        # dal più grande al più piccolo, ognuno nel gruppo al momento più leggero
        groups: list[list[RemoteEntry]] = [[] for _ in range(max_jobs)]
        weights = [0] * max_jobs
        for e in sorted(dirs, key=lambda e: -sizes.get(e.name, 0)):
            i = weights.index(min(weights))
            groups[i].append(e)
            weights[i] += sizes.get(e.name, 0) or 1
        jobs = []
        for group, weight in zip(groups, weights):
            names = sorted(e.name for e in group)
            label = f"{base}/{names[0]}" if len(names) == 1 else _(
                "{base}/ ({n} cartelle, da {first})", base=base, n=len(names), first=names[0])
            jobs.append(make([e.path for e in sorted(group, key=lambda e: e.name)], target, label=label,
                             size_hint=weight if scan else None))
    else:
        jobs = [make([e.path], target, label=f"{base}/{e.name}", size_hint=sizes.get(e.name)) for e in dirs]
    if any(not e.is_dir for e in entries):
        loose = sum(sizes.get(e.name, e.size) for e in entries if not e.is_dir)
        jobs.append(make([source], target, label=_("{base}/ (file sciolti)", base=base), contents=True,
                         extra_filters=["--exclude=/*/"], size_hint=loose))
    if not jobs:
        jobs.append(make([source], dest_dir, label=base))
    jobs.sort(key=lambda j: -(j.size_hint or 0))
    return jobs


AUTO_SPLIT_MIN_BYTES = 1024 ** 3  # sotto 1 GiB dividere non fa guadagnare nulla


def should_auto_split(scan: ScanResult, parallel: int) -> bool:
    """True se conviene dividere da soli una cartella: è grande, ci sono più trasferimenti
    simultanei a disposizione e il peso sta in almeno due sottocartelle (non tutto in una)."""
    if parallel < 2 or scan.total_bytes < AUTO_SPLIT_MIN_BYTES:
        return False
    big = sorted(scan.per_child.values(), reverse=True)
    return len(big) >= 2 and big[1] >= scan.total_bytes // 20


def queue_path() -> Path:
    return config_dir() / "queue.json"


_QUEUE_KEEP = ("queued", "running", "retrying", "paused", "failed")


def save_queue(jobs: Iterable[TransferJob]) -> None:
    """Salva i download verso cartelle locali non ancora conclusi, per ritrovarli al prossimo avvio.

    Si salvano solo percorsi ed etichette, mai password. I trasferimenti verso altre destinazioni
    (server, share non montate, cloud) non si salvano: dipendono da credenziali chieste al momento.
    """
    rows = []
    for j in jobs:
        if type(j) is not TransferJob or j.status not in _QUEUE_KEEP:
            continue
        rows.append({"sources": j.sources, "dest_dir": j.dest_dir, "label": j.label, "contents": j.contents,
                     "extra_filters": j.extra_filters, "size_hint": j.size_hint, "src_is_dir": j.src_is_dir,
                     "site": j.site, "percent": j.progress.percent})
    path = queue_path()
    text = json.dumps({"version": 1, "jobs": rows}, indent=1, ensure_ascii=False)
    try:
        if not rows:
            if path.exists():
                path.unlink()
            return
        if path.exists() and path.read_text(encoding="utf-8") == text:
            return
        atomic_write_text(path, text)
    except OSError:
        pass  # la coda salvata è una comodità: un disco pieno non deve fermare i trasferimenti


def load_queue() -> list[TransferJob]:
    """I download salvati da save_queue, in pausa; lista vuota se non ce ne sono o il file è rovinato."""
    try:
        data = json.loads(queue_path().read_text(encoding="utf-8"))
        rows = data.get("jobs", []) if isinstance(data, dict) else []
    except (OSError, ValueError):
        return []
    jobs: list[TransferJob] = []
    for r in rows:
        try:
            j = TransferJob([str(s) for s in r["sources"]], str(r["dest_dir"]), label=str(r.get("label", "")),
                            contents=bool(r.get("contents")),
                            extra_filters=[str(x) for x in r.get("extra_filters", [])],
                            size_hint=int(r["size_hint"]) if r.get("size_hint") is not None else None,
                            src_is_dir=bool(r.get("src_is_dir", True)))
        except (KeyError, TypeError, ValueError, RsyncDlError):
            continue
        j.site = str(r.get("site", ""))
        try:
            j.progress.percent = max(0, min(100, int(r.get("percent", 0))))
        except (TypeError, ValueError):
            pass
        j.status = "paused"
        jobs.append(j)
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
        return _("Spazio libero insufficiente in {path}: servono circa {need}, disponibili {free} "
                 "(i file già presenti non vengono riscaricati).",
                 path=p, need=human_size(needed), free=human_size(free))
    return None


# --------------------------------------------------------------------------- #
# Configurazione persistente                                                    #
# --------------------------------------------------------------------------- #
_CFG_STR_KEYS = ("theme", "language", "last_profile", "last_local_dir", "backend_kind", "custom_rsync", "custom_ssh",
                 "last_destination", "rclone_path")
_CFG_BOOL_KEYS = ("animations", "auto_start", "nc_maintenance_during_queue", "remember_sites")


@dataclass
class AppConfig:
    profiles: list[Profile] = field(default_factory=list)
    options: TransferOptions = field(default_factory=TransferOptions)
    theme: str = "system"           # system | light | medium | dark | contrast
    language: str = "auto"          # auto | it | en
    last_profile: str = ""
    last_local_dir: str = ""
    backend_kind: str = ""          # vuoto = automatico
    custom_rsync: str = ""
    custom_ssh: str = ""
    animations: bool = True
    auto_start: bool = True         # avvia la coda appena si aggiunge un download
    nc_maintenance_during_queue: bool = False
    remember_sites: bool = True     # ricorda da solo i server a cui ci si collega (mai le password)
    destinations: list[dict] = field(default_factory=list)  # destinazioni salvate (senza segreti)
    last_destination: str = ""
    rclone_path: str = ""           # vuoto = cerca rclone nel PATH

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
        for k in _CFG_STR_KEYS:
            if isinstance(data.get(k), str):
                setattr(cfg, k, data[k])
        for k in _CFG_BOOL_KEYS:
            if k in data:
                setattr(cfg, k, bool(data[k]))
        cfg.destinations = [d for d in data.get("destinations", []) if isinstance(d, dict)]
        return cfg

    def save(self) -> None:
        data: dict = {"app": APP_NAME, "version": __version__,
                      "profiles": [p.to_dict() for p in self.profiles], "options": self.options.to_dict()}
        for k in (*_CFG_STR_KEYS, *_CFG_BOOL_KEYS):
            data[k] = getattr(self, k)
        data["destinations"] = self.destinations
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
        b.ssh_argv = _split_cmd(cfg.custom_ssh)
    return b


def iter_lines(text: str) -> Iterable[str]:
    for line in text.splitlines():
        if line.strip():
            yield line
