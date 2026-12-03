#!/usr/bin/env bash
# =============================================================================
# build.sh - crea gli eseguibili di RsyncDownloader su Linux e macOS (PyInstaller)
#
# Uso:      ./build.sh [--update] [--onefile] [--help]
#   --update   aggiorna le dipendenze all'ultima versione e riscrive requirements.lock
#              (se la build o il selftest falliscono, ripristina il lock precedente)
#   --onefile  un unico file invece di una cartella (avvio più lento)
#
# Uscita:   dist/RsyncDownloader-<versione>-<os>-<arch>/  + archivio .tar.gz + SHA256
#           (su macOS anche RsyncDownloader.app)
# Codici:   0 ok, 1 errore di build, 2 dipendenze mancanti, 3 selftest fallito
# Richiede: python3 >= 3.9 con venv. Su Linux la GUI richiede le librerie Qt di sistema
#           (vedi install.sh). rsync NON viene incluso: si usa quello del sistema.
# Firma macOS (facoltativa): con MACOS_SIGN_IDENTITY="Developer ID Application: Nome (TEAMID)"
#           e il certificato nel portachiavi, PyInstaller firma app e CLI con hardened runtime e
#           timestamp; anche il .dmg viene firmato. La notarizzazione è un passo a parte:
#           packaging/notarize_macos.sh (vedi README, «Firma digitale»).
# =============================================================================
set -Eeuo pipefail
IFS=$'\n\t'

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly SCRIPT_DIR
readonly VENV="$SCRIPT_DIR/.venv-build"
readonly LOCK="$SCRIPT_DIR/requirements.lock"
UPDATE=0
ONEFILE=0

# timeout non esiste su macOS: si usa gtimeout (coreutils di Homebrew) se c'è, altrimenti nulla
run_limited() {
  if command -v timeout >/dev/null 2>&1; then timeout "$@"
  elif command -v gtimeout >/dev/null 2>&1; then gtimeout "$@"
  else shift; "$@"; fi
}
log() { printf '[%s] %s\n' "$(date '+%H:%M:%S')" "$*" >&2; }
die() { log "ERRORE: $2"; exit "$1"; }
trap 'log "Errore alla riga $LINENO: $BASH_COMMAND"' ERR

while [[ $# -gt 0 ]]; do
  case "$1" in
    --update) UPDATE=1 ;;
    --onefile) ONEFILE=1 ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) die 1 "opzione sconosciuta: $1" ;;
  esac
  shift
done

cd "$SCRIPT_DIR"
PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null || die 2 "python3 non trovato"
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 9))' || die 2 "serve Python 3.9 o successivo"

VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' rsyncdl/core.py)"
[[ -n "$VERSION" ]] || die 1 "versione non trovata in rsyncdl/core.py"
OS="$(uname -s | tr '[:upper:]' '[:lower:]')"
ARCH="$(uname -m)"
NAME="RsyncDownloader-$VERSION-$OS-$ARCH"
log "Build $NAME"

if [[ ! -x "$VENV/bin/python" ]]; then
  log "Creo l'ambiente virtuale $VENV"
  "$PY" -m venv "$VENV" || die 2 "impossibile creare il venv (Debian/Ubuntu: sudo apt install python3-venv)"
fi
VPY="$VENV/bin/python"
"$VPY" -m pip install --quiet --upgrade pip

LOCK_BACKUP=""
restore_lock() {
  if [[ -n "$LOCK_BACKUP" && -f "$LOCK_BACKUP" ]]; then
    cp -f "$LOCK_BACKUP" "$LOCK"
    log "Ripristinato requirements.lock precedente (rollback)."
  fi
}

if [[ $UPDATE -eq 1 ]]; then
  LOCK_BACKUP="$(mktemp)"
  cp -f "$LOCK" "$LOCK_BACKUP"
  log "Aggiornamento dipendenze..."
  "$VPY" -m pip list --outdated || true
  "$VPY" -m pip install --quiet --upgrade -r requirements.txt -r requirements-build.txt
  {
    echo "# Versioni esatte dell'ultima build riuscita (aggiornate da build.ps1 -Update / build.sh --update)."
    "$VPY" -m pip freeze | grep -i -E '^(pyside6-essentials|shiboken6|pyinstaller|pillow)=='
  } > "$LOCK.new"
  mv -f "$LOCK.new" "$LOCK"
else
  log "Installo le dipendenze da requirements.lock (build riproducibile)"
  "$VPY" -m pip install --quiet -r "$LOCK"
fi

build() {
  rm -rf build/pyi dist/"$NAME"
  log "Genero le icone"
  QT_QPA_PLATFORM=offscreen "$VPY" -m rsyncdl.gui --export-icons build/icons
  local icon="build/icons/icon.png"
  [[ "$OS" == "darwin" && -s build/icons/icon.icns ]] && icon="build/icons/icon.icns"
  local mode=(--onedir)
  [[ $ONEFILE -eq 1 ]] && mode=(--onefile)
  local common=(--noconfirm --clean --noupx --workpath build/pyi --specpath build/pyi
                --distpath "dist/$NAME" --icon "$SCRIPT_DIR/$icon"
                --add-data "$SCRIPT_DIR/rsyncdl/resources:rsyncdl/resources"
                --exclude-module tkinter)
  if [[ -n "${MACOS_SIGN_IDENTITY:-}" ]]; then
    [[ "$OS" == "darwin" ]] || die 1 "MACOS_SIGN_IDENTITY vale solo su macOS"
    log "Firma con: $MACOS_SIGN_IDENTITY"
    common+=(--codesign-identity "$MACOS_SIGN_IDENTITY"
             --osx-entitlements-file "$SCRIPT_DIR/packaging/macos/entitlements.plist")
  fi
  log "PyInstaller: GUI"
  "$VPY" -m PyInstaller "${common[@]}" "${mode[@]}" --windowed --name RsyncDownloader packaging/rsyncdl_gui.py
  log "PyInstaller: CLI"
  # la CLI non usa Qt: escluderlo evita ~150 MB inutili
  "$VPY" -m PyInstaller "${common[@]}" "${mode[@]}" --console --name rsyncdl \
    --exclude-module PySide6 --exclude-module shiboken6 --exclude-module rsyncdl.gui --exclude-module rsyncdl.theme \
    packaging/rsyncdl_cli.py
}

if ! build; then
  restore_lock
  die 1 "build fallita"
fi

# Selftest degli eseguibili prodotti
gui_bin="dist/$NAME/RsyncDownloader/RsyncDownloader"
cli_bin="dist/$NAME/rsyncdl/rsyncdl"
[[ $ONEFILE -eq 1 ]] && gui_bin="dist/$NAME/RsyncDownloader" && cli_bin="dist/$NAME/rsyncdl"
[[ "$OS" == "darwin" && -d "dist/$NAME/RsyncDownloader.app" ]] && \
  gui_bin="dist/$NAME/RsyncDownloader.app/Contents/MacOS/RsyncDownloader"
log "Selftest GUI: $gui_bin"
if ! QT_QPA_PLATFORM=offscreen run_limited 120 "$gui_bin" --selftest; then
  restore_lock
  die 3 "selftest della GUI fallito"
fi
log "Selftest CLI: $cli_bin"
"$cli_bin" --version || { restore_lock; die 3 "selftest della CLI fallito"; }

if [[ -n "${MACOS_SIGN_IDENTITY:-}" ]]; then
  log "Verifico le firme"
  for signed in "dist/$NAME/RsyncDownloader.app" "$cli_bin"; do
    [[ -e "$signed" ]] || continue
    codesign --verify --deep --strict --verbose=2 "$signed" || { restore_lock; die 1 "firma non valida: $signed"; }
  done
fi

cp -f README.md "dist/$NAME/" 2>/dev/null || true
log "Creo l'archivio"
tar -C dist -czf "dist/$NAME.tar.gz" "$NAME"
if [[ "$OS" == "darwin" ]] && command -v hdiutil >/dev/null 2>&1; then
  log "Creo l'immagine disco .dmg"
  hdiutil create -volname "RsyncDownloader $VERSION" -srcfolder "dist/$NAME" -ov -format UDZO "dist/$NAME.dmg" >/dev/null
  if [[ -n "${MACOS_SIGN_IDENTITY:-}" ]]; then
    codesign --force --sign "$MACOS_SIGN_IDENTITY" --timestamp "dist/$NAME.dmg"
  fi
  (cd dist && shasum -a 256 "$NAME.dmg" > "$NAME.dmg.sha256")
fi
if command -v sha256sum >/dev/null; then
  (cd dist && sha256sum "$NAME.tar.gz" > "$NAME.tar.gz.sha256")
else
  (cd dist && shasum -a 256 "$NAME.tar.gz" > "$NAME.tar.gz.sha256")
fi
{
  echo "build: $NAME"
  echo "data: $(date -Iseconds 2>/dev/null || date)"
  "$VPY" -m pip freeze
} > "dist/$NAME.build.log"
rm -rf build/pyi
[[ -n "$LOCK_BACKUP" ]] && rm -f "$LOCK_BACKUP"
log "Fatto: dist/$NAME.tar.gz ($(cut -d' ' -f1 "dist/$NAME.tar.gz.sha256"))"
