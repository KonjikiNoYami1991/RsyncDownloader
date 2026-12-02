#!/usr/bin/env bash
# check.sh - controlli prima di ogni consegna: sintassi e ShellCheck degli script, ruff e test Python.
# Uso: ./check.sh        (usa .venv se presente, altrimenti python3 del sistema)
# Codici: 0 tutto ok, 1 almeno un controllo fallito
set -Euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")" || exit 1
PY=python3
[[ -x .venv/bin/python ]] && PY=.venv/bin/python
rc=0
step() { printf '\n== %s\n' "$*"; }
step "bash -n"
for f in build.sh install.sh check.sh tests/fakessh.sh; do bash -n "$f" || rc=1; done
step "shellcheck"
if command -v shellcheck >/dev/null 2>&1; then
  shellcheck -x -S style build.sh install.sh check.sh tests/fakessh.sh || rc=1
else
  echo "shellcheck non installato: saltato"
fi
step "ruff"
"$PY" -m ruff check rsyncdl tests || rc=1
step "pytest"
QT_QPA_PLATFORM=offscreen "$PY" -m pytest -q || rc=1
step "esito"
[[ $rc -eq 0 ]] && echo "tutto ok" || echo "ci sono errori"
exit "$rc"
