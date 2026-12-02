"""Riga di comando di RsyncDownloader (senza interfaccia grafica: server, NAS, LXC, tmux).

Esempi:
    rsyncdl ls admin@10.0.0.5:/var/www/nextcloud/data --sudo
    rsyncdl nc-info admin@10.0.0.5 --sudo
    rsyncdl get admin@10.0.0.5:/var/www/nextcloud/data/alice ~/recupero --sudo --jobs 4 --split
    rsyncdl get --profile vm-nextcloud /mnt/ncdata/alice/files /srv/recupero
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

from . import core
from .core import (
    APP_NAME,
    AppConfig,
    Profile,
    RsyncDlError,
    SshContext,
    TransferJob,
    TransferOptions,
    human_size,
    __version__,
)

EXIT_OK, EXIT_ERR, EXIT_PARTIAL, EXIT_VERIFY, EXIT_INTERRUPTED = 0, 1, 4, 5, 130


_TARGET_RE = re.compile(r"^(?:(?P<user>[^@/\s]+)@)?(?:\[(?P<v6>[^\]]+)\]|(?P<host>[^:/\[\]\s]+))(?::(?P<path>.*))?$")


def parse_target(target: str) -> tuple[str, str, str]:
    """'utente@host:/percorso' -> (utente, host, percorso). Utente e percorso possono mancare."""
    m = _TARGET_RE.match(target.strip())
    if not m:
        raise RsyncDlError(f"Destinazione remota non valida: {target!r} (formato: utente@host:/percorso)")
    return m.group("user") or "", m.group("v6") or m.group("host"), m.group("path") or ""


def _add_conn_args(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("connessione")
    g.add_argument("--profile", help="usa un profilo salvato dalla GUI (Gestione siti)")
    g.add_argument("-p", "--port", type=int, help="porta SSH (predefinita 22)")
    g.add_argument("-i", "--identity", help="chiave privata SSH")
    g.add_argument("--sudo", action="store_true", help="legge i file remoti con 'sudo -n rsync'")
    g.add_argument("--sudo-cmd", help="comando rsync remoto con sudo (predefinito: 'sudo -n rsync')")
    g.add_argument("--cipher", help="cifrario SSH, es. aes128-gcm@openssh.com (veloce con AES-NI)")
    g.add_argument("--ssh-opt", action="append", default=[], help="opzione ssh aggiuntiva, ripetibile")
    g.add_argument("--password-env", metavar="VAR",
                   help="nome della variabile d'ambiente con la password SSH (meglio le chiavi)")
    g.add_argument("--rsync", help="percorso o comando rsync locale (es. 'wsl.exe -e rsync')")
    g.add_argument("--ssh", help="percorso del client ssh da usare")


def build_profile(args: argparse.Namespace, cfg: AppConfig, target: str) -> tuple[Profile, str]:
    path = ""
    if args.profile:
        prof = cfg.find_profile(args.profile)
        if not prof:
            raise RsyncDlError(f"Profilo '{args.profile}' non trovato. Profili: "
                               + (", ".join(p.name for p in cfg.profiles) or "nessuno"))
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
        prof.extra_ssh = " ".join([prof.extra_ssh, *(f"-o {o}" if not o.startswith("-") else o for o in args.ssh_opt)])
    if args.password_env:
        prof.password = os.environ.get(args.password_env, "")
        if not prof.password:
            raise RsyncDlError(f"La variabile {args.password_env} è vuota.")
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
    ctx = SshContext(prof, backend)
    return ctx, path or prof.remote_start or "", cfg


# ------------------------------------------------------------------ comandi --
def cmd_backends(_args: argparse.Namespace) -> int:
    found = core.detect_backends()
    if not found:
        print(core.backend_help())
        return EXIT_ERR
    for i, b in enumerate(found):
        mark = "*" if i == 0 else " "
        print(f"{mark} [{b.kind}] {b.label}: {b.version_text}")
    return EXIT_OK


def cmd_ls(args: argparse.Namespace) -> int:
    ctx, path, _ = make_ctx(args, args.target)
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
        print(f"Totale: {human_size(res.total_bytes)} in {res.files} file e {res.dirs} cartelle")
        for name, size in sorted(res.per_child.items(), key=lambda x: -x[1])[:30]:
            print(f"  {human_size(size):>12}  {name}")
    finally:
        ctx.close()
    return EXIT_OK


def cmd_nc_info(args: argparse.Namespace) -> int:
    ctx, path, _ = make_ctx(args, args.target)
    try:
        info = core.nc_discover(ctx, hint=args.nc_datadir or path)
        print(f"Data directory: {info.datadir}")
        if info.config_path:
            print(f"config.php:     {info.config_path}")
        print(f"Utenti:         {', '.join(info.users) or '(nessuno)'}")
        if info.has_groupfolders:
            print("Group folders:  sì (__groupfolders)")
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

    def status_line(self) -> None:
        if self.quiet:
            return
        running = [j for j in self.jobs.values() if j.status in ("running", "retrying")]
        if not running:
            return
        parts = [f"{j.label[:24]} {j.progress.percent:3d}% {j.progress.speed} ETA {j.progress.eta}"
                 for j in running[:3]]
        text = " | ".join(parts)
        now = time.monotonic()
        with self.lock:
            if self.tty:
                cols = 120
                try:
                    cols = os.get_terminal_size().columns
                except OSError:
                    pass
                print("\r" + text[: cols - 1].ljust(cols - 1), end="", flush=True)
            elif now - self.last_line > 15:
                self.last_line = now
                print(text, flush=True)

    def line(self, job: TransferJob, s: str) -> None:
        # Nomi dei file e statistiche: nel log di rsync; qui solo errori e messaggi importanti.
        important = s.startswith(("!!", "rsync:", "rsync error", "ssh:", "≠", "$ ")) or "error" in s.lower()
        if self.quiet and not s.startswith(("!!", "rsync error")):
            return
        if important or (not self.tty and s.startswith(("Number of", "Total ", "sent "))):
            with self.lock:
                if self.tty:
                    print("\r" + " " * 100 + "\r", end="")
                print(f"[{job.label}] {s}", flush=True)


def cmd_get(args: argparse.Namespace) -> int:
    ctx, path, cfg = make_ctx(args, args.source)
    opts = TransferOptions.from_dict(cfg.options.to_dict())
    opts.parallel = args.jobs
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
    dest = os.path.abspath(os.path.expanduser(args.dest))
    if not path:
        raise RsyncDlError("Indica il percorso remoto, es. utente@host:/var/www/nextcloud/data/alice")
    printer = _Printer(args.quiet)
    stop = threading.Event()
    maintenance_on = False
    jobs: list[TransferJob] = []

    def on_sigint(_s, _f):
        if stop.is_set():
            os._exit(EXIT_INTERRUPTED)
        stop.set()
        print("\nInterruzione: fermo rsync (i file parziali restano per la ripresa)... "
              "Premi di nuovo Ctrl+C per uscire subito.", file=sys.stderr)
        for j in jobs:
            j.stop(pause=True)

    signal.signal(signal.SIGINT, on_sigint)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, on_sigint)
    try:
        info = core.test_connection(ctx)
        print(f"Connesso. rsync remoto: {info.remote_rsync}")
        if ctx.profile.nc_datadir == "" and args.nc_auto:
            try:
                nci = core.nc_discover(ctx)
                ctx.profile.nc_datadir = nci.datadir
                print(f"Nextcloud: data directory {nci.datadir}")
                for n in nci.notes:
                    print(f"  - {n}")
            except RsyncDlError as exc:
                print(f"Nextcloud non rilevato ({exc.args[0].splitlines()[0]})")
        filters = []
        if ctx.profile.nc_datadir:
            filters = [f"--exclude={r}" for r in core.nc_excludes_for(path, ctx.profile.nc_datadir, opts, True)]
        filters += [f"--exclude={x}" for x in opts.excludes]
        scan = None
        if not args.no_scan:
            print("Calcolo la dimensione (scansione remota)...")
            scan = core.scan_tree(ctx, path, filters, stop=stop)
            print(f"Da scaricare al massimo: {human_size(scan.total_bytes)} in {scan.files} file")
            warn = core.check_free_space(dest, scan.total_bytes)
            if warn:
                print("ATTENZIONE: " + warn)
                if not args.yes and sys.stdin.isatty():
                    answer = input("Continuo lo stesso? [s/N] ").strip().lower()
                    if answer not in ("s", "si", "sì", "y", "yes"):
                        return EXIT_ERR
        if stop.is_set():
            return EXIT_INTERRUPTED
        if args.maintenance:
            print("Nextcloud in modalità manutenzione...")
            print(core.nc_maintenance(ctx, True))
            maintenance_on = True
        entries_is_dir = True
        try:
            core.list_dir(ctx, path)
        except RsyncDlError:
            entries_is_dir = False
        if opts.split_dirs and entries_is_dir:
            jobs.extend(core.split_job(ctx, path, dest, scan, opts))
        else:
            jobs.append(TransferJob([path], dest, label=posixpath.basename(path.rstrip("/")) or "/"))
        for j in jobs:
            printer.jobs[j.id] = j
        print(f"Avvio {len(jobs)} trasferimento/i, {opts.parallel} in parallelo -> {dest}")
        t0 = time.monotonic()

        def run(j: TransferJob) -> core.JobResult:
            if stop.is_set():
                j.status = "cancelled"
                return core.JobResult("cancelled", -1, "Non avviato", 0, 0.0)
            return j.run(ctx, opts, on_progress=lambda _j: printer.status_line(), on_line=printer.line)

        with cf.ThreadPoolExecutor(max_workers=opts.parallel) as pool:
            futs = {pool.submit(run, j): j for j in jobs}
            for fut in cf.as_completed(futs):
                j = futs[fut]
                r = fut.result()
                with printer.lock:
                    if printer.tty:
                        print("\r" + " " * 100 + "\r", end="")
                    print(f"[{j.label}] {r.message} (tentativi: {r.attempts}, {core.human_duration(r.elapsed)})"
                          f" log: {r.log_path}")
        elapsed = time.monotonic() - t0
        if stop.is_set():
            print("Interrotto. Rilancia lo stesso comando per riprendere da dove si era fermato.")
            return EXIT_INTERRUPTED
        failed = [j for j in jobs if j.status == "failed"]
        warned = [j for j in jobs if j.status == "warning"]
        print(f"Fine in {core.human_duration(elapsed)}: {len(jobs) - len(failed) - len(warned)} ok, "
              f"{len(warned)} con avvisi, {len(failed)} falliti.")
        rc = EXIT_PARTIAL if failed else EXIT_OK
        if opts.verify_after and not failed:
            print("Verifica a checksum (rilegge i dati su entrambi i lati, può richiedere tempo)...")
            total = 0
            for j in jobs:
                n, _ = j.verify(ctx, opts, on_line=printer.line)
                total += n
            if total:
                print(f"Verifica: {total} file diversi o mancanti. Rilancia il comando per riallinearli.")
                rc = EXIT_VERIFY
            else:
                print("Verifica: tutti i file coincidono. ✔")
        return rc
    finally:
        if maintenance_on:
            try:
                print("Disattivo la modalità manutenzione...")
                print(core.nc_maintenance(ctx, False))
            except RsyncDlError as exc:
                print(f"ATTENZIONE: impossibile disattivare la manutenzione: {exc}", file=sys.stderr)
        ctx.close()


def cmd_gui(_args: argparse.Namespace) -> int:
    from .gui import main as gui_main
    return gui_main([])


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="rsyncdl", description=f"{APP_NAME} {__version__} - download via rsync over SSH")
    ap.add_argument("--version", action="version", version=f"{APP_NAME} {__version__} ({core.__build_date__})")
    ap.add_argument("--selftest", action="store_true", help="verifica l'installazione ed esce")
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("backends", help="mostra i rsync locali trovati").set_defaults(func=cmd_backends)

    p = sub.add_parser("ls", help="elenca una cartella remota")
    p.add_argument("target", help="utente@host:/percorso  (o percorso, con --profile)")
    _add_conn_args(p)
    p.set_defaults(func=cmd_ls)

    p = sub.add_parser("scan", help="calcola la dimensione di una cartella remota")
    p.add_argument("target")
    _add_conn_args(p)
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("nc-info", help="trova data directory e utenti di Nextcloud")
    p.add_argument("target", help="utente@host[:datadir]")
    p.add_argument("--nc-datadir")
    _add_conn_args(p)
    p.set_defaults(func=cmd_nc_info)

    p = sub.add_parser("get", help="scarica una cartella o un file")
    p.add_argument("source", help="utente@host:/percorso  (o percorso, con --profile)")
    p.add_argument("dest", help="cartella locale di destinazione")
    _add_conn_args(p)
    t = p.add_argument_group("trasferimento")
    t.add_argument("-j", "--jobs", type=int, default=1, help="rsync in parallelo (con --split)")
    t.add_argument("--split", action="store_true", help="divide la cartella in sottocartelle parallele")
    t.add_argument("--bwlimit", help="limite di banda, es. 20M (KiB/s senza suffisso)")
    t.add_argument("-z", "--compress", action="store_true", help="compressione (solo linee lente)")
    t.add_argument("--append-verify", action="store_true", help="ripresa dei file grandi accodando")
    t.add_argument("--checksum", action="store_true", help="confronto a checksum invece che data+dimensione")
    t.add_argument("--whole-file", action="store_true", help="niente delta (LAN veloce)")
    t.add_argument("--preserve", action="store_true", help="conserva permessi/proprietari (-a)")
    t.add_argument("--exclude", action="append", help="pattern da escludere, ripetibile")
    t.add_argument("--retries", type=int, default=6)
    t.add_argument("--dry-run", action="store_true", help="mostra cosa farebbe, senza scrivere")
    t.add_argument("--no-verify", action="store_true", help="salta la verifica finale a checksum")
    t.add_argument("--no-scan", action="store_true", help="salta il calcolo iniziale della dimensione")
    t.add_argument("--fast-start", action="store_true", help="niente --no-inc-recursive (% meno precisa)")
    t.add_argument("-y", "--yes", action="store_true", help="non chiedere conferme")
    t.add_argument("-q", "--quiet", action="store_true")
    n = p.add_argument_group("Nextcloud")
    n.add_argument("--nc-datadir", help="data directory (attiva il preset di esclusioni)")
    n.add_argument("--nc-auto", action="store_true", help="cerca la data directory leggendo config.php")
    n.add_argument("--no-nc-preset", action="store_true", help="non escludere anteprime, cache, upload")
    n.add_argument("--skip-trash", action="store_true", help="salta il cestino (files_trashbin)")
    n.add_argument("--skip-versions", action="store_true", help="salta le versioni (files_versions)")
    n.add_argument("--maintenance", action="store_true", help="manutenzione ON durante la copia, poi OFF")
    n.add_argument("--occ", help="comando occ, es. 'sudo -n -u www-data php /var/www/nextcloud/occ'")
    p.set_defaults(func=cmd_get)

    sub.add_parser("gui", help="apre l'interfaccia grafica").set_defaults(func=cmd_gui)
    return ap


def selftest() -> int:
    ok = True
    print(f"{APP_NAME} {__version__} - Python {sys.version.split()[0]} su {sys.platform}")
    found = core.detect_backends()
    if found:
        print(f"rsync: {found[0].label} -> {found[0].version_text}")
    else:
        print("rsync: NON TROVATO\n" + core.backend_help())
        ok = False
    try:
        core.log_dir()
        print(f"log: {core.log_dir()}")
    except OSError as exc:
        print(f"cartella log non scrivibile: {exc}")
        ok = False
    return EXIT_OK if ok else EXIT_ERR


def main(argv: list[str] | None = None) -> int:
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
        print(f"Errore: {exc}", file=sys.stderr)
        return EXIT_ERR
    except KeyboardInterrupt:
        return EXIT_INTERRUPTED


if __name__ == "__main__":
    sys.exit(main())
