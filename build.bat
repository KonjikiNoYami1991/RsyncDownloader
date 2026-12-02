@echo off
REM Doppio clic: crea gli eseguibili Windows con build.ps1 (aggiungi -Update per aggiornare le dipendenze)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0build.ps1" %*
pause
