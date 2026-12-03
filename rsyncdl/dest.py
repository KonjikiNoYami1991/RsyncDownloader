"""Destinazioni dei download: dove finiscono i file e con quale trasporto.

I dati non vengono mai salvati in locale per poi essere ricopiati: ogni destinazione usa il
percorso più diretto possibile.

==========  =============================================  =====================================
Tipo        Trasporto                                      Percorso dei dati
==========  =============================================  =====================================
local       rsync locale                                   VM -> questo computer
smb, nfs    rsync verso la share già montata (o UNC su     VM -> questo computer -> share
            Windows) con opzioni adatte al filesystem;     (in streaming, niente disco locale)
            SMB non montata: rclone (backend smb)
ssh         rsync lanciato SULLA destinazione via SSH:     diretto: VM -> destinazione
            «diretto» se la destinazione raggiunge la VM,  ponte: VM -> tunnel nel computer ->
            altrimenti «ponte» con un tunnel SSH inverso   destinazione (niente disco locale)
sftp, ftp,  rclone: legge dalla VM via SFTP (anche con     VM -> computer -> destinazione
webdav, s3, sudo) e scrive in streaming sulla destinazione (in streaming, niente disco locale)
rclone
==========  =============================================  =====================================

rsync non sa copiare tra due host remoti (man rsync): per «ssh» rsync gira sulla destinazione.
Le password non vengono mai salvate né passate sulla riga di comando (visibile con ``ps``):
arrivano a rclone tramite variabili d'ambiente, offuscate con ``rclone obscure -``.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import os
import posixpath
import random
import re
import shlex
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import unquote, urlsplit

from .core import (
    IS_WINDOWS,
    FS_SMB,
    Backend,
    JobFactory,
    Profile,
    Progress,
    RemoteEntry,
    RsyncDlError,
    SshContext,
    TransferJob,
    TransferOptions,
    _decode,
    _mount_table,
    _popen_flags,
    _rsh_quote,
    _terminate,
    detect_fs,
    explain_ssh_error,
    human_duration,
    human_size,
    list_dir,
    nc_excludes_for,
)
from .i18n import N_, _
from .resume import (
    FtpTarget,
    NextcloudTarget,
    Pump,
    ResumableTarget,
    S3Target,
    ShellTarget,
    Stopped,
    WebDavTarget,
    nextcloud_split,
    parse_rate,
)

KINDS = ("local", "ssh", "smb", "nfs", "sftp", "ftp", "webdav", "s3", "rclone")
KIND_LABELS = {
    "local": N_("Cartella locale"),
    "ssh": N_("Server SSH (rsync)"),
    "smb": N_("Share SMB / Windows"),
    "nfs": N_("Export NFS"),
    "sftp": N_("Server SFTP"),
    "ftp": N_("Server FTP / FTPS"),
    "webdav": N_("WebDAV (Nextcloud, ownCloud…)"),
    "s3": N_("Object storage S3"),
    "rclone": N_("Remote rclone configurato"),
}
WEBDAV_VENDORS = ("nextcloud", "owncloud", "sharepoint", "fastmail", "infinitescale", "other")
SFTP_SERVER_PATHS = ("/usr/lib/openssh/sftp-server", "/usr/libexec/openssh/sftp-server", "/usr/lib/ssh/sftp-server",
                     "/usr/libexec/sftp-server", "/usr/lib/sftp-server", "/usr/sbin/sftp-server")


# --------------------------------------------------------------------------- #
# Modello                                                                       #
# --------------------------------------------------------------------------- #
@dataclass
class Destination:
    kind: str = "local"
    name: str = ""
    path: str = ""            # cartella locale | percorso remoto | share/sottocartella | bucket/prefisso | export
    host: str = ""
    port: int = 0             # 0 = predefinita del protocollo
    user: str = ""
    identity: str = ""        # chiave privata locale (ssh, sftp)
    domain: str = ""          # SMB
    ssh_mode: str = "auto"    # ssh: auto | direct | bridge
    src_host: str = ""        # ssh diretto: nome/IP della VM come lo vede la destinazione
    src_key: str = ""         # ssh diretto: chiave privata SULLA destinazione per entrare nella VM
    ssh_program: str = "ssh"  # ssh sulla destinazione
    rsync_program: str = "rsync"  # rsync sulla destinazione
    ftp_tls: str = "explicit"  # none | explicit | implicit
    insecure_tls: bool = False
    url: str = ""             # WebDAV
    vendor: str = "other"     # WebDAV
    s3_provider: str = "Other"
    s3_endpoint: str = ""
    s3_region: str = ""
    access_key: str = ""      # S3 access key id (il segreto non si salva)
    rclone_remote: str = ""   # es. "backup:" (configurato con rclone config)
    password: str = field(default="", repr=False, compare=False)   # solo in memoria
    secret_key: str = field(default="", repr=False, compare=False)  # S3, solo in memoria

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d.pop("password", None)
        d.pop("secret_key", None)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Destination:
        names = {f.name for f in dataclasses.fields(cls)} - {"password", "secret_key"}
        dest = cls(**{k: v for k, v in d.items() if k in names})
        try:
            dest.port = int(dest.port or 0)
        except (TypeError, ValueError):
            dest.port = 0
        return dest

    @property
    def userhost(self) -> str:
        host = self.host.strip()
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        return f"{self.user}@{host}" if self.user else host

    def label(self) -> str:
        k = self.kind
        if k == "local":
            return self.path
        if k == "ssh":
            return f"ssh://{self.userhost}{self.path}"
        if k == "smb":
            return f"smb://{self.host}/{self.path.lstrip('/')}"
        if k == "nfs":
            return f"nfs://{self.host}{self.path}"
        if k in ("sftp", "ftp"):
            scheme = {"none": "ftp", "explicit": "ftpes", "implicit": "ftps"}[self.ftp_tls] if k == "ftp" else k
            return f"{scheme}://{self.userhost}{self.path}"
        if k == "webdav":
            return f"{self.url.rstrip('/')}/{self.path.lstrip('/')}"
        if k == "s3":
            return f"s3://{self.path.lstrip('/')}"
        return f"{self.rclone_remote}{self.path}"

    def validate(self) -> None:
        if self.kind not in KINDS:
            raise RsyncDlError(_("Tipo di destinazione sconosciuto: {kind}", kind=self.kind))
        need_host = self.kind in ("ssh", "smb", "nfs", "sftp", "ftp")
        if need_host and (not self.host.strip() or self.host.strip().startswith("-")
                          or any(c.isspace() for c in self.host)):
            raise RsyncDlError(_("Destinazione: inserisci un host valido."))
        if self.user.startswith("-") or any(c.isspace() for c in self.user):
            raise RsyncDlError(_("Destinazione: nome utente non valido."))
        if self.kind == "local" and not self.path.strip():
            raise RsyncDlError(_("Destinazione: scegli una cartella."))
        if self.kind in ("ssh", "nfs") and not self.path.startswith("/"):
            raise RsyncDlError(_("Destinazione: il percorso remoto deve essere assoluto (iniziare con /)."))
        if self.kind == "smb" and not self.path.strip("/"):
            raise RsyncDlError(_("Destinazione SMB: indica almeno il nome della share (es. dati/backup)."))
        if self.kind == "webdav" and not self.url.startswith(("http://", "https://")):
            raise RsyncDlError(_("Destinazione WebDAV: l'URL deve iniziare con https:// (o http://)."))
        if self.kind == "s3" and not self.path.strip("/"):
            raise RsyncDlError(_("Destinazione S3: indica almeno il bucket."))
        if self.kind == "rclone" and not self.rclone_remote.strip():
            raise RsyncDlError(_("Destinazione rclone: indica il nome del remote, es. backup:"))
        if self.identity and not Path(self.identity).expanduser().is_file():
            raise RsyncDlError(_("La chiave privata non esiste: {path}", path=self.identity))


_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")
_SCP = re.compile(r"^(?:(?P<user>[^@/\s]+)@)?(?P<host>\[[^\]]+\]|[^:/\s]+):(?P<path>/.*)$")


def parse_dest_url(text: str) -> Destination:
    """Interpreta una destinazione scritta come URL o percorso.

    Esempi: /mnt/backup · C:\\Backup · \\\\nas\\share\\dir · utente@server:/srv/backup ·
    ssh://utente@server:2222/srv/backup · smb://DOMINIO;utente@nas/share/dir · nfs://nas/export/dir ·
    sftp://utente@host/dir · ftp:// ftpes:// ftps://utente@host/dir · webdavs://cloud.example.com/remote.php/dav/files/u
    · s3://bucket/prefisso · rclone:nome-remote:percorso
    """
    t = text.strip()
    if not t:
        raise RsyncDlError(_("Destinazione vuota."))
    if _DRIVE.match(t) or (t.startswith(("/", "~", ".")) and "://" not in t):
        return Destination(kind="local", path=os.path.expanduser(t))
    if t.startswith(("\\\\", "//")):  # UNC: \\server\share\dir
        parts = t.replace("\\", "/").lstrip("/").split("/", 1)
        return Destination(kind="smb", host=parts[0], path=parts[1] if len(parts) > 1 else "")
    if t.startswith("rclone:"):
        rest = t[len("rclone:"):]
        name, _sep, path = rest.partition(":")
        return Destination(kind="rclone", rclone_remote=f"{name}:", path=path)
    m = _SCP.match(t)
    if m and "://" not in t:
        return Destination(kind="ssh", user=m.group("user") or "", host=m.group("host").strip("[]"),
                           path=m.group("path"))
    u = urlsplit(t)
    scheme = u.scheme.lower()
    user = unquote(u.username or "")
    password = unquote(u.password or "")
    host = u.hostname or ""
    port = u.port or 0
    path = unquote(u.path or "")
    if scheme == "ssh":
        return Destination(kind="ssh", user=user, host=host, port=port, path=path or "/", password=password)
    if scheme == "sftp":
        return Destination(kind="sftp", user=user, host=host, port=port, path=path, password=password)
    if scheme in ("ftp", "ftps", "ftpes"):
        tls = {"ftp": "none", "ftps": "implicit", "ftpes": "explicit"}[scheme]
        return Destination(kind="ftp", user=user, host=host, port=port, path=path, password=password, ftp_tls=tls)
    if scheme == "smb":
        domain = ""
        if ";" in user:
            domain, user = user.split(";", 1)
        return Destination(kind="smb", user=user, domain=domain, host=host, port=port, path=path.lstrip("/"),
                           password=password)
    if scheme == "nfs":
        return Destination(kind="nfs", host=host, path=path or "/")
    if scheme in ("webdav", "webdavs", "dav", "davs", "http", "https"):
        real = "https" if scheme in ("webdavs", "davs", "https") else "http"
        netloc = host + (f":{port}" if port else "")
        vendor = "nextcloud" if "/remote.php/" in path else "other"
        return Destination(kind="webdav", url=f"{real}://{netloc}", path=path, user=user, password=password,
                           vendor=vendor)
    if scheme == "s3":
        return Destination(kind="s3", path=(u.netloc + path).strip("/"))
    if scheme == "file":
        return Destination(kind="local", path=path)
    if not scheme:
        return Destination(kind="local", path=os.path.abspath(os.path.expanduser(t)))
    raise RsyncDlError(_("Protocollo di destinazione non supportato: {scheme}", scheme=scheme))


# --------------------------------------------------------------------------- #
# Share montate (SMB, NFS)                                                      #
# --------------------------------------------------------------------------- #
def _split_share(path: str) -> tuple[str, str]:
    parts = path.strip("/").split("/", 1)
    return parts[0], parts[1] if len(parts) > 1 else ""


def find_mount(dest: Destination) -> str | None:
    """Punto di mount locale di una share SMB/NFS già montata (Linux, macOS, gvfs), o None."""
    host = dest.host.lower().strip("[]")
    if dest.kind == "smb":
        share, _sub = _split_share(dest.path)
        for dev, mnt, fstype in _mount_table():
            if fstype.lower() not in FS_SMB:
                continue
            m = re.match(r"^//(?:[^@/]+@)?([^/]+)/([^/]+)", dev.replace("\\", "/"))
            if m and m.group(1).lower() == host and m.group(2).lower() == share.lower():
                return mnt
        gvfs = Path(f"/run/user/{os.getuid()}/gvfs") if hasattr(os, "getuid") else None
        if gvfs and gvfs.is_dir():
            for entry in gvfs.iterdir():
                low = entry.name.lower()
                if low.startswith("smb-share:") and f"server={host}" in low and f"share={share.lower()}" in low:
                    return str(entry)
        return None
    if dest.kind == "nfs":
        export = dest.path.rstrip("/") or "/"
        best = None
        for dev, mnt, fstype in _mount_table():
            if not fstype.lower().startswith("nfs") or ":" not in dev:
                continue
            dev_host, dev_path = dev.rsplit(":", 1)
            dev_path = dev_path.rstrip("/") or "/"
            if dev_host.strip("[]").lower() == host and (export == dev_path or export.startswith(dev_path + "/")):
                if best is None or len(dev_path) > len(best[0]):
                    best = (dev_path, mnt)
        if best:
            rest = export[len(best[0]):].lstrip("/")
            return os.path.join(best[1], rest) if rest else best[1]
    return None


def local_path_for(dest: Destination, backend: Backend) -> str | None:
    """Percorso locale su cui rsync può scrivere direttamente, se esiste."""
    if dest.kind == "local":
        return os.path.abspath(os.path.expanduser(dest.path))
    if dest.kind == "smb":
        share, sub = _split_share(dest.path)
        if IS_WINDOWS and backend.kind != "wsl":
            return "\\\\" + dest.host + "\\" + share + ("\\" + sub.replace("/", "\\") if sub else "")
        mnt = find_mount(dest)
        if mnt:
            return os.path.join(mnt, sub) if sub else mnt
        return None
    if dest.kind == "nfs":
        return find_mount(dest)
    return None


# --------------------------------------------------------------------------- #
# rclone                                                                        #
# --------------------------------------------------------------------------- #
_RCLONE_VER = re.compile(r"rclone v?(\d+)\.(\d+)\.(\d+)")


def find_rclone(custom: str = "") -> tuple[str, tuple[int, int, int]] | None:
    cands = [custom] if custom else []
    which = shutil.which("rclone")
    if which:
        cands.append(which)
    for c in cands:
        try:
            cp = subprocess.run([c, "version"], capture_output=True, timeout=20, creationflags=_popen_flags())
        except (OSError, subprocess.SubprocessError):
            continue
        m = _RCLONE_VER.search(_decode(cp.stdout))
        if cp.returncode == 0 and m:
            return c, (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


def rclone_help() -> str:
    return _("Per questa destinazione serve rclone (https://rclone.org). Installalo, ad esempio:\n"
             " Linux: dal gestore pacchetti (apt/dnf/pacman install rclone)\n"
             " macOS: brew install rclone\n"
             " Windows: winget install Rclone.Rclone  (oppure scoop/choco install rclone)")


def rclone_obscure(rclone: str, secret: str) -> str:
    """Offusca una password per rclone leggendola da stdin (mai sulla riga di comando)."""
    cp = subprocess.run([rclone, "obscure", "-"], input=secret.encode("utf-8"), capture_output=True, timeout=20,
                        creationflags=_popen_flags())
    if cp.returncode != 0:
        raise RsyncDlError(_("rclone obscure non riuscito: {err}", err=_decode(cp.stderr).strip()))
    return _decode(cp.stdout).strip()


# opzioni di tipo «password» che rclone vuole offuscate
_OBSCURED = {"pass"}


def rclone_env(name: str, cfg: dict[str, str], obscure: Callable[[str], str]) -> dict[str, str]:
    """Definisce il remote ``name`` con variabili d'ambiente RCLONE_CONFIG_<NAME>_<OPZIONE>."""
    env = {}
    for key, value in cfg.items():
        if value in ("", None):
            continue
        if key in _OBSCURED:
            value = obscure(value)
        env[f"RCLONE_CONFIG_{name.upper()}_{key.upper()}"] = str(value)
    return env


def _known_hosts() -> str:
    kh = Path.home() / ".ssh" / "known_hosts"
    return str(kh) if kh.is_file() else ""


def source_rclone_config(profile: Profile, server_command: str = "") -> dict[str, str]:
    """Remote SFTP per leggere dalla VM (stessi dati del profilo SSH)."""
    cfg = {
        "type": "sftp", "host": profile.host.strip("[]"), "user": profile.user,
        "port": str(profile.port) if profile.port and int(profile.port) != 22 else "",
        "key_file": str(Path(profile.identity).expanduser()) if profile.identity else "",
        "pass": profile.password, "known_hosts_file": _known_hosts(), "server_command": server_command,
    }
    return cfg


def dest_rclone_config(dest: Destination) -> dict[str, str]:
    k = dest.kind
    if k == "sftp":
        return {"type": "sftp", "host": dest.host.strip("[]"), "user": dest.user,
                "port": str(dest.port) if dest.port else "", "pass": dest.password,
                "key_file": str(Path(dest.identity).expanduser()) if dest.identity else "",
                "known_hosts_file": _known_hosts()}
    if k == "ftp":
        cfg = {"type": "ftp", "host": dest.host, "user": dest.user, "port": str(dest.port) if dest.port else "",
               "pass": dest.password}
        if dest.ftp_tls == "implicit":
            cfg["tls"] = "true"
        elif dest.ftp_tls == "explicit":
            cfg["explicit_tls"] = "true"
        if dest.insecure_tls:
            cfg["no_check_certificate"] = "true"
        return cfg
    if k == "webdav":
        return {"type": "webdav", "url": dest.url.rstrip("/"), "vendor": dest.vendor, "user": dest.user,
                "pass": dest.password}
    if k == "s3":
        return {"type": "s3", "provider": dest.s3_provider or "Other", "access_key_id": dest.access_key,
                "secret_access_key": dest.secret_key, "endpoint": dest.s3_endpoint, "region": dest.s3_region,
                "env_auth": "false" if dest.access_key else "true"}
    if k == "smb":
        return {"type": "smb", "host": dest.host, "user": dest.user, "pass": dest.password, "domain": dest.domain,
                "port": str(dest.port) if dest.port else ""}
    return {}


def rsync_rules_to_rclone(rules: list[str]) -> list[str]:
    """--exclude di rsync -> --exclude di rclone (le cartelle «dir/» diventano «dir/**»)."""
    out = []
    for r in rules:
        r = r.strip()
        if not r:
            continue
        out.append(r + "**" if r.endswith("/") else r)
    return out


def _secs(v: float | None) -> str:
    return human_duration(v) if v else ""


RCLONE_EXIT = {
    1: N_("errore non classificato (rete o autenticazione?)"),
    2: N_("errore di sintassi o di utilizzo"),
    3: N_("cartella non trovata"),
    4: N_("file non trovato"),
    5: N_("errore temporaneo (altri tentativi possono risolverlo)"),
    6: N_("errori minori su alcuni file"),
    7: N_("errore fatale (es. account sospeso o permessi)"),
    8: N_("superato il limite di trasferimento"),
    9: N_("nessun file da trasferire"),
    10: N_("superato il limite di durata"),
    11: N_("superato il limite di errori"),
}


class RcloneJob(TransferJob):
    """Trasporto rclone: dalla VM (SFTP) a FTP/FTPS, SFTP, WebDAV, S3, SMB o un remote rclone."""

    engine = "rclone"
    writes_own_log = True

    def __init__(self, sources, dest_dir: str, *, dest: Destination, rclone: str,
                 src_prefix: str | None = None, **kw):
        super().__init__(sources, dest_dir, **kw)
        self.dest = dest
        self.rclone = rclone
        self._src_prefix = src_prefix   # solo test: "" = sorgente locale
        self._env: dict[str, str] | None = None
        self._small_max: str = ""        # --max-size della fase rclone quando i file grandi usano la ripresa
        self._big_total = 0              # byte dei file grandi (per l'avanzamento complessivo)
        self._done_before = 0            # byte già contati prima della fase in corso

    @property
    def dest_label(self) -> str:
        if self.dest.kind == "rclone":
            return f"{self.dest.rclone_remote}{self.dest_dir}"
        return f"{self.dest.kind}://{self.dest.host or self.dest.url}/{self.dest_dir.lstrip('/')}"

    def _dst_prefix(self) -> str:
        return self.dest.rclone_remote if self.dest.kind == "rclone" else "DST:"

    def _build_env(self, ctx: SshContext) -> dict[str, str]:
        if self._env is None:
            ob = functools.partial(rclone_obscure, self.rclone)
            env = dict(ctx.env())
            if self._src_prefix is None:
                server_cmd = ""
                if ctx.profile.use_sudo:
                    server_cmd = "sudo -n " + detect_sftp_server(ctx)
                env.update(rclone_env("SRC", source_rclone_config(ctx.profile, server_cmd), ob))
            if self.dest.kind != "rclone":
                env.update(rclone_env("DST", dest_rclone_config(self.dest), ob))
            self._env = env
        return self._env

    def _paths(self) -> tuple[str, str]:
        src = self.sources[0]
        prefix = "SRC:" if self._src_prefix is None else self._src_prefix
        base = posixpath.basename(src.rstrip("/"))
        target = self.dest_dir.rstrip("/")
        if self.src_is_dir and not self.contents:
            target = posixpath.join(target, base) if target else base
        return prefix + src, self._dst_prefix() + target

    def _filters(self, ctx: SshContext, opts: TransferOptions) -> list[str]:
        rules = nc_excludes_for(self.sources[0], ctx.profile.nc_datadir, opts, contents=True) if self.src_is_dir else []
        rules += [r.split("=", 1)[1] for r in self.extra_filters if r.startswith("--exclude=")]
        rules += [p for p in opts.excludes if p.strip()]
        args = []
        for r in rsync_rules_to_rclone(rules):
            args += ["--exclude", r]
        return args

    def _common(self, ctx: SshContext, opts: TransferOptions) -> list[str]:
        args = ["--retries", "1", "--low-level-retries", "10", "--contimeout", "20s"]
        if opts.timeout:
            args += ["--timeout", f"{int(opts.timeout)}s"]
        return args + self._filters(ctx, opts)

    def _prepare(self, ctx, opts, log_file, attempt):
        env = self._build_env(ctx)
        src, dst = self._paths()
        if not opts.dry_run and attempt == 1:
            self._ensure_root(dst, env)
        argv = [self.rclone, "copy", src, dst, "--use-json-log", "--log-level", "INFO", "--stats", "1s",
                "--stats-log-level", "NOTICE", "--transfers", str(max(4, opts.parallel))]
        argv += self._common(ctx, opts)
        if opts.bwlimit.strip():
            argv += ["--bwlimit", opts.bwlimit.strip()]
        if opts.checksum:
            argv.append("--checksum")
        if opts.dry_run:
            argv.append("--dry-run")
        if self._small_max:
            argv += ["--max-size", self._small_max]
        if attempt == 1 and not self.notes:
            self.notes = [_("Trasporto rclone: i file già completi vengono saltati; "
                            "un file interrotto riparte da capo.")]
        return argv, env

    def _handle_line(self, line: str) -> str | None:
        try:
            obj = json.loads(line)
        except ValueError:
            return line
        if not isinstance(obj, dict):
            return line
        st = obj.get("stats")
        if isinstance(st, dict):
            total = int(st.get("totalBytes") or 0) + self._big_total
            done = int(st.get("bytes") or 0)
            cur = st.get("transferring") or []
            self.progress = Progress(
                bytes_done=done, percent=int(done * 100 / total) if total else 0,
                speed=human_size(st.get("speed") or 0) + "/s", eta=_secs(st.get("eta")),
                files_done=int(st.get("transfers") or 0), total_files=int(st.get("totalTransfers") or 0),
                current_file=(cur[0].get("name", "") if cur and isinstance(cur[0], dict) else ""),
            )
            return None
        msg = str(obj.get("msg", "")).strip()
        if msg.startswith("Config file") and "not found" in msg:
            return ""  # nessun rclone.conf: normale, i remote arrivano dalle variabili d'ambiente
        obj_name = obj.get("object")
        level = str(obj.get("level", "")).lower()
        if obj_name and level == "info":
            return msg if obj_name in msg else f"{obj_name}: {msg}"
        prefix = {"error": "ERROR ", "warning": "Warning "}.get(level, "")
        return prefix + (f"{obj_name}: " if obj_name else "") + msg

    def _exit_policy(self, rc: int, retried_once: bool) -> tuple[str, str]:
        text = _(RCLONE_EXIT[rc]) if rc in RCLONE_EXIT else _("codice di uscita {rc}", rc=rc)
        if rc in (0, 9):
            return "done", ""
        if rc in (1, 5):
            return "retry", text
        if rc in (6, 8, 10, 11):
            return "warning", _("Completato con avvisi: ") + text
        return "failed", _("Errore rclone {rc}: {text}", rc=rc, text=text)

    def _paused_message(self) -> str:
        return _("In pausa: riprendendo, i file già completi vengono saltati.")

    def _ensure_root(self, dst: str, env: dict[str, str]) -> None:
        """Crea la cartella di destinazione: alcuni backend rifiutano una radice che non esiste ancora."""
        d = self.dest
        if d.kind == "ftp":
            ftp = FtpTarget(d.host, d.port, d.user, d.password, d.ftp_tls, d.insecure_tls)
            try:
                ftp._mkdirs(dst[len(self._dst_prefix()):])
            except Exception:  # se non riesce, sarà rclone a riportare l'errore vero
                pass
            finally:
                ftp.close()
            return
        subprocess.run([self.rclone, "mkdir", dst], capture_output=True, env=env, timeout=120,
                       stdin=subprocess.DEVNULL, creationflags=_popen_flags())

    # -- ripresa dei file grandi -------------------------------------------- #
    def _target_root(self) -> str:
        return self._paths()[1][len(self._dst_prefix()):]

    def resumable_target(self, ctx: SshContext) -> tuple[ResumableTarget, str] | None:
        """(destinazione con ripresa, cartella radice sulla destinazione) oppure None se non possibile."""
        d = self.dest
        root = self._target_root()
        if d.kind == "ftp":
            return FtpTarget(d.host, d.port, d.user, d.password, d.ftp_tls, d.insecure_tls), root
        if d.kind == "sftp":
            target = ShellTarget(SshContext(dest_ssh_profile(d), ctx.backend))
            if target.available():
                return target, root
            target.ctx.close()
            return None
        if d.kind == "s3":
            access = d.access_key or os.environ.get("AWS_ACCESS_KEY_ID", "")
            secret = d.secret_key or os.environ.get("AWS_SECRET_ACCESS_KEY", "")
            if not (access and secret):
                return None  # credenziali da ruolo IAM o simili: le gestisce solo rclone
            bucket, _sep, prefix = root.strip("/").partition("/")
            # come rclone: AWS usa l'indirizzo virtual-hosted, gli altri provider il path-style
            path_style = d.s3_provider.lower() not in ("aws", "alibaba", "netease", "tencentcos")
            return S3Target(d.s3_endpoint, d.s3_region, bucket, access, secret,
                            os.environ.get("AWS_SESSION_TOKEN", "") if not d.access_key else "",
                            path_style=path_style, insecure=d.insecure_tls), prefix
        if d.kind == "webdav":
            if d.vendor == "nextcloud":
                split = nextcloud_split(d.url, root)
                if split:
                    server, userid, rel = split
                    return NextcloudTarget(server, userid, d.user, d.password, insecure=d.insecure_tls), rel
            # qualsiasi altro server WebDAV: TUS, SabreDAV PATCH o PUT con Content-Range, se li supporta
            dav = WebDavTarget(d.url, d.user, d.password, insecure=d.insecure_tls,
                               state_file=str(core_state_dir() / "tus-uploads.json"))
            if dav.detect(root):
                return dav, root
        return None

    def _list_big(self, ctx: SshContext, opts: TransferOptions, threshold: int) -> list[tuple[str, int, float | None]]:
        src = self._paths()[0]
        argv = [self.rclone, "lsjson", "-R", "--files-only", "--min-size", f"{threshold}B", src,
                *self._filters(ctx, opts)]
        cp = subprocess.run(argv, capture_output=True, env=self._build_env(ctx), timeout=None,
                            stdin=subprocess.DEVNULL, creationflags=_popen_flags())
        if cp.returncode != 0:
            raise RsyncDlError(_("Elenco dei file grandi non riuscito: {err}", err=_decode(cp.stderr).strip()[-400:]))
        out = []
        for item in json.loads(_decode(cp.stdout) or "[]"):
            out.append((str(item.get("Path", "")), int(item.get("Size") or 0), _parse_mtime(item.get("ModTime"))))
        return out

    def run(self, ctx, opts, on_progress=lambda j: None, on_line=lambda j, s: None, on_status=lambda j: None):
        self._small_max, self._big_total, self._done_before = "", 0, 0
        self.notes = []
        target = None
        if opts.resume_large and not opts.dry_run:
            try:
                target = self.resumable_target(ctx)
            except (OSError, RsyncDlError) as exc:
                on_line(self, "i " + _("Ripresa dei file grandi non disponibile: {err}", err=exc))
        if target is None:
            return super().run(ctx, opts, on_progress, on_line, on_status)
        tgt, root = target
        threshold = opts.resume_threshold_mb * 1024 * 1024
        try:
            big = self._list_big(ctx, opts, threshold)
        except RsyncDlError as exc:
            tgt.close()
            on_line(self, "i " + str(exc))
            return super().run(ctx, opts, on_progress, on_line, on_status)
        self._small_max = f"{threshold - 1}B"
        self._big_total = sum(size for _r, size, _m in big)
        self.notes = [_("File da {mb} MiB in su: ripresa dal punto esatto ({method}); file più piccoli: rclone.",
                        mb=opts.resume_threshold_mb, method=tgt.name)]
        try:
            res = super().run(ctx, opts, on_progress, on_line, on_status)
            if res.status not in ("done", "warning") or not big:
                return res
            big_res = self._run_big(ctx, opts, tgt, root, big, on_progress, on_line, on_status)
            if big_res.status == "done" and res.status == "warning":
                big_res.status, big_res.message = "warning", res.message
            big_res.attempts = max(big_res.attempts, res.attempts)
            big_res.elapsed += res.elapsed
            big_res.log_path = res.log_path
            self.status, self.result = big_res.status, big_res
            on_status(self)
            return big_res
        finally:
            tgt.close()
            if isinstance(tgt, ShellTarget):
                tgt.ctx.close()

    def _run_big(self, ctx, opts, tgt: ResumableTarget, root: str, big, on_progress, on_line, on_status):
        from .core import JobResult

        t0 = time.monotonic()
        src_base = self._paths()[0]
        small_done = self.progress.bytes_done
        done_bytes = 0
        grand = max(1, small_done + self._big_total)
        rate = parse_rate(opts.bwlimit)
        speed_t0, speed_bytes = time.monotonic(), 0
        attempts_max = 1
        self.status = "running"
        on_status(self)

        def account(n: int) -> None:
            nonlocal done_bytes, speed_bytes
            done_bytes += n
            speed_bytes += n
            el = max(0.001, time.monotonic() - speed_t0)
            speed = speed_bytes / el
            left = self._big_total - done_bytes
            self.progress = Progress(bytes_done=small_done + done_bytes, percent=int((small_done + done_bytes) * 100
                                     / grand), speed=human_size(speed) + "/s",
                                     eta=human_duration(left / speed) if speed > 0 else "",
                                     current_file=self.progress.current_file,
                                     files_done=self.progress.files_done, total_files=self.progress.total_files)
            on_progress(self)

        for rel, size, mtime in big:
            src_file = src_base if not rel or not self.src_is_dir else posixpath.join(src_base, rel)
            if not self.src_is_dir:
                rel = posixpath.basename(self.sources[0])
            dest_rel = posixpath.join(root, rel) if root else rel
            self.progress.current_file = rel
            wait = opts.retry_wait
            attempt = 0
            while True:
                attempt += 1
                attempts_max = max(attempts_max, attempt)
                proc = None
                before = done_bytes
                try:
                    if tgt.final_size(dest_rel) == size:
                        account(size)
                        break
                    tgt.set_mtime(dest_rel, mtime)
                    offset = tgt.resume_offset(dest_rel, size)
                    if offset:
                        on_line(self, "↻ " + _("Ripresa di {name} da {done} su {total}", name=rel,
                                               done=human_size(offset), total=human_size(size)))
                    account(offset)
                    if offset < size:
                        argv = [self.rclone, "cat", "--offset", str(offset), src_file]
                        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                                stdin=subprocess.DEVNULL, env=self._build_env(ctx),
                                                creationflags=_popen_flags())
                        self._proc = proc
                        tgt.upload(dest_rel, offset, size, proc.stdout, Pump(self._stop, account, rate))
                        if proc.wait() != 0:
                            raise RsyncDlError(_("Lettura dalla VM interrotta (rclone cat)."))
                    tgt.finalize(dest_rel, size, mtime)
                    on_line(self, _("Completato con ripresa: {name}", name=rel))
                    break
                except Stopped:
                    if proc is not None:
                        _terminate(proc)
                    if not self._pause:
                        try:  # annullato: niente parziali (su S3 le parti costano spazio)
                            tgt.discard(dest_rel)
                        except Exception:
                            pass
                    self.status = "paused" if self._pause else "cancelled"
                    msg = (_("In pausa: riprendendo, i file grandi continuano dal punto in cui erano.")
                           if self._pause else _("Annullato."))
                    return JobResult(self.status, -1, msg, attempts_max, time.monotonic() - t0)
                except Exception as exc:  # rete, protocollo: si riprova dal punto raggiunto
                    if proc is not None:
                        _terminate(proc)
                    done_bytes = before  # il prossimo giro riconta dal parziale sulla destinazione
                    if self._stop.is_set():
                        self.status = "paused" if self._pause else "cancelled"
                        return JobResult(self.status, -1, _("In pausa: riprendendo, i file grandi continuano "
                                                            "dal punto in cui erano.") if self._pause
                                         else _("Annullato."), attempts_max, time.monotonic() - t0)
                    if attempt > opts.retries:
                        return JobResult("failed", -1, _("{name}: {err}", name=rel, err=exc), attempts_max,
                                         time.monotonic() - t0)
                    self.status = "retrying"
                    on_status(self)
                    on_line(self, "!! " + _("{name}: {err}. Nuovo tentativo {n}/{tot} tra {secs} s, dal punto "
                                            "raggiunto...", name=rel, err=exc, n=attempt, tot=opts.retries, secs=wait))
                    self._stop.wait(wait)
                    wait = min(wait * 2, 300)
                    self.status = "running"
                    on_status(self)
                finally:
                    self._proc = None
        self.progress.percent = 100
        on_progress(self)
        return JobResult("done", 0, _("Completato"), attempts_max, time.monotonic() - t0)

    def verify(self, ctx, opts, on_line=lambda j, s: None):
        env = self._build_env(ctx)
        src, dst = self._paths()
        argv = [self.rclone, "check", src, dst, "--one-way", "--combined", "-", *self._common(ctx, opts)]
        if opts.checksum:
            argv.append("--download")
        try:
            cp = subprocess.run(argv, capture_output=True, env=env, stdin=subprocess.DEVNULL,
                                creationflags=_popen_flags())
        except OSError as exc:
            raise RsyncDlError(_("Programma non trovato: {path}", path=self.rclone)) from exc
        err = _decode(cp.stderr)
        if cp.returncode not in (0, 1):
            raise RsyncDlError(_("Verifica fallita: ") + err.strip()[-800:])
        if "no common hash" in err.lower() or "not using a hash" in err.lower():
            on_line(self, "i " + _("Nessun hash in comune tra sorgente e destinazione: confronto per dimensione. "
                                   "Per confrontare il contenuto attiva «Decidi cosa copiare con checksum»."))
        diffs = [ln for ln in _decode(cp.stdout).splitlines() if ln.startswith(("+ ", "* ", "! "))]
        for d in diffs[:50]:
            on_line(self, "≠ " + d)
        self.verified = True
        return len(diffs), diffs[:50]


def core_state_dir():
    from .core import state_dir

    d = state_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d


def _parse_mtime(value) -> float | None:
    """ModTime di rclone (RFC 3339, anche con nanosecondi) -> secondi epoch."""
    if not value:
        return None
    text = re.sub(r"(\.\d{6})\d+", r"\1", str(value)).replace("Z", "+00:00")
    try:
        from datetime import datetime

        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return None


def detect_sftp_server(ctx: SshContext) -> str:
    """Percorso di sftp-server sulla VM (serve per leggere con sudo via rclone)."""
    script = "for p in " + " ".join(shlex.quote(p) for p in SFTP_SERVER_PATHS) + \
             '; do if [ -x "$p" ]; then echo "$p"; exit 0; fi; done; exit 1'
    cp = ctx.run_remote(script, timeout=30)
    path = _decode(cp.stdout).strip().splitlines()[0] if cp.returncode == 0 and cp.stdout.strip() else ""
    if not path:
        raise RsyncDlError(_("sftp-server non trovato sulla VM: per questa destinazione rclone legge la VM via "
                             "SFTP. Installa il server OpenSSH completo (es. openssh-sftp-server)."))
    return path


# --------------------------------------------------------------------------- #
# Server SSH come destinazione: rsync lanciato sulla destinazione               #
# --------------------------------------------------------------------------- #
class SshDestJob(TransferJob):
    """rsync eseguito sul server di destinazione, che preleva dalla VM.

    «diretto»: la destinazione si collega da sola alla VM (con l'agente SSH inoltrato o una sua chiave).
    «ponte»: un tunnel SSH inverso (-R) fa passare la connessione dal computer locale, senza scrivere
    nulla sul suo disco. La ripresa funziona come in locale: i parziali restano sulla destinazione.
    """

    engine = "rsync-ssh"
    writes_own_log = True

    def __init__(self, sources, dest_dir: str, *, dest: Destination, dest_ctx: SshContext,
                 mode_cache: dict | None = None, **kw):
        super().__init__(sources, dest_dir, **kw)
        self.dest = dest
        self.dest_ctx = dest_ctx
        self._mode_cache = mode_cache if mode_cache is not None else {}
        self._remote_pid: str | None = None
        self._port = 0

    @property
    def dest_label(self) -> str:
        return f"{self.dest_ctx.profile.userhost}:{self.dest_dir}"

    def _vm_userhost(self, ctx: SshContext, bridge: bool) -> str:
        p = ctx.profile
        host = "localhost" if bridge else (self.dest.src_host.strip() or p.host.strip())
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        return f"{p.user}@{host}" if p.user else host

    def _inner_ssh(self, ctx: SshContext, bridge: bool, port: int) -> list[str]:
        p = ctx.profile
        opts = [self.dest.ssh_program or "ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new",
                "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=6", "-o", "ConnectTimeout=20",
                "-o", "Compression=no"]
        if bridge:
            # la chiave dell'host viene verificata con il nome vero della VM, non con «localhost»
            opts += ["-p", str(port), "-o", f"HostKeyAlias={p.host.strip('[]')}"]
        elif p.port and int(p.port) != 22:
            opts += ["-p", str(int(p.port))]
        if self.dest.src_key:
            opts += ["-i", self.dest.src_key, "-o", "IdentitiesOnly=yes"]
        if p.cipher.strip():
            opts += ["-c", p.cipher.strip()]
        return opts

    def _mode(self, ctx: SshContext) -> str:
        if self.dest.ssh_mode in ("direct", "bridge"):
            return self.dest.ssh_mode
        key = (self.dest.host, self.dest.src_host, ctx.profile.host)
        if key not in self._mode_cache:
            probe = " ".join(shlex.quote(a) for a in [*self._inner_ssh(ctx, False, 0), "-o", "ConnectTimeout=10",
                                                       self._vm_userhost(ctx, False), "true"])
            cp = self.dest_ctx.run(self._outer(probe, bridge=False, port=0), timeout=60)
            self._mode_cache[key] = "direct" if cp.returncode == 0 else "bridge"
        return self._mode_cache[key]

    def _outer(self, remote_cmd: str, bridge: bool, port: int) -> list[str]:
        dc = self.dest_ctx
        argv = [*dc.backend.ssh_argv, *dc._ssh_opts(mux=False)]
        if not self.dest.src_key:
            argv.append("-A")  # inoltra l'agente SSH: la chiave resta sul computer locale
        if bridge:
            src = self._src_profile
            target = src.host.strip()
            if ":" in target and not target.startswith("["):
                target = f"[{target}]"
            argv += ["-o", "ExitOnForwardFailure=yes", "-R", f"{port}:{target}:{int(src.port or 22)}"]
        return [*argv, "--", dc.profile.userhost, remote_cmd]

    def _remote_command(self, ctx: SshContext, opts: TransferOptions, verify: bool, bridge: bool, port: int) -> str:
        p = ctx.profile
        rsh = " ".join(_rsh_quote(a) for a in self._inner_ssh(ctx, bridge, port))
        args = [self.dest.rsync_program or "rsync", "-e", rsh]
        if p.use_sudo:
            args.append(f"--rsync-path={p.sudo_rsync.strip() or 'sudo -n rsync'}")
        args += self.rsync_options(opts, p.nc_datadir, verify=verify)
        args.append("--")
        userhost = self._vm_userhost(ctx, bridge)
        args += self.source_specs(lambda s: f"{userhost}:{s}")
        target = self.dest_dir.rstrip("/") + "/"
        args.append(target)
        inner = " ".join(shlex.quote(a) for a in args)
        return f"mkdir -p -- {shlex.quote(target)} && printf 'RSYNCDL_PID %s\\n' $$ && exec {inner}"

    def _build(self, ctx: SshContext, opts: TransferOptions, verify: bool) -> list[str]:
        self._src_profile = ctx.profile
        mode = self._mode(ctx)
        bridge = mode == "bridge"
        self._port = random.randint(20000, 60999) if bridge else 0
        self.notes = [_("Copia server → server ({mode}): i dati non passano dal disco di questo computer.",
                        mode=_("diretta") if not bridge else _("ponte tramite tunnel SSH"))]
        return self._outer(self._remote_command(ctx, opts, verify, bridge, self._port), bridge, self._port)

    def _prepare(self, ctx, opts, log_file, attempt):
        return self._build(ctx, opts, verify=False), self.dest_ctx.env()

    def _handle_line(self, line: str) -> str | None:
        if line.startswith("RSYNCDL_PID "):
            self._remote_pid = line.split()[1]
            return ""
        return super()._handle_line(line)

    def _on_stop(self) -> None:
        pid = self._remote_pid
        if pid and pid.isdigit():
            try:
                self.dest_ctx.run_remote(f"kill -TERM {pid} 2>/dev/null; true", timeout=20)
            except RsyncDlError:
                pass

    def verify(self, ctx, opts, on_line=lambda j, s: None):
        argv = self._build(ctx, opts, verify=True)
        cp = self.dest_ctx.run(argv, timeout=None)
        out = "\n".join(ln for ln in _decode(cp.stdout).splitlines() if not ln.startswith("RSYNCDL_PID "))
        return self._count_rsync_diffs(cp.returncode, out, _decode(cp.stderr), on_line)


# --------------------------------------------------------------------------- #
# Piano: quale trasporto usare                                                  #
# --------------------------------------------------------------------------- #
@dataclass
class DestinationPlan:
    dest: Destination
    engine: str                 # rsync-local | rsync-ssh | rclone
    base_dir: str               # cartella di destinazione da passare ai lavori
    remote_dest: bool           # True se base_dir è un percorso POSIX remoto
    factory: JobFactory
    can_split: bool
    notes: list[str] = field(default_factory=list)
    dest_ctx: SshContext | None = None

    def close(self) -> None:
        if self.dest_ctx is not None:
            self.dest_ctx.close()


def dest_ssh_profile(dest: Destination) -> Profile:
    return Profile(name=dest.name or dest.host, host=dest.host, user=dest.user, port=dest.port or 22,
                   identity=dest.identity, password=dest.password)


def plan_destination(dest: Destination, ctx: SshContext, rclone_path: str = "") -> DestinationPlan:
    """Sceglie il trasporto migliore per la destinazione. Solleva RsyncDlError con istruzioni se manca qualcosa."""
    dest.validate()
    if dest.kind in ("local", "smb", "nfs"):
        path = local_path_for(dest, ctx.backend)
        if path:
            notes = []
            if dest.kind != "local":
                notes.append(_("Scrivo direttamente sulla share montata: {path}", path=path))
            return DestinationPlan(dest, "rsync-local", path, False, TransferJob, True, notes)
        if dest.kind == "nfs":
            raise RsyncDlError(_("L'export NFS {host}:{path} non risulta montato su questo computer. Montarlo "
                                 "richiede i permessi di amministratore, es.:\n"
                                 "sudo mount -t nfs {host}:{path} /mnt/backup\n"
                                 "poi scegli /mnt/backup come cartella locale.", host=dest.host, path=dest.path))
    if dest.kind == "ssh":
        dctx = SshContext(dest_ssh_profile(dest), ctx.backend)
        cache: dict = {}
        factory = functools.partial(SshDestJob, dest=dest, dest_ctx=dctx, mode_cache=cache)
        return DestinationPlan(dest, "rsync-ssh", dest.path, True, factory, True, [], dctx)
    found = find_rclone(rclone_path)
    if not found:
        extra = ""
        if dest.kind == "smb":
            extra = "\n\n" + _("In alternativa monta la share e scegli la cartella montata come destinazione locale.")
        raise RsyncDlError(rclone_help() + extra)
    rclone = found[0]
    base = dest.path.strip("/") if dest.kind in ("smb", "s3") else dest.path
    if ctx.profile.extra_ssh.strip():
        notes = [_("Le opzioni ssh aggiuntive del profilo (es. ProxyJump) non valgono per rclone.")]
    else:
        notes = []
    factory = functools.partial(RcloneJob, dest=dest, rclone=rclone)
    return DestinationPlan(dest, "rclone", base, True, factory, False, notes)


# --------------------------------------------------------------------------- #
# Prova della destinazione                                                      #
# --------------------------------------------------------------------------- #
def test_destination(plan: DestinationPlan, ctx: SshContext, rclone_path: str = "") -> list[str]:
    """Verifica che la destinazione sia raggiungibile e scrivibile; restituisce righe informative."""
    info: list[str] = []
    d = plan.dest
    if plan.engine == "rsync-local":
        os.makedirs(plan.base_dir, exist_ok=True)
        if not os.access(plan.base_dir, os.W_OK):
            raise RsyncDlError(_("La cartella non è scrivibile: {path}", path=plan.base_dir))
        fs = detect_fs(plan.base_dir) or "?"
        free = shutil.disk_usage(plan.base_dir).free
        info.append(_("Cartella scrivibile: {path} (filesystem {fs}, liberi {free})", path=plan.base_dir, fs=fs,
                      free=human_size(free)))
    elif plan.engine == "rsync-ssh":
        assert plan.dest_ctx is not None
        dc = plan.dest_ctx
        cp = dc.run_remote(f"mkdir -p -- {shlex.quote(d.path)} && command -v {shlex.quote(d.rsync_program)} "
                           f"&& df -Pk -- {shlex.quote(d.path)} | tail -n 1", timeout=45)
        if cp.returncode != 0:
            raise RsyncDlError(_("Destinazione SSH non utilizzabile: ")
                               + explain_ssh_error(_decode(cp.stderr), cp.returncode))
        lines = _decode(cp.stdout).strip().splitlines()
        free_kb = lines[-1].split()[3] if lines and len(lines[-1].split()) >= 4 else ""
        info.append(_("Destinazione raggiungibile, rsync presente, liberi {free}",
                      free=human_size(int(free_kb) * 1024) if free_kb.isdigit() else "?"))
        job = plan.factory([ctx.profile.remote_start or "/"], d.path)
        mode = job._mode(ctx)
        info.append(_("Modalità: {mode}", mode=_("diretta (la destinazione raggiunge la VM)") if mode == "direct"
                      else _("ponte tramite tunnel SSH (la destinazione non raggiunge la VM)")))
        if mode == "bridge" and not d.src_key and not os.environ.get("SSH_AUTH_SOCK") and not IS_WINDOWS:
            info.append(_("Attenzione: nessun agente SSH attivo. Carica la chiave con «ssh-add» oppure indica una "
                          "chiave sulla destinazione, altrimenti la destinazione non potrà autenticarsi sulla VM."))
    else:
        found = find_rclone(rclone_path)
        if not found:
            raise RsyncDlError(rclone_help())
        rclone = found[0]
        env = dict(ctx.env())
        if d.kind != "rclone":
            env.update(rclone_env("DST", dest_rclone_config(d), functools.partial(rclone_obscure, rclone)))
        prefix = d.rclone_remote if d.kind == "rclone" else "DST:"
        cp = subprocess.run([rclone, "mkdir", prefix + plan.base_dir], capture_output=True, env=env, timeout=90,
                            stdin=subprocess.DEVNULL, creationflags=_popen_flags())
        if cp.returncode != 0:
            raise RsyncDlError(_("Destinazione non raggiungibile: ") + _decode(cp.stderr).strip()[-800:])
        info.append(_("Destinazione raggiungibile via rclone {ver}", ver=".".join(map(str, found[1]))))
        probe = RcloneJob([ctx.profile.remote_start or "/"], plan.base_dir, dest=d, rclone=rclone)
        try:
            target = probe.resumable_target(ctx)
        except (OSError, RsyncDlError):
            target = None
        if target:
            info.append(_("Ripresa dei file grandi: sì ({method})", method=target[0].name))
            target[0].close()
            if isinstance(target[0], ShellTarget):
                target[0].ctx.close()
        else:
            info.append(_("Ripresa dei file grandi: non disponibile per questa destinazione, un file interrotto "
                          "riparte da capo."))
        if ctx.profile.use_sudo:
            info.append(_("Lettura dalla VM con sudo tramite: {cmd}", cmd="sudo -n " + detect_sftp_server(ctx)))
    return info + plan.notes


def list_destination(plan: DestinationPlan, path: str, rclone_path: str = "",
                     env_base: dict[str, str] | None = None) -> list[RemoteEntry]:
    """Contenuto di una cartella della destinazione (per sfogliarla prima di scaricare)."""
    if plan.engine == "rsync-local":
        out = []
        for e in sorted(os.scandir(path), key=lambda x: (not x.is_dir(), x.name.lower())):
            st = e.stat(follow_symlinks=False)
            out.append(RemoteEntry(e.name, e.path, "d" if e.is_dir() else "f", st.st_size, "", ""))
        return out
    if plan.engine == "rsync-ssh":
        assert plan.dest_ctx is not None
        return list_dir(plan.dest_ctx, path)
    found = find_rclone(rclone_path)
    if not found:
        raise RsyncDlError(rclone_help())
    rclone = found[0]
    env = dict(env_base or os.environ)
    d = plan.dest
    if d.kind != "rclone":
        env.update(rclone_env("DST", dest_rclone_config(d), functools.partial(rclone_obscure, rclone)))
    prefix = d.rclone_remote if d.kind == "rclone" else "DST:"
    cp = subprocess.run([rclone, "lsjson", "--max-depth", "1", prefix + path], capture_output=True, env=env,
                        timeout=120, stdin=subprocess.DEVNULL, creationflags=_popen_flags())
    if cp.returncode != 0:
        raise RsyncDlError(_decode(cp.stderr).strip()[-800:])
    items = json.loads(_decode(cp.stdout) or "[]")
    return [RemoteEntry(i.get("Name", ""), posixpath.join(path, i.get("Name", "")), "d" if i.get("IsDir") else "f",
                        int(i.get("Size") or 0), str(i.get("ModTime", ""))[:19].replace("T", " "), "")
            for i in sorted(items, key=lambda x: (not x.get("IsDir"), str(x.get("Name", "")).lower()))]


_lock = threading.Lock()
