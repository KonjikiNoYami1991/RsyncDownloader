"""Riga di comando di RsyncDownloader (senza interfaccia grafica: server, NAS, LXC, tmux).

Esempi:
    rsyncdl ls admin@10.0.0.5:/var/www/nextcloud/data --sudo
    rsyncdl nc-info admin@10.0.0.5 --sudo
    rsyncdl get admin@10.0.0.5:/var/www/nextcloud/data/alice ~/recupero --sudo --jobs 4 --split
    rsyncdl get --profile vm-nextcloud /mnt/ncdata/alice/files /srv/recupero

Codici di uscita: 0 ok, 1 errore, 4 alcuni trasferimenti falliti, 5 la verifica ha trovato
differenze, 130 interrotto (rilanciando lo stesso comando si riprende).
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import os
import posixpath
import re
import signal
import sys
import threading
import time

from . import core, i18n
from . import dest as dest_mod
from .core import (
    APP_NAME,
    AppConfig,
    Profile,
    RsyncDlError,
    SshContext,
    TransferJob,
    TransferOptions,
    __version__,
    human_size,
)
from .i18n import _

EXIT_OK, EXIT_ERR, EXIT_PARTIAL, EXIT_VERIFY, EXIT_INTERRUPTED = 0, 1, 4, 5, 130

_TARGET_RE = re.compile(r"^(?:(?P<user>[^@/\s]+)@)?(?:\[(?P<v6>[^\]]+)\]|(?P<host>[^:/\[\]\s]+))(?::(?P<path>.*))?$")


def parse_target(target: str) -> tuple[str, str, str]:
    """'utente@host:/percorso' -> (utente, host, percorso). Utente e percorso possono mancare."""
    m = _TARGET_RE.match(target.strip())
    if not m:
        raise RsyncDlError(_("Destinazione remota non valida: {target} (formato: utente@host:/percorso)",
                             target=repr(target)))
    return m.group("user") or "", m.group("v6") or m.group("host"), m.group("path") or ""


def _add_conn_args(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group(_("connessione"))
    g.add_argument("--profile", help=_("usa un profilo salvato dalla GUI (Gestione siti)"))
    g.add_argument("-p", "--port", type=int, help=_("porta SSH (predefinita 22)"))
    g.add_argument("-i", "--identity", help=_("chiave privata SSH"))
    g.add_argument("--sudo", action="store_true", help=_("legge i file remoti con 'sudo -n rsync'"))
    g.add_argument("--sudo-cmd", help=_("comando rsync remoto con sudo (predefinito: 'sudo -n rsync')"))
    g.add_argument("--cipher", help=_("cifrario SSH, es. aes128-gcm@openssh.com (veloce con AES-NI)"))
    g.add_argument("--ssh-opt", action="append", default=[], help=_("opzione ssh aggiuntiva, ripetibile"))
    g.add_argument("--password-env", metavar="VAR",
                   help=_("nome della variabile d'ambiente con la password SSH (meglio le chiavi)"))
    g.add_argument("--rsync", help=_("percorso o comando rsync locale (es. 'wsl.exe -e rsync')"))
    g.add_argument("--ssh", help=_("percorso del client ssh da usare"))


def build_profile(args: argparse.Namespace, cfg: AppConfig, target: str) -> tuple[Profile, str]:
    path = ""
    if args.profile:
        prof = cfg.find_profile(args.profile)
        if not prof:
            raise RsyncDlError(_("Profilo '{name}' non trovato. Profili: {names}", name=args.profile,
                                 names=", ".join(p.name for p in cfg.profiles) or "-"))
        prof = Profile.from_dict(prof.to_dict())
        path = target
    else:
        user, host, path = parse_target(target)
        prof = Profile(name=host, host=host, user=user)
    if args.port:
        prof.port = args.port
    if args.identity:
        prof.identity = args.identity
    if args.sudo:
        prof.use_sudo = True
    if args.sudo_cmd:
        prof.sudo_rsync = args.sudo_cmd
        prof.use_sudo = True
    if args.cipher:
        prof.cipher = args.cipher
    if args.ssh_opt:
        prof.extra_ssh = " ".join([prof.extra_ssh, *(o if o.startswith("-") else f"-o {o}" for o in args.ssh_opt)])
    if args.password_env:
        prof.password = os.environ.get(args.password_env, "")
        if not prof.password:
            raise RsyncDlError(_("La variabile {var} è vuota.", var=args.password_env))
    if getattr(args, "nc_datadir", None):
        prof.nc_datadir = args.nc_datadir
    if getattr(args, "occ", None):
        prof.nc_occ = args.occ
    return prof, path


def make_ctx(args: argparse.Namespace, target: str) -> tuple[SshContext, str, AppConfig]:
    cfg = AppConfig.load()
    if args.rsync:
        cfg.custom_rsync = args.rsync
    if args.ssh:
        cfg.custom_ssh = args.ssh
    backend = core.pick_backend(cfg)
    prof, path = build_profile(args, cfg, target)
    return SshContext(prof, backend), path or prof.remote_start or "", cfg


# ------------------------------------------------------------------ comandi --
def cmd_backends(_args: argparse.Namespace) -> int:
    found = core.detect_backends()
    if not found:
        print(core.backend_help())
        return EXIT_ERR
    for i, b in enumerate(found):
        print(f"{'*' if i == 0 else ' '} [{b.kind}] {b.label}: {b.version_text}")
    return EXIT_OK


def cmd_ls(args: argparse.Namespace) -> int:
    ctx, path, _cfg = make_ctx(args, args.target)
    try:
        for e in core.list_dir(ctx, path or "/"):
            kind = {"d": "DIR ", "l": "LINK", "f": "    "}.get(e.kind, "?   ")
            size = "" if e.is_dir else human_size(e.size)
            print(f"{kind} {size:>12}  {e.mtime}  {e.name}{'/' if e.is_dir else ''}")
    finally:
        ctx.close()
    return EXIT_OK


def cmd_scan(args: argparse.Namespace) -> int:
    ctx, path, _cfg = make_ctx(args, args.target)
    try:
        def prog(r: core.ScanResult) -> None:
            if sys.stderr.isatty():
                print(f"\r  {r.files} file, {human_size(r.total_bytes)}...", end="", file=sys.stderr)

        res = core.scan_tree(ctx, path or "/", on_progress=prog)
        if sys.stderr.isatty():
            print(file=sys.stderr)
        print(_("Totale: {size} in {files} file e {dirs} cartelle", size=human_size(res.total_bytes),
                files=res.files, dirs=res.dirs))
        for name, size in sorted(res.per_child.items(), key=lambda x: -x[1])[:30]:
            print(f"  {human_size(size):>12}  {name}")
    finally:
        ctx.close()
    return EXIT_OK


def cmd_nc_info(args: argparse.Namespace) -> int:
    ctx, path, _cfg = make_ctx(args, args.target)
    try:
        info = core.nc_discover(ctx, hint=args.nc_datadir or path)
        print(_("Data directory: {path}", path=info.datadir))
        if info.config_path:
            print(f"config.php:     {info.config_path}")
        print(_("Utenti:         {users}", users=", ".join(info.users) or "-"))
        if info.has_groupfolders:
            print(_("Group folders:  sì (__groupfolders)"))
        for n in info.notes:
            print(f"- {n}")
    finally:
        ctx.close()
    return EXIT_OK


class _Printer:
    def __init__(self, quiet: bool):
        self.quiet = quiet
        self.tty = sys.stdout.isatty()
        self.lock = threading.Lock()
        self.last_line = 0.0
        self.jobs: dict[int, TransferJob] = {}

    def _clear(self) -> None:
        if self.tty:
            print("\r" + " " * 100 + "\r", end="")

    def status_line(self) -> None:
        if self.quiet:
            return
        running = [j for j in self.jobs.values() if j.status in ("running", "retrying")]
        if not running:
            return
        text = " | ".join(f"{j.label[:24]} {j.progress.percent:3d}% {j.progress.speed} ETA {j.progress.eta}"
                          for j in running[:3])
        with self.lock:
            if self.tty:
                try:
                    cols = os.get_terminal_size().columns
                except OSError:
                    cols = 120
                print("\r" + text[: cols - 1].ljust(cols - 1), end="", flush=True)
            elif time.monotonic() - self.last_line > 15:
                self.last_line = time.monotonic()
                print(text, flush=True)

    def line(self, job: TransferJob, s: str) -> None:
        # I nomi dei file vanno nel log di rsync; qui solo errori e messaggi importanti.
        important = s.startswith(("!!", "rsync:", "rsync error", "ssh:", "≠", "$ ")) or "error" in s.lower()
        if self.quiet and not s.startswith(("!!", "rsync error")):
            return
        if important or (not self.tty and s.startswith(("Number of", "Total ", "sent "))):
            with self.lock:
                self._clear()
                print(f"[{job.label}] {s}", flush=True)


def _apply_get_options(args: argparse.Namespace, cfg: AppConfig) -> TransferOptions:
    opts = TransferOptions.from_dict(cfg.options.to_dict())
    opts.parallel = max(1, min(16, args.jobs))
    opts.split_dirs = args.split
    opts.bwlimit = core.check_bwlimit(args.bwlimit or "")
    opts.compress = args.compress
    opts.append_verify = args.append_verify
    opts.checksum = args.checksum
    opts.whole_file = args.whole_file
    opts.preserve = args.preserve
    opts.dry_run = args.dry_run
    opts.verify_after = not args.no_verify and not args.dry_run
    opts.full_scan = not args.fast_start
    opts.nc_preset = not args.no_nc_preset
    opts.nc_skip_trash = args.skip_trash
    opts.nc_skip_versions = args.skip_versions
    opts.retries = args.retries
    opts.excludes = list(args.exclude or [])
    opts.resume_large = not args.no_resume_large
    if args.resume_threshold:
        opts.resume_threshold_mb = max(1, args.resume_threshold)
    return opts


def cmd_get(args: argparse.Namespace) -> int:
    ctx, path, cfg = make_ctx(args, args.source)
    opts = _apply_get_options(args, cfg)
    if not path:
        ctx.close()
        raise RsyncDlError(_("Indica il percorso remoto, es. utente@host:/var/www/nextcloud/data/alice"))
    try:
        dst = _destination_from_args(args)
        plan = dest_mod.plan_destination(dst, ctx, args.rclone_path or cfg.rclone_path)
    except RsyncDlError:
        ctx.close()
        raise
    dest = plan.base_dir
    printer = _Printer(args.quiet)
    stop = threading.Event()
    maintenance_on = False
    jobs: list[TransferJob] = []

    def on_signal(_s, _f):
        if stop.is_set():
            os._exit(EXIT_INTERRUPTED)
        stop.set()
        print("\n" + _("Interruzione: fermo rsync (i file parziali restano per la ripresa)... "
                       "Premi di nuovo Ctrl+C per uscire subito."), file=sys.stderr)
        for j in jobs:
            j.stop(pause=True)

    signal.signal(signal.SIGINT, on_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, on_signal)
    try:
        info = core.test_connection(ctx)
        print(_("Connesso. rsync remoto: {ver}", ver=info.remote_rsync))
        if not ctx.profile.nc_datadir and args.nc_auto:
            try:
                nci = core.nc_discover(ctx)
                ctx.profile.nc_datadir = nci.datadir
                print(_("Nextcloud: data directory {path}", path=nci.datadir))
                for n in nci.notes:
                    print(f"  - {n}")
            except RsyncDlError as exc:
                print(_("Nextcloud non rilevato ({err})", err=str(exc).splitlines()[0]))
        filters = []
        if ctx.profile.nc_datadir:
            filters = [f"--exclude={r}" for r in core.nc_excludes_for(path, ctx.profile.nc_datadir, opts, True)]
        filters += [f"--exclude={x}" for x in opts.excludes]
        scan = None
        if not args.no_scan:
            print(_("Calcolo la dimensione (scansione remota)..."))
            scan = core.scan_tree(ctx, path, filters, stop=stop)
            print(_("Da scaricare al massimo: {size} in {files} file", size=human_size(scan.total_bytes),
                    files=scan.files))
            warn = core.check_free_space(dest, scan.total_bytes) if plan.engine == "rsync-local" else None
            if warn:
                print(_("ATTENZIONE: ") + warn)
                if not args.yes and sys.stdin.isatty():
                    answer = input(_("Continuo lo stesso? [s/N] ")).strip().lower()
                    if answer not in ("s", "si", "sì", "y", "yes"):
                        return EXIT_ERR
        if stop.is_set():
            return EXIT_INTERRUPTED
        if args.maintenance:
            print(_("Nextcloud in modalità manutenzione..."))
            print(core.nc_maintenance(ctx, True))
            maintenance_on = True
        try:
            core.list_dir(ctx, path)
            is_dir = True
        except RsyncDlError:
            is_dir = False
        for note in plan.notes:
            print("i " + note)
        if opts.split_dirs and is_dir and plan.can_split:
            jobs.extend(core.split_job(ctx, path, dest, scan, opts, plan.factory, remote_dest=plan.remote_dest))
        else:
            jobs.append(plan.factory([path], dest, label=posixpath.basename(path.rstrip("/")) or "/",
                                     src_is_dir=is_dir))
        for j in jobs:
            printer.jobs[j.id] = j
        print(_("Avvio {n} trasferimenti, {p} in parallelo -> {dest}", n=len(jobs), p=opts.parallel,
                dest=dst.label() if dst.kind != "local" else dest))
        t0 = time.monotonic()

        def run(j: TransferJob) -> core.JobResult:
            if stop.is_set():
                j.status = "cancelled"
                return core.JobResult("cancelled", -1, _("Non avviato"), 0, 0.0)
            return j.run(ctx, opts, on_progress=lambda _j: printer.status_line(), on_line=printer.line)

        with cf.ThreadPoolExecutor(max_workers=opts.parallel) as pool:
            futs = {pool.submit(run, j): j for j in jobs}
            for fut in cf.as_completed(futs):
                j, r = futs[fut], fut.result()
                with printer.lock:
                    printer._clear()
                    print(_("[{label}] {msg} (tentativi: {n}, {dur}) log: {path}", label=j.label, msg=r.message,
                            n=r.attempts, dur=core.human_duration(r.elapsed), path=r.log_path))
        if stop.is_set():
            print(_("Interrotto. Rilancia lo stesso comando per riprendere da dove si era fermato."))
            return EXIT_INTERRUPTED
        failed = [j for j in jobs if j.status == "failed"]
        warned = [j for j in jobs if j.status == "warning"]
        print(_("Fine in {dur}: {ok} ok, {warn} con avvisi, {failed} falliti.",
                dur=core.human_duration(time.monotonic() - t0), ok=len(jobs) - len(failed) - len(warned),
                warn=len(warned), failed=len(failed)))
        rc = EXIT_PARTIAL if failed else EXIT_OK
        if opts.verify_after and not failed:
            print(_("Verifica a checksum (rilegge i dati su entrambi i lati, può richiedere tempo)..."))
            total = sum(j.verify(ctx, opts, on_line=printer.line)[0] for j in jobs)
            if total:
                print(_("Verifica: {n} file diversi o mancanti. Rilancia il comando per riallinearli.", n=total))
                rc = EXIT_VERIFY
            else:
                print(_("Verifica: tutti i file coincidono. ✔"))
        return rc
    finally:
        if maintenance_on:
            try:
                print(_("Disattivo la modalità manutenzione..."))
                print(core.nc_maintenance(ctx, False))
            except RsyncDlError as exc:
                print(_("ATTENZIONE: impossibile disattivare la manutenzione: {err}", err=exc), file=sys.stderr)
        plan.close()
        ctx.close()


def _destination_from_args(args: argparse.Namespace) -> dest_mod.Destination:
    d = dest_mod.parse_dest_url(args.dest)
    if args.dest_password_env:
        d.password = os.environ.get(args.dest_password_env, "")
        if not d.password:
            raise RsyncDlError(_("La variabile {var} è vuota.", var=args.dest_password_env))
    if args.dest_key:
        d.identity = args.dest_key
    if args.dest_mode:
        d.ssh_mode = args.dest_mode
    if args.dest_src_host:
        d.src_host = args.dest_src_host
    if args.dest_src_key:
        d.src_key = args.dest_src_key
    if args.dest_ssh:
        d.ssh_program = args.dest_ssh
    if args.dest_rsync:
        d.rsync_program = args.dest_rsync
    if args.insecure_tls:
        d.insecure_tls = True
    if args.webdav_vendor:
        d.vendor = args.webdav_vendor
    if d.kind == "s3":
        d.s3_provider = args.s3_provider or "Other"
        d.s3_endpoint = args.s3_endpoint or ""
        d.s3_region = args.s3_region or ""
        d.access_key = os.environ.get("AWS_ACCESS_KEY_ID", "")
        d.secret_key = os.environ.get("AWS_SECRET_ACCESS_KEY", "")
    return d


def cmd_gui(_args: argparse.Namespace) -> int:
    from .gui import main as gui_main

    return gui_main([])


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="rsyncdl", description=_("{app} {ver} - download via rsync over SSH",
                                                               app=APP_NAME, ver=__version__))
    ap.add_argument("--version", action="version", version=f"{APP_NAME} {__version__} ({core.__build_date__})")
    ap.add_argument("--selftest", action="store_true", help=_("verifica l'installazione ed esce"))
    ap.add_argument("--lang", choices=["auto", "it", "en"], help=_("lingua dei messaggi (predefinita: del sistema)"))
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("backends", help=_("mostra i rsync locali trovati")).set_defaults(func=cmd_backends)

    p = sub.add_parser("ls", help=_("elenca una cartella remota"))
    p.add_argument("target", help=_("utente@host:/percorso  (o percorso, con --profile)"))
    _add_conn_args(p)
    p.set_defaults(func=cmd_ls)

    p = sub.add_parser("scan", help=_("calcola la dimensione di una cartella remota"))
    p.add_argument("target")
    _add_conn_args(p)
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("nc-info", help=_("trova data directory e utenti di Nextcloud"))
    p.add_argument("target", help=_("utente@host[:datadir]"))
    p.add_argument("--nc-datadir")
    _add_conn_args(p)
    p.set_defaults(func=cmd_nc_info)

    p = sub.add_parser("get", help=_("scarica una cartella o un file"))
    p.add_argument("source", help=_("utente@host:/percorso  (o percorso, con --profile)"))
    p.add_argument("dest", help=_("destinazione: cartella locale oppure utente@server:/dir, smb://, nfs://, sftp://, "
                                  "ftp:// ftpes:// ftps://, webdavs://, s3://bucket/dir, rclone:remote:dir"))
    _add_conn_args(p)
    t = p.add_argument_group(_("trasferimento"))
    t.add_argument("-j", "--jobs", type=int, default=1, help=_("rsync in parallelo (con --split)"))
    t.add_argument("--split", action="store_true", help=_("divide la cartella in sottocartelle parallele"))
    t.add_argument("--bwlimit", help=_("limite di banda, es. 20M (KiB/s senza suffisso)"))
    t.add_argument("-z", "--compress", action="store_true", help=_("compressione (solo linee lente)"))
    t.add_argument("--append-verify", action="store_true", help=_("ripresa dei file grandi accodando"))
    t.add_argument("--checksum", action="store_true", help=_("confronto a checksum invece che data+dimensione"))
    t.add_argument("--whole-file", action="store_true", help=_("niente delta (LAN veloce)"))
    t.add_argument("--no-resume-large", action="store_true",
                   help=_("rclone: niente ripresa dei file grandi (ripartono da capo)"))
    t.add_argument("--resume-threshold", type=int, metavar="MiB",
                   help=_("rclone: dimensione da cui un file usa la ripresa (predefinita 64)"))
    t.add_argument("--preserve", action="store_true", help=_("conserva permessi/proprietari (-a)"))
    t.add_argument("--exclude", action="append", help=_("pattern da escludere, ripetibile"))
    t.add_argument("--retries", type=int, default=6)
    t.add_argument("--dry-run", action="store_true", help=_("mostra cosa farebbe, senza scrivere"))
    t.add_argument("--no-verify", action="store_true", help=_("salta la verifica finale a checksum"))
    t.add_argument("--no-scan", action="store_true", help=_("salta il calcolo iniziale della dimensione"))
    t.add_argument("--fast-start", action="store_true", help=_("niente --no-inc-recursive (%% meno precisa)"))
    t.add_argument("-y", "--yes", action="store_true", help=_("non chiedere conferme"))
    t.add_argument("-q", "--quiet", action="store_true")
    d = p.add_argument_group(_("destinazione remota"))
    d.add_argument("--dest-password-env", metavar="VAR", help=_("variabile d'ambiente con la password della "
                                                                "destinazione"))
    d.add_argument("--dest-key", help=_("chiave privata per la destinazione (ssh, sftp)"))
    d.add_argument("--dest-mode", choices=["auto", "direct", "bridge"],
                   help=_("server SSH: copia diretta tra i server o ponte tramite questo computer"))
    d.add_argument("--dest-src-host", help=_("nome della VM come la raggiunge la destinazione (modalità diretta)"))
    d.add_argument("--dest-src-key", help=_("chiave privata SULLA destinazione per entrare nella VM"))
    d.add_argument("--dest-ssh", help=_("comando ssh sulla destinazione (predefinito: ssh)"))
    d.add_argument("--dest-rsync", help=_("comando rsync sulla destinazione (predefinito: rsync)"))
    d.add_argument("--webdav-vendor", choices=list(dest_mod.WEBDAV_VENDORS))
    d.add_argument("--s3-provider", help=_("provider S3 (Other, AWS, Cloudflare, Wasabi, Minio...); chiavi da "
                                           "AWS_ACCESS_KEY_ID e AWS_SECRET_ACCESS_KEY"))
    d.add_argument("--s3-endpoint")
    d.add_argument("--s3-region")
    d.add_argument("--insecure-tls", action="store_true", help=_("accetta certificati non verificati (FTPS)"))
    d.add_argument("--rclone-path", help=_("percorso di rclone (predefinito: dal PATH)"))
    n = p.add_argument_group("Nextcloud")
    n.add_argument("--nc-datadir", help=_("data directory (attiva il preset di esclusioni)"))
    n.add_argument("--nc-auto", action="store_true", help=_("cerca la data directory leggendo config.php"))
    n.add_argument("--no-nc-preset", action="store_true", help=_("non escludere anteprime, cache, upload"))
    n.add_argument("--skip-trash", action="store_true", help=_("salta il cestino (files_trashbin)"))
    n.add_argument("--skip-versions", action="store_true", help=_("salta le versioni (files_versions)"))
    n.add_argument("--maintenance", action="store_true", help=_("manutenzione ON durante la copia, poi OFF"))
    n.add_argument("--occ", help=_("comando occ, es. 'sudo -n -u www-data php /var/www/nextcloud/occ'"))
    p.set_defaults(func=cmd_get)

    sub.add_parser("gui", help=_("apre l'interfaccia grafica")).set_defaults(func=cmd_gui)
    return ap


def selftest() -> int:
    ok = True
    print(f"{APP_NAME} {__version__} - Python {sys.version.split()[0]} - {sys.platform} - {i18n.get_language()}")
    found = core.detect_backends()
    if found:
        print(f"rsync: {found[0].label} -> {found[0].version_text}")
    else:
        print(core.backend_help())
        ok = False
    try:
        print(f"log: {core.log_dir()}")
    except OSError as exc:
        print(_("cartella log non scrivibile: {err}", err=exc))
        ok = False
    return EXIT_OK if ok else EXIT_ERR


def main(argv: list[str] | None = None) -> int:
    asked = core.askpass_main()  # lanciato da ssh per avere la password (Windows): stampa ed esce
    if asked is not None:
        return asked
    for stream in (sys.stdout, sys.stderr):
        # output rediretto su Windows: la codifica locale non ha simboli come ✔, meglio un «?» che un errore
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="replace")
            except (OSError, ValueError):
                pass
    argv = list(sys.argv[1:] if argv is None else argv)
    # la lingua serve prima di costruire l'help: --lang, poi config, poi sistema
    lang = AppConfig.load().language
    for i, a in enumerate(argv):
        if a == "--lang" and i + 1 < len(argv):
            lang = argv[i + 1]
        elif a.startswith("--lang="):
            lang = a.split("=", 1)[1]
    i18n.set_language(lang)
    ap = build_parser()
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if not getattr(args, "func", None):
        ap.print_help()
        return EXIT_ERR
    try:
        return int(args.func(args) or 0)
    except RsyncDlError as exc:
        print(_("Errore: {err}", err=exc), file=sys.stderr)
        return EXIT_ERR
    except KeyboardInterrupt:
        return EXIT_INTERRUPTED


if __name__ == "__main__":
    sys.exit(main())
