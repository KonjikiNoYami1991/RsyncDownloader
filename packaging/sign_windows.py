"""Firma Authenticode degli eseguibili Windows con jsign, poi rigenera lo zip e il file .sha256.

Uso (dopo build.ps1, oppure in CI):
    python packaging/sign_windows.py dist/RsyncDownloader-<ver>-windows-x64

jsign (https://ebourg.github.io/jsign/) è uno strumento Java open source che firma i file PE da
Windows, Linux e macOS e parla con quasi tutti i fornitori: Azure Artifact Signing, SignPath,
SSL.com eSigner, DigiCert KeyLocker, Certum, Azure Key Vault, AWS/Google KMS, YubiKey e altri
token PKCS#11, oppure un semplice file .pfx/.p12. La configurazione arriva da variabili d'ambiente,
così nessun segreto compare sulla riga di comando:

    JSIGN_JAR                    percorso di jsign-<ver>.jar (in alternativa: comando «jsign» nel PATH)
    WINDOWS_SIGN_STORETYPE       tipo di keystore jsign, es. TRUSTEDSIGNING, PKCS12, SIGNPATH, ESIGNER
    WINDOWS_SIGN_KEYSTORE        file .pfx, endpoint del servizio (es. weu.codesigning.azure.net), …
    WINDOWS_SIGN_KEYSTORE_B64    in alternativa: il .pfx in base64 (viene scritto in un file temporaneo)
    WINDOWS_SIGN_STOREPASS       password o token; per Azure si possono usare invece
                                 AZURE_TENANT_ID / AZURE_CLIENT_ID / AZURE_CLIENT_SECRET
    WINDOWS_SIGN_ALIAS           alias del certificato (Azure: <account>/<profilo>)
    WINDOWS_SIGN_CERTFILE        catena di certificati, se il keystore contiene solo la chiave
    WINDOWS_SIGN_TSAURL          server di marca temporale (predefiniti: DigiCert, Sectigo)

Codici di uscita: 0 ok, 1 firma non riuscita, 2 configurazione o strumenti mancanti.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

APP_NAME = "RsyncDownloader"
DEFAULT_TSA = "http://timestamp.digicert.com,http://timestamp.sectigo.com"


class SignError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def has_authenticode(path: Path) -> bool:
    """True se il file PE ha una tabella dei certificati (cioè una firma Authenticode incorporata)."""
    data = path.read_bytes()
    if data[:2] != b"MZ" or len(data) < 0x40:
        return False
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        return False
    opt = pe + 24
    magic = struct.unpack_from("<H", data, opt)[0]
    # le data directory iniziano a 96 byte (PE32) o 112 byte (PE32+); la n. 4 è la Certificate Table
    dirs = opt + (112 if magic == 0x20B else 96)
    if struct.unpack_from("<I", data, dirs - 4)[0] <= 4:
        return False
    offset, size = struct.unpack_from("<II", data, dirs + 4 * 8)
    return size > 0 and offset + size <= len(data)


def targets(folder: Path) -> list[Path]:
    """Gli eseguibili da firmare: GUI e CLI (onedir: cartella/nome.exe; onefile: nome.exe)."""
    found = []
    for name in (APP_NAME, "rsyncdl"):
        for cand in (folder / name / f"{name}.exe", folder / f"{name}.exe"):
            if cand.is_file():
                found.append(cand)
                break
    return found


def jsign_command(env: dict[str, str]) -> list[str]:
    jar = env.get("JSIGN_JAR", "")
    if jar:
        if not Path(jar).is_file():
            raise SignError(2, f"JSIGN_JAR non trovato: {jar}")
        java = shutil.which("java")
        if not java:
            raise SignError(2, "java non trovato (serve per jsign)")
        return [java, "-jar", jar]
    exe = shutil.which("jsign")
    if not exe:
        raise SignError(2, "jsign non trovato: impostare JSIGN_JAR o installare jsign")
    return [exe]


def build_argv(env: dict[str, str], keystore_file: str | None, files: list[Path]) -> list[str]:
    storetype = env.get("WINDOWS_SIGN_STORETYPE", "").strip()
    if not storetype:
        raise SignError(2, "WINDOWS_SIGN_STORETYPE non impostata: nessuna firma configurata")
    argv = ["--storetype", storetype]
    keystore = keystore_file or env.get("WINDOWS_SIGN_KEYSTORE", "")
    if keystore:
        argv += ["--keystore", keystore]
    if env.get("WINDOWS_SIGN_STOREPASS"):
        argv += ["--storepass", "env:WINDOWS_SIGN_STOREPASS"]   # jsign legge il valore dall'ambiente
    if env.get("WINDOWS_SIGN_ALIAS"):
        argv += ["--alias", env["WINDOWS_SIGN_ALIAS"]]
    if env.get("WINDOWS_SIGN_CERTFILE"):
        argv += ["--certfile", env["WINDOWS_SIGN_CERTFILE"]]
    argv += ["--alg", "SHA-256",
             "--tsaurl", env.get("WINDOWS_SIGN_TSAURL") or DEFAULT_TSA, "--tsmode", "RFC3161",
             "--tsretries", "5", "--tsretrywait", "10",
             "--name", APP_NAME, "--url", "https://github.com/KonjikiNoYami1991/RsyncDownloader",
             "--replace"]
    return argv + [str(f) for f in files]


def repackage(folder: Path) -> Path:
    """Rigenera <cartella>.zip con la stessa struttura di Compress-Archive (contenuto alla radice)."""
    zip_path = folder.with_name(folder.name + ".zip")
    tmp = zip_path.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for item in sorted(folder.rglob("*")):
            if item.is_file():
                zf.write(item, item.relative_to(folder).as_posix())
    os.replace(tmp, zip_path)
    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest().upper()
    Path(str(zip_path) + ".sha256").write_text(f"{digest}  {zip_path.name}\n", encoding="ascii")
    return zip_path


def sign(folder: Path, env: dict[str, str] | None = None, package: bool = True,
         runner=subprocess.run) -> list[Path]:
    env = dict(os.environ if env is None else env)
    if not folder.is_dir():
        raise SignError(2, f"cartella di build non trovata: {folder}")
    files = targets(folder)
    if not files:
        raise SignError(2, f"nessun eseguibile da firmare in {folder}")
    cmd = jsign_command(env)
    with tempfile.TemporaryDirectory(prefix="rsyncdl-sign-") as tmpdir:
        keystore_file = None
        if env.get("WINDOWS_SIGN_KEYSTORE_B64"):
            keystore_file = str(Path(tmpdir) / "codesign.pfx")
            Path(keystore_file).write_bytes(base64.b64decode(env["WINDOWS_SIGN_KEYSTORE_B64"]))
        argv = cmd + build_argv(env, keystore_file, files)
        print("Firmo:", ", ".join(f.name for f in files), flush=True)
        rc = runner(argv, env=env).returncode
    if rc != 0:
        raise SignError(1, f"jsign è uscito con codice {rc}")
    unsigned = [f for f in files if not has_authenticode(f)]
    if unsigned:
        raise SignError(1, "firma assente dopo jsign: " + ", ".join(map(str, unsigned)))
    if package:
        print("Archivio aggiornato:", repackage(folder), flush=True)
    return files


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("folder", type=Path, help="cartella di build, es. dist/RsyncDownloader-1.5.0-windows-x64")
    ap.add_argument("--no-package", action="store_true", help="non rigenerare lo zip e il .sha256")
    args = ap.parse_args(argv)
    try:
        sign(args.folder, package=not args.no_package)
    except SignError as exc:
        print(f"ERRORE: {exc}", file=sys.stderr)
        return exc.code
    return 0


if __name__ == "__main__":
    sys.exit(main())
