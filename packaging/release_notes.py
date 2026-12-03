"""Note di rilascio per GitHub Releases, ricavate dal changelog in rsyncdl/core.py.

Uso:  python packaging/release_notes.py v1.5.0 [--signed-macos] [--signed-windows] > notes.md
Esce con codice 1 se il tag non corrisponde a __version__ (evita release con versione sbagliata).
--signed-macos / --signed-windows: gli eseguibili di quel sistema sono firmati (e su macOS notarizzati),
quindi le note non riportano più le istruzioni per aggirare Gatekeeper o SmartScreen.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


REPO = "KonjikiNoYami1991/RsyncDownloader"


def signing_notes(signed_macos: bool, signed_windows: bool) -> str:
    lines = []
    if signed_macos:
        lines.append("- **macOS**: firmato con Developer ID e notarizzato da Apple / signed with Developer ID and "
                     "notarized by Apple.")
    else:
        lines.append("- **macOS** non firmato / not signed: se compare «danneggiato» o «sviluppatore non "
                     "identificato» / if you see «damaged» or «unidentified developer»:\n"
                     "  `xattr -dr com.apple.quarantine /Applications/RsyncDownloader.app`")
    if signed_windows:
        lines.append("- **Windows**: `RsyncDownloader.exe` e `rsyncdl.exe` hanno la firma Authenticode / carry an "
                     "Authenticode signature.")
    else:
        lines.append("- **Windows** non firmato / not signed: SmartScreen → «Ulteriori informazioni» → «Esegui "
                     "comunque» / «More info» → «Run anyway».")
    lines.append("- Ogni archivio ha un'attestazione di provenienza firmata con Sigstore: prova che è stato costruito "
                 "da questo repository con GitHub Actions / Every archive has a Sigstore-signed provenance "
                 "attestation proving it was built from this repository by GitHub Actions:\n"
                 f"  `gh attestation verify <file> -R {REPO}`")
    return "\n".join(lines)


def main(tag: str, signed_macos: bool = False, signed_windows: bool = False) -> int:
    src = (ROOT / "rsyncdl" / "core.py").read_text(encoding="utf-8")
    version = re.search(r'^__version__ = "(.+)"', src, re.M).group(1)
    if tag.lstrip("v") != version:
        print(f"Il tag {tag} non corrisponde a __version__ {version}", file=sys.stderr)
        return 1
    doc = src.split('"""', 2)[1]
    changelog = doc.split("Changelog\n---------\n", 1)[1]
    m = re.search(rf"^{re.escape(version)} - .*?(?=^\d+\.\d+\.\d+ - |\Z)", changelog, re.M | re.S)
    entry = "\n".join(line.strip() for line in (m.group(0) if m else "").splitlines()[1:]).strip()
    print(f"""## RsyncDownloader {version}

{entry}

### Download

| Sistema / System | File |
|---|---|
| Windows 10/11 x64 | `RsyncDownloader-{version}-windows-x64.zip` |
| macOS Apple Silicon | `RsyncDownloader-{version}-darwin-arm64.dmg` (o `.tar.gz`) |
| macOS Intel | `RsyncDownloader-{version}-darwin-x86_64.dmg` (o `.tar.gz`) |
| Linux x86_64 (glibc ≥ 2.35) | `RsyncDownloader-{version}-linux-x86_64.tar.gz` |
| Linux ARM64 (glibc ≥ 2.39) | `RsyncDownloader-{version}-linux-aarch64.tar.gz` |

Ogni archivio contiene l'interfaccia grafica `RsyncDownloader` e la riga di comando `rsyncdl`; accanto c'è il file
`.sha256` per verificarlo. / Each archive contains the `RsyncDownloader` GUI and the `rsyncdl` command line; the
`.sha256` file next to it lets you verify it.

### Prima di iniziare / Before you start

- **rsync non è incluso / rsync is not bundled**: Linux `sudo apt install rsync openssh-client` (o dnf/pacman/zypper),
  macOS `brew install rsync`, Windows [cwRsync](https://www.itefix.net/cwrsync/), MSYS2 o WSL.
- **rclone** solo per destinazioni SFTP/FTP/WebDAV/S3 / only for SFTP/FTP/WebDAV/S3 destinations.

### Firma e verifica / Signing and verification

{signing_notes(signed_macos, signed_windows)}

Guida completa / Full guide: [README (IT)](../../blob/main/README.md) · [README (EN)](../../blob/main/README.en.md)
""")
    return 0


if __name__ == "__main__":
    args = sys.argv[1:]
    tag = next((a for a in args if not a.startswith("--")), "")
    sys.exit(main(tag, "--signed-macos" in args, "--signed-windows" in args))
