"""Test della firma degli eseguibili (packaging/sign_windows.py, entitlements macOS, workflow).

jsign viene sostituito da un esecutore finto: la firma reale richiede un certificato vero e si
esegue solo nel workflow di release quando i segreti sono configurati.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import os
import plistlib
import shutil
import struct
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("sign_windows", ROOT / "packaging" / "sign_windows.py")
sw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sw)


def minimal_pe() -> bytes:
    """Un PE32+ minimo e valido (x64, una sezione .text con un «ret»): non fa nulla."""
    file_align, sect_align = 0x200, 0x1000
    dos = bytearray(0x80)
    dos[0:2] = b"MZ"
    struct.pack_into("<I", dos, 0x3C, 0x80)
    coff = struct.pack("<HHIIIHH", 0x8664, 1, 0, 0, 0, 240, 0x0022)
    opt = bytearray(240)
    struct.pack_into("<HBBIIIII", opt, 0, 0x20B, 14, 0, file_align, 0, 0, sect_align, sect_align)
    struct.pack_into("<Q", opt, 24, 0x140000000)                        # ImageBase
    struct.pack_into("<II", opt, 32, sect_align, file_align)            # allineamenti
    struct.pack_into("<HHHHHH", opt, 40, 6, 0, 0, 0, 6, 0)              # versioni OS/sottosistema
    struct.pack_into("<IIII", opt, 56, 2 * sect_align, file_align, 0, 3)  # SizeOfImage/Headers, Subsystem
    struct.pack_into("<H", opt, 70, 0x8160)                             # DllCharacteristics
    struct.pack_into("<QQQQ", opt, 72, 0x100000, 0x1000, 0x100000, 0x1000)
    struct.pack_into("<I", opt, 108, 16)                                # NumberOfRvaAndSizes
    section = struct.pack("<8sIIIIIIHHI", b".text", 1, sect_align, file_align, file_align,
                          0, 0, 0, 0, 0x60000020)
    headers = bytes(dos) + b"PE\0\0" + coff + bytes(opt) + section
    headers += b"\0" * (file_align - len(headers))
    return headers + b"\xc3" + b"\0" * (file_align - 1)


def make_build(tmp_path: Path) -> Path:
    folder = tmp_path / "RsyncDownloader-9.9.9-windows-x64"
    for name in ("RsyncDownloader", "rsyncdl"):
        (folder / name / "_internal").mkdir(parents=True)
        (folder / name / f"{name}.exe").write_bytes(minimal_pe())
        (folder / name / "_internal" / "data.txt").write_text("x")
    (folder / "README.md").write_text("readme")
    return folder


def test_minimal_pe_is_unsigned(tmp_path):
    folder = make_build(tmp_path)
    files = sw.targets(folder)
    assert [f.name for f in files] == ["RsyncDownloader.exe", "rsyncdl.exe"]
    assert not any(sw.has_authenticode(f) for f in files)
    (tmp_path / "x.exe").write_bytes(b"not a PE")
    assert not sw.has_authenticode(tmp_path / "x.exe")


def test_has_authenticode_reads_certificate_table(tmp_path):
    data = bytearray(minimal_pe())
    cert_dir = 0x80 + 24 + 112 + 4 * 8
    struct.pack_into("<II", data, cert_dir, len(data), 16)
    data += b"\0" * 16
    (tmp_path / "s.exe").write_bytes(bytes(data))
    assert sw.has_authenticode(tmp_path / "s.exe")


def test_onefile_targets(tmp_path):
    (tmp_path / "RsyncDownloader.exe").write_bytes(minimal_pe())
    (tmp_path / "rsyncdl.exe").write_bytes(minimal_pe())
    assert [f.name for f in sw.targets(tmp_path)] == ["RsyncDownloader.exe", "rsyncdl.exe"]


def test_argv_keeps_secrets_off_the_command_line(tmp_path):
    env = {"WINDOWS_SIGN_STORETYPE": "TRUSTEDSIGNING", "WINDOWS_SIGN_KEYSTORE": "weu.codesigning.azure.net",
           "WINDOWS_SIGN_STOREPASS": "s3cr3t-token", "WINDOWS_SIGN_ALIAS": "acct/profile"}
    argv = sw.build_argv(env, None, [tmp_path / "a.exe"])
    assert "s3cr3t-token" not in argv
    assert argv[argv.index("--storepass") + 1] == "env:WINDOWS_SIGN_STOREPASS"
    assert argv[argv.index("--keystore") + 1] == "weu.codesigning.azure.net"
    assert argv[argv.index("--alias") + 1] == "acct/profile"
    assert argv[argv.index("--tsaurl") + 1] == sw.DEFAULT_TSA
    # Azure con AZURE_TENANT_ID/CLIENT_ID/CLIENT_SECRET: nessuna --storepass
    del env["WINDOWS_SIGN_STOREPASS"]
    assert "--storepass" not in sw.build_argv(env, None, [tmp_path / "a.exe"])
    with pytest.raises(sw.SignError) as exc:
        sw.build_argv({}, None, [])
    assert exc.value.code == 2


def test_sign_flow_with_fake_jsign(tmp_path):
    """Con un jsign finto: pfx in base64 su file temporaneo, verifica della firma, zip e sha256."""
    folder = make_build(tmp_path)
    jar = tmp_path / "jsign.jar"
    jar.write_bytes(b"jar")
    seen = {}

    def fake_run(argv, env):
        ks = argv[argv.index("--keystore") + 1]
        seen["pfx"] = Path(ks).read_bytes()
        seen["argv"] = argv
        for f in argv[-2:]:                       # simula la firma: aggiunge una tabella dei certificati
            data = bytearray(Path(f).read_bytes())
            struct.pack_into("<II", data, 0x80 + 24 + 112 + 32, len(data), 8)
            Path(f).write_bytes(bytes(data) + b"\0" * 8)
        return SimpleNamespace(returncode=0)

    env = {"JSIGN_JAR": str(jar), "WINDOWS_SIGN_STORETYPE": "PKCS12",
           "WINDOWS_SIGN_KEYSTORE_B64": base64.b64encode(b"PFXDATA").decode(), "PATH": os.environ["PATH"]}
    if not shutil.which("java"):
        pytest.skip("java non disponibile")
    sw.sign(folder, env=env, runner=fake_run)
    assert seen["pfx"] == b"PFXDATA"
    assert not Path(seen["argv"][seen["argv"].index("--keystore") + 1]).exists()   # file temporaneo rimosso
    zip_path = tmp_path / "RsyncDownloader-9.9.9-windows-x64.zip"
    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
    assert {"README.md", "RsyncDownloader/RsyncDownloader.exe", "rsyncdl/_internal/data.txt"} <= names
    digest, name = (tmp_path / (zip_path.name + ".sha256")).read_text().split()
    assert name == zip_path.name and digest == hashlib.sha256(zip_path.read_bytes()).hexdigest().upper()


def test_sign_fails_when_signature_missing(tmp_path):
    folder = make_build(tmp_path)
    jar = tmp_path / "jsign.jar"
    jar.write_bytes(b"jar")
    if not shutil.which("java"):
        pytest.skip("java non disponibile")
    env = {"JSIGN_JAR": str(jar), "WINDOWS_SIGN_STORETYPE": "PKCS12", "PATH": os.environ["PATH"]}
    with pytest.raises(sw.SignError) as exc:
        sw.sign(folder, env=env, runner=lambda argv, env: SimpleNamespace(returncode=0))
    assert exc.value.code == 1
    with pytest.raises(sw.SignError) as exc:
        sw.sign(folder, env=env, runner=lambda argv, env: SimpleNamespace(returncode=3))
    assert exc.value.code == 1
    assert not (tmp_path / "RsyncDownloader-9.9.9-windows-x64.zip").exists()


def test_cli_reports_missing_configuration(tmp_path, monkeypatch, capsys):
    folder = make_build(tmp_path)
    monkeypatch.delenv("JSIGN_JAR", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path))             # niente jsign né java
    assert sw.main([str(folder)]) == 2
    assert "jsign" in capsys.readouterr().err
    assert sw.main([str(tmp_path / "manca")]) == 2


def test_entitlements_plist():
    data = plistlib.loads((ROOT / "packaging" / "macos" / "entitlements.plist").read_bytes())
    assert data == {"com.apple.security.cs.allow-unsigned-executable-memory": True,
                    "com.apple.security.cs.disable-library-validation": True}


def test_workflow_signing_is_gated_and_secret_safe():
    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "actions/attest-build-provenance@" in wf
    assert "id-token: write" in wf and "attestations: write" in wf
    assert "jsign-7.6.jar" in wf and "6cf58aa080e7ff82656f320cff8d4a3bff30408df8766806dcba3740dd839fa5" in wf
    # i segreti non finiscono nell'ambiente dell'intero job
    job_env = wf.split("  build:", 1)[1].split("steps:", 1)[0]
    assert "secrets." not in job_env
