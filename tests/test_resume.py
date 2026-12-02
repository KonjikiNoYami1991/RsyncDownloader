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


# ------------------------------------------------------------------ S3 ---
def test_sigv4_matches_botocore():
    pytest.importorskip("botocore")
    import hashlib as _h
    from datetime import datetime, timezone

    from botocore.auth import S3SigV4Auth
    from botocore.awsrequest import AWSRequest
    from botocore.credentials import Credentials

    creds = Credentials("AKIDEXAMPLE", "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY")
    cases = [
        ("GET", "http://127.0.0.1:9000/bucket/dir/file%20name.bin?uploadId=abc%2Fx&partNumber=3", b"",
         "127.0.0.1:9000", "/bucket/dir/file%20name.bin", {"uploadId": "abc/x", "partNumber": "3"}, {}, "us-east-1"),
        ("POST", "https://s3.eu-south-1.amazonaws.com/bkt/a/b%2Bc.iso?uploadId=XYZ", b"<CompleteMultipartUpload/>",
         "s3.eu-south-1.amazonaws.com", "/bkt/a/b%2Bc.iso", {"uploadId": "XYZ"},
         {"content-type": "application/xml"}, "eu-south-1"),
    ]
    for method, url, body, host, path, query, headers, region in cases:
        digest = _h.sha256(body).hexdigest()
        req = AWSRequest(method=method, url=url, data=body or None,
                         headers={**{k.title(): v for k, v in headers.items()}, "X-Amz-Content-SHA256": digest})
        S3SigV4Auth(creds, "s3", region).add_auth(req)
        now = datetime.strptime(req.headers["X-Amz-Date"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        mine = resume.sigv4_headers(method, host, path, query, headers, digest, creds.access_key, creds.secret_key,
                                    region, now=now)
        assert mine["authorization"] == req.headers["Authorization"]


@pytest.fixture()
def s3_server():
    pytest.importorskip("moto")
    boto3 = pytest.importorskip("boto3")
    import socket as _s

    from moto.server import ThreadedMotoServer

    with _s.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        port = sk.getsockname()[1]
    server = ThreadedMotoServer(ip_address="127.0.0.1", port=port, verbose=False)
    server.start()
    endpoint = f"http://127.0.0.1:{port}"
    client = boto3.client("s3", endpoint_url=endpoint, aws_access_key_id="testkey", aws_secret_access_key="testsecret",
                          region_name="us-east-1")
    client.create_bucket(Bucket="bucket")
    yield endpoint, client
    server.stop()


def test_s3_target_resume(s3_server):
    endpoint, client = s3_server
    target = resume.S3Target(endpoint, "us-east-1", "bucket", "testkey", "testsecret", part_size=resume.S3_MIN_PART)
    psize = target.part_size(0)
    data = os.urandom(3 * psize + 4321)
    key = "backup/disk image.img"
    target.set_mtime(key, 1_700_000_000.5)
    assert target.final_size(key) is None and target.resume_offset(key, len(data)) == 0
    stop = StopAfter(psize + resume.PIECE)
    with pytest.raises(resume.Stopped):
        target.upload(key, 0, len(data), io.BytesIO(data), resume.Pump(stop.event, stop))
    # nuova istanza = nuovo avvio del programma: ritrova l'upload e le parti sul server
    target2 = resume.S3Target(endpoint, "us-east-1", "bucket", "testkey", "testsecret", part_size=resume.S3_MIN_PART)
    off = target2.resume_offset(key, len(data))
    assert off == psize  # la parte 1 è completa, la 2 si era interrotta a metà e si rifà
    target2.upload(key, off, len(data), io.BytesIO(data[off:]), resume.Pump(threading.Event(), lambda n: None))
    target2.finalize(key, len(data), None)
    obj = client.get_object(Bucket="bucket", Key=key)
    assert sha(obj["Body"].read()) == sha(data)
    assert obj["Metadata"].get("mtime", "").startswith("1700000000.5")  # come lo scrive rclone
    assert not client.list_multipart_uploads(Bucket="bucket").get("Uploads")
    # annullamento: l'upload in corso viene abortito, niente parti a pagamento
    target2.set_mtime("x.bin", None)
    stop = StopAfter(resume.PIECE)
    with pytest.raises(resume.Stopped):
        target2.upload("x.bin", 0, len(data), io.BytesIO(data), resume.Pump(stop.event, stop))
    target2.discard("x.bin")
    assert not client.list_multipart_uploads(Bucket="bucket").get("Uploads")


@pytest.mark.skipif(not RCLONE or os.name == "nt", reason="serve rclone")
def test_rclone_job_s3_resume(tmp_path, s3_server, monkeypatch):
    monkeypatch.setattr(core, "log_dir", lambda: (tmp_path / "logs").mkdir(exist_ok=True) or tmp_path / "logs")
    # alcune sandbox impostano AWS_CA_BUNDLE per il loro proxy: rclone 1.60 non lo gestisce col suo trasporto
    monkeypatch.delenv("AWS_CA_BUNDLE", raising=False)
    endpoint, client = s3_server
    src = tmp_path / "vm" / "data"
    src.mkdir(parents=True)
    big = os.urandom(12 * 1024 * 1024 + 99)
    (src / "big.iso").write_bytes(big)
    (src / "small.txt").write_text("ciao")
    ctx = SshContext(Profile(host="vm"), Backend("native", ["rsync"], ["ssh"]))
    d = Destination(kind="s3", path="bucket/backup", s3_provider="Other", s3_endpoint=endpoint,
                    s3_region="us-east-1", access_key="testkey", secret_key="testsecret")
    opts = TransferOptions(resume_threshold_mb=1, bwlimit="2048", retry_wait=1)
    job = dest.RcloneJob([str(src)], "bucket/backup", dest=d, rclone=RCLONE, src_prefix="")
    lines: list[str] = []
    t = threading.Thread(target=job.run, args=(ctx, opts), kwargs={"on_line": lambda j, s: lines.append(s)})
    t.start()
    end = time.monotonic() + 30
    while time.monotonic() < end and job.progress.bytes_done < 7 * 1024 * 1024:
        time.sleep(0.1)
    job.stop(pause=True)
    t.join(30)
    assert job.status == "paused", "\n".join(lines)
    assert client.list_multipart_uploads(Bucket="bucket").get("Uploads")  # parti conservate per la ripresa
    job.reset_for_resume()
    res = job.run(ctx, TransferOptions(resume_threshold_mb=1, retry_wait=1), on_line=lambda j, s: lines.append(s))
    assert res.status == "done", "\n".join(lines)
    assert any(s.startswith("↻") for s in lines)
    assert sha(client.get_object(Bucket="bucket", Key="backup/data/big.iso")["Body"].read()) == sha(big)
    assert client.get_object(Bucket="bucket", Key="backup/data/small.txt")["Body"].read() == b"ciao"
    assert job.verify(ctx, opts)[0] == 0
    ctx.close()
