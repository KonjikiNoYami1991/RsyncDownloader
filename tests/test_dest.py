"""Test delle destinazioni: URL, filesystem, share montate, server SSH (rsync remoto) e rclone."""

from __future__ import annotations

import hashlib
import os
import shutil
import threading
import time
from pathlib import Path

import pytest

from rsyncdl import core, dest
from rsyncdl.core import Backend, Profile, SshContext, TransferOptions
from rsyncdl.dest import Destination, parse_dest_url

HERE = Path(__file__).resolve().parent
FAKESSH = str(HERE / "fakessh.sh")
HAVE_RSYNC = shutil.which("rsync") is not None and os.name != "nt"
HAVE_RCLONE = shutil.which("rclone") is not None and os.name != "nt"


# ------------------------------------------------------------------ unit ---
@pytest.mark.parametrize("text,kind,host,path", [
    ("/mnt/backup", "local", "", "/mnt/backup"),
    ("C:\\Backup\\x", "local", "", "C:\\Backup\\x"),
    ("\\\\nas\\dati\\backup", "smb", "nas", "dati/backup"),
    ("admin@srv:/srv/backup", "ssh", "srv", "/srv/backup"),
    ("ssh://admin@srv:2222/srv/b", "ssh", "srv", "/srv/b"),
    ("smb://CORP;mario@nas/dati/x", "smb", "nas", "dati/x"),
    ("nfs://nas/export/x", "nfs", "nas", "/export/x"),
    ("sftp://u@host/home/u/b", "sftp", "host", "/home/u/b"),
    ("ftpes://u@ftp.example.com/b", "ftp", "ftp.example.com", "/b"),
    ("s3://bucket/prefix/x", "s3", "", "bucket/prefix/x"),
    ("rclone:gdrive:backup/x", "rclone", "", "backup/x"),
])
def test_parse_dest_url(text, kind, host, path):
    d = parse_dest_url(text)
    assert (d.kind, d.host, d.path) == (kind, host, path)


def test_parse_dest_details():
    d = parse_dest_url("smb://CORP;mario@nas/dati/x")
    assert d.domain == "CORP" and d.user == "mario"
    assert parse_dest_url("ssh://admin@srv:2222/srv/b").port == 2222
    assert parse_dest_url("ftps://u@h/b").ftp_tls == "implicit"
    assert parse_dest_url("ftp://u@h/b").ftp_tls == "none"
    w = parse_dest_url("webdavs://cloud.example.com/remote.php/dav/files/u")
    assert w.kind == "webdav" and w.url == "https://cloud.example.com" and w.vendor == "nextcloud"
    assert parse_dest_url("rclone:gdrive:backup").rclone_remote == "gdrive:"
    with pytest.raises(core.RsyncDlError):
        parse_dest_url("gopher://x/y")
    assert "password" not in Destination(kind="ftp", host="h", password="pw").to_dict()


def test_windows_names_and_fs_tuning():
    assert core.windows_invalid_name("a:b.txt") and core.windows_invalid_name("CON.txt")
    assert core.windows_invalid_name("fine.") and not core.windows_invalid_name("ok file.txt")
    args, notes = core.fs_tuning("cifs", TransferOptions(preserve=True))
    assert "--modify-window=1" in args and "--no-links" in args and "--no-perms" in args and notes
    args, _n = core.fs_tuning("vfat", TransferOptions())
    assert "--max-size=4294967295" in args
    assert core.fs_tuning("ext4", TransferOptions()) == ([], [])


@pytest.mark.skipif(os.name == "nt", reason="tabella dei mount POSIX")
def test_detect_fs_and_find_mount(monkeypatch, tmp_path):
    table = [("/dev/sda1", "/", "ext4"), ("//nas.lan/Dati", str(tmp_path), "cifs"),
             ("filer:/export/backup", "/mnt/nfs", "nfs4")]
    monkeypatch.setattr(core, "_mount_table", lambda: table)
    monkeypatch.setattr(dest, "_mount_table", lambda: table)
    assert core.detect_fs(str(tmp_path / "sub")) == "cifs"
    assert dest.find_mount(Destination(kind="smb", host="NAS.lan", path="dati/x")) == str(tmp_path)
    assert dest.find_mount(Destination(kind="nfs", host="filer", path="/export/backup/y")) == "/mnt/nfs/y"
    assert dest.find_mount(Destination(kind="smb", host="other", path="dati")) is None


def test_rclone_env_obscures_only_passwords():
    cfg = dest.dest_rclone_config(Destination(kind="ftp", host="h", user="u", password="pw", ftp_tls="explicit"))
    env = dest.rclone_env("DST", cfg, lambda s: "OBS(" + s + ")")
    assert env["RCLONE_CONFIG_DST_TYPE"] == "ftp" and env["RCLONE_CONFIG_DST_EXPLICIT_TLS"] == "true"
    assert env["RCLONE_CONFIG_DST_PASS"] == "OBS(pw)"
    s3 = dest.rclone_env("DST", dest.dest_rclone_config(Destination(kind="s3", path="b", access_key="AK",
                                                                    secret_key="SK")), lambda s: "X")
    assert s3["RCLONE_CONFIG_DST_SECRET_ACCESS_KEY"] == "SK"  # i segreti S3 non vanno offuscati
    src = dest.source_rclone_config(Profile(host="vm", user="me", port=2222), "sudo -n /usr/lib/openssh/sftp-server")
    assert src["port"] == "2222" and src["server_command"].startswith("sudo -n")
    assert dest.rsync_rules_to_rclone(["/cache/", "*.part"]) == ["/cache/**", "*.part"]


# ------------------------------------------------------------ integrazione ---
def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "log_dir", lambda: (tmp_path / "logs").mkdir(exist_ok=True) or tmp_path / "logs")
    src = tmp_path / "vm" / "data"
    (src / "Foto").mkdir(parents=True)
    (src / "Foto" / "a b.jpg").write_bytes(os.urandom(200_000))
    (src / "doc.txt").write_text("ciao")
    b = Backend("native", [shutil.which("rsync") or "rsync"], [FAKESSH])
    b.version, b.version_text = core.probe_rsync(b.rsync_argv)
    ctx = SshContext(Profile(name="vm", host="vm", user="me"), b)
    yield ctx, src, tmp_path
    ctx.close()


@pytest.mark.skipif(not HAVE_RSYNC, reason="serve rsync")
@pytest.mark.parametrize("mode", ["direct", "bridge", "auto"])
def test_ssh_destination(env, mode):
    ctx, src, tmp = env
    target = tmp / "server2" / "backup"
    d = Destination(kind="ssh", host="server2", user="me", path=str(target), ssh_mode=mode, ssh_program=FAKESSH)
    plan = dest.plan_destination(d, ctx)
    try:
        assert plan.engine == "rsync-ssh" and plan.remote_dest
        info = dest.test_destination(plan, ctx)
        assert any("rsync" in i for i in info)
        job = plan.factory([str(src)], plan.base_dir)
        lines: list[str] = []
        res = job.run(ctx, TransferOptions(retry_wait=1), on_line=lambda j, s: lines.append(s))
        assert res.status == "done", "\n".join(lines)
        assert _sha(target / "data" / "Foto" / "a b.jpg") == _sha(src / "Foto" / "a b.jpg")
        assert job.progress.percent == 100
        assert job.verify(ctx, TransferOptions())[0] == 0
        assert Path(res.log_path).read_text()  # il log locale contiene l'output del rsync remoto
        if mode == "auto":
            assert "diretta" in " ".join(lines)  # il finto ssh raggiunge sempre la VM
    finally:
        plan.close()


@pytest.mark.skipif(not HAVE_RSYNC, reason="serve rsync")
def test_ssh_destination_pause_resume(env):
    ctx, src, tmp = env
    big = src / "video.bin"
    big.write_bytes(os.urandom(6 * 1024 * 1024))
    target = tmp / "server2"
    d = Destination(kind="ssh", host="server2", path=str(target), ssh_mode="direct", ssh_program=FAKESSH)
    plan = dest.plan_destination(d, ctx)
    try:
        job = plan.factory([str(big)], plan.base_dir, src_is_dir=False)
        t = threading.Thread(target=job.run, args=(ctx, TransferOptions(bwlimit="1024", full_scan=False)))
        t.start()
        time.sleep(2.5)
        job.stop(pause=True)
        t.join(30)
        assert job.status == "paused"
        partial = target / ".rsync-partial" / "video.bin"
        assert partial.exists() and 0 < partial.stat().st_size < big.stat().st_size
        job.reset_for_resume()
        assert job.run(ctx, TransferOptions(retry_wait=1)).status == "done"
        assert _sha(target / "video.bin") == _sha(big)
    finally:
        plan.close()


@pytest.mark.skipif(not HAVE_RSYNC, reason="serve rsync")
def test_split_to_ssh_destination(env):
    ctx, src, tmp = env
    target = tmp / "server2"
    d = Destination(kind="ssh", host="server2", path=str(target), ssh_mode="direct", ssh_program=FAKESSH)
    plan = dest.plan_destination(d, ctx)
    try:
        jobs = core.split_job(ctx, str(src), plan.base_dir, None, TransferOptions(), plan.factory, remote_dest=True)
        assert {type(j).__name__ for j in jobs} == {"SshDestJob"}
        for j in jobs:
            assert j.run(ctx, TransferOptions(retry_wait=1)).status == "done"
        assert (target / "data" / "doc.txt").read_text() == "ciao"
        assert (target / "data" / "Foto" / "a b.jpg").exists()
    finally:
        plan.close()


@pytest.mark.skipif(not (HAVE_RSYNC and HAVE_RCLONE), reason="serve rclone")
def test_rclone_job_local(env):
    ctx, src, tmp = env
    (src / "x.ocTransferId9.part").write_text("tmp")
    target = tmp / "rclone-dst"
    d = Destination(kind="rclone", rclone_remote=":local:", path=str(target))
    job = dest.RcloneJob([str(src)], str(target), dest=d, rclone=shutil.which("rclone"), src_prefix="")
    lines: list[str] = []
    opts = TransferOptions(retry_wait=1, excludes=["*.ocTransferId*.part"])
    res = job.run(ctx, opts, on_line=lambda j, s: lines.append(s))
    assert res.status == "done", "\n".join(lines)
    assert _sha(target / "data" / "Foto" / "a b.jpg") == _sha(src / "Foto" / "a b.jpg")
    assert not (target / "data" / "x.ocTransferId9.part").exists()
    assert job.progress.percent == 100 and job.progress.total_files >= 2
    assert job.verify(ctx, opts)[0] == 0
    (target / "data" / "doc.txt").write_text("CIAO!")
    n, diffs = job.verify(ctx, opts)
    assert n == 1 and "doc.txt" in diffs[0]
    # file singolo: va nella cartella di destinazione, non in una sottocartella col suo nome
    job2 = dest.RcloneJob([str(src / "doc.txt")], str(tmp / "single"), dest=Destination(
        kind="rclone", rclone_remote=":local:", path=str(tmp / "single")), rclone=shutil.which("rclone"),
        src_prefix="", src_is_dir=False)
    assert job2.run(ctx, TransferOptions(retry_wait=1)).status == "done"
    assert (tmp / "single" / "doc.txt").read_text() == "ciao"


@pytest.mark.skipif(not HAVE_RCLONE, reason="serve rclone")
def test_rclone_obscure_roundtrip():
    rc = shutil.which("rclone")
    ob = dest.rclone_obscure(rc, "s3gr3t0 con spazi")
    assert ob and "s3gr3t0" not in ob


@pytest.mark.skipif(not HAVE_RSYNC, reason="serve rsync")
def test_plan_local_and_missing_nfs(env, monkeypatch):
    ctx, _src, tmp = env
    plan = dest.plan_destination(Destination(kind="local", path=str(tmp / "out")), ctx)
    assert plan.engine == "rsync-local" and plan.base_dir == str(tmp / "out")
    monkeypatch.setattr(dest, "_mount_table", list)
    with pytest.raises(core.RsyncDlError, match="mount"):
        dest.plan_destination(Destination(kind="nfs", host="filer", path="/export"), ctx)
