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
    # la ricerca automatica di Nextcloud non deve dipendere da ciò che c'è sulla macchina dei test
    monkeypatch.setattr(core, "NC_CONFIG_CANDIDATES", ("/non/esiste/config/config.php",))
    monkeypatch.setattr(core, "NC_DATADIR_CANDIDATES", ("/non/esiste/data",))
    monkeypatch.setattr(core, "ssh_config_hosts", lambda path=None: [])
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


def test_address_field_remembers_server_and_detects_nextcloud(win, monkeypatch):
    w, dd, tmp, errors, _app = win
    inst = tmp / "remote" / "www" / "nextcloud" / "config"
    inst.mkdir(parents=True)
    (inst / "config.php").write_text(f"<?php $CONFIG = array ('datadirectory' => '{dd}',);")
    monkeypatch.setattr(core, "NC_CONFIG_CANDIDATES", (str(inst / "config.php"),))
    assert not w.details.isVisible()  # i dettagli non servono per collegarsi
    w.q_host.setText("ssh -p 2222 me@fakehost")  # comando incollato così com'è
    w.connect_vm()
    assert wait_until(lambda: w.ctx is not None), errors
    assert (w.ctx.profile.user, w.ctx.profile.host, w.ctx.profile.port) == ("me", "fakehost", 2222)
    # ricordato da solo, senza password, e proposto al prossimo avvio
    saved = w.cfg.find_profile("me@fakehost:2222")
    assert saved is not None and "password" not in saved.to_dict()
    assert w.cfg.last_profile == "me@fakehost:2222" and w.q_host.text() == "me@fakehost:2222"
    assert w.q_profile.findText("me@fakehost:2222") >= 0
    # Nextcloud trovato da solo: avviso nel pannello, utenti pronti nella scheda, nessuna finestra
    assert wait_until(lambda: w.remote_pane.banner.isVisible() and w.nc_users.count() == 1), errors
    assert w.ctx.profile.nc_datadir == str(dd) and saved.nc_datadir == str(dd)
    assert not errors
    # cambiare indirizzo non si porta dietro i dettagli del server di prima
    w.disconnect_vm()
    assert not w.remote_pane.banner.isVisible()
    w.q_host.setText("altro@fakehost2")
    w.q_host.textEdited.emit("altro@fakehost2")
    assert w.q_port.value() == 22 and w.nc_dir.text() == "" and w.nc_users.count() == 0
    # riscrivere l'indirizzo noto riprende i suoi dettagli
    w.q_host.setText("me@fakehost:2222")
    prof = w._current_profile()
    assert (prof.port, prof.user, prof.nc_datadir) == (2222, "me", str(dd))
    assert len(w.cfg.profiles) == 1


def test_sudo_is_offered_when_folder_is_protected(win, monkeypatch):
    w, dd, _tmp, errors, _app = win
    monkeypatch.setattr(core, "nc_autodetect", lambda ctx: (None, False))
    w.q_host.setText("me@fakehost")
    w.connect_vm()
    assert wait_until(lambda: w.ctx is not None and w.remote_pane.model.rowCount() > 0), errors
    real_list = core.list_dir

    def protected(ctx, path, timeout=120):
        if path.startswith(str(dd)) and not ctx.profile.use_sudo:
            raise core.PermissionDenied("Permesso negato su " + path)
        return real_list(ctx, path, timeout)

    monkeypatch.setattr(core, "list_dir", protected)
    w.ctx.profile.sudo_rsync = "rsync"  # il finto server non ha sudo: «sudo» è rsync stesso
    asked = []
    # sul server sudo chiede la password: errore con le istruzioni, nessuna domanda
    monkeypatch.setattr(core, "sudo_available", lambda ctx: False)
    monkeypatch.setattr(gui.MainWindow, "confirm", lambda self, t, m: asked.append(t) or True)
    w.remote_pane.navigate(str(dd))
    assert wait_until(lambda: errors), "atteso un errore"
    assert "NOPASSWD" in errors[0][1] and not asked and not w.ctx.profile.use_sudo
    errors.clear()
    # sudo funziona: una domanda, poi la cartella si apre e la scelta resta salvata
    monkeypatch.setattr(core, "sudo_available", lambda ctx: True)
    w.remote_pane.navigate(str(dd))
    assert wait_until(lambda: w.remote_pane.cwd == str(dd)), errors
    assert asked == ["Cartella protetta"] and w.ctx.profile.use_sudo and w.q_sudo.isChecked()
    assert w.cfg.find_profile("me@fakehost").use_sudo
    assert "(sudo)" in w.conn_label.text() and not errors


def test_password_is_asked_only_when_needed(win, monkeypatch):
    w, _dd, _tmp, errors, _app = win
    monkeypatch.setattr(core, "nc_autodetect", lambda ctx: (None, False))
    real = core.test_connection
    seen = []

    def needs_password(ctx):
        seen.append(ctx.profile.password)
        if ctx.profile.password != "segreta":
            raise core.AuthError("Permission denied (publickey,password)")
        return real(ctx)

    monkeypatch.setattr(core, "test_connection", needs_password)
    prompts = []
    monkeypatch.setattr(gui.MainWindow, "ask_password", lambda self, p: prompts.append(p) or "segreta")
    w.q_host.setText("me@fakehost")
    w.connect_vm()
    assert wait_until(lambda: w.ctx is not None), errors
    assert seen == ["", "segreta"] and len(prompts) == 1 and not errors
    assert "password" not in w.cfg.find_profile("me@fakehost").to_dict()
    assert "segreta" not in (core.AppConfig.path()).read_text(encoding="utf-8")
    # se l'utente rinuncia, l'errore viene mostrato
    w.disconnect_vm()
    w.q_pass.clear()
    monkeypatch.setattr(gui.MainWindow, "ask_password", lambda self, p: None)
    w.connect_vm()
    assert wait_until(lambda: errors)
    assert w.ctx is None


def test_queue_buttons_without_selection_and_auto_options(win):
    w, dd, tmp, _errors, _app = win
    w.cfg.auto_start = False
    jobs = [core.TransferJob([str(dd / "alice")], str(tmp / d)) for d in ("a", "b")]
    w.queue.model.add(jobs)
    assert w._target_jobs(w.queue.pause) == jobs  # nessuna selezione: tutti
    w.queue.pause(w._target_jobs(w.queue.pause))
    assert [j.status for j in jobs] == ["paused", "paused"]
    jobs[1].status = "cancelled"
    assert w._target_jobs(w.queue.resume) == [jobs[0]]  # ciò che è stato annullato non riparte da solo
    w.queue_view.selectRow(1)
    assert w._target_jobs(w.queue.resume) == [jobs[1]]  # la selezione vince sempre
    # regolazione automatica: i due controlli che governa sono bloccati finché è attiva
    assert w.cfg.options.auto_tune and not w.opt_parallel.isEnabled() and not w.opt_compress.isEnabled()
    w.network = "wan"
    assert (w.effective_options().compress, w.effective_options().parallel) == (True, 2)
    w.opt_auto.setChecked(False)
    assert w.opt_parallel.isEnabled() and not w.effective_options().compress


def test_queue_survives_restart_and_big_folders_are_split(win, monkeypatch):
    w, dd, tmp, errors, _app = win
    monkeypatch.setattr(core, "nc_autodetect", lambda ctx: (None, False))
    # un download rimasto a metà alla chiusura precedente, più uno di un altro server
    mine = core.TransferJob([str(dd / "alice")], str(tmp / "ripresa"))
    mine.site, mine.status = "me@fakehost", "running"
    other = core.TransferJob([str(dd / "alice")], str(tmp / "altro"))
    other.site, other.status = "me@altrove", "paused"
    core.save_queue([mine, other])
    assert w.queue.restore() == 2
    restored = w.queue.model.jobs
    assert [j.status for j in restored] == ["paused", "paused"]
    asked = []
    monkeypatch.setattr(gui.MainWindow, "confirm", lambda self, t, m: asked.append(t) or True)
    w.q_host.setText("me@fakehost")
    w.connect_vm()
    assert wait_until(lambda: restored[0].status == "done", 60), (errors, restored[0].result)
    assert asked == ["Download da riprendere"]
    assert wait_until(lambda: restored[0].verified, 60), errors  # verifica finita prima di toccare la sorgente
    assert (tmp / "ripresa" / "alice" / "files" / "nota.txt").read_text() == "ciao"
    # quello dell'altro server non parte, nemmeno premendo Riprendi
    w.queue.resume([restored[1]])
    assert restored[1].status == "paused" and not (tmp / "altro").exists()
    w.queue.persist()
    assert [j.site for j in core.load_queue()] == ["me@altrove"]
    # cartella grande in rete locale: divisa da sola in più trasferimenti
    monkeypatch.setattr(core, "AUTO_SPLIT_MIN_BYTES", 1000)
    (dd / "alice" / "files" / "Video").mkdir()
    (dd / "alice" / "files" / "Video" / "v.bin").write_bytes(os.urandom(150_000))
    w.network = "lan"
    before = len(w.queue.model.jobs)
    w._download_local([(str(dd / "alice" / "files"), True, None)], str(tmp / "diviso"))
    assert wait_until(lambda: len(w.queue.model.jobs) > before + 1 and all(
        j.status == "done" for j in w.queue.model.jobs[before:]), 60), errors
    assert (tmp / "diviso" / "files" / "Video" / "v.bin").stat().st_size == 150_000
    assert (tmp / "diviso" / "files" / "Foto" / "a.jpg").stat().st_size == 200_000
    assert (tmp / "diviso" / "files" / "nota.txt").read_text() == "ciao"
    assert not errors
