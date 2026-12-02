#!/bin/sh
# Finto ssh per i test: ignora host e opzioni, esegue il comando remoto in locale
# con sh -c, esattamente come farebbe sshd con la shell dell'utente.
while [ $# -gt 0 ]; do
  case "$1" in
    -o|-p|-i|-c|-l|-F|-J|-O|-R|-L|-D|-b|-E|-W) shift 2 ;;
    --) shift; break ;;
    -*) shift ;;
    *) break ;;
  esac
done
[ $# -gt 0 ] && shift   # host
[ -n "$FAKESSH_FAIL_FILE" ] && [ -f "$FAKESSH_FAIL_FILE" ] && { rm -f "$FAKESSH_FAIL_FILE"; echo "ssh: connect to host x port 22: Connection refused" >&2; exit 255; }
[ $# -eq 0 ] && exit 0
exec sh -c "$*"
