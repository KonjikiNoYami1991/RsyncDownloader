"""Ripresa dei file grandi per le destinazioni servite da rclone (solo libreria standard).

rclone non riprende i file interrotti: se un trasferimento fallisce cancella il file
``.partial`` e al giro successivo riparte da zero (documentazione di rclone, opzione
``--inplace``). Per i file grandi questo modulo aggiunge una vera ripresa usando i comandi
nativi di ciascun protocollo. La sorgente si legge da un punto preciso con
``rclone cat --offset`` (in streaming, niente disco locale).

==================  ==========================================================================
Destinazione        Come si riprende
==================  ==========================================================================
FTP / FTPS          SIZE del file parziale, poi APPE (accoda); alla fine RNFR/RNTO e MFMT
SFTP con shell      ``cat >> file.rsyncdl-partial`` via SSH; alla fine ``mv`` e ``touch``
WebDAV Nextcloud    upload a blocchi v2: i blocchi già caricati restano sul server (24 ore)
                    e vengono saltati; il server li assembla con MOVE
altre               nessuna ripresa possibile: il file riparte da capo (S3, WebDAV generico,
                    SMB non montata, SFTP senza shell)
==================  ==========================================================================

Il file in corso ha nome ``<nome>.rsyncdl-partial`` e prende il nome definitivo solo a fine
copia: chi guarda la destinazione non vede mai file troncati con il nome vero.
"""

from __future__ import annotations

import base64
import ftplib
import hashlib
import http.client
import posixpath
import re
import shlex
import socket
import ssl
import subprocess
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import datetime, timezone
from urllib.parse import quote, unquote, urlsplit

from .core import RsyncDlError, SshContext, _decode, _popen_flags, _terminate
from .i18n import _

PARTIAL_SUFFIX = ".rsyncdl-partial"
PIECE = 1024 * 1024  # lettura/scrittura a pezzi da 1 MiB


class Stopped(Exception):
    """Trasferimento fermato dall'utente (pausa o annullamento)."""


def parse_rate(value: str) -> float:
    """'20M' -> byte/s; numero senza suffisso = KiB/s (come rsync e rclone). 0 = nessun limite."""
    v = (value or "").strip()
    if not v:
        return 0.0
    m = re.match(r"^(\d+(?:\.\d+)?)([KkMmGg]?)$", v)
    if not m:
        return 0.0
    mult = {"": 1024, "k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}[m.group(2).lower()]
    return float(m.group(1)) * mult


class Pump:
    """Copia da uno stream a una funzione di scrittura con limite di banda, stop e conteggio."""

    def __init__(self, stop: threading.Event, on_bytes: Callable[[int], None], rate: float = 0.0):
        self.stop = stop
        self.on_bytes = on_bytes
        self.rate = rate
        self._t0 = time.monotonic()
        self._sent = 0

    def chunks(self, stream, limit: int | None = None):
        remaining = limit
        while remaining is None or remaining > 0:
            if self.stop.is_set():
                raise Stopped()
            n = PIECE if remaining is None else min(PIECE, remaining)
            data = stream.read(n)
            if not data:
                return
            if remaining is not None:
                remaining -= len(data)
            yield data
            self._sent += len(data)
            self.on_bytes(len(data))
            if self.rate:
                ahead = self._sent / self.rate - (time.monotonic() - self._t0)
                if ahead > 0:
                    time.sleep(min(ahead, 2.0))


# --------------------------------------------------------------------------- #
# Destinazioni con ripresa                                                      #
# --------------------------------------------------------------------------- #
class ResumableTarget:
    """Interfaccia comune. ``rel`` è il percorso del file sulla destinazione (POSIX)."""

    name = "base"

    def final_size(self, rel: str) -> int | None:
        raise NotImplementedError

    def resume_offset(self, rel: str, total: int) -> int:
        raise NotImplementedError

    def upload(self, rel: str, offset: int, total: int, stream, pump: Pump) -> None:
        raise NotImplementedError

    def finalize(self, rel: str, total: int, mtime: float | None) -> None:
        raise NotImplementedError

    def discard(self, rel: str) -> None:
        """Elimina un parziale non riutilizzabile (es. la sorgente è cambiata)."""

    def close(self) -> None:
        pass


class _ImplicitFTP_TLS(ftplib.FTP_TLS):
    """FTPS implicito: il canale di controllo è cifrato fin dalla connessione."""

    def connect(self, host="", port=0, timeout=-999, source_address=None):  # type: ignore[override]
        if host:
            self.host = host
        if port > 0:
            self.port = port
        if timeout != -999:
            self.timeout = timeout
        if source_address is not None:
            self.source_address = source_address
        sock = socket.create_connection((self.host, self.port), self.timeout, source_address=self.source_address)
        self.af = sock.family
        self.sock = self.context.wrap_socket(sock, server_hostname=self.host)
        self.file = self.sock.makefile("r", encoding=self.encoding)
        self.welcome = self.getresp()
        return self.welcome


class FtpTarget(ResumableTarget):
    """FTP e FTPS (esplicito o implicito) con ripresa tramite SIZE + APPE."""

    name = "ftp"

    def __init__(self, host: str, port: int, user: str, password: str, tls: str = "explicit",
                 insecure: bool = False, timeout: float = 60):
        self.host, self.user, self.password, self.tls = host, user or "anonymous", password, tls
        self.port = port or (990 if tls == "implicit" else 21)
        self.timeout = timeout
        self.insecure = insecure
        self.ftp: ftplib.FTP | None = None

    def _connect(self) -> ftplib.FTP:
        if self.ftp is not None:
            try:
                self.ftp.voidcmd("NOOP")
                return self.ftp
            except (OSError, ftplib.Error, EOFError):
                self.close()
        ctx = ssl.create_default_context()
        if self.insecure:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        if self.tls == "implicit":
            ftp: ftplib.FTP = _ImplicitFTP_TLS(context=ctx, timeout=self.timeout)
        elif self.tls == "explicit":
            ftp = ftplib.FTP_TLS(context=ctx, timeout=self.timeout)
        else:
            ftp = ftplib.FTP(timeout=self.timeout)
        ftp.connect(self.host, self.port)
        ftp.login(self.user, self.password)
        if isinstance(ftp, ftplib.FTP_TLS):
            ftp.prot_p()  # cifra anche il canale dati
        ftp.voidcmd("TYPE I")
        self.ftp = ftp
        return ftp

    def _size(self, path: str) -> int | None:
        ftp = self._connect()
        try:
            size = ftp.size(path)
            return int(size) if size is not None else None
        except ftplib.error_perm:
            return None

    def _mkdirs(self, directory: str) -> None:
        ftp = self._connect()
        cur = ""
        for part in [p for p in directory.split("/") if p]:
            cur += "/" + part
            try:
                ftp.mkd(cur)
            except ftplib.error_perm:
                pass  # esiste già

    def final_size(self, rel: str) -> int | None:
        return self._size(rel)

    def resume_offset(self, rel: str, total: int) -> int:
        size = self._size(rel + PARTIAL_SUFFIX) or 0
        if size > total:
            self.discard(rel)
            return 0
        return size

    def upload(self, rel: str, offset: int, total: int, stream, pump: Pump) -> None:
        self._mkdirs(posixpath.dirname(rel))
        ftp = self._connect()
        cmd = ("APPE " if offset else "STOR ") + rel + PARTIAL_SUFFIX
        conn = ftp.transfercmd(cmd)
        try:
            for data in pump.chunks(stream):
                conn.sendall(data)
            if isinstance(conn, ssl.SSLSocket):
                conn.unwrap()
        finally:
            conn.close()
        ftp.voidresp()

    def finalize(self, rel: str, total: int, mtime: float | None) -> None:
        ftp = self._connect()
        got = self._size(rel + PARTIAL_SUFFIX)
        if got != total:
            raise RsyncDlError(_("Dimensione inattesa dopo l'invio di {name}: {got} invece di {total}",
                                 name=rel, got=got, total=total))
        if self._size(rel) is not None:
            ftp.delete(rel)
        ftp.rename(rel + PARTIAL_SUFFIX, rel)
        if mtime:
            stamp = datetime.fromtimestamp(mtime, timezone.utc).strftime("%Y%m%d%H%M%S")
            try:
                ftp.sendcmd(f"MFMT {stamp} {rel}")
            except ftplib.Error:
                pass  # il server non permette di impostare la data

    def discard(self, rel: str) -> None:
        try:
            self._connect().delete(rel + PARTIAL_SUFFIX)
        except ftplib.Error:
            pass

    def close(self) -> None:
        if self.ftp is not None:
            try:
                self.ftp.quit()
            except (OSError, ftplib.Error, EOFError):
                self.ftp.close()
            self.ftp = None


class ShellTarget(ResumableTarget):
    """Server raggiungibile in SSH con una shell (anche se lo usi come SFTP): accoda con «cat >>»."""

    name = "ssh-shell"

    def __init__(self, ctx: SshContext):
        self.ctx = ctx

    def _run(self, cmd: str, timeout: float = 60) -> subprocess.CompletedProcess:
        return self.ctx.run_remote(cmd, timeout=timeout)

    def available(self) -> bool:
        cp = self._run("printf rsyncdl-ok", timeout=30)
        return cp.returncode == 0 and b"rsyncdl-ok" in cp.stdout

    def _stat(self, path: str) -> int | None:
        q = shlex.quote(path)
        cp = self._run(f"if [ -f {q} ]; then wc -c < {q}; fi")
        out = _decode(cp.stdout).strip()
        return int(out) if cp.returncode == 0 and out.isdigit() else None

    def final_size(self, rel: str) -> int | None:
        return self._stat(rel)

    def resume_offset(self, rel: str, total: int) -> int:
        size = self._stat(rel + PARTIAL_SUFFIX) or 0
        if size > total:
            self.discard(rel)
            return 0
        return size

    def upload(self, rel: str, offset: int, total: int, stream, pump: Pump) -> None:
        part = shlex.quote(rel + PARTIAL_SUFFIX)
        d = shlex.quote(posixpath.dirname(rel) or "/")
        redirect = ">>" if offset else ">"
        argv = self.ctx.ssh_argv(f"mkdir -p -- {d} && cat {redirect} {part}", mux=False)
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                env=self.ctx.env(), creationflags=_popen_flags())
        assert proc.stdin is not None
        try:
            for data in pump.chunks(stream):
                proc.stdin.write(data)
            proc.stdin.close()
        except Stopped:
            _terminate(proc)
            raise
        except BrokenPipeError:
            pass
        rc = proc.wait()
        if rc != 0:
            err = _decode(proc.stderr.read() if proc.stderr else b"")
            raise RsyncDlError(_("Scrittura sulla destinazione non riuscita: {err}", err=err.strip()[-400:]))

    def finalize(self, rel: str, total: int, mtime: float | None) -> None:
        got = self._stat(rel + PARTIAL_SUFFIX)
        if got != total:
            raise RsyncDlError(_("Dimensione inattesa dopo l'invio di {name}: {got} invece di {total}",
                                 name=rel, got=got, total=total))
        q, part = shlex.quote(rel), shlex.quote(rel + PARTIAL_SUFFIX)
        cmd = f"mv -f -- {part} {q}"
        if mtime:
            cmd += f" && (touch -d @{int(mtime)} -- {q} 2>/dev/null || true)"
        cp = self._run(cmd)
        if cp.returncode != 0:
            raise RsyncDlError(_("Rinomina finale non riuscita: {err}", err=_decode(cp.stderr).strip()[-400:]))

    def discard(self, rel: str) -> None:
        self._run(f"rm -f -- {shlex.quote(rel + PARTIAL_SUFFIX)}")


class NextcloudTarget(ResumableTarget):
    """WebDAV di Nextcloud con upload a blocchi v2 (blocchi da 5 MB a 5 GB, assemblati dal server)."""

    name = "nextcloud"

    def __init__(self, server: str, userid: str, user: str, password: str, chunk_size: int = 64 * 1024 * 1024,
                 insecure: bool = False, timeout: float = 120):
        u = urlsplit(server)
        self.scheme, self.netloc, self.base = u.scheme, u.netloc, u.path.rstrip("/")
        self.userid, self.user, self.password = userid, user, password
        self.chunk = chunk_size
        self.timeout = timeout
        self.insecure = insecure

    # -- HTTP --------------------------------------------------------------- #
    def _conn(self) -> http.client.HTTPConnection:
        if self.scheme == "https":
            ctx = ssl.create_default_context()
            if self.insecure:
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
            return http.client.HTTPSConnection(self.netloc, timeout=self.timeout, context=ctx)
        return http.client.HTTPConnection(self.netloc, timeout=self.timeout)

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        token = base64.b64encode(f"{self.user}:{self.password}".encode()).decode()
        h = {"Authorization": f"Basic {token}", "OCS-APIRequest": "true"}
        h.update(extra or {})
        return h

    def _req(self, method: str, path: str, body: bytes | None = None,
             headers: dict[str, str] | None = None) -> tuple[int, bytes]:
        conn = self._conn()
        try:
            conn.request(method, path, body=body, headers=self._headers(headers))
            r = conn.getresponse()
            return r.status, r.read()
        finally:
            conn.close()

    def _files_path(self, rel: str) -> str:
        return f"{self.base}/remote.php/dav/files/{quote(self.userid)}/{quote(rel.lstrip('/'))}"

    def _files_url(self, rel: str) -> str:
        return f"{self.scheme}://{self.netloc}{self._files_path(rel)}"

    def _upload_dir(self, rel: str, total: int) -> str:
        key = hashlib.sha1(f"{rel}|{total}".encode()).hexdigest()[:24]
        return f"{self.base}/remote.php/dav/uploads/{quote(self.userid)}/rsyncdl-{key}"

    def _propfind(self, path: str, depth: str) -> list[tuple[str, int | None]] | None:
        body = (b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:getcontentlength/>'
                b"</d:prop></d:propfind>")
        status, data = self._req("PROPFIND", path, body, {"Depth": depth, "Content-Type": "application/xml"})
        if status == 404:
            return None
        if status != 207:
            raise RsyncDlError(_("WebDAV: risposta inattesa {status} a PROPFIND", status=status))
        out = []
        ns = {"d": "DAV:"}
        for resp in ET.fromstring(data).findall("d:response", ns):
            href = unquote(resp.findtext("d:href", default="", namespaces=ns))
            length = resp.findtext(".//d:getcontentlength", default="", namespaces=ns)
            out.append((href, int(length) if length.isdigit() else None))
        return out

    def _mkcols(self, rel_dir: str) -> None:
        cur = ""
        for part in [p for p in rel_dir.split("/") if p]:
            cur += "/" + part
            self._req("MKCOL", self._files_path(cur))  # 405 = esiste già

    def final_size(self, rel: str) -> int | None:
        res = self._propfind(self._files_path(rel), "0")
        return res[0][1] if res else None

    def _chunks(self, rel: str, total: int) -> dict[int, int]:
        res = self._propfind(self._upload_dir(rel, total), "1")
        if res is None:
            return {}
        out = {}
        for href, length in res:
            name = href.rstrip("/").rsplit("/", 1)[-1]
            if name.isdigit() and length is not None:
                out[int(name)] = length
        return out

    def resume_offset(self, rel: str, total: int) -> int:
        chunks = self._chunks(rel, total)
        n = 0
        while chunks.get(n + 1) == min(self.chunk, total - n * self.chunk) and (n + 1) * self.chunk <= total:
            n += 1
        # i blocchi oltre il primo «buco» o incompleti vanno ricaricati
        for k in [k for k in chunks if k > n]:
            self._req("DELETE", f"{self._upload_dir(rel, total)}/{k:05d}")
        return n * self.chunk

    def upload(self, rel: str, offset: int, total: int, stream, pump: Pump) -> None:
        if offset % self.chunk:
            raise RsyncDlError(_("Ripresa WebDAV non allineata ai blocchi."))
        updir = self._upload_dir(rel, total)
        dest = {"Destination": self._files_url(rel), "OC-Total-Length": str(total)}
        status, _body = self._req("MKCOL", updir, headers=dest)
        if status not in (201, 405):
            raise RsyncDlError(_("WebDAV: impossibile creare la cartella di upload ({status}).", status=status))
        index = offset // self.chunk + 1
        pos = offset
        while pos < total:
            size = min(self.chunk, total - pos)
            conn = self._conn()
            try:
                conn.putrequest("PUT", f"{updir}/{index:05d}")
                for k, v in self._headers({**dest, "Content-Length": str(size)}).items():
                    conn.putheader(k, v)
                conn.endheaders()
                sent = 0
                for data in pump.chunks(stream, size):
                    conn.send(data)
                    sent += len(data)
                if sent != size:
                    raise RsyncDlError(_("La sorgente si è interrotta prima della fine del file."))
                r = conn.getresponse()
                r.read()
                if r.status not in (200, 201, 204):
                    raise RsyncDlError(_("WebDAV: invio del blocco {n} non riuscito ({status}).", n=index,
                                         status=r.status))
            finally:
                conn.close()
            pos += size
            index += 1

    def finalize(self, rel: str, total: int, mtime: float | None) -> None:
        self._mkcols(posixpath.dirname(rel))
        headers = {"Destination": self._files_url(rel), "OC-Total-Length": str(total), "Overwrite": "T"}
        if mtime:
            headers["X-OC-Mtime"] = str(int(mtime))
        status, _body = self._req("MOVE", f"{self._upload_dir(rel, total)}/.file", headers=headers)
        if status not in (201, 204):
            raise RsyncDlError(_("WebDAV: assemblaggio del file non riuscito ({status}).", status=status))

    def discard(self, rel: str) -> None:
        pass  # la cartella dipende dalla dimensione: una nuova dimensione usa una nuova cartella


_NC_FILES = re.compile(r"^(https?://[^/]+(?:/.*?)?)/remote\.php/(?:dav/files/([^/]+)|webdav)(/.*)?$")


def nextcloud_split(url: str, path: str) -> tuple[str, str, str] | None:
    """(server, userid, percorso relativo) da URL+percorso di Nextcloud, oppure None."""
    full = url.rstrip("/") + "/" + path.lstrip("/")
    m = _NC_FILES.match(full)
    if not m or not m.group(2):
        return None
    return m.group(1), unquote(m.group(2)), (m.group(3) or "/")
