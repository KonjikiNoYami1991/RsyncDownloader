# RsyncDownloader

[🇮🇹 Italiano](README.md) · 🇬🇧 English

**A dual-pane browser and downloader built on rsync over SSH.** It is made for recovering large amounts of data (tens or hundreds of GB) from a remote machine that only has SSH: no FTP, no SFTP required. The main use case is a **VM running Nextcloud**, but it works with any Linux/Unix server you can reach over SSH.

The interface feels like the MobaXterm SSH browser and FileZilla: **the VM on the left, your computer on the right**. Drag from left to right (or press Ctrl+D) and rsync does the rest: automatic resume, retries and checksum verification.

![Main window, light theme](docs/screenshot-en-light.png)

| Dark (Italian UI) | Medium | High contrast |
|---|---|---|
| ![Dark](docs/screenshot-it-dark.png) | ![Medium](docs/screenshot-it-medium.png) | ![High contrast](docs/screenshot-en-contrast.png) |

---

## Contents

- [Features](#features)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Installation](#installation)
- [Preparing the VM](#preparing-the-vm)
- [Using the GUI](#using-the-gui)
- [Command line](#command-line)
- [Destinations: straight to where they belong](#destinations-straight-to-where-they-belong)
- [Recovering Nextcloud data](#recovering-nextcloud-data)
- [Speed tips for 50 GB and more](#speed-tips-for-50-gb-and-more)
- [Accessibility](#accessibility)
- [Language and themes](#language-and-themes)
- [Building executables](#building-executables)
- [Code signing](#code-signing)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Sources](#sources)

## Features

- **Dual pane**: remote on the left, local on the right. Download by drag and drop, with the «Download ▶» button or with Ctrl+D.
- **Only rsync and SSH**: remote browsing uses `rsync --list-only`, so the server only needs `sshd` and `rsync`. It also works when files can only be read through `sudo`.
- **Automatic resume**: interrupted files are kept in `.rsync-partial` and the download continues from there. This covers pause, network drops, VM reboots and closing the app, and also large files going to FTP/FTPS, SFTP, WebDAV and S3.
- **Smart retries**: network errors, timeouts and dropped SSH sessions are retried automatically with growing waits (10 s, 20 s, 40 s… up to 5 minutes).
- **Checksum verification** at the end. It is a second, read-only pass that reports files that differ or are missing.
- **Parallel transfers**: a large folder is split into subfolders, each with its own rsync. This uses more CPU cores for SSH encryption and more TCP streams.
- **The full power of rsync**:
  - bandwidth limit and negotiated zstd/lz4 compression;
  - choice of SSH cipher and whole-file copy for LANs;
  - `--append-verify` for huge files, and pre-allocation;
  - custom exclusions and dry run (`--dry-run`).
- **Nextcloud tools**:
  - finds the data directory by reading `config.php` and lists the users;
  - warns if **server-side encryption** is enabled;
  - a preset that skips previews, caches and incomplete uploads;
  - maintenance mode through `occ`, optionally automatic while the queue runs.
- **Site manager** like FileZilla's. Profiles are saved; passwords never are.
- **Queue** with progress, speed, time left, current file, pause/resume/cancel and a full rsync log for each item.
- **Free-space check** before downloading.
- **Remote destinations with no double hop**: download from the VM straight to another SSH server, an SMB/NFS share, SFTP, FTP/FTPS, WebDAV (Nextcloud, ownCloud…), S3 or any rclone remote. Data is never saved locally and then copied again.
- **Never deletes anything**, locally or on the server: `--delete` is never used.
- **Cross-platform**:
  - Linux (any distro);
  - macOS (with Homebrew rsync 3.x);
  - Windows (cwRsync, MSYS2 or WSL, with automatic path conversion).
- **Accessible, in English and Italian**, with Light, Medium, Dark and High-contrast themes.
- A complete **command line** for servers, NAS boxes and headless containers.

## How it works

```mermaid
flowchart LR
    GUI["PySide6 GUI / CLI"] --> Core["Engine (standard library only)"]
    Core -->|"rsync --list-only"| SSH["ssh"]
    Core -->|"rsync -rlt --partial-dir ..."| SSH
    SSH --> VM["VM: sshd + rsync (optionally via sudo)"]
```

| Operation | Command used under the hood |
|---|---|
| List a folder | `rsync --list-only user@vm:/path/` |
| Compute the size | `rsync -r --list-only` with the active exclusions |
| Download | `rsync -rlt --partial-dir=.rsync-partial --info=progress2 --timeout=300 …` |
| Verify | `rsync -rlt --dry-run --checksum --itemize-changes …` |
| Read Nextcloud's `config.php` | a small `rsync` of the file into a temporary folder |
| Nextcloud maintenance | `ssh vm '<occ command> maintenance:mode --on/--off'` |

The SSH options are tuned for long transfers:
- `ServerAliveInterval`, to notice a dead connection quickly;
- `BatchMode`, so it never hangs waiting for a password;
- `StrictHostKeyChecking=accept-new`: on first connection the host key is accepted and saved, and any later change is reported.

## Requirements

| Where | What is needed |
|---|---|
| **Local computer** | Python ≥ 3.9 (unless you use the executable), **rsync ≥ 3.1**, OpenSSH client |
| **Linux** | rsync and openssh from the package manager; for the GUI, the Qt system libraries (`install.sh` installs them) |
| **macOS** | `brew install rsync` (the system `openrsync` of macOS 15.4+ is not suitable: it is detected and skipped) |
| **Windows** | one of **cwRsync** (recommended), **MSYS2** (`pacman -S rsync openssh`) or **WSL** with `rsync` and `openssh-client` |
| **Remote VM** | `sshd`, `rsync` installed, and a user who can read the files (directly or through `sudo`) |

The GUI uses **PySide6** (Qt 6, LGPL licence). The engine and the CLI use only Python's standard library. SFTP, FTP, WebDAV, S3 and unmounted SMB destinations also need [rclone](https://rclone.org); an SSH destination server needs rsync and ssh on that server.

## Installation

### Linux (any distro) and macOS

```bash
git clone https://github.com/KonjikiNoYami1991/RsyncDownloader.git
```

```bash
cd RsyncDownloader
```

```bash
./install.sh
```

`install.sh`:
1. installs rsync, ssh, Python and the Qt libraries. It recognises apt, dnf, yum, zypper, pacman, apk, xbps and brew;
2. creates a virtual environment in `~/.local/share/rsyncdl/venv`;
3. creates the `rsyncdl` and `rsyncdl-gui` commands in `~/.local/bin` and an application-menu entry.

You can run it again to update. Useful options:

| Option | Effect |
|---|---|
| `--cli-only` | command line only (NAS, LXC, servers, Alpine) |
| `--no-system-packages` | leaves system packages alone |
| `--dry-run` | shows what it would do |
| `--uninstall` | removes everything except the configuration |

> On **Alpine** (musl) PySide6 is not available: the script automatically installs only the CLI.

### Windows

1. Install **rsync**, choosing one of these:
   - [cwRsync](https://www.itefix.net/cwrsync), recommended because it includes `ssh.exe` (also `choco install rsync`);
   - MSYS2: `pacman -S rsync openssh`;
   - WSL: `wsl --install`, then inside the distro `sudo apt install rsync openssh-client`.
2. Install Python 3.9+ (e.g. `winget install -e --id Python.Python.3.13`).
3. In the project folder:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1
```

You will find **RsyncDownloader** in the Start menu. The app looks for cwRsync, MSYS2 and WSL on its own; you can force a choice under *Tools → Local rsync…*.

> With cwRsync and WSL the private key must have strict permissions. If ssh rejects it («UNPROTECTED PRIVATE KEY»), copy it into that environment's home: `~/.ssh` inside WSL, or the profile's `.ssh` folder for cwRsync.

### Prebuilt versions (Releases)

The [Releases](https://github.com/KonjikiNoYami1991/RsyncDownloader/releases) page has ready-to-run executables:
- Windows x64: `.zip`;
- macOS Apple Silicon and Intel: `.dmg` or `.tar.gz`;
- Linux x86_64 and ARM64: `.tar.gz`.

Each comes with its SHA256 checksum. rsync must be installed separately, as above.

Every archive also has a **provenance attestation** signed with Sigstore. It proves the file was built from this repository by GitHub Actions and has not been modified. To check it you need the [GitHub CLI](https://cli.github.com/):

```bash
gh attestation verify RsyncDownloader-1.5.0-windows-x64.zip -R KonjikiNoYami1991/RsyncDownloader
```

Each release's notes say whether the macOS and Windows executables are signed (see [Code signing](#code-signing)). If they are not:
- on **macOS**, if you see «damaged», run `xattr -dr com.apple.quarantine /Applications/RsyncDownloader.app`;
- on **Windows**, SmartScreen asks for confirmation: «More info» → «Run anyway».

Releases are made by GitHub Actions (`.github/workflows/release.yml`). On every push it runs the tests on Linux and macOS and builds and checks the executables on all five platforms. When a `vX.Y.Z` tag equal to `__version__` is pushed, it creates the release with notes taken from the changelog.

### Building the executables yourself

`build.sh` (Linux/macOS) or `build.bat`/`build.ps1` (Windows) produce a folder with `RsyncDownloader` (GUI) and `rsyncdl` (CLI), plus an archive and its SHA256. See [Building executables](#building-executables).

## Preparing the VM

1. **SSH key** (recommended over a password):

   ```bash
   ssh-keygen -t ed25519
   ```

   ```bash
   ssh-copy-id user@vm-ip
   ```

2. **rsync on the VM**: `sudo apt install rsync` (or dnf, zypper, apk…).

3. **Read permissions.** Nextcloud data belongs to `www-data`. The options, safest first:

   - **Read-only ACL** (recommended: no sudo, no write permission):

     ```bash
     sudo setfacl -R -m u:user:rX /path/to/data
     ```

   - **Passwordless sudo for rsync only**: in that case tick *Use sudo*. Create the rule with `sudo visudo -f /etc/sudoers.d/rsyncdl`:

     ```text
     user ALL=(root) NOPASSWD: /usr/bin/rsync
     ```

     ⚠️ rsync running as root can read **and write** any file: this is a powerful rule. Remove it once the recovery is done, with `sudo rm /etc/sudoers.d/rsyncdl`.

## Using the GUI

1. **Connect**: enter host, user and (if needed) key in the top bar, tick *Use sudo* if required and press **Connect**. *File → Site manager* (Ctrl+S) saves profiles like FileZilla.
2. **Browse the VM on the left**: Enter or double-click to open, Backspace to go up, Ctrl+L to type a path.
3. **Pick the local destination on the right**: the badge shows the free space.
4. **Download**: drag from left to right, or select and press **Download ▶** or Ctrl+D. The right-click menu also has *Download to…*, *Compute size* and *Copy path*.
5. **Queue**: progress, speed, time left and current file. Pause, Resume (also to retry failed items), Cancel and Open log. A checksum verification runs at the end.

### Keyboard shortcuts

| Key | Action |
|---|---|
| Ctrl+D | download the selection into the open local folder |
| Alt+1 / Alt+2 / Alt+3 | go to the remote pane / local pane / queue |
| Enter | open a folder (or download the file) |
| Backspace | parent folder |
| F5 | refresh the remote pane |
| Ctrl+L | type a remote path |
| Shift+F10 | context menu |
| Ctrl+S | site manager |
| Alt+underlined letter | jump to that field |
| F1 | quick guide |

### rsync options («rsync options» tab)

| Option | When to use it |
|---|---|
| Simultaneous transfers + Split folders | fast LAN and multi-core CPU: 3-4 rsync processes in parallel |
| Bandwidth limit | avoid saturating the network or disk of a production VM |
| Compression | only on slow Internet/VPN links; photos and videos do not compress |
| Copy without delta | gigabit or faster LAN |
| Resume by appending | huge files (disk images, videos) |
| Full scan | accurate percentage (slower start with millions of files) |
| Verify with checksum when done | on by default: it is what guarantees the data is intact |
| Dry run | see what would be copied without writing anything |

## Command line

```bash
rsyncdl ls admin@10.0.0.5:/var/www/nextcloud/data --sudo
```

```bash
rsyncdl nc-info admin@10.0.0.5 --sudo
```

```bash
rsyncdl get admin@10.0.0.5:/var/www/nextcloud/data/alice ~/recovery --sudo --nc-auto --jobs 4 --split
```

```bash
rsyncdl get --profile vm-nextcloud /mnt/ncdata ~/recovery --maintenance --occ "sudo -n -u www-data php /var/www/nextcloud/occ"
```

`rsyncdl --help` and `rsyncdl get --help` list every option. Messages follow the system language; force it with `--lang it|en`.

Exit codes:

| Code | Meaning |
|---|---|
| 0 | all good |
| 1 | error |
| 4 | some transfers failed |
| 5 | the verification found differences |
| 130 | interrupted (Ctrl+C): run the same command again to resume |

For long transfers over SSH on a server, run the CLI inside `tmux` or `screen`.

## Destinations: straight to where they belong

In the right-hand pane choose the **destination type**. «Local folder» shows the file browser; the other types show a form with only the fields they need. You can also type a **quick address** (e.g. `smb://nas/share/folder`) and press Enter: the fields fill in by themselves. Destinations can be saved, passwords excluded, and **«Test destination»** checks that they are reachable and writable and tells you which method will be used.

In no case are files written to the local computer's disk and then copied again.

![Destination form: WebDAV](docs/screenshot-en-dark-destination.png)

| Destination | How the copy is done | Where the data travels |
|---|---|---|
| Local folder | rsync | VM → this computer |
| **Mounted** SMB or NFS share (or `\\server\share` on Windows) | rsync to the share, with options suited to the file system | VM → this computer → share, streamed |
| SSH server with rsync | rsync run **on the destination**, which pulls from the VM | **direct**: VM → destination · **bridge**: VM → tunnel through the computer → destination |
| SFTP, FTP/FTPS, WebDAV, S3, unmounted SMB, rclone remote | [rclone](https://rclone.org) reads the VM over SFTP and writes to the destination | VM → this computer → destination, streamed |

### SSH server: direct copy or bridge

rsync [does not copy directly between two remote hosts](https://manpages.debian.org/trixie/rsync/rsync.1.en.html), so the app runs it on the destination server:

- **direct**: the destination connects to the VM by itself and the data never passes through your computer. This is the fastest. The destination must be able to reach the VM over the network.
- **bridge**: if the destination cannot see the VM, a reverse SSH tunnel (`ssh -R`) carries the connection through your computer, which only relays it.
- **automatic** (default): tries direct and falls back to bridge.

To log into the VM the destination uses your **forwarded SSH agent** (`ssh -A`): load your key first with `ssh-add`. Alternatively, set a key stored **on the destination**.

> ⚠️ With agent forwarding, root on the destination can use your key while the connection is open (the key is not copied). Use it only towards trusted servers, or use a dedicated key on the destination.

Resume works as it does locally: partial files stay on the destination in `.rsync-partial`. The checksum verification also runs on the destination.

### Mounted shares and special file systems

When the destination is an SMB (CIFS) share or a FAT/exFAT/NTFS disk, the app detects it and adapts rsync:
- `--modify-window=1`: timestamps are coarse (2 s on FAT); without a tolerance everything would be copied again;
- symbolic links are skipped, because these file systems do not support them;
- Unix permissions are ignored;
- on FAT32, files of 4 GiB or more are skipped, because they cannot exist there.

NFS shares must be mounted first, because mounting needs administrator rights. The app finds the mount point by itself, even when the share was opened from the file manager (gvfs on Linux).

### With rclone

For SFTP-only servers, FTP/FTPS, WebDAV, S3 and unmounted SMB you need **rclone** installed on the local computer:
- Linux: from the package manager;
- macOS: `brew install rclone`;
- Windows: `winget install Rclone.Rclone`.

How it works:
- rclone reads the VM over SFTP with the profile's credentials. With *Use sudo* it starts `sudo -n sftp-server` on the VM.
- Passwords reach rclone through environment variables, obscured with `rclone obscure -`: they never appear on the command line.
- For services with special authentication (Google Drive, OneDrive…) configure a remote with `rclone config` and choose «Configured rclone remote».
- Verification uses `rclone check`: it compares hashes when source and destination share one, otherwise sizes. «Decide what to copy by checksum» makes it re-read the contents.

#### Resuming large files with rclone

On its own, rclone does not resume interrupted files: if a transfer fails it deletes the partial file and starts from zero next time. That is why large files (default threshold 64 MiB, adjustable in *rsync options*) do not go through rclone but through a resume engine that uses each protocol's native commands. The VM is read from the right point with `rclone cat --offset`, always streamed. Small files stay with rclone, which is more efficient for them.

| Destination | Resume | How |
|---|---|---|
| FTP / FTPS | from the exact byte | `SIZE` of the partial, then `APPE` (append); at the end `RNFR/RNTO` and `MFMT` for the date |
| SFTP with a shell (most SSH servers) | from the exact byte | `cat >> file.rsyncdl-partial` over SSH, then `mv` and `touch` |
| Nextcloud WebDAV | from the last complete chunk | [chunked upload v2](https://github.com/nextcloud/documentation/blob/master/developer_manual/client_apis/WebDAV/chunking.rst): chunks already sent stay on the server for 24 hours and the server assembles them |
| S3 and compatible (AWS, MinIO, Ceph, Wasabi, Cloudflare R2…) | from the last complete part | multipart upload: parts already uploaded stay on the server, the app lists them and continues from the first missing one |
| Generic WebDAV supporting [TUS](https://tus.io), [SabreDAV PATCH](https://sabre.io/dav/http-patch/) or `PUT` with `Content-Range` (e.g. Apache mod_dav) | from the last confirmed segment | the method is chosen by asking the server; `Content-Range` is used only if a test on a temporary file proves the server really appends |
| WebDAV with none of these methods (e.g. nginx), unmounted SMB, SFTP without a shell | whole file | the protocol cannot append: the file starts over |

- The file in progress is called `<name>.rsyncdl-partial` and only gets its real name once complete, so nobody sees truncated files under the final name.
- If the source changes size in the meantime, the partial file is discarded.
- **Generic WebDAV**: data is sent in 16 MiB segments and every segment confirmed by the server is kept. With TUS the upload address is remembered between runs. Tested on Apache 2.4 (mod_dav) and on nginx, which is correctly detected as «no resume».
- **S3**:
  - parts of at least 5 MiB (the S3 minimum), at most 1000 per file, so an interruption loses at most one part;
  - you need the key pair, in the form or in `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY`; with IAM-role credentials resume is not available;
  - when **paused**, parts stay on the server and use (billed) space; when **cancelled**, the upload is aborted and its parts deleted;
  - as a safety net, add an `AbortIncompleteMultipartUpload` lifecycle rule to the bucket.
- «Test destination» tells you whether resume is available.
- On the command line: `--resume-threshold MiB` changes the threshold, `--no-resume-large` turns it off.

### From the command line

```bash
rsyncdl get admin@vm:/srv/data backup@server2:/srv/backup --sudo --dest-mode auto
```

```bash
rsyncdl get admin@vm:/srv/data "smb://DOMAIN;user@nas/share/backup" --sudo --dest-password-env SMB_PASS
```

```bash
rsyncdl get admin@vm:/srv/data webdavs://cloud.example.com/remote.php/dav/files/user/backup --webdav-vendor nextcloud --dest-password-env DAV_PASS
```

```bash
rsyncdl get admin@vm:/srv/data s3://bucket/backup --s3-provider Other --s3-endpoint https://s3.example.com
```

Other accepted addresses:
- `sftp://user@host/dir`;
- `ftp://`, `ftpes://` (explicit FTPS), `ftps://` (implicit);
- `nfs://host/export/dir` (if mounted);
- `rclone:remote-name:path`.

S3 keys are read from `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`.

## Recovering Nextcloud data

1. Connect with *Use sudo* (or the read-only ACL), open the **Nextcloud** tab and press **Detect**. The app:
   - reads `config.php` in the most common locations and takes `datadirectory` from it;
   - lists the users (the folders containing `files/`) and the Group folders;
   - **warns if server-side encryption is enabled**. In that case the files on disk are encrypted and must first be decrypted with `occ encryption:decrypt-all`, or downloaded with the Nextcloud client.
2. Choose what to include:
   - previous versions (`files_versions`);
   - trash bin (`files_trashbin`);
   - Group folders.

   The preset always excludes `appdata_*` (previews: regenerable and often huge), `<user>/cache`, `<user>/uploads` and `*.ocTransferId*.part` files.
3. For a **consistent copy**, set the `occ` command and tick *Turn it on when the queue starts and off at the end*. Users will be locked out during the copy. Example commands:
   - classic install: `sudo -n -u www-data php /var/www/nextcloud/occ`
   - Docker: `docker exec -u www-data nextcloud php occ`
   - Snap: `sudo -n nextcloud.occ`
4. Press **Download ticked users**: the data lands in `<local folder>/nextcloud-<host>/<user>/files/…` as plain files.

> Files on **external storage** (SMB, S3…) are not in the data directory: fetch them from their source. If you later upload the files back into a Nextcloud, run `occ files:scan --all` after copying.

## Speed tips for 50 GB and more

- **Gigabit or faster LAN**:
  - cipher `aes128-gcm@openssh.com` in the site (CPU with AES-NI);
  - «Copy without delta»;
  - 3-4 simultaneous transfers with «Split folders».

  A single SSH stream uses one core for encryption, and that is often the bottleneck rather than the network.
- **Internet or VPN**: enable compression (rsync negotiates zstd or lz4) and, if the VM is in production, a bandwidth limit.
- **Many small files** (photos, documents): splitting in parallel pays off. **A few huge files**: one rsync with «Resume by appending» is better.
- The **checksum verification** re-reads all data on both sides. On 50 GB it takes time, but it is what guarantees the copy is intact.

## Accessibility

Designed following WCAG 2.1/2.2 level AA.

- **Contrast**: text is at least 4.5:1 in every theme, and at least 7:1 in the **High contrast** theme. An automated test checks this (`tests/test_theme.py`).
- **Keyboard**:
  - everything is reachable without a mouse, with a logical tab order;
  - labels have Alt+letter shortcuts;
  - drag and drop always has a keyboard alternative (Ctrl+D, «Download» button).
- **Visible focus**: a 2 px border in a dedicated colour on every control.
- **Screen readers**:
  - accessible name and description on every control, icon-only buttons included;
  - accessible text for rows and percentages;
  - announcements when an operation ends (Qt ≥ 6.8).
- **Not colour alone**: results always have text and a symbol (✔ ⚠ ✖).
- **Text size**: the system size is respected; titles and UI scale with the OS zoom.
- **Large targets**: buttons are at least 32 px tall.
- **Animations** are short and can be turned off (*View → Animations*).

## Language and themes

- **Language**: English or Italian, picked automatically from the system language. Change it under *View → Lingua / Language* (the app offers to restart). The CLI has `--lang`; for both, the `RSYNCDL_LANG=it|en` variable also works.
- **Themes**: Follow the system, Light, Medium (a restful mid grey), Dark, High contrast. Switch them on the fly under *View → Theme*.

## Building executables

| System | Command | Result |
|---|---|---|
| Linux / macOS | `./build.sh` | `dist/RsyncDownloader-<ver>-<os>-<arch>/` + `.tar.gz` + `.sha256` |
| Windows | `build.bat` (double-click) or `build.ps1` | `dist\RsyncDownloader-<ver>-windows-x64\` + `.zip` + `.sha256` |

- With no options it installs the exact versions in `requirements.lock`, so the build is reproducible.
- `--update` / `-Update` updates the dependencies. If the build or the selftest fails, the previous lock file is restored.
- Each executable is tested with `--selftest` before the archive is created.
- The build uses PyInstaller in `--onedir` mode without UPX, so antivirus tools flag it less often. Code signing is the real fix: see [Code signing](#code-signing).
- rsync is **not** bundled: the system one is used.

## Code signing

The release workflow signs the executables **only if it finds the repository secrets** (Settings → Secrets and variables → Actions). Without them those steps are skipped and the build stays the same, unsigned. Signing happens only for releases (a `vX.Y.Z` tag, or a manual run with the «tag» field).

| What | Always on? | What you need |
|---|---|---|
| Sigstore provenance attestation (all archives) | yes | nothing: free for public repositories |
| macOS: Developer ID signature + hardened runtime | with secrets | Apple Developer Program membership (USD 99/year) |
| macOS: Apple notarization of the `.dmg` | with secrets | an App Store Connect API key |
| Windows: Authenticode signature | with secrets | a code signing certificate (cloud service or token) |

**macOS** — secrets:

| Secret | Content |
|---|---|
| `MACOS_CERT_P12_BASE64` | the «Developer ID Application» certificate exported as `.p12`, base64-encoded (`base64 -i cert.p12`) |
| `MACOS_CERT_PASSWORD` | the `.p12` password |
| `MACOS_SIGN_IDENTITY` | optional: the identity name, e.g. `Developer ID Application: Name (TEAMID)`; read from the certificate if missing |
| `MACOS_NOTARY_KEY_BASE64` | the App Store Connect API key `AuthKey_XXXXXX.p8`, base64-encoded |
| `MACOS_NOTARY_KEY_ID` | the key ID |
| `MACOS_NOTARY_ISSUER` | the team's Issuer ID |

The certificate is imported into a temporary keychain that is deleted at the end of the job. PyInstaller signs the app and the CLI with hardened runtime and a timestamp; the exceptions Python and Qt need are in `packaging/macos/entitlements.plist`. Then `packaging/notarize_macos.sh` submits the `.dmg` to Apple, waits for the result and staples the ticket to the `.dmg` and to the app, so Gatekeeper opens it offline too.

Locally: `MACOS_SIGN_IDENTITY="Developer ID Application: …" ./build.sh`, then `packaging/notarize_macos.sh dist/<name>.dmg` with `MACOS_NOTARY_KEY` (path to the `.p8`), `MACOS_NOTARY_KEY_ID` and `MACOS_NOTARY_ISSUER`.

**Windows** — signing uses [jsign](https://ebourg.github.io/jsign/), an open source tool that supports almost every provider. Since 2023 code signing keys must live on protected hardware (a token or a cloud HSM), so a plain `.pfx` only works for test or internal certificates. Secrets:

| Secret | Example with Azure Artifact Signing | Example with a `.pfx` |
|---|---|---|
| `WINDOWS_SIGN_STORETYPE` | `TRUSTEDSIGNING` | `PKCS12` |
| `WINDOWS_SIGN_KEYSTORE` | endpoint, e.g. `weu.codesigning.azure.net` | — |
| `WINDOWS_SIGN_KEYSTORE_BASE64` | — | the `.pfx` file, base64-encoded |
| `WINDOWS_SIGN_STOREPASS` | — (the three `AZURE_*` secrets are used) | the `.pfx` password |
| `WINDOWS_SIGN_ALIAS` | `<account>/<certificate profile>` | the alias in the `.pfx` |
| `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET` | the registered app with the «Code Signing Certificate Profile Signer» role (the name jsign gives) | — |

Other providers (SignPath, SSL.com eSigner, DigiCert KeyLocker, Certum, Azure Key Vault, …) are set up the same way with the matching jsign `storetype`. The workflow downloads jsign 7.6 and checks its SHA256, signs `RsyncDownloader.exe` and `rsyncdl.exe` with an RFC 3161 timestamp, checks the signature with `Get-AuthenticodeSignature`, and rebuilds the `.zip` and its `.sha256`. The password never appears on a command line: jsign reads it from the environment variable.

Locally, after `build.ps1`: set `JSIGN_JAR` and the `WINDOWS_SIGN_*` variables and run `python packaging\sign_windows.py dist\RsyncDownloader-<ver>-windows-x64`.

Cost and availability (December 2026): Azure Artifact Signing starts at USD 9.99/month, but for individual developers it is only available in the United States and Canada (organizations also in the EU and the UK). Alternatives are OV certificates on a token or in the cloud from other providers, or, for open source projects with an OSI-approved license, [SignPath Foundation](https://signpath.org/): it is free, but needs approval and the certificate is issued in the foundation's name, not the project's.

## Troubleshooting

| Message | Cause and fix |
|---|---|
| *Authentication refused* | wrong user, key or password; try `ssh user@host` in a terminal |
| *The host key changed* | VM reinstalled? Check it, then `ssh-keygen -R <host>` |
| *sudo asks for a password* | the NOPASSWD rule is missing (see [Preparing the VM](#preparing-the-vm)) |
| *Permission denied on …* | the files belong to `www-data`: enable *Use sudo* or the read-only ACL |
| *rsync is not installed on the VM* | `sudo apt install rsync` on the VM |
| *Found openrsync* (macOS) | `brew install rsync` |
| *No usable rsync found* (Windows) | install cwRsync, MSYS2 or WSL; then *Tools → Local rsync…* |
| *Could not load the Qt platform plugin "xcb"* (Linux) | `libxcb-cursor0` (Debian/Ubuntu) or `xcb-util-cursor` (Fedora/Arch) is missing; `install.sh` tries to install it |
| *partial transfer: files vanished* (code 24) | normal on a Nextcloud in use; use maintenance mode to avoid it |
| *Verification: N files differ* | select the items and press **Resume**: rsync only re-syncs what is needed |

- **Logs**: *Tools → Open the log folder*. Each transfer has its own rsync log with the full list of files.
  - Linux: `~/.local/state/rsyncdl/logs`
  - macOS: `~/Library/Application Support/RsyncDownloader/logs`
  - Windows: `%LOCALAPPDATA%\RsyncDownloader\logs`
- **Configuration**: `config.json` in the configuration folder (Linux: `~/.config/rsyncdl`). Passwords are never saved.

## Development

```text
rsyncdl/
  core.py      engine: rsync backends, SSH, remote listing, jobs, Nextcloud, config (stdlib only)
  dest.py      destinations: SSH server (direct/bridge), SMB/NFS, rclone (SFTP, FTP, WebDAV, S3...)
  resume.py    resume of large files for FTP/FTPS, SFTP with a shell, WebDAV (Nextcloud, TUS, SabreDAV, Content-Range), S3 (multipart)
  cli.py       command line
  gui.py       PySide6 interface
  theme.py     palettes, SVG icons, style sheet, contrast
  i18n.py      translations (source strings in Italian) + i18n_en.py
tests/         unit and end-to-end tests with a fake ssh (tests/fakessh.sh)
```

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -e ".[gui]" -r requirements-dev.txt
```

```bash
./check.sh
```

`check.sh` runs `bash -n`, ShellCheck, ruff and pytest. The end-to-end tests use real rsync and a fake `ssh` that runs the «remote» command locally. They cover browsing, downloads, resume after pause, retry after an SSH drop, Nextcloud exclusions, verification and the GUI in offscreen mode. New strings must be wrapped in `_()` and translated in `rsyncdl/i18n_en.py`: a test checks that none is missing.

## Sources

- [rsync(1) — man page (Debian)](https://manpages.debian.org/trixie/rsync/rsync.1.en.html): options and exit codes
- [Nextcloud — Backup](https://docs.nextcloud.com/server/stable/admin_manual/maintenance/backup.html) and [occ system commands](https://docs.nextcloud.com/server/latest/admin_manual/occ_system.html): data directory and maintenance mode
- [macOS Sequoia: rsync replaced by openrsync (heise)](https://heise.de/-10350663) and [M. Tsai's write-up](https://mjtsai.com/blog/2025/06/06/sequoias-new-rsync/)
- [rclone documentation (source on GitHub)](https://github.com/rclone/rclone/tree/master/docs/content): SFTP/SMB/FTP/WebDAV/S3 backends, `rclone obscure`, `rclone check`, exit codes
- [Amazon S3: multipart upload and limits](https://docs.aws.amazon.com/AmazonS3/latest/userguide/qfacts.html) and [Signature Version 4](https://docs.aws.amazon.com/AmazonS3/latest/API/sig-v4-authenticating-requests.html)
- [cwRsync](https://www.itefix.net/cwrsync/) and [MSYS2 — filesystem paths](https://www.msys2.org/docs/filesystem-paths/)
- [Qt ≥ 6.5 needs libxcb-cursor0 (Qt forum)](https://forum.qt.io/topic/163623/library-problem-libxcb-cursor0-libxcb-cursor-dev/5)
- [WCAG 2.2](https://www.w3.org/TR/WCAG22/): accessibility guidelines
- Signing: [GitHub — artifact attestations](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations), [jsign](https://ebourg.github.io/jsign/), [Microsoft — code signing options](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options), [Apple — notarization](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution) and [hardened runtime](https://developer.apple.com/documentation/security/hardened-runtime), [GitHub — Apple certificate on macOS runners](https://docs.github.com/en/actions/how-tos/deploy/deploy-to-third-party-platforms/sign-xcode-applications)
