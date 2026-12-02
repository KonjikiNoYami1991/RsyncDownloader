"""Test della GUI in modalità offscreen: connessione (finto ssh), navigazione, coda, Nextcloud."""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox

from rsyncdl import core, gui

FAKESSH = str(Path(__file__).resolve().parent / "fakessh.sh")
pytestmark = pytest.mark.skipif(shutil.which("rsync") is None or os.name == "nt", reason="serve rsync POSIX")


def wait_until(cond, timeout=30.0):
    app = QApplication.instance()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture()
def win(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "config_dir", lambda: tmp_path / "cfg")
    monkeypatch.setattr(core, "log_dir", lambda: (tmp_path / "logs").mkdir(exist_ok=True) or tmp_path / "logs")
    errors = []
    monkeypatch.setattr(gui.MainWindow, "error", lambda self, t, m: errors.append((t, m)))
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    app = QApplication.instance() or QApplication([])
    gui.install_translator(app)
    dd = tmp_path / "remote" / "data"
    (dd / "alice" / "files" / "Foto").mkdir(parents=True)
    (dd / "alice" / "cache").mkdir()
    (dd / ".ocdata").write_text("")
    (dd / "alice" / "files" / "Foto" / "a.jpg").write_bytes(os.urandom(200_000))
    (dd / "alice" / "files" / "nota.txt").write_text("ciao")
    (dd / "alice" / "cache" / "x").write_text("x")
    cfg = core.AppConfig()
    cfg.custom_ssh = FAKESSH
    cfg.last_local_dir = str(tmp_path)
    w = gui.MainWindow(cfg)
    w.resize(1400, 900)
    w.show()
    assert wait_until(lambda: w.backend is not None), errors
    yield w, dd, tmp_path, errors, app
    w.queue.stop_all()
    w.queue.pool.waitForDone(10000)
    if w.ctx:
        w.ctx.close()
    w.hide()
    w.deleteLater()


def test_connect_browse_download(win):
    w, dd, tmp, errors, _app = win
    w.q_host.setText("fakehost")
    w.q_user.setText("me")
    w.connect_vm()
    assert wait_until(lambda: w.ctx is not None and w.remote_pane.model.rowCount() > 0), errors
    w.remote_pane.navigate(str(dd / "alice" / "files"))
    assert wait_until(lambda: w.remote_pane.cwd.endswith("alice/files") and w.remote_pane.model.rowCount() == 2)
    assert w.remote_pane.model.item(0, 0).text() == "Foto"  # cartelle prima

    # Nextcloud: rilevamento con data directory indicata
    w.nc_dir.setText(str(dd))
    w.nc_detect()
    assert wait_until(lambda: w.nc_users.count() == 1), errors
    assert w.ctx.profile.nc_datadir == str(dd)

    # download dell'utente intero dalla scheda Nextcloud: cache esclusa, verifica finale
    dest = tmp / "dl"
    dest.mkdir()
    w.local_pane.navigate(str(dest))
    w.nc_download_users()
    assert wait_until(lambda: w.queue.model.jobs and all(j.status in ("done", "warning", "failed")
                                                          for j in w.queue.model.jobs), 60), errors
    job = w.queue.model.jobs[0]
    assert job.status == "done", (job.result, errors)
    out = dest / "nextcloud-fakehost" / "alice"
    assert (out / "files" / "Foto" / "a.jpg").stat().st_size == 200_000
    assert not (out / "cache").exists()
    assert wait_until(lambda: "verificato" in w.statusBar().currentMessage(), 60), w.log_view.toPlainText()
    assert not errors

    # screenshot nei tre temi (artefatti per la revisione visiva)
    shots = Path(os.environ.get("RSYNCDL_SHOTS", tmp / "shots"))
    shots.mkdir(parents=True, exist_ok=True)
    w.remote_pane.navigate(str(dd / "alice" / "files"))
    wait_until(lambda: w.remote_pane.model.rowCount() == 2)
    for theme in ("light", "medium", "dark"):
        w.set_theme(theme)
        wait_until(lambda: False, 0.3)
        assert w.grab().save(str(shots / f"gui-{theme}.png"))


def test_connection_failure_is_reported(win):
    w, _dd, _tmp, errors, _app = win
    w.q_host.setText("fakehost")
    os.environ["FAKESSH_FAIL_FILE"] = str(_tmp / "flag")
    (_tmp / "flag").write_text("1")
    try:
        w.connect_vm()
        assert wait_until(lambda: errors, 20)
    finally:
        os.environ.pop("FAKESSH_FAIL_FILE", None)
    assert w.ctx is None
    assert "Connection refused" in errors[0][1] or "SSH" in errors[0][1]


def test_download_to_ssh_destination_and_rclone_test(win):
    from rsyncdl import dest as dest_mod

    w, dd, tmp, errors, _app = win
    w.q_host.setText("fakehost")
    w.connect_vm()
    assert wait_until(lambda: w.ctx is not None), errors
    # destinazione: un altro server SSH (rsync gira «sulla destinazione»)
    target = tmp / "server2"
    d = dest_mod.Destination(kind="ssh", host="server2", path=str(target), ssh_mode="direct", ssh_program=FAKESSH)
    w._download_to_destination([(str(dd / "alice" / "files"), True, None)], d)
    assert wait_until(lambda: w.queue.model.jobs and w.queue.model.jobs[-1].status in ("done", "failed"), 60), errors
    job = w.queue.model.jobs[-1]
    assert job.status == "done", (job.result, errors, w.log_view.toPlainText()[-2000:])
    assert (target / "files" / "Foto" / "a.jpg").stat().st_size == 200_000
    assert job.dest_label.startswith("server2:")
    # modulo destinazione: tipo rclone con remote ":local:" e prova
    if shutil.which("rclone"):
        w.local_pane.set_kind("rclone")
        assert w.local_pane.stack.currentIndex() == 1
        w.local_pane.form.w["rclone_remote"].setText(":local:")
        w.local_pane.form.w["path"].setText(str(tmp / "rc"))
        w.test_destination()
        assert wait_until(lambda: w.local_pane.form.info.text().startswith(("✔", "✖")), 30)
        assert w.local_pane.form.info.text().startswith("✔"), w.local_pane.form.info.text()
        assert (tmp / "rc").is_dir()
