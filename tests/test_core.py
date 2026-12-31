"""Test del motore. Quelli di integrazione usano rsync reale e un finto ssh (tests/fakessh.sh)
che esegue il "comando remoto" in locale: si prova tutto il percorso rsync tranne la rete."""

from __future__ import annotations

import hashlib
import os
import shutil
import threading
import time
from pathlib import Path

import pytest

from rsyncdl import core
from rsyncdl.core import (
    Backend,
    Profile,
    SshContext,
    TransferJob,
    TransferOptions,
    nc_excludes_for,
    parse_list_line,
    parse_progress,
    unescape_rsync_name,
    win_to_cygdrive,
    win_to_msys,
    win_to_wsl,
)

HERE = Path(__file__).resolve().parent
FAKESSH = str(HERE / "fakessh.sh")
HAVE_RSYNC = shutil.which("rsync") is not None and os.name != "nt"


# ------------------------------------------------------------------ unit ---
def test_windows_paths():
    assert win_to_cygdrive(r"C:\Users\Mario Rossi\Dati") == "/cygdrive/c/Users/Mario Rossi/Dati"
    assert win_to_cygdrive("D:\\") == "/cygdrive/d"
    assert win_to_cygdrive(r"\\nas\share\x") == "//nas/share/x"
    assert win_to_msys(r"E:\backup") == "/e/backup"
    assert win_to_wsl(r"C:\a\b") == "/mnt/c/a/b"
    with pytest.raises(core.RsyncDlError):
        win_to_wsl(r"\\nas\share")


def test_parse_list_line_and_escape():
    assert parse_list_line("drwxr-xr-x        4096 2026/12/02 08:39:11 a b") == (
        "drwxr-xr-x", 4096, "2026/12/02 08:39:11", "a b")
    assert parse_list_line("-rw-r--r--      1,234,567 2026/12/02 08:39:11 f")[1] == 1234567
    assert parse_list_line("receiving incremental file list") is None
    assert unescape_rsync_name(r"new\#012line") == "new\nline"
    assert unescape_rsync_name(r"caf\#303\#251") == "café"


def test_parse_progress():
    p = parse_progress("    557,580,288  21%   26.54MB/s    0:01:10 (xfr#3, to-chk=15/42)")
    assert p and p.bytes_done == 557580288 and p.percent == 21 and p.speed == "26.54MB/s"
    assert p.files_done == 3 and p.to_check == 15 and p.total_files == 42
    p = parse_progress("  1.000.000 100%  1,00MB/s 0:00:01 (xfr#1, ir-chk=1000/1002)")
    assert p and p.bytes_done == 1000000 and p.total_files == 1002
    assert parse_progress("sent 1,234 bytes  received 5 bytes") is None
    # rsync 3.5.2: unità esplicite (NEWS, «Human-readable output ...»)
    p = parse_progress("    782,448B 100%  113,295B/s    0:00:00 (xfr#1, to-chk=0/2)")
    assert p and p.bytes_done == 782448 and p.percent == 100 and p.speed == "110.64 KiB/s" and p.total_files == 2
    p = parse_progress("     46.7Mi  37%   48.8MiB/s    0:00:01")
    assert p and p.percent == 37 and 46 * 1024 ** 2 < p.bytes_done < 47 * 1024 ** 2
    p = parse_progress("  1,000B   1%  10B/s  ??:??:??")
    assert p and p.eta == "" and p.bytes_done == 1000


def test_nextcloud_excludes():
    o = TransferOptions(nc_skip_trash=True)
    dd = "/var/ncdata"
    r = nc_excludes_for("/var/ncdata", dd, o)
    assert "/ncdata/appdata_*/" in r and "/ncdata/*/cache/" in r and "/ncdata/*/files_trashbin/" in r
    r = nc_excludes_for("/var/ncdata/alice", dd, o)
    assert "/alice/cache/" in r and "/alice/uploads/" in r and "/alice/files_trashbin/" in r
    assert not any("appdata" in x for x in r)
    r = nc_excludes_for("/var/ncdata/alice/files/Foto", dd, o)
    assert r == list(core.NC_EXCLUDES_ANYWHERE)  # dentro files/ niente esclusioni di struttura
    r = nc_excludes_for("/var/ncdata/alice", dd, o, contents=True)
    assert "/cache/" in r
    assert nc_excludes_for("/home/x", dd, o) == []
    assert nc_excludes_for("/var/ncdata", dd, TransferOptions(nc_preset=False)) == []
    # la cartella appdata stessa scaricata esplicitamente non si autoesclude
    assert "/appdata_x/" not in nc_excludes_for("/var/ncdata/appdata_x", dd, o)


def test_rsh_quoting_and_profile_roundtrip(tmp_path):
    b = Backend("native", ["rsync"], ["ssh"], version=(3, 2, 7))
    key = tmp_path / "my key"
    key.write_text("x")
    p = Profile(name="vm", host="10.0.0.5", user="admin", port=2222, identity=str(key), password="segreta")
    ctx = SshContext(p, b)
    try:
        rsh = ctx.rsh()
        assert "-p 2222" in rsh and f"'{key}'" in rsh
        # con password si usa SSH_ASKPASS, quindi niente BatchMode; la password non è nella riga
        assert ("BatchMode=yes" in rsh) == (ctx._askpass is None)
        assert "segreta" not in rsh
        assert ctx.remote("/a b") == "admin@10.0.0.5:/a b"
    finally:
        ctx.close()
    d = p.to_dict()
    assert "password" not in d
    assert Profile.from_dict(d).port == 2222
    assert Profile(host="fe80::1", user="u").userhost == "u@[fe80::1]"
    with pytest.raises(core.RsyncDlError):
        Profile(host="-oProxyCommand=x").validate()


def test_config_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "config_dir", lambda: tmp_path)
    cfg = core.AppConfig()
    cfg.profiles.append(Profile(name="vm", host="h", password="pw"))
    cfg.options.parallel = 4
    cfg.theme = "medium"
    cfg.save()
    text = (tmp_path / "config.json").read_text()
    assert "pw" not in text
    again = core.AppConfig.load()
    assert again.options.parallel == 4 and again.theme == "medium" and again.profiles[0].host == "h"
    (tmp_path / "config.json").write_text("{rotto")
    assert core.AppConfig.load().profiles == []
    assert (tmp_path / "config.broken.json").exists()


# ------------------------------------------------------------ integrazione ---
def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.fixture()
def remote(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "log_dir", lambda: tmp_path / "logs")
    (tmp_path / "logs").mkdir()
    dd = tmp_path / "remote" / "ncdata"
    (dd / ".ocdata").parent.mkdir(parents=True)
    (dd / ".ocdata").write_text("")
    (dd / "appdata_oc123" / "preview").mkdir(parents=True)
    (dd / "appdata_oc123" / "preview" / "big.png").write_bytes(os.urandom(50_000))
    for sub in ("files/Foto 2024", "files/Documenti", "cache", "uploads/123", "files_trashbin/files"):
        (dd / "alice" / sub).mkdir(parents=True)
    (dd / "alice" / "files" / "Foto 2024" / "mare àè.jpg").write_bytes(os.urandom(300_000))
    (dd / "alice" / "files" / "Documenti" / "tesi.pdf").write_bytes(os.urandom(120_000))
    (dd / "alice" / "files" / "Documenti" / "x.ocTransferId123.part").write_bytes(b"tmp")
    (dd / "alice" / "files" / "cache").mkdir()  # cartella utente chiamata cache: va copiata!
    (dd / "alice" / "files" / "cache" / "mia.txt").write_text("mia")
    (dd / "alice" / "files" / "radice.txt").write_text("ciao")
    (dd / "alice" / "cache" / "c.bin").write_bytes(b"c")
    (dd / "alice" / "uploads" / "123" / "chunk").write_bytes(b"u")
    (dd / "alice" / "files_trashbin" / "files" / "old.txt").write_text("old")
    (dd / "bob" / "files").mkdir(parents=True)
    (dd / "bob" / "files" / "nota.txt").write_text("bob")
    (dd / "nextcloud.log").write_text("log")
    b = Backend("native", [shutil.which("rsync") or "rsync"], [FAKESSH])
    b.version, b.version_text = core.probe_rsync(b.rsync_argv)
    ctx = SshContext(Profile(name="t", host="fakehost", user="me", nc_datadir=str(dd)), b)
    yield ctx, dd, tmp_path
    ctx.close()


pytestmark_int = pytest.mark.skipif(not HAVE_RSYNC, reason="serve rsync locale (POSIX)")


@pytestmark_int
def test_connection_and_listing(remote):
    ctx, dd, _ = remote
    info = core.test_connection(ctx)
    assert info.remote_rsync.startswith("rsync")
    names = [e.name for e in core.list_dir(ctx, str(dd / "alice" / "files"))]
    assert names[:3] == ["cache", "Documenti", "Foto 2024"]  # cartelle prima, ordine alfabetico
    assert "radice.txt" in names
    with pytest.raises(core.RsyncDlError):
        core.list_dir(ctx, str(dd / "non-esiste"))


@pytestmark_int
def test_nc_discover_and_scan(remote):
    ctx, dd, _ = remote
    info = core.nc_discover(ctx, hint=str(dd))
    assert sorted(info.users) == ["alice", "bob"] and not info.encryption_suspected
    opts = TransferOptions()
    filters = [f"--exclude={r}" for r in nc_excludes_for(str(dd), str(dd), opts, contents=True)]
    res = core.scan_tree(ctx, str(dd), filters)
    assert "appdata_oc123" not in res.per_child
    assert res.total_bytes == 300_000 + 120_000 + 3 + 4 + 3 + 3 + 3  # niente cache/uploads/part


@pytestmark_int
def test_download_datadir_with_preset_and_verify(remote):
    ctx, dd, tmp = remote
    dest = tmp / "locale"
    opts = TransferOptions(nc_skip_trash=True, retry_wait=1)
    job = TransferJob([str(dd)], str(dest))
    lines = []
    res = job.run(ctx, opts, on_line=lambda j, s: lines.append(s))
    assert res.status == "done", "\n".join(lines)
    out = dest / "ncdata"
    assert _sha(out / "alice/files/Foto 2024/mare àè.jpg") == _sha(dd / "alice/files/Foto 2024/mare àè.jpg")
    assert (out / "alice/files/cache/mia.txt").read_text() == "mia"
    assert (out / "bob/files/nota.txt").exists()
    for gone in ("appdata_oc123", "alice/cache", "alice/uploads", "alice/files_trashbin",
                 "alice/files/Documenti/x.ocTransferId123.part"):
        assert not (out / gone).exists(), gone
    assert job.progress.percent == 100
    n, _ = job.verify(ctx, opts)
    assert n == 0
    (out / "alice/files/radice.txt").write_text("CIAO")  # stessa dimensione, contenuto diverso
    n, diffs = job.verify(ctx, opts)
    assert n == 1 and "radice.txt" in diffs[0]


@pytestmark_int
def test_retry_after_ssh_failure(remote, monkeypatch):
    ctx, dd, tmp = remote
    flag = tmp / "fail-once"
    flag.write_text("1")
    monkeypatch.setenv("FAKESSH_FAIL_FILE", str(flag))
    job = TransferJob([str(dd / "bob")], str(tmp / "dl"))
    res = job.run(ctx, TransferOptions(retry_wait=1))
    assert res.status == "done" and res.attempts == 2
    assert (tmp / "dl/bob/files/nota.txt").read_text() == "bob"


@pytestmark_int
def test_pause_and_resume_keeps_partial(remote):
    ctx, dd, tmp = remote
    big = dd / "bob" / "files" / "video.bin"
    big.write_bytes(os.urandom(6 * 1024 * 1024))
    opts = TransferOptions(bwlimit="1024", retry_wait=1, full_scan=False)
    job = TransferJob([str(big)], str(tmp / "dl"))
    t = threading.Thread(target=job.run, args=(ctx, opts))
    t.start()
    time.sleep(2.5)
    job.stop(pause=True)
    t.join(30)
    assert job.status == "paused"
    partial = tmp / "dl" / ".rsync-partial" / "video.bin"
    assert partial.exists() and 0 < partial.stat().st_size < big.stat().st_size
    job.reset_for_resume()
    res = job.run(ctx, TransferOptions(retry_wait=1))
    assert res.status == "done"
    assert _sha(tmp / "dl" / "video.bin") == _sha(big)


@pytestmark_int
def test_split_job(remote):
    ctx, dd, tmp = remote
    scan = core.scan_tree(ctx, str(dd / "alice" / "files"))
    jobs = core.split_job(ctx, str(dd / "alice" / "files"), str(tmp / "dl"), scan)
    labels = [j.label for j in jobs]
    assert labels[0] == "files/Foto 2024"  # la più grande per prima
    assert "files/ (file sciolti)" in labels
    for j in jobs:
        assert j.run(ctx, TransferOptions(retry_wait=1)).status == "done"
    assert (tmp / "dl/files/radice.txt").read_text() == "ciao"
    assert (tmp / "dl/files/Documenti/tesi.pdf").exists()


@pytestmark_int
def test_fetch_remote_file(remote):
    ctx, dd, _ = remote
    cfg = dd.parent / "config.php"
    cfg.write_text("<?php $CONFIG = array ( 'datadirectory' => '/mnt/ncdata', );")
    data = core.fetch_remote_file(ctx, str(cfg))
    assert data and core._NC_DATADIR_RE.search(data.decode()).group(1) == "/mnt/ncdata"


@pytestmark_int
def test_split_respects_nextcloud_preset(remote):
    ctx, dd, tmp = remote
    opts = TransferOptions(retry_wait=1, nc_skip_trash=True)
    jobs = core.split_job(ctx, str(dd / "alice"), str(tmp / "dl"), None, opts)
    labels = sorted(j.label for j in jobs)
    assert labels == ["alice/files"]  # cache, uploads e cestino esclusi; nessun file sciolto
    assert core.nc_is_excluded(str(dd / "alice" / "cache"), str(dd), opts)
    assert not core.nc_is_excluded(str(dd / "alice" / "files" / "cache"), str(dd), opts)


# ------------------------------------------------- indirizzi, rete, sonde ---
def test_parse_address_forms():
    a = core.parse_address("me@host")
    assert (a.user, a.host, a.port, a.path) == ("me", "host", 0, "")
    a = core.parse_address(" me@host:2222 ")
    assert (a.user, a.host, a.port) == ("me", "host", 2222)
    a = core.parse_address("me@host:/srv/my dir")
    assert (a.host, a.port, a.path) == ("host", 0, "/srv/my dir")
    a = core.parse_address("ssh://me@h:2200/a/b")
    assert (a.user, a.host, a.port, a.path) == ("me", "h", 2200, "/a/b")
    a = core.parse_address("ssh -p 2222 -i ~/.ssh/k -o Foo=bar me@host uptime")  # comando incollato
    assert (a.user, a.host, a.port, a.identity) == ("me", "host", 2222, "~/.ssh/k")
    assert core.parse_address("ssh -l bob h").user == "bob"
    a = core.parse_address("[fe80::1]:2200")
    assert (a.host, a.port) == ("fe80::1", 2200)
    assert core.parse_address("me@fe80::1").host == "fe80::1"
    assert core.parse_address("sftp://u:segreta@h/x").user == "u"  # la password nell'URL non si usa
    for bad in ("", "due parole", "ssh -p 22", "-oProxyCommand=x", "me@host:99999"):
        with pytest.raises(core.RsyncDlError):
            core.parse_address(bad)


def test_address_label_and_ssh_config(tmp_path):
    assert core.address_label("me", "h") == "me@h"
    assert core.address_label("me", "h", 2222) == "me@h:2222"
    assert core.address_label("", "fe80::1", 22) == "[fe80::1]"
    cfg = tmp_path / "config"
    cfg.write_text("Host nas vm-*\n  HostName 10.0.0.1\nhost = prox\nHost *\n  User x\n# Host no\n")
    assert core.ssh_config_hosts(str(cfg)) == ["nas", "prox"]
    assert core.ssh_config_hosts(str(tmp_path / "manca")) == []


def test_auto_tune_and_migration():
    assert core.classify_ip("192.168.1.5") == "lan" and core.classify_ip("10.1.2.3") == "lan"
    assert core.classify_ip("8.8.8.8") == "wan" and core.classify_ip("100.100.1.1") == "wan"  # CGNAT/Tailscale
    assert core.classify_ip("fd00::1") == "lan" and core.classify_ip("nas.local") == ""
    opts = TransferOptions()
    assert opts.auto_tune
    lan = core.effective_options(opts, "lan")
    assert (lan.compress, lan.parallel) == (False, 3)
    wan = core.effective_options(opts, "wan")
    assert (wan.compress, wan.parallel) == (True, 2)
    unknown = core.effective_options(opts, "")
    assert (unknown.compress, unknown.parallel) == (False, 1)
    assert (opts.compress, opts.parallel) == (False, 1)  # l'originale non viene toccato
    manual = TransferOptions(auto_tune=False, compress=True, parallel=5)
    assert (core.effective_options(manual, "lan").compress, core.effective_options(manual, "lan").parallel) == (True, 5)
    assert core.effective_options(TransferOptions(parallel=6), "lan").parallel == 6  # mai meno di quanto chiesto
    # configurazioni salvate prima di questa opzione: automatica solo se i due valori erano i predefiniti
    old = TransferOptions().to_dict()
    del old["auto_tune"]
    assert TransferOptions.from_dict(old).auto_tune
    assert not TransferOptions.from_dict({**old, "compress": True}).auto_tune
    assert not TransferOptions.from_dict({**old, "parallel": 4}).auto_tune
    assert not TransferOptions.from_dict({**old, "auto_tune": False}).auto_tune
    assert "LAN" not in core.describe_auto("lan") and core.describe_auto("") and core.describe_auto("wan")


@pytestmark_int
def test_probe_existing_one_call(remote, monkeypatch):
    ctx, dd, _ = remote
    calls = []
    real_run = ctx.run
    monkeypatch.setattr(ctx, "run", lambda argv, timeout=60: calls.append(argv) or real_run(argv, timeout=timeout))
    wanted = [str(dd / "alice" / "files"), str(dd / "bob" / "files"), str(dd / "nessuno" / "files"),
              str(dd / "alice" / "files" / "Foto 2024"), str(dd / "nextcloud.log")]
    found = core.probe_existing(ctx, wanted)
    assert found == set(wanted) - {str(dd / "nessuno" / "files")}
    assert len(calls) == 1
    assert core.probe_existing(ctx, []) == set()
    assert core.probe_existing(ctx, [str(dd / "nessuno")]) == set()


@pytestmark_int
def test_nc_autodetect(remote, monkeypatch):
    ctx, dd, tmp = remote
    ctx.profile.nc_datadir = ""
    inst = tmp / "remote" / "www" / "nextcloud"
    (inst / "config").mkdir(parents=True)
    (inst / "config" / "config.php").write_text(f"<?php $CONFIG = array ('datadirectory' => '{dd}',);")
    monkeypatch.setattr(core, "NC_CONFIG_CANDIDATES", ("/non/esiste/config/config.php",
                                                       str(inst / "config" / "config.php")))
    monkeypatch.setattr(core, "NC_DATADIR_CANDIDATES", ("/non/esiste/data",))
    info, needs_sudo = core.nc_autodetect(ctx)
    assert info is not None and not needs_sudo
    assert info.datadir == str(dd) and sorted(info.users) == ["alice", "bob"]
    # config.php illeggibile ma installazione visibile: niente dati, però si può proporre sudo
    (inst / "config" / "config.php").unlink()
    info, needs_sudo = core.nc_autodetect(ctx)
    assert info is None and needs_sudo
    ctx.profile.use_sudo = True
    ctx.profile.sudo_rsync = "rsync"  # il finto server non ha sudo
    assert core.nc_autodetect(ctx) == (None, False)
    # nessuna traccia di Nextcloud: silenzio
    ctx.profile.use_sudo = False
    monkeypatch.setattr(core, "NC_CONFIG_CANDIDATES", ("/non/esiste/config/config.php",))
    assert core.nc_autodetect(ctx) == (None, False)


@pytestmark_int
def test_nc_discover_finds_datadir_by_marker(remote, monkeypatch):
    ctx, dd, _ = remote
    monkeypatch.setattr(core, "NC_CONFIG_CANDIDATES", ("/non/esiste/config/config.php",))
    monkeypatch.setattr(core, "NC_DATADIR_CANDIDATES", ("/non/esiste/data", str(dd)))
    assert core.nc_discover(ctx).datadir == str(dd)


@pytestmark_int
def test_sudo_available_and_auth_error(remote, monkeypatch):
    ctx, _dd, _ = remote
    ctx.profile.sudo_rsync = "rsync"
    assert core.sudo_available(ctx)
    ctx.profile.sudo_rsync = "false"
    assert not core.sudo_available(ctx)
    assert core.is_auth_error("me@h: Permission denied (publickey,password).")
    assert not core.is_auth_error("rsync: opendir failed: Permission denied (13)")


# ------------------------------------- divisione automatica, coda salvata ---
def test_should_auto_split(monkeypatch):
    monkeypatch.setattr(core, "AUTO_SPLIT_MIN_BYTES", 1000)
    scan = core.ScanResult(total_bytes=5000, per_child={"a": 2500, "b": 2000, "c": 500})
    assert core.should_auto_split(scan, 3)
    assert not core.should_auto_split(scan, 1)                                    # un solo trasferimento
    assert not core.should_auto_split(core.ScanResult(total_bytes=900, per_child={"a": 500, "b": 400}), 3)
    assert not core.should_auto_split(core.ScanResult(total_bytes=5000, per_child={"a": 4990, "b": 10}), 3)
    assert not core.should_auto_split(core.ScanResult(total_bytes=5000, per_child={"a": 5000}), 3)


@pytestmark_int
def test_split_job_groups_and_downloads(remote):
    ctx, dd, tmp = remote
    src = dd / "tante"
    for i in range(7):
        (src / f"d{i}").mkdir(parents=True)
        (src / f"d{i}" / "f.bin").write_bytes(os.urandom(1000 * (i + 1)))
    (src / "sciolto.txt").write_text("x")
    scan = core.scan_tree(ctx, str(src))
    jobs = core.split_job(ctx, str(src), str(tmp / "out"), scan, TransferOptions(), max_jobs=3)
    assert len(jobs) == 4  # tre gruppi di cartelle + i file sciolti
    grouped = [j for j in jobs if not j.contents]
    assert sorted(s for j in grouped for s in j.sources) == sorted(str(src / f"d{i}") for i in range(7))
    weights = [j.size_hint for j in grouped]
    assert max(weights) - min(weights) <= 7000  # gruppi di peso simile
    opts = TransferOptions(verify_after=False)
    for j in jobs:
        assert j.run(ctx, opts).status == "done"
        assert j.verify(ctx, opts)[0] == 0
    for i in range(7):
        assert (tmp / "out" / "tante" / f"d{i}" / "f.bin").stat().st_size == 1000 * (i + 1)
    assert (tmp / "out" / "tante" / "sciolto.txt").read_text() == "x"
    # senza limite: un lavoro per sottocartella, come prima
    assert len(core.split_job(ctx, str(src), str(tmp / "out"), scan, TransferOptions())) == 8


def test_queue_is_saved_and_restored(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "config_dir", lambda: tmp_path / "cfg")
    a = TransferJob(["/srv/a", "/srv/b"], str(tmp_path / "dl"), label="gruppo", size_hint=123)
    a.site, a.status = "me@nas", "running"
    b = TransferJob(["/srv/c"], str(tmp_path / "dl"), contents=True, extra_filters=["--exclude=/*/"], src_is_dir=True)
    b.site, b.status = "me@nas", "failed"
    done = TransferJob(["/srv/d"], str(tmp_path / "dl"))
    done.status = "done"
    cancelled = TransferJob(["/srv/e"], str(tmp_path / "dl"))
    cancelled.status = "cancelled"
    core.save_queue([a, b, done, cancelled])
    text = core.queue_path().read_text(encoding="utf-8")
    assert "password" not in text.lower()
    back = core.load_queue()
    assert [(j.sources, j.label, j.site, j.status, j.size_hint) for j in back] == [
        (["/srv/a", "/srv/b"], "gruppo", "me@nas", "paused", 123), (["/srv/c"], "c", "me@nas", "paused", None)]
    assert back[1].contents and back[1].extra_filters == ["--exclude=/*/"]
    core.save_queue([done])  # niente da riprendere: il file sparisce
    assert not core.queue_path().exists() and core.load_queue() == []
    core.queue_path().write_text("{rotto", encoding="utf-8")
    assert core.load_queue() == []


def test_askpass_mode(monkeypatch, capsys):
    from rsyncdl import cli

    assert core.askpass_main() is None
    monkeypatch.setenv("RSYNCDL_ASKPASS", "1")
    monkeypatch.setenv("RSYNCDL_SSH_PASS", "se greta")
    assert cli.main(["qualsiasi", "richiesta di ssh"]) == 0
    assert capsys.readouterr().out == "se greta\n"


def test_windows_home_ssh_opts(tmp_path):
    home = tmp_path / "Utente Prova"
    msys = core.Backend("msys2", ["rsync"], ["ssh"])
    opts = core.windows_home_ssh_opts(msys, False, str(home))
    assert (home / ".ssh").is_dir()  # senza la cartella ssh non salverebbe la chiave del server
    assert opts == ["-o", 'UserKnownHostsFile="' + msys.local_path(str(home / ".ssh" / "known_hosts")) + '"']
    assert core._rsh_quote(opts[1]).startswith("'UserKnownHostsFile=")  # passa intero anche da rsync -e
    (home / ".ssh" / "id_ed25519").write_text("k")
    (home / ".ssh" / "id_rsa").write_text("k")
    opts = core.windows_home_ssh_opts(msys, False, str(home))
    assert opts[2:] == ["-i", msys.local_path(str(home / ".ssh" / "id_ed25519")),
                        "-i", msys.local_path(str(home / ".ssh" / "id_rsa"))]
    # con una chiave scelta dall'utente non se ne aggiungono altre
    assert len(core.windows_home_ssh_opts(msys, True, str(home))) == 2
    assert core.windows_home_ssh_opts(core.Backend("native", ["rsync"], ["ssh"]), False, str(home)) == []
    assert core.windows_home_ssh_opts(core.Backend("wsl", ["rsync"], ["ssh"]), False, str(home)) == []


def test_askpass_program_compiled_layout(tmp_path, monkeypatch):
    # versione compilata: la GUI e «rsyncdl» stanno in due cartelle sorelle
    gui = tmp_path / "RsyncDownloader" / "RsyncDownloader.exe"
    cli = tmp_path / "rsyncdl" / ("rsyncdl.exe" if core.IS_WINDOWS else "rsyncdl")
    for f in (gui, cli):
        f.parent.mkdir()
        f.write_text("x")
    monkeypatch.setattr(core.sys, "executable", str(gui))
    assert core.askpass_program() == str(cli.resolve())


def test_rescue_partials(tmp_path):
    sub = tmp_path / "Foto"
    sub.mkdir()
    (sub / ".grosso.bin.Ab3xZ9").write_bytes(b"x" * 10)      # temporaneo di rsync di questo trasferimento
    (sub / ".vecchio.bin.Qw12Er").write_bytes(b"y")          # temporaneo di un'altra volta: non si tocca
    old = time.time() - 3600
    os.utime(sub / ".vecchio.bin.Qw12Er", (old, old))
    (sub / ".nascosto").write_text("z")                      # file dell'utente
    (sub / "normale.txt").write_text("z")
    assert core.rescue_partials(str(tmp_path), time.time() - 60) == 1
    assert (sub / ".rsync-partial" / "grosso.bin").read_bytes() == b"x" * 10
    assert (sub / ".vecchio.bin.Qw12Er").exists() and (sub / ".nascosto").exists()
    assert core.rescue_partials(str(tmp_path), time.time() - 60) == 0
    assert core.rescue_partials(str(tmp_path), 0, "/assoluto") == 0


def test_progress_speed_in_bytes_is_readable():
    p = core.parse_progress("    107,479,040  14%  4380444B/s    0:02:22")
    assert p is not None and p.speed == "4.18 MiB/s"


def test_rescue_partials_only_own_and_free_files(tmp_path):
    for d in ("A", "B"):
        (tmp_path / d).mkdir()
        (tmp_path / d / f".{d}.bin.j7JSje").write_bytes(b"x")
    (tmp_path / ".solo.iso.Kq2LmN").write_bytes(b"x")
    (tmp_path / ".altro.iso.Kq2LmN").write_bytes(b"x")
    since = time.time() - 60
    # il lavoro che scarica A e il file «solo.iso» non tocca B né altri file singoli
    assert core.rescue_partials(str(tmp_path), since, names=["A", "solo.iso"], wait=0) == 2
    assert (tmp_path / "A" / ".rsync-partial" / "A.bin").exists()
    assert (tmp_path / ".rsync-partial" / "solo.iso").exists()
    assert (tmp_path / "B" / ".B.bin.j7JSje").exists() and (tmp_path / ".altro.iso.Kq2LmN").exists()
    # un file ancora aperto da un altro processo resta dov'è; liberato entro l'attesa, viene spostato
    assert core.rescue_partials(str(tmp_path), since, names=["B"], wait=0, in_use=lambda p: True) == 0
    assert (tmp_path / "B" / ".B.bin.j7JSje").exists()
    calls = []
    assert core.rescue_partials(str(tmp_path), since, names=["B"], wait=2,
                                in_use=lambda p: calls.append(p) or len(calls) < 2) == 1
    assert (tmp_path / "B" / ".rsync-partial" / "B.bin").exists()


def test_rescue_partials_only_current_file(tmp_path):
    sub = tmp_path / "A"
    sub.mkdir()
    (sub / ".grosso.bin.Ab3xZ9").write_bytes(b"x")   # il file che si stava scaricando
    (sub / ".dati.sqlite").write_bytes(b"y")          # file finito dell'utente, nome «da temporaneo»
    since = time.time() - 60
    assert core.rescue_partials(str(tmp_path), since, names=["A"], wait=0, current="A/grosso.bin") == 1
    assert (sub / ".rsync-partial" / "grosso.bin").exists() and (sub / ".dati.sqlite").exists()
    # file in corso sconosciuto: comportamento di prima
    assert core.rescue_partials(str(tmp_path), since, names=["A"], wait=0) == 1


def test_host_key_changed():
    assert core.host_key_changed("Host key verification failed.")
    assert core.host_key_changed("@ WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED! @")
    assert not core.host_key_changed("rsync error: error in rsync protocol data stream (code 12)")
