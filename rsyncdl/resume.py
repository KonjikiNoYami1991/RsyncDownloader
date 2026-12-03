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
S3 e compatibili    upload multipart: le parti già caricate restano sul server (ListParts) e si
                    riparte dalla prima mancante; firma AWS SigV4; annullando, l'upload è abortito
WebDAV generico     scelto interrogando il server: TUS (Upload-Offset), SabreDAV PATCH
                    (X-Update-Range: append) o PUT con Content-Range (es. Apache mod_dav,
                    attivato solo se una prova dimostra che il server accoda davvero)
altre               nessuna ripresa possibile: il file riparte da capo (WebDAV senza nessuno
                    dei metodi sopra, es. nginx; SMB non montata; SFTP senza shell; S3 con
                    credenziali da ruolo IAM)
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

    def set_mtime(self, rel: str, mtime: float | None) -> None:
        """Data di modifica da applicare (per S3 va indicata all'inizio dell'upload)."""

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
            # GNU: touch -d @epoch ; BSD/macOS: touch -t AAAAMMGGhhmm.ss (in UTC)
            stamp = datetime.fromtimestamp(int(mtime), timezone.utc).strftime("%Y%m%d%H%M.%S")
            cmd += (f" && (touch -d @{int(mtime)} -- {q} 2>/dev/null || TZ=UTC touch -t {stamp} -- {q} "
                    f"2>/dev/null || true)")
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


# --------------------------------------------------------------------------- #
# S3 (e compatibili): upload multipart con ripresa                              #
# --------------------------------------------------------------------------- #
_S3NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
S3_MIN_PART = 5 * 1024 * 1024        # limiti di S3: parti da 5 MiB a 5 GiB, al massimo 10000 parti
S3_MAX_PARTS = 10000


def _uri_encode(text: str, keep_slash: bool) -> str:
    return quote(text, safe="-_.~" + ("/" if keep_slash else ""))


def sigv4_headers(method: str, host: str, path: str, query: dict[str, str], headers: dict[str, str],
                  payload_hash: str, access_key: str, secret_key: str, region: str,
                  session_token: str = "", now: datetime | None = None) -> dict[str, str]:
    """Intestazioni firmate AWS Signature Version 4 per S3 (``path`` già codificato)."""
    import hmac

    now = now or datetime.now(timezone.utc)
    amzdate = now.strftime("%Y%m%dT%H%M%SZ")
    day = amzdate[:8]
    h = {k.lower(): str(v) for k, v in headers.items()}
    h["host"] = host
    h["x-amz-date"] = amzdate
    h["x-amz-content-sha256"] = payload_hash
    if session_token:
        h["x-amz-security-token"] = session_token
    canonical_query = "&".join(f"{_uri_encode(k, False)}={_uri_encode(v, False)}" for k, v in sorted(query.items()))
    names = sorted(h)
    canonical_headers = "".join(f"{k}:{' '.join(h[k].strip().split())}\n" for k in names)
    signed = ";".join(names)
    creq = "\n".join([method, path, canonical_query, canonical_headers, signed, payload_hash])
    scope = f"{day}/{region}/s3/aws4_request"
    sts = "\n".join(["AWS4-HMAC-SHA256", amzdate, scope, hashlib.sha256(creq.encode()).hexdigest()])

    def _hmac(key: bytes, msg: str) -> bytes:
        return hmac.new(key, msg.encode(), hashlib.sha256).digest()

    k = _hmac(_hmac(_hmac(_hmac(("AWS4" + secret_key).encode(), day), region), "s3"), "aws4_request")
    sig = hmac.new(k, sts.encode(), hashlib.sha256).hexdigest()
    h["authorization"] = f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, SignedHeaders={signed}, Signature={sig}"
    return h


class S3Target(ResumableTarget):
    """Upload multipart S3: le parti già caricate restano sul server e si riprende dalla prima mancante.

    La dimensione delle parti dipende solo dalla dimensione del file, così una ripresa ritrova
    sempre le stesse parti. Un upload annullato viene abortito per non lasciare parti a pagamento.
    """

    name = "s3"

    def __init__(self, endpoint: str, region: str, bucket: str, access_key: str, secret_key: str,
                 session_token: str = "", path_style: bool = True, insecure: bool = False, timeout: float = 120,
                 part_size: int = S3_MIN_PART):
        self.region = region or "us-east-1"
        self.bucket = bucket
        self.access_key, self.secret_key, self.token = access_key, secret_key, session_token
        self.path_style = path_style
        if not endpoint:
            endpoint = f"https://s3.{self.region}.amazonaws.com"
        u = urlsplit(endpoint if "://" in endpoint else "https://" + endpoint)
        self.scheme, self.netloc = u.scheme, u.netloc
        self.timeout, self.insecure = timeout, insecure
        self.base_part = max(S3_MIN_PART, part_size)
        self._mtime: dict[str, float] = {}
        self._uploads: dict[str, tuple[str, dict[int, str]]] = {}  # key -> (UploadId, {parte: ETag})

    # -- HTTP --------------------------------------------------------------- #
    def part_size(self, total: int) -> int:
        """Parti piccole = ripresa più fine: al massimo 1000 parti per file, mai sotto 5 MiB (limite S3).

        Dipende solo dalla dimensione del file, così una ripresa ritrova sempre le stesse parti.
        """
        mib = 1024 * 1024
        size = max(self.base_part, -(-total // 1000 // mib) * mib)
        while size * S3_MAX_PARTS < total:
            size *= 2
        return size

    def _host(self) -> str:
        return self.netloc if self.path_style else f"{self.bucket}.{self.netloc}"

    def _path(self, key: str = "") -> str:
        p = "/" + _uri_encode(key.lstrip("/"), True) if key else "/"
        return f"/{_uri_encode(self.bucket, False)}{p if key else ''}" if self.path_style else p

    def _conn(self) -> http.client.HTTPConnection:
        if self.scheme == "https":
            ctx = ssl.create_default_context()
            if self.insecure:
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
            return http.client.HTTPSConnection(self._host(), timeout=self.timeout, context=ctx)
        return http.client.HTTPConnection(self._host(), timeout=self.timeout)

    def _signed(self, method: str, path: str, query: dict[str, str], headers: dict[str, str] | None,
                payload_hash: str) -> tuple[str, dict[str, str]]:
        h = sigv4_headers(method, self._host(), path, query, headers or {}, payload_hash, self.access_key,
                          self.secret_key, self.region, self.token)
        qs = "&".join(f"{_uri_encode(k, False)}={_uri_encode(v, False)}" if v else _uri_encode(k, False)
                      for k, v in sorted(query.items()))
        return path + ("?" + qs if qs else ""), h

    def _req(self, method: str, key: str, query: dict[str, str] | None = None, body: bytes = b"",
             headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
        url, h = self._signed(method, self._path(key), query or {}, headers, hashlib.sha256(body).hexdigest())
        conn = self._conn()
        try:
            conn.request(method, url, body=body or None, headers=h)
            r = conn.getresponse()
            return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
        finally:
            conn.close()

    @staticmethod
    def _error(status: int, body: bytes) -> str:
        try:
            root = ET.fromstring(body)
            code = root.findtext("Code") or ""
            msg = root.findtext("Message") or ""
            return f"{status} {code} {msg}".strip()
        except ET.ParseError:
            return str(status)

    # -- multipart ---------------------------------------------------------- #
    def _find_upload(self, key: str) -> str | None:
        status, _h, body = self._req("GET", "", {"uploads": "", "prefix": key})
        if status != 200:
            raise RsyncDlError(_("S3: elenco degli upload in corso non riuscito ({err}).",
                                 err=self._error(status, body)))
        best = None
        for up in ET.fromstring(body).findall("s3:Upload", _S3NS):
            if up.findtext("s3:Key", namespaces=_S3NS) == key:
                initiated = up.findtext("s3:Initiated", default="", namespaces=_S3NS)
                uid = up.findtext("s3:UploadId", namespaces=_S3NS)
                if uid and (best is None or initiated > best[0]):
                    best = (initiated, uid)
        return best[1] if best else None

    def _list_parts(self, key: str, upload_id: str) -> dict[int, tuple[int, str]]:
        parts: dict[int, tuple[int, str]] = {}
        marker = "0"
        while True:
            status, _h, body = self._req("GET", key, {"uploadId": upload_id, "part-number-marker": marker})
            if status == 404:
                return {}
            if status != 200:
                raise RsyncDlError(_("S3: elenco delle parti non riuscito ({err}).", err=self._error(status, body)))
            root = ET.fromstring(body)
            for p in root.findall("s3:Part", _S3NS):
                n = int(p.findtext("s3:PartNumber", default="0", namespaces=_S3NS))
                parts[n] = (int(p.findtext("s3:Size", default="0", namespaces=_S3NS)),
                            p.findtext("s3:ETag", default="", namespaces=_S3NS))
            if root.findtext("s3:IsTruncated", default="false", namespaces=_S3NS) != "true":
                return parts
            marker = root.findtext("s3:NextPartNumberMarker", default="0", namespaces=_S3NS)

    def _abort(self, key: str, upload_id: str) -> None:
        self._req("DELETE", key, {"uploadId": upload_id})

    def final_size(self, rel: str) -> int | None:
        status, h, _b = self._req("HEAD", rel)
        if status == 404:
            return None
        if status != 200:
            raise RsyncDlError(_("S3: risposta inattesa {status}.", status=status))
        return int(h.get("content-length", "0"))

    def set_mtime(self, rel: str, mtime: float | None) -> None:
        if mtime:
            self._mtime[rel] = mtime

    def resume_offset(self, rel: str, total: int) -> int:
        psize = self.part_size(total)
        uid = self._find_upload(rel)
        if not uid:
            self._uploads.pop(rel, None)
            return 0
        parts = self._list_parts(rel, uid)
        n = 0
        while n + 1 in parts and parts[n + 1][0] == min(psize, total - n * psize) and (n + 1) * psize <= total:
            n += 1
        if not n and parts:
            # parti di dimensione diversa (altro programma o altra versione): si ricomincia pulito
            self._abort(rel, uid)
            self._uploads.pop(rel, None)
            return 0
        self._uploads[rel] = (uid, {k: parts[k][1] for k in range(1, n + 1)})
        return n * psize

    def upload(self, rel: str, offset: int, total: int, stream, pump: Pump) -> None:
        psize = self.part_size(total)
        if offset % psize:
            raise RsyncDlError(_("Ripresa S3 non allineata alle parti."))
        if rel not in self._uploads:
            headers = {}
            if rel in self._mtime:
                headers["x-amz-meta-mtime"] = f"{self._mtime[rel]:.9f}"  # stessa convenzione di rclone
            status, _h, body = self._req("POST", rel, {"uploads": ""}, headers=headers)
            if status != 200:
                raise RsyncDlError(_("S3: avvio dell'upload non riuscito ({err}).", err=self._error(status, body)))
            uid = ET.fromstring(body).findtext("s3:UploadId", namespaces=_S3NS) or ""
            self._uploads[rel] = (uid, {})
        uid, etags = self._uploads[rel]
        number = offset // psize + 1
        pos = offset
        while pos < total:
            size = min(psize, total - pos)
            url, h = self._signed("PUT", self._path(rel), {"partNumber": str(number), "uploadId": uid},
                                  {"content-length": str(size)}, "UNSIGNED-PAYLOAD")
            conn = self._conn()
            try:
                conn.putrequest("PUT", url, skip_host=True, skip_accept_encoding=True)
                for k, v in h.items():
                    conn.putheader(k, v)
                conn.endheaders()
                sent = 0
                for data in pump.chunks(stream, size):
                    conn.send(data)
                    sent += len(data)
                if sent != size:
                    raise RsyncDlError(_("La sorgente si è interrotta prima della fine del file."))
                r = conn.getresponse()
                body = r.read()
                if r.status != 200:
                    raise RsyncDlError(_("S3: invio della parte {n} non riuscito ({err}).", n=number,
                                         err=self._error(r.status, body)))
                etags[number] = r.getheader("ETag") or ""
            finally:
                conn.close()
            pos += size
            number += 1

    def finalize(self, rel: str, total: int, mtime: float | None) -> None:
        uid, etags = self._uploads[rel]
        xml = "".join(f"<Part><PartNumber>{n}</PartNumber><ETag>{etags[n]}</ETag></Part>" for n in sorted(etags))
        body = f"<CompleteMultipartUpload>{xml}</CompleteMultipartUpload>".encode()
        status, _h, resp = self._req("POST", rel, {"uploadId": uid}, body=body,
                                     headers={"content-type": "application/xml"})
        if status != 200 or b"<Error>" in resp:
            raise RsyncDlError(_("S3: completamento dell'upload non riuscito ({err}).", err=self._error(status, resp)))
        self._uploads.pop(rel, None)
        got = self.final_size(rel)
        if got != total:
            raise RsyncDlError(_("Dimensione inattesa dopo l'invio di {name}: {got} invece di {total}",
                                 name=rel, got=got, total=total))

    def discard(self, rel: str) -> None:
        uid = self._uploads.pop(rel, (None, {}))[0] or self._find_upload(rel)
        if uid:
            self._abort(rel, uid)


# --------------------------------------------------------------------------- #
# WebDAV generico: TUS, SabreDAV PATCH o PUT con Content-Range                  #
# --------------------------------------------------------------------------- #
class WebDavTarget(ResumableTarget):
    """WebDAV di qualsiasi server: il metodo di ripresa si sceglie interrogando il server.

    1. TUS (protocollo aperto per upload riprendibili): il server annuncia ``Tus-Version``;
    2. SabreDAV PATCH con ``X-Update-Range: append``: annunciato nell'intestazione ``DAV:``;
    3. PUT con ``Content-Range``: non standard, lo usa per esempio mod_dav di Apache; si attiva
       solo se una prova su un file temporaneo dimostra che il server accoda davvero
       (nginx, per esempio, risponde 501 e lascia il file intatto).
    I dati si inviano a segmenti: ogni segmento confermato dal server resta acquisito.
    """

    SEGMENT = 16 * 1024 * 1024

    def __init__(self, base_url: str, user: str, password: str, insecure: bool = False, timeout: float = 120,
                 segment: int = SEGMENT, state_file: str | None = None):
        u = urlsplit(base_url)
        self.scheme, self.netloc, self.base = u.scheme, u.netloc, u.path.rstrip("/")
        self.user, self.password = user, password
        self.insecure, self.timeout, self.segment = insecure, timeout, segment
        self.method: str | None = None
        self.state_file = state_file
        self.name = "webdav"

    # -- HTTP --------------------------------------------------------------- #
    def _conn(self, netloc: str | None = None, scheme: str | None = None) -> http.client.HTTPConnection:
        netloc, scheme = netloc or self.netloc, scheme or self.scheme
        if scheme == "https":
            ctx = ssl.create_default_context()
            if self.insecure:
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
            return http.client.HTTPSConnection(netloc, timeout=self.timeout, context=ctx)
        return http.client.HTTPConnection(netloc, timeout=self.timeout)

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        h = {}
        if self.user or self.password:
            token = base64.b64encode(f"{self.user}:{self.password}".encode()).decode()
            h["Authorization"] = f"Basic {token}"
        h.update(extra or {})
        return h

    def _path(self, rel: str) -> str:
        return f"{self.base}/{quote(rel.lstrip('/'))}"

    def _abs(self, path: str) -> str:
        return f"{self.scheme}://{self.netloc}{path}"

    def _req(self, method: str, path: str, body: bytes | None = None, headers: dict[str, str] | None = None,
             url: str | None = None) -> tuple[int, dict[str, str], bytes]:
        scheme, netloc = self.scheme, self.netloc
        if url:  # URL assoluto (es. Location di TUS)
            u = urlsplit(url)
            scheme, netloc, path = u.scheme, u.netloc, u.path + ("?" + u.query if u.query else "")
        conn = self._conn(netloc, scheme)
        try:
            conn.request(method, path, body=body, headers=self._headers(headers))
            r = conn.getresponse()
            return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
        finally:
            conn.close()

    def _send(self, method: str, path: str, size: int, stream, pump: Pump, headers: dict[str, str],
              url: str | None = None) -> tuple[int, dict[str, str]]:
        scheme, netloc = self.scheme, self.netloc
        if url:
            u = urlsplit(url)
            scheme, netloc, path = u.scheme, u.netloc, u.path + ("?" + u.query if u.query else "")
        conn = self._conn(netloc, scheme)
        try:
            conn.putrequest(method, path)
            for k, v in self._headers({**headers, "Content-Length": str(size)}).items():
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
            return r.status, {k.lower(): v for k, v in r.getheaders()}
        finally:
            conn.close()

    # -- scelta del metodo -------------------------------------------------- #
    def detect(self, probe_dir: str = "") -> str | None:
        """Sceglie il metodo di ripresa; la prova Content-Range si fa in ``probe_dir`` (la destinazione)."""
        self._probe_dir = probe_dir
        status, h, _b = self._req("OPTIONS", self.base + "/")
        if status in (200, 204) and "1.0.0" in h.get("tus-version", ""):
            self.method = "tus"
        elif "sabredav-partialupdate" in h.get("dav", "").lower():
            self.method = "sabredav-patch"
        elif self._probe_content_range():
            self.method = "content-range"
        else:
            self.method = None
        if self.method:
            self.name = f"webdav {self.method}"
        return self.method

    def _probe_content_range(self) -> bool:
        probe_dir = getattr(self, "_probe_dir", "")
        self._mkcols(probe_dir)
        probe = posixpath.join(probe_dir, f".rsyncdl-probe-{hashlib.sha1(str(time.time()).encode()).hexdigest()[:12]}")
        path = self._path(probe)
        try:
            status, _h, _b = self._req("PUT", path, b"abc")
            if status not in (200, 201, 204):
                return False
            status, _h, _b = self._req("PUT", path, b"def", {"Content-Range": "bytes 3-5/6"})
            if status not in (200, 201, 204):
                return False
            status, _h, body = self._req("GET", path)
            return status == 200 and body == b"abcdef"
        except (OSError, http.client.HTTPException):
            return False
        finally:
            try:
                self._req("DELETE", path)
            except (OSError, http.client.HTTPException):
                pass

    # -- stato TUS (l'URL dell'upload va ricordato tra un avvio e l'altro) ---- #
    def _state(self) -> dict:
        if not self.state_file:
            return {}
        try:
            import json

            with open(self.state_file, encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    def _save_state(self, data: dict) -> None:
        if self.state_file:
            import json
            from pathlib import Path

            from .core import atomic_write_text

            atomic_write_text(Path(self.state_file), json.dumps(data, indent=1))

    def _key(self, rel: str, total: int) -> str:
        return f"{self._abs(self._path(rel))}|{total}"

    # -- operazioni ---------------------------------------------------------- #
    def _size(self, path: str) -> int | None:
        status, h, _b = self._req("HEAD", path)
        if status in (404, 410):
            return None
        if status not in (200, 204):
            raise RsyncDlError(_("WebDAV: risposta inattesa {status} a HEAD", status=status))
        return int(h.get("content-length", "0"))

    def _mkcols(self, rel_dir: str) -> None:
        cur = ""
        for part in [p for p in rel_dir.split("/") if p]:
            cur += "/" + part
            self._req("MKCOL", self._path(cur))  # 405 = esiste già

    def final_size(self, rel: str) -> int | None:
        return self._size(self._path(rel))

    def resume_offset(self, rel: str, total: int) -> int:
        if self.method == "tus":
            loc = self._state().get(self._key(rel, total))
            if not loc:
                return 0
            status, h, _b = self._req("HEAD", "", headers={"Tus-Resumable": "1.0.0"}, url=loc)
            if status not in (200, 204) or "upload-offset" not in h:
                self._forget(rel, total)
                return 0
            return int(h["upload-offset"])
        size = self._size(self._path(rel + PARTIAL_SUFFIX)) or 0
        if size > total:
            self.discard(rel)
            return 0
        return size

    def _forget(self, rel: str, total: int) -> None:
        state = self._state()
        if state.pop(self._key(rel, total), None) is not None:
            self._save_state(state)

    def set_mtime(self, rel: str, mtime: float | None) -> None:
        self._mtime = mtime

    def upload(self, rel: str, offset: int, total: int, stream, pump: Pump) -> None:
        if self.method is None:
            raise RsyncDlError(_("Questo server WebDAV non permette la ripresa."))
        self._mkcols(posixpath.dirname(rel))
        if self.method == "tus":
            self._upload_tus(rel, offset, total, stream, pump)
            return
        part = self._path(rel + PARTIAL_SUFFIX)
        pos = offset
        while pos < total:
            size = min(self.segment, total - pos)
            if pos == 0:
                status, _h = self._send("PUT", part, size, stream, pump, {})
            elif self.method == "sabredav-patch":
                status, _h = self._send("PATCH", part, size, stream, pump, {
                    "Content-Type": "application/x-sabredav-partialupdate", "X-Update-Range": "append"})
            else:
                status, _h = self._send("PUT", part, size, stream, pump,
                                        {"Content-Range": f"bytes {pos}-{pos + size - 1}/{total}"})
            if status not in (200, 201, 204):
                raise RsyncDlError(_("WebDAV: invio del segmento non riuscito ({status}).", status=status))
            pos += size

    def _upload_tus(self, rel: str, offset: int, total: int, stream, pump: Pump) -> None:
        state = self._state()
        key = self._key(rel, total)
        loc = state.get(key)
        if not loc:
            meta = "filename " + base64.b64encode(posixpath.basename(rel).encode()).decode()
            if getattr(self, "_mtime", None):
                meta += ",mtime " + base64.b64encode(str(int(self._mtime)).encode()).decode()
            parent = self._path(posixpath.dirname(rel)).rstrip("/") + "/"
            status, h, _b = self._req("POST", parent, b"", {"Tus-Resumable": "1.0.0", "Upload-Length": str(total),
                                                          "Upload-Metadata": meta})
            if status != 201 or "location" not in h:
                raise RsyncDlError(_("TUS: creazione dell'upload non riuscita ({status}).", status=status))
            from urllib.parse import urljoin

            loc = urljoin(self._abs(parent), h["location"])
            state[key] = loc
            self._save_state(state)
        pos = offset
        while pos < total:
            size = min(self.segment, total - pos)
            status, h = self._send("PATCH", "", size, stream, pump, {
                "Tus-Resumable": "1.0.0", "Upload-Offset": str(pos),
                "Content-Type": "application/offset+octet-stream"}, url=loc)
            if status != 204 or int(h.get("upload-offset", "-1")) != pos + size:
                raise RsyncDlError(_("TUS: invio non accettato ({status}).", status=status))
            pos += size

    def finalize(self, rel: str, total: int, mtime: float | None) -> None:
        if self.method == "tus":
            self._forget(rel, total)
        else:
            got = self._size(self._path(rel + PARTIAL_SUFFIX))
            if got != total:
                raise RsyncDlError(_("Dimensione inattesa dopo l'invio di {name}: {got} invece di {total}",
                                     name=rel, got=got, total=total))
            status, _h, _b = self._req("MOVE", self._path(rel + PARTIAL_SUFFIX),
                                       headers={"Destination": self._abs(self._path(rel)), "Overwrite": "T"})
            if status not in (201, 204):
                raise RsyncDlError(_("WebDAV: rinomina finale non riuscita ({status}).", status=status))
        got = self.final_size(rel)
        if got != total:
            raise RsyncDlError(_("Dimensione inattesa dopo l'invio di {name}: {got} invece di {total}",
                                 name=rel, got=got, total=total))

    def discard(self, rel: str) -> None:
        if self.method == "tus":
            for key, loc in list(self._state().items()):
                if key.startswith(self._abs(self._path(rel)) + "|"):
                    self._req("DELETE", "", headers={"Tus-Resumable": "1.0.0"}, url=loc)
                    self._forget(rel, int(key.rsplit("|", 1)[1]))
            return
        self._req("DELETE", self._path(rel + PARTIAL_SUFFIX))
