#Requires -Version 5.1
<#
.SYNOPSIS
    Installa RsyncDownloader per l'utente corrente su Windows (senza compilare l'exe).

.DESCRIPTION
    1. verifica Python 3.9+ (py launcher o python nel PATH);
    2. crea un ambiente virtuale in %LOCALAPPDATA%\RsyncDownloader\venv e ci installa il programma
       con l'interfaccia grafica (PySide6);
    3. crea il collegamento nel menu Start con l'icona;
    4. controlla che ci sia un rsync utilizzabile (cwRsync, MSYS2 o WSL) e, se manca, spiega come
       installarlo. Non installa nulla di sistema e non chiede privilegi di amministratore.
    Idempotente: rilanciarlo aggiorna l'installazione.

.PARAMETER Uninstall
    Rimuove ambiente virtuale e collegamento (la configurazione resta).

.NOTES
    Versione script: 1.0.0 (2026-12-02)
    Codici di uscita: 0 ok, 1 errore, 2 Python mancante.
    Uso: powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 [-Uninstall]
#>
[CmdletBinding()]
param([switch]$Uninstall)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$AppDir = Join-Path $env:LOCALAPPDATA 'RsyncDownloader'
$Venv = Join-Path $AppDir 'venv'
$Shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'RsyncDownloader.lnk'

function Write-Ok([string]$t) { Write-Host "[OK] $t" -ForegroundColor Green }
function Write-Warn([string]$t) { Write-Host "[!!] $t" -ForegroundColor Yellow }

if ($Uninstall) {
    if (Test-Path -LiteralPath $Venv) { Remove-Item -LiteralPath $Venv -Recurse -Force }
    if (Test-Path -LiteralPath $Shortcut) { Remove-Item -LiteralPath $Shortcut -Force }
    Write-Ok "Rimosso. La configurazione resta in $AppDir (config.json, log): cancellala a mano se non serve."
    exit 0
}

# --- Python ---------------------------------------------------------------------
function Find-Python {
    # Cerca Python >= 3.9. EAP locale 'Continue': in Windows PowerShell 5.1 lo stderr di un
    # eseguibile nativo con EAP 'Stop' diventerebbe un errore bloccante.
    $ErrorActionPreference = 'Continue'
    foreach ($candidate in @(@('py', '-3'), @('python'))) {
        if (-not (Get-Command $candidate[0] -ErrorAction SilentlyContinue)) { continue }
        $probe = @($candidate | Select-Object -Skip 1) + @('-c', 'import sys; sys.exit(sys.version_info < (3, 9))')
        try { & $candidate[0] @probe 2>$null | Out-Null } catch { continue }
        if ($LASTEXITCODE -eq 0) { return ,$candidate }
    }
    return $null
}
$Py = Find-Python
if (-not $Py) {
    Write-Host 'Python 3.9 o successivo non trovato. Installalo, ad esempio con:' -ForegroundColor Red
    Write-Host '  winget install -e --id Python.Python.3.13'
    exit 2
}

try {
    New-Item -ItemType Directory -Force -Path $AppDir | Out-Null
    if (-not (Test-Path -LiteralPath (Join-Path $Venv 'Scripts\python.exe'))) {
        $venvArgs = @($Py | Select-Object -Skip 1) + @('-m', 'venv', $Venv)
        & $Py[0] @venvArgs
        if ($LASTEXITCODE -ne 0) { throw 'creazione del venv non riuscita' }
    }
    $VPy = Join-Path $Venv 'Scripts\python.exe'
    & $VPy -m pip install --quiet --upgrade pip
    & $VPy -m pip install --quiet --upgrade "$PSScriptRoot[gui]"
    if ($LASTEXITCODE -ne 0) { throw 'installazione con pip non riuscita' }

    # icona e collegamento nel menu Start
    $env:QT_QPA_PLATFORM = 'offscreen'
    & $VPy -m rsyncdl.gui --export-icons (Join-Path $AppDir 'icons') | Out-Null
    Remove-Item Env:\QT_QPA_PLATFORM
    $target = Join-Path $Venv 'Scripts\rsyncdl-gui.exe'
    $shell = New-Object -ComObject WScript.Shell
    $lnk = $shell.CreateShortcut($Shortcut)
    $lnk.TargetPath = $target
    $lnk.WorkingDirectory = $env:USERPROFILE
    $lnk.IconLocation = (Join-Path $AppDir 'icons\icon.ico')
    $lnk.Description = 'RsyncDownloader'
    $lnk.Save()
    Write-Ok "Installato. Menu Start: RsyncDownloader   Riga di comando: $(Join-Path $Venv 'Scripts\rsyncdl.exe')"
} catch {
    Write-Host "ERRORE: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}

# --- rsync ----------------------------------------------------------------------
& (Join-Path $Venv 'Scripts\rsyncdl.exe') backends
if ($LASTEXITCODE -ne 0) {
    Write-Warn 'Nessun rsync utilizzabile: il programma si apre ma non può scaricare finché non ne installi uno.'
    if (Get-Command choco -ErrorAction SilentlyContinue) {
        Write-Host '  Con Chocolatey (da amministratore): choco install rsync'
    }
}
if (-not (Get-Command rclone -ErrorAction SilentlyContinue)) {
    Write-Warn 'rclone non trovato: serve solo per destinazioni SFTP, FTP, WebDAV, S3 o SMB non montate.'
    Write-Host '  Installa con: winget install Rclone.Rclone'
}
exit 0
