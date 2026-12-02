"""Ripresa dei file grandi per le destinazioni rclone: FTP reale (pyftpdlib), shell via SSH, Nextcloud simulato."""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import pytest

from rsyncdl import core, dest, resume
from rsyncdl.core import Backend, Profile, SshContext, TransferOptions
from rsyncdl.dest import Destination

HERE = Path(__file__).resolve().parent
FAKESSH = str(HERE / "fakessh.sh")
RCLONE = shutil.which("rclone")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class StopAfter:
    """Ferma il trasferimento dopo ``limit`` byte (simula una pausa o una rete caduta)."""

    def __init__(self, limit: int):
        self.limit, self.count, self.event = limit, 0, threading.Event()

    def __call__(self, n: int) -> None:
        self.count += n
        if self.count >= self.limit:
            self.event.set()


def test_parse_rate_and_pump():
    assert resume.parse_rate("") == 0 and resume.parse_rate("2M") == 2 * 1024 ** 2
    assert resume.parse_rate("100") == 100 * 1024
    stop = StopAfter(3 * resume.PIECE)
    pump = resume.Pump(stop.event, stop)
    got = b""
    with pytest.raises(resume.Stopped):
        for chunk in pump.chunks(io.BytesIO(os.urandom(5 * resume.PIECE))):
            got += chunk
    assert len(got) == 3 * resume.PIECE


def test_nextcloud_split():
    assert resume.nextcloud_split("https://c.example.com", "/remote.php/dav/files/mario/backup/x") == (
        "https://c.example.com", "mario", "/backup/x")
    assert resume.nextcloud_split("https://c.example.com/nc", "/remote.php/dav/files/a%20b/x")[1] == "a b"
    assert resume.nextcloud_split("https://c.example.com", "/remote.php/webdav/x") is None


# --------------------------------------------------------------- shell/SSH ---
@pytest.mark.skipif(os.name == "nt", reason="POSIX")
def test_shell_target_resume(tmp_path):
    b = Backend("native", ["rsync"], [FAKESSH])
    ctx = SshContext(Profile(host="dest"), b)
    try:
        target = resume.ShellTarget(ctx)
        assert target.available()
        data = os.urandom(5 * resume.PIECE + 123)
        rel = str(tmp_path / "out" / "big file.bin")
        assert target.final_size(rel) is None and target.resume_offset(rel, len(data)) == 0
        stop = StopAfter(2 * resume.PIECE)
        with pytest.raises(resume.Stopped):
            target.upload(rel, 0, len(data), io.BytesIO(data), resume.Pump(stop.event, stop))
        off = target.resume_offset(rel, len(data))
        assert 0 < off < len(data)
        ev = threading.Event()
        target.upload(rel, off, len(data), io.BytesIO(data[off:]), resume.Pump(ev, lambda n: None))
        target.finalize(rel, len(data), 1_600_000_000)
        out = Path(rel)
        assert sha(out.read_bytes()) == sha(data) and int(out.stat().st_mtime) == 1_600_000_000
        assert not Path(rel + resume.PARTIAL_SUFFIX).exists()
    finally:
        ctx.close()


# --------------------------------------------------------- Nextcloud (mock) ---
class _NcStore:
    def __init__(self):
        self.files: dict[str, bytes] = {}
        self.dirs: set[str] = set()
        self.mtimes: dict[str, int] = {}


def _nc_handler(store: _NcStore):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _p(self) -> str:
            return unquote(self.path).rstrip("/")

        def _reply(self, code: int, body: bytes = b"") -> None:
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_MKCOL(self):
            p = self._p()
            if p in store.dirs:
                return self._reply(405)
            store.dirs.add(p)
            self._reply(201)

        def do_PUT(self):
            n = int(self.headers["Content-Length"])
            store.files[self._p()] = self.rfile.read(n)
            self._reply(201)

        def do_DELETE(self):
            store.files.pop(self._p(), None)
            self._reply(204)

        def do_PROPFIND(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            p = self._p()
            items = []
            if p in store.files:
                items = [(p, len(store.files[p]))]
            elif p in store.dirs:
                items = [(p, None)] + [(k, len(v)) for k, v in store.files.items() if k.rsplit("/", 1)[0] == p]
            else:
                return self._reply(404)
            parts = "".join(f"<d:response><d:href>{h}</d:href><d:propstat><d:prop>"
                            f"{'' if n is None else f'<d:getcontentlength>{n}</d:getcontentlength>'}"
                            f"</d:prop></d:propstat></d:response>" for h, n in items)
            self._reply(207, f'<?xml version="1.0"?><d:multistatus xmlns:d="DAV:">{parts}</d:multistatus>'.encode())

        def do_MOVE(self):
            updir = self._p().rsplit("/", 1)[0]
            chunks = sorted((k, v) for k, v in store.files.items() if k.rsplit("/", 1)[0] == updir)
            data = b"".join(v for _k, v in chunks)
            if len(data) != int(self.headers["OC-Total-Length"]):
                return self._reply(400)
            target = unquote(self.headers["Destination"].split("://", 1)[1].split("/", 1)[1])
            store.files["/" + target] = data
            store.mtimes["/" + target] = int(self.headers.get("X-OC-Mtime", "0"))
            for k, _v in chunks:
                del store.files[k]
            store.dirs.discard(updir)
            self._reply(201)

    return H


def test_nextcloud_target_resume():
    store = _NcStore()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _nc_handler(store))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        target = resume.NextcloudTarget(url, "mario", "mario", "pw", chunk_size=resume.PIECE)
        data = os.urandom(4 * resume.PIECE + 777)
        rel = "/backup/video.mkv"
        stop = StopAfter(2 * resume.PIECE + 10)
        with pytest.raises(resume.Stopped):
            target.upload(rel, 0, len(data), io.BytesIO(data), resume.Pump(stop.event, stop))
        updir = unquote(target._upload_dir(rel, len(data)))
        assert sorted(k for k in store.files if k.startswith(updir)) == [f"{updir}/0000{i}" for i in (1, 2, 3)]
        # un blocco incompleto (connessione caduta a metà) non va considerato
        store.files[f"{updir}/00004"] = b"x" * 1000
        off = target.resume_offset(rel, len(data))
        assert off == 3 * resume.PIECE and f"{updir}/00004" not in store.files
        target.upload(rel, off, len(data), io.BytesIO(data[off:]), resume.Pump(threading.Event(), lambda n: None))
        target.finalize(rel, len(data), 1_650_000_000)
        final = "/remote.php/dav/files/mario/backup/video.mkv"
        assert sha(store.files[final]) == sha(data) and store.mtimes[final] == 1_650_000_000
        assert target.final_size(rel) == len(data)
    finally:
        srv.shutdown()


# ------------------------------------------------------- FTP reale + rclone ---
@pytest.fixture()
def ftp_server(tmp_path):
    pytest.importorskip("pyftpdlib")
    from pyftpdlib.authorizers import DummyAuthorizer
    from pyftpdlib.handlers import FTPHandler
    from pyftpdlib.servers import ThreadedFTPServer

    home = tmp_path / "ftphome"
    home.mkdir()
    auth = DummyAuthorizer()
    auth.add_user("u", "pw", str(home), perm="elradfmwMT")
    handler = type("H", (FTPHandler,), {"authorizer": auth, "passive_ports": range(60000, 60100)})
    server = ThreadedFTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield home, server.address[1]
    server.close_all()


@pytest.mark.skipif(not RCLONE or os.name == "nt", reason="serve rclone")
def test_rclone_job_ftp_resume(tmp_path, ftp_server, monkeypatch):
    monkeypatch.setattr(core, "log_dir", lambda: (tmp_path / "logs").mkdir(exist_ok=True) or tmp_path / "logs")
    home, port = ftp_server
    src = tmp_path / "vm" / "data"
    (src / "sub").mkdir(parents=True)
    big = os.urandom(3 * 1024 * 1024 + 55)
    (src / "sub" / "big.iso").write_bytes(big)
    (src / "small.txt").write_text("ciao")
    b = Backend("native", [shutil.which("rsync") or "rsync"], ["ssh"])
    ctx = SshContext(Profile(host="vm"), b)
    d = Destination(kind="ftp", host="127.0.0.1", port=port, user="u", password="pw", ftp_tls="none", path="/backup")
    opts = TransferOptions(resume_threshold_mb=1, bwlimit="1024", retry_wait=1)
    job = dest.RcloneJob([str(src)], "/backup", dest=d, rclone=RCLONE, src_prefix="")
    lines: list[str] = []
    t = threading.Thread(target=job.run, args=(ctx, opts), kwargs={"on_line": lambda j, s: lines.append(s)})
    t.start()
    partial = home / "backup" / "data" / "sub" / ("big.iso" + resume.PARTIAL_SUFFIX)
    end = time.monotonic() + 20
    while time.monotonic() < end and not (partial.exists() and partial.stat().st_size > 512 * 1024):
        time.sleep(0.1)
    job.stop(pause=True)
    t.join(30)
    assert job.status == "paused", "\n".join(lines)
    assert (home / "backup" / "data" / "small.txt").read_text() == "ciao"  # fase rclone completata
    first = partial.stat().st_size
    assert 0 < first < len(big)
    job.reset_for_resume()
    res = job.run(ctx, TransferOptions(resume_threshold_mb=1, retry_wait=1), on_line=lambda j, s: lines.append(s))
    assert res.status == "done", "\n".join(lines)
    assert any(s.startswith("↻") for s in lines)  # è ripartito dal parziale, non da zero
    out = home / "backup" / "data" / "sub" / "big.iso"
    assert sha(out.read_bytes()) == sha(big) and not partial.exists()
    assert job.progress.percent == 100
    assert job.verify(ctx, opts)[0] == 0
    ctx.close()
