#!/usr/bin/env bash
# =============================================================================
# notarize_macos.sh - notarizza e "pinza" (staple) il .dmg firmato da build.sh
#
# Uso:      packaging/notarize_macos.sh dist/RsyncDownloader-<ver>-darwin-<arch>.dmg
# Richiede: Xcode Command Line Tools (xcrun notarytool, xcrun stapler) e una chiave API di
#           App Store Connect (consigliata da Apple per l'automazione: nessuna password sulla
#           riga di comando):
#             MACOS_NOTARY_KEY       percorso del file AuthKey_XXXXXX.p8
#             MACOS_NOTARY_KEY_ID    ID della chiave (10 caratteri)
#             MACOS_NOTARY_ISSUER    Issuer ID (UUID) del team
# Effetto:  invia il .dmg ad Apple e attende l'esito; poi allega il ticket al .dmg e, se
#           possibile, all'app nella cartella di build e rigenera .tar.gz e file .sha256.
# Codici:   0 ok, 1 notarizzazione rifiutata o errore, 2 strumenti o credenziali mancanti
# =============================================================================
set -Eeuo pipefail
IFS=$'\n\t'

log() { printf '[%s] %s\n' "$(date '+%H:%M:%S')" "$*" >&2; }
die() { log "ERRORE: $2"; exit "$1"; }

DMG="${1:-}"
[[ -f "$DMG" ]] || die 2 "file .dmg non trovato: ${DMG:-(nessuno)}"
command -v xcrun >/dev/null || die 2 "xcrun non trovato (serve macOS con Xcode Command Line Tools)"
for var in MACOS_NOTARY_KEY MACOS_NOTARY_KEY_ID MACOS_NOTARY_ISSUER; do
  [[ -n "${!var:-}" ]] || die 2 "variabile $var mancante"
done
[[ -f "$MACOS_NOTARY_KEY" ]] || die 2 "chiave API non trovata: $MACOS_NOTARY_KEY"
codesign --verify --strict "$DMG" || die 1 "il .dmg non è firmato (build.sh con MACOS_SIGN_IDENTITY)"

DIST="$(cd -- "$(dirname -- "$DMG")" && pwd)"
NAME="$(basename -- "$DMG" .dmg)"

log "Invio ad Apple: $NAME.dmg (di solito pochi minuti)"
out="$(mktemp)"
trap 'rm -f "$out"' EXIT
# l'esito si legge dal JSON: notarytool può uscire con 0 anche se Apple rifiuta il pacchetto
xcrun notarytool submit "$DMG" --key "$MACOS_NOTARY_KEY" --key-id "$MACOS_NOTARY_KEY_ID" \
  --issuer "$MACOS_NOTARY_ISSUER" --wait --timeout 45m --output-format json > "$out" || true
cat "$out" >&2
field() { python3 -c 'import json,sys
try: print(json.load(open(sys.argv[1])).get(sys.argv[2], ""))
except ValueError: print("")' "$out" "$1"; }
status="$(field status)"
if [[ "$status" != "Accepted" ]]; then
  sub_id="$(field id)"
  if [[ -n "$sub_id" ]]; then
    xcrun notarytool log "$sub_id" --key "$MACOS_NOTARY_KEY" --key-id "$MACOS_NOTARY_KEY_ID" \
      --issuer "$MACOS_NOTARY_ISSUER" >&2 || true
  fi
  die 1 "notarizzazione: ${status:-invio non riuscito}"
fi

log "Allego il ticket al .dmg"
xcrun stapler staple "$DMG"
xcrun stapler validate "$DMG"
(cd "$DIST" && shasum -a 256 "$NAME.dmg" > "$NAME.dmg.sha256")

# Apple registra i ticket anche per il codice contenuto nel .dmg: se l'app è ancora nella cartella
# di build, le si allega il ticket e si rigenera il .tar.gz (così funziona anche offline).
APP="$DIST/$NAME/RsyncDownloader.app"
if [[ -d "$APP" ]] && xcrun stapler staple "$APP"; then
  log "Ticket allegato anche all'app: rigenero $NAME.tar.gz"
  tar -C "$DIST" -czf "$DIST/$NAME.tar.gz" "$NAME"
  (cd "$DIST" && shasum -a 256 "$NAME.tar.gz" > "$NAME.tar.gz.sha256")
else
  log "App senza ticket allegato: Gatekeeper la verificherà online al primo avvio"
fi
log "Fatto: $NAME.dmg notarizzato"
