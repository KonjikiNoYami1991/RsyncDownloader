#Requires -Version 5.1
<#
.SYNOPSIS
    Crea gli eseguibili Windows di RsyncDownloader (GUI senza console + CLI) con PyInstaller.

.DESCRIPTION
    1. crea o riusa l'ambiente virtuale .venv-build nella cartella del progetto;
    2. con -Update mostra i pacchetti obsoleti, li aggiorna e riscrive requirements.lock
       (il lock precedente viene salvato e ripristinato se build o selftest falliscono);
       senza -Update installa esattamente da requirements.lock (build riproducibile);
    3. legge __version__ da rsyncdl\core.py e genera il file di versione dell'exe;
    4. genera l'icona .ico multi-risoluzione;
    5. compila con PyInstaller (--onedir, --noupx: meno falsi positivi antivirus);
    6. lancia gli exe con --selftest e controlla il codice di uscita;
    7. crea lo zip, calcola lo SHA256, scrive il log di build e pulisce build\pyi.

    rsync NON è incluso: su Windows serve cwRsync, MSYS2 o WSL (vedi README).

.PARAMETER Update
    Aggiorna le dipendenze all'ultima versione (con rollback automatico in caso di errore).

.PARAMETER OneFile
    Un unico exe invece di una cartella (avvio più lento, più segnalato dagli antivirus).

.NOTES
    Versione script: 1.0.0 (2026-12-02)
    Codici di uscita: 0 ok, 1 errore di build, 2 dipendenze mancanti, 3 selftest fallito.
    Doppio clic: build.bat
#>
[CmdletBinding()]
param(
    [switch]$Update,
    [switch]$OneFile
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProjectDir = $PSScriptRoot
Set-Location -LiteralPath $ProjectDir
$Venv = Join-Path $ProjectDir '.venv-build'
$Lock = Join-Path $ProjectDir 'requirements.lock'
$LockBackup = $null

function Write-Step([string]$Text) { Write-Host ("[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $Text) -ForegroundColor Cyan }
function Stop-Build([int]$Code, [string]$Text) {
    Write-Host "ERRORE: $Text" -ForegroundColor Red
    if ($LockBackup -and (Test-Path -LiteralPath $LockBackup)) {
        Copy-Item -LiteralPath $LockBackup -Destination $Lock -Force
        Write-Host 'Ripristinato il requirements.lock precedente (rollback).' -ForegroundColor Yellow
    }
    exit $Code
}
function Invoke-Checked([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Comando fallito ($LASTEXITCODE): $Exe $($Arguments -join ' ')" }
}

# --- Python ------------------------------------------------------------------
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
$PyCmd = Find-Python
if (-not $PyCmd) { Stop-Build 2 'Python 3.9+ non trovato. Installa con: winget install -e --id Python.Python.3.13' }

$verMatch = Select-String -LiteralPath (Join-Path $ProjectDir 'rsyncdl\core.py') -Pattern '^__version__ = "(.+)"'
if (-not $verMatch) { Stop-Build 1 'versione non trovata in rsyncdl\core.py' }
$Version = $verMatch.Matches[0].Groups[1].Value
$Arch = if ([Environment]::Is64BitOperatingSystem) { 'x64' } else { 'x86' }
$Name = "RsyncDownloader-$Version-windows-$Arch"
Write-Step "Build $Name"

try {
    if (-not (Test-Path -LiteralPath (Join-Path $Venv 'Scripts\python.exe'))) {
        Write-Step "Creo l'ambiente virtuale $Venv"
        $venvArgs = @($PyCmd | Select-Object -Skip 1) + @('-m', 'venv', $Venv)
        Invoke-Checked $PyCmd[0] $venvArgs
    }
    $VPy = Join-Path $Venv 'Scripts\python.exe'
    Invoke-Checked $VPy @('-m', 'pip', 'install', '--quiet', '--upgrade', 'pip')

    if ($Update) {
        $LockBackup = "$Lock.bak"
        Copy-Item -LiteralPath $Lock -Destination $LockBackup -Force
        Write-Step 'Pacchetti obsoleti:'
        & $VPy -m pip list --outdated
        Invoke-Checked $VPy @('-m', 'pip', 'install', '--quiet', '--upgrade', '-r', 'requirements.txt', '-r', 'requirements-build.txt')
        $frozen = & $VPy -m pip freeze | Where-Object { $_ -match '^(?i)(pyside6-essentials|shiboken6|pyinstaller|pillow)==' }
        $content = @("# Versioni esatte dell'ultima build riuscita (aggiornate da build.ps1 -Update / build.sh --update).") + $frozen
        [IO.File]::WriteAllLines($Lock, [string[]]$content, (New-Object System.Text.UTF8Encoding($false)))
    } else {
        Write-Step 'Installo le dipendenze da requirements.lock (build riproducibile)'
        Invoke-Checked $VPy @('-m', 'pip', 'install', '--quiet', '-r', $Lock)
    }

    # --- icona e file di versione ---------------------------------------------
    $env:QT_QPA_PLATFORM = 'offscreen'
    Invoke-Checked $VPy @('-m', 'rsyncdl.gui', '--export-icons', 'build\icons')
    Remove-Item Env:\QT_QPA_PLATFORM
    $ico = Join-Path $ProjectDir 'build\icons\icon.ico'
    Invoke-Checked $VPy @('-c', "from PIL import Image; Image.open(r'build\icons\icon.png').save(r'$ico', sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])")

    $v = ($Version.Split('.') + @('0', '0', '0', '0'))[0..3] -join ', '
    $verFile = Join-Path $ProjectDir 'build\version_info.txt'
    $verText = @"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($v), prodvers=($v), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable(u'040904B0', [
      StringStruct(u'CompanyName', u'RsyncDownloader'),
      StringStruct(u'FileDescription', u'RsyncDownloader - rsync over SSH downloader'),
      StringStruct(u'FileVersion', u'$Version'),
      StringStruct(u'InternalName', u'RsyncDownloader'),
      StringStruct(u'OriginalFilename', u'RsyncDownloader.exe'),
      StringStruct(u'ProductName', u'RsyncDownloader'),
      StringStruct(u'ProductVersion', u'$Version')])]),
    VarFileInfo([VarStruct(u'Translation', [1033, 1200])])
  ]
)
"@
    [IO.File]::WriteAllText($verFile, $verText, (New-Object System.Text.UTF8Encoding($false)))

    # --- PyInstaller -------------------------------------------------------------
    $dist = Join-Path $ProjectDir "dist\$Name"
    if (Test-Path -LiteralPath $dist) { Remove-Item -LiteralPath $dist -Recurse -Force }
    $mode = if ($OneFile) { '--onefile' } else { '--onedir' }
    $common = @('--noconfirm', '--clean', '--noupx', $mode, '--workpath', 'build\pyi', '--specpath', 'build\pyi',
                '--distpath', $dist, '--icon', $ico, '--version-file', $verFile,
                '--add-data', "$ProjectDir\rsyncdl\resources;rsyncdl\resources", '--exclude-module', 'tkinter')
    Write-Step 'PyInstaller: GUI'
    Invoke-Checked $VPy (@('-m', 'PyInstaller') + $common + @('--noconsole', '--name', 'RsyncDownloader', 'packaging\rsyncdl_gui.py'))
    Write-Step 'PyInstaller: CLI'
    # la CLI non usa Qt: escluderlo evita ~150 MB inutili
    $noQt = @('--exclude-module', 'PySide6', '--exclude-module', 'shiboken6', '--exclude-module', 'rsyncdl.gui',
              '--exclude-module', 'rsyncdl.theme')
    Invoke-Checked $VPy (@('-m', 'PyInstaller') + $common + $noQt + @('--console', '--name', 'rsyncdl', 'packaging\rsyncdl_cli.py'))
} catch {
    Stop-Build 1 $_.Exception.Message
}

# --- selftest -----------------------------------------------------------------
$guiExe = if ($OneFile) { Join-Path $dist 'RsyncDownloader.exe' } else { Join-Path $dist 'RsyncDownloader\RsyncDownloader.exe' }
$cliExe = if ($OneFile) { Join-Path $dist 'rsyncdl.exe' } else { Join-Path $dist 'rsyncdl\rsyncdl.exe' }
Write-Step "Selftest GUI: $guiExe"
$p = Start-Process -FilePath $guiExe -ArgumentList '--selftest' -Wait -PassThru -WindowStyle Hidden
if ($p.ExitCode -ne 0) { Stop-Build 3 "selftest della GUI fallito (codice $($p.ExitCode))" }
Write-Step "Selftest CLI: $cliExe"
& $cliExe --version
if ($LASTEXITCODE -ne 0) { Stop-Build 3 'selftest della CLI fallito' }

# --- pacchetto ----------------------------------------------------------------
Copy-Item -LiteralPath (Join-Path $ProjectDir 'README.md') -Destination $dist -ErrorAction SilentlyContinue
$zip = Join-Path $ProjectDir "dist\$Name.zip"
if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
Compress-Archive -Path (Join-Path $dist '*') -DestinationPath $zip
$hash = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash
"$hash  $Name.zip" | Set-Content -LiteralPath "$zip.sha256" -Encoding ASCII
$log = @("build: $Name", "data: $(Get-Date -Format o)", "sha256: $hash") + (& $VPy -m pip freeze)
$log | Set-Content -LiteralPath (Join-Path $ProjectDir "dist\$Name.build.log") -Encoding UTF8
Remove-Item -LiteralPath (Join-Path $ProjectDir 'build\pyi') -Recurse -Force -ErrorAction SilentlyContinue
if ($LockBackup) { Remove-Item -LiteralPath $LockBackup -Force -ErrorAction SilentlyContinue }
Write-Host "Fatto: $zip" -ForegroundColor Green
Write-Host "SHA256: $hash"
exit 0
