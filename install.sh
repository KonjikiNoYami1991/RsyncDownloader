#!/usr/bin/env bash
# =============================================================================
# install.sh - installa RsyncDownloader per l'utente corrente
#              (Linux di qualsiasi distro, macOS). Per Windows usa install.ps1.
#
# Uso:  ./install.sh [opzioni]
#   --cli-only             solo riga di comando (niente PySide6): NAS, LXC, server, Alpine
#   --no-system-packages   non installare pacchetti di sistema (rsync, python, librerie Qt)
#   --uninstall            rimuove programma, collegamenti e icona (la configurazione resta)
#   --dry-run              mostra cosa farebbe senza farlo
#   -h, --help             questo aiuto
#
# Cosa fa:  1) installa rsync, ssh, python3, rclone (facoltativo, per destinazioni FTP/WebDAV/S3...)
#              e le librerie Qt per la GUI col gestore pacchetti
#              della distro (apt, dnf, yum, zypper, pacman, apk, xbps, brew);
#           2) crea un ambiente virtuale in ~/.local/share/rsyncdl/venv e ci installa il programma;
#           3) crea i comandi ~/.local/bin/rsyncdl e ~/.local/bin/rsyncdl-gui e la voce di menu.
# Codici:   0 ok, 1 errore, 2 dipendenze mancanti
# Idempotente: si può rilanciare per aggiornare.
# =============================================================================
set -Eeuo pipefail
IFS=$'\n\t'

readonly APP_ID="rsyncdl"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly SCRIPT_DIR
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
readonly DATA_HOME
readonly APP_DIR="$DATA_HOME/$APP_ID"
readonly VENV="$APP_DIR/venv"
readonly BIN_DIR="$HOME/.local/bin"
readonly DESKTOP_FILE="$DATA_HOME/applications/$APP_ID.desktop"
readonly ICON_FILE="$DATA_HOME/icons/hicolor/scalable/apps/$APP_ID.svg"

CLI_ONLY=0
SYSTEM_PKGS=1
UNINSTALL=0
DRY_RUN=0

if [[ -t 1 && -z "${NO_COLOR:-}" ]]; then
  C_OK=$'\e[32m'; C_WARN=$'\e[33m'; C_ERR=$'\e[31m'; C_OFF=$'\e[0m'
else
  C_OK=""; C_WARN=""; C_ERR=""; C_OFF=""
fi
log_info()  { printf '%s[OK]%s %s\n' "$C_OK" "$C_OFF" "$*"; }
log_warn()  { printf '%s[!!]%s %s\n' "$C_WARN" "$C_OFF" "$*" >&2; }
log_error() { printf '%s[ERRORE]%s %s\n' "$C_ERR" "$C_OFF" "$*" >&2; }
trap 'log_error "riga $LINENO: $BASH_COMMAND"' ERR

run() {
  if [[ $DRY_RUN -eq 1 ]]; then
    local IFS=' '
    printf '  (prova) %s\n' "$*"
  else
    "$@"
  fi
}

usage() { sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --cli-only) CLI_ONLY=1 ;;
    --no-system-packages) SYSTEM_PKGS=0 ;;
    --uninstall) UNINSTALL=1 ;;
    --dry-run) DRY_RUN=1 ;;
    -h|--help) usage; exit 0 ;;
    *) log_error "opzione sconosciuta: $1"; usage; exit 1 ;;
  esac
  shift
done

# --------------------------------------------------------------------------- #
uninstall() {
  run rm -rf -- "$VENV"
  run rm -f -- "$BIN_DIR/rsyncdl" "$BIN_DIR/rsyncdl-gui" "$DESKTOP_FILE" "$ICON_FILE"
  log_info "RsyncDownloader rimosso. La configurazione resta in ${XDG_CONFIG_HOME:-$HOME/.config}/$APP_ID"
  log_info "(su macOS: ~/Library/Application Support/RsyncDownloader). Cancellala a mano se non serve."
}

SUDO=()
need_sudo() {
  if [[ $EUID -eq 0 ]]; then
    SUDO=()
  elif command -v sudo >/dev/null 2>&1; then
    SUDO=(sudo)
  elif command -v doas >/dev/null 2>&1; then
    SUDO=(doas)
  else
    return 1
  fi
}

# Installa i pacchetti indicati; i fallimenti dei soli pacchetti "facoltativi" non sono fatali.
install_pkgs() {
  local pm="$1"; shift
  local required=() optional=() mode=req p
  for p in "$@"; do
    if [[ "$p" == "--" ]]; then mode=opt; continue; fi
    if [[ $mode == req ]]; then required+=("$p"); else optional+=("$p"); fi
  done
  local cmd=()
  case "$pm" in
    apt-get) run "${SUDO[@]}" apt-get update -qq || log_warn "apt-get update non riuscito"
             cmd=(apt-get install -y -qq) ;;
    dnf)     cmd=(dnf install -y -q) ;;
    yum)     cmd=(yum install -y -q) ;;
    zypper)  cmd=(zypper --non-interactive install --no-recommends) ;;
    pacman)  cmd=(pacman -S --needed --noconfirm) ;;
    apk)     cmd=(apk add --no-cache) ;;
    xbps-install) cmd=(xbps-install -Sy) ;;
    brew)    cmd=(brew install) ;;
  esac
  if [[ ${#required[@]} -gt 0 ]]; then
    if [[ "$pm" == brew ]]; then
      run "${cmd[@]}" "${required[@]}" || return 1
    else
      run "${SUDO[@]}" "${cmd[@]}" "${required[@]}" || return 1
    fi
  fi
  for p in "${optional[@]}"; do
    if [[ "$pm" == brew ]]; then
      run "${cmd[@]}" "$p" >/dev/null 2>&1 || log_warn "pacchetto facoltativo non installato: $p"
    else
      run "${SUDO[@]}" "${cmd[@]}" "$p" >/dev/null 2>&1 || log_warn "pacchetto facoltativo non installato: $p"
    fi
  done
}

system_packages() {
  local pm=""
  for c in apt-get dnf yum zypper pacman apk xbps-install brew; do
    if command -v "$c" >/dev/null 2>&1; then pm="$c"; break; fi
  done
  if [[ -z "$pm" ]]; then
    log_warn "Gestore pacchetti non riconosciuto: installa a mano rsync (>= 3.1), openssh e python3 (>= 3.9)."
    return 0
  fi
  if [[ "$pm" != brew ]] && ! need_sudo; then
    log_warn "Servono i permessi di amministratore per installare i pacchetti (né sudo né doas trovati)."
    return 0
  fi
  log_info "Gestore pacchetti: $pm"
  local gui=()
  case "$pm" in
    apt-get)
      [[ $CLI_ONLY -eq 0 ]] && gui=(libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1
                                   libxcb-shape0 libxcb-xinerama0 libfontconfig1 libdbus-1-3)
      install_pkgs "$pm" rsync openssh-client python3 python3-venv -- rclone "${gui[@]}" ;;
    dnf|yum)
      [[ $CLI_ONLY -eq 0 ]] && gui=(mesa-libEGL libxkbcommon-x11 xcb-util-cursor xcb-util-wm xcb-util-keysyms fontconfig)
      install_pkgs "$pm" rsync openssh-clients python3 -- python3-pip rclone "${gui[@]}" ;;
    zypper)
      [[ $CLI_ONLY -eq 0 ]] && gui=(libEGL1 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 fontconfig)
      install_pkgs "$pm" rsync openssh-clients python3 -- rclone "${gui[@]}" ;;
    pacman)
      [[ $CLI_ONLY -eq 0 ]] && gui=(libglvnd libxkbcommon-x11 xcb-util-cursor xcb-util-wm xcb-util-keysyms fontconfig)
      install_pkgs "$pm" rsync openssh python -- rclone "${gui[@]}" ;;
    apk)
      # PySide6 non ha pacchetti pip per musl: su Alpine solo riga di comando
      CLI_ONLY=1
      install_pkgs "$pm" rsync openssh-client python3 -- rclone ;;
    xbps-install)
      [[ $CLI_ONLY -eq 0 ]] && gui=(libxkbcommon-x11 xcb-util-cursor xcb-util-wm xcb-util-keysyms fontconfig)
      install_pkgs "$pm" rsync openssh python3 -- rclone "${gui[@]}" ;;
    brew)
      install_pkgs "$pm" rsync python3 -- rclone ;;
  esac
}

pick_python() {
  local c
  for c in python3.13 python3.12 python3.11 python3.10 python3.9 python3; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys, venv; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
      command -v "$c"
      return 0
    fi
  done
  return 1
}

write_desktop_entry() {
  [[ "$(uname -s)" == "Darwin" ]] && return 0
  run mkdir -p -- "$(dirname -- "$DESKTOP_FILE")" "$(dirname -- "$ICON_FILE")"
  run cp -f -- "$SCRIPT_DIR/rsyncdl/resources/icon.svg" "$ICON_FILE"
  if [[ $DRY_RUN -eq 0 ]]; then
    cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=RsyncDownloader
GenericName=rsync downloader
Comment=Download files from a VM over SSH with rsync
Comment[it]=Scarica file da una VM via SSH con rsync
Exec=$BIN_DIR/rsyncdl-gui
Icon=$APP_ID
Terminal=false
Categories=Network;FileTransfer;Utility;
Keywords=rsync;ssh;download;nextcloud;
StartupWMClass=RsyncDownloader
EOF
  fi
  if command -v update-desktop-database >/dev/null 2>&1; then
    run update-desktop-database "$(dirname -- "$DESKTOP_FILE")" || true
  fi
}

main() {
  if [[ $UNINSTALL -eq 1 ]]; then
    uninstall
    return 0
  fi
  [[ -f "$SCRIPT_DIR/pyproject.toml" ]] || { log_error "lancia install.sh dalla cartella del progetto"; exit 1; }
  if [[ $SYSTEM_PKGS -eq 1 ]]; then
    system_packages
  fi
  command -v rsync >/dev/null 2>&1 || log_warn "rsync non trovato nel PATH: il programma non potrà scaricare."
  local py
  py="$(pick_python)" || { log_error "Serve Python 3.9 o successivo con il modulo venv."; exit 2; }
  log_info "Python: $py ($("$py" --version 2>&1))"

  run mkdir -p -- "$APP_DIR" "$BIN_DIR"
  if [[ ! -x "$VENV/bin/python" ]]; then
    run "$py" -m venv "$VENV" || { log_error "venv non creato (Debian/Ubuntu: sudo apt install python3-venv)"; exit 2; }
  fi
  run "$VENV/bin/python" -m pip install --quiet --upgrade pip
  if [[ $CLI_ONLY -eq 0 ]]; then
    if ! run "$VENV/bin/python" -m pip install --quiet --upgrade "${SCRIPT_DIR}[gui]"; then
      log_warn "PySide6 non installabile su questo sistema (architettura o glibc non supportate): installo solo la CLI."
      CLI_ONLY=1
    fi
  fi
  if [[ $CLI_ONLY -eq 1 ]]; then
    run "$VENV/bin/python" -m pip install --quiet --upgrade "$SCRIPT_DIR"
  fi
  run ln -sf -- "$VENV/bin/rsyncdl" "$BIN_DIR/rsyncdl"
  if [[ $CLI_ONLY -eq 0 ]]; then
    run ln -sf -- "$VENV/bin/rsyncdl-gui" "$BIN_DIR/rsyncdl-gui"
    write_desktop_entry
  fi
  if [[ $DRY_RUN -eq 0 ]]; then
    "$VENV/bin/rsyncdl" --selftest || log_warn "selftest con avvisi (vedi sopra)"
  fi
  case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) log_warn "$BIN_DIR non è nel PATH: aggiungi al tuo ~/.bashrc o ~/.zshrc la riga
     export PATH=\"\$HOME/.local/bin:\$PATH\"" ;;
  esac
  log_info "Installato. Comandi: rsyncdl (riga di comando)$([[ $CLI_ONLY -eq 0 ]] && echo ', rsyncdl-gui (interfaccia grafica)')"
}

main
