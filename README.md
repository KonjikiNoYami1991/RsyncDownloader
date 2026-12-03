# RsyncDownloader

🇮🇹 Italiano · [🇬🇧 English](README.en.md)

**Navigatore a doppio pannello e downloader basato su rsync over SSH**, pensato per recuperare grandi quantità di dati (decine o centinaia di GB) da una macchina remota che ha solo SSH: niente FTP, niente SFTP obbligatorio. Il caso d'uso principale è una **VM con Nextcloud**, ma funziona con qualsiasi server Linux/Unix raggiungibile in SSH.

L'interfaccia ricorda il browser SSH di MobaXterm e FileZilla: **a sinistra la VM, a destra il tuo computer**. Trascini da sinistra a destra (oppure Ctrl+D) e rsync fa il resto: ripresa automatica, retry, verifica a checksum.

![Finestra principale, tema scuro](docs/screenshot-it-dark.png)

| Tema chiaro (inglese) | Tema intermedio | Alto contrasto |
|---|---|---|
| ![Tema chiaro](docs/screenshot-en-light.png) | ![Tema intermedio](docs/screenshot-it-medium.png) | ![Alto contrasto](docs/screenshot-en-contrast.png) |

---

## Indice

- [Funzioni](#funzioni)
- [Come funziona](#come-funziona)
- [Requisiti](#requisiti)
- [Installazione](#installazione)
- [Preparare la VM](#preparare-la-vm)
- [Uso dell'interfaccia grafica](#uso-dellinterfaccia-grafica)
- [Uso da riga di comando](#uso-da-riga-di-comando)
- [Destinazioni: direttamente dove servono](#destinazioni-direttamente-dove-servono)
- [Recuperare i dati di Nextcloud](#recuperare-i-dati-di-nextcloud)
- [Velocità: consigli per 50 GB e oltre](#velocità-consigli-per-50-gb-e-oltre)
- [Accessibilità](#accessibilità)
- [Lingua e temi](#lingua-e-temi)
- [Creare gli eseguibili](#creare-gli-eseguibili)
- [Firma digitale degli eseguibili](#firma-digitale-degli-eseguibili)
- [Risoluzione dei problemi](#risoluzione-dei-problemi)
- [Sviluppo](#sviluppo)
- [Fonti](#fonti)

## Funzioni

- **Doppio pannello**: remoto a sinistra, locale a destra. Si scarica con il trascinamento, con il pulsante «Scarica ▶» o con Ctrl+D.
- **Solo rsync e SSH**: la navigazione remota usa `rsync --list-only`, quindi sul server servono soltanto `sshd` e `rsync`. Funziona anche quando i file si leggono solo con `sudo`.
- **Ripresa automatica**: i file interrotti restano in `.rsync-partial` e il download riparte da lì. Vale per pausa, rete caduta, VM riavviata o programma chiuso, e anche per i file grandi verso FTP/FTPS, SFTP, WebDAV e S3.
- **Retry intelligenti**: rete, timeout e SSH caduto si ritentano da soli, con attesa crescente (10 s, 20 s, 40 s… fino a 5 minuti).
- **Verifica a checksum** al termine. È un secondo passaggio in sola lettura che segnala i file diversi o mancanti.
- **Trasferimenti paralleli**: una cartella grande si divide in sottocartelle, ognuna con il suo rsync. Così si usano più core per la cifratura SSH e più flussi TCP.
- **Tutto il potenziale di rsync**:
  - limite di banda e compressione zstd/lz4 negoziata;
  - cifrario SSH a scelta e copia senza delta per la LAN;
  - `--append-verify` per i file enormi e preallocazione;
  - esclusioni personalizzate e prova a secco (`--dry-run`).
- **Strumenti Nextcloud**:
  - trova la data directory leggendo `config.php` ed elenca gli utenti;
  - avvisa se è attiva la **cifratura lato server**;
  - preset che salta anteprime, cache e upload incompleti;
  - modalità manutenzione via `occ`, anche automatica durante la coda.
- **Gestione siti** come in FileZilla. I profili si salvano, le password mai.
- **Coda** con avanzamento, velocità, tempo rimasto, file corrente, pausa/riprendi/annulla e log rsync completo per ogni elemento.
- **Controllo dello spazio libero** prima di scaricare.
- **Destinazioni remote senza doppio passaggio**: si può scaricare dalla VM direttamente su un altro server SSH, una share SMB/NFS, SFTP, FTP/FTPS, WebDAV (Nextcloud, ownCloud…), S3 o qualsiasi remote rclone. I dati non vengono mai salvati in locale per poi essere ricopiati.
- **Non cancella mai nulla**, né in locale né sul server: `--delete` non viene mai usato.
- **Multipiattaforma**:
  - Linux (qualsiasi distro);
  - macOS (con rsync 3.x di Homebrew);
  - Windows (cwRsync, MSYS2 o WSL, con conversione automatica dei percorsi).
- **Accessibile, in italiano e inglese**, con temi Chiaro, Intermedio, Scuro e Alto contrasto.
- **Riga di comando** completa per server, NAS e container senza interfaccia grafica.

## Come funziona

```mermaid
flowchart LR
    GUI["GUI PySide6 / CLI"] --> Core["Motore (solo libreria standard)"]
    Core -->|"rsync --list-only"| SSH["ssh"]
    Core -->|"rsync -rlt --partial-dir ..."| SSH
    SSH --> VM["VM: sshd + rsync (eventualmente via sudo)"]
```

| Operazione | Comando usato sotto il cofano |
|---|---|
| Elencare una cartella | `rsync --list-only utente@vm:/percorso/` |
| Calcolare la dimensione | `rsync -r --list-only` con le esclusioni attive |
| Scaricare | `rsync -rlt --partial-dir=.rsync-partial --info=progress2 --timeout=300 …` |
| Verificare | `rsync -rlt --dry-run --checksum --itemize-changes …` |
| Leggere `config.php` di Nextcloud | un piccolo `rsync` del file in una cartella temporanea |
| Manutenzione Nextcloud | `ssh vm '<comando occ> maintenance:mode --on/--off'` |

Le opzioni di SSH sono pensate per i trasferimenti lunghi:
- `ServerAliveInterval` per accorgersi presto di una connessione morta;
- `BatchMode`, così non resta mai appeso in attesa di una password;
- `StrictHostKeyChecking=accept-new`: alla prima connessione la chiave dell'host viene accettata e salvata, poi un eventuale cambio viene segnalato.

## Requisiti

| Dove | Cosa serve |
|---|---|
| **Computer locale** | Python ≥ 3.9 (solo se non usi l'eseguibile), **rsync ≥ 3.1**, client OpenSSH |
| **Linux** | rsync e openssh dal gestore pacchetti; per la GUI le librerie Qt di sistema (le installa `install.sh`) |
| **macOS** | `brew install rsync` (l'`openrsync` di sistema di macOS 15.4+ non va bene: viene rilevato e scartato) |
| **Windows** | uno tra **cwRsync** (consigliato), **MSYS2** (`pacman -S rsync openssh`) o **WSL** con `rsync` e `openssh-client` |
| **VM remota** | `sshd`, `rsync` installato e un utente che possa leggere i file (direttamente o via `sudo`) |

La GUI usa **PySide6** (Qt 6, licenza LGPL). Il motore e la CLI usano solo la libreria standard di Python. Per le destinazioni SFTP, FTP, WebDAV, S3 e SMB non montate serve anche [rclone](https://rclone.org); per un server SSH di destinazione, rsync e ssh su quel server.

## Installazione

### Linux (qualsiasi distro) e macOS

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
1. installa rsync, ssh, Python e le librerie Qt. Riconosce apt, dnf, yum, zypper, pacman, apk, xbps e brew;
2. crea un ambiente virtuale in `~/.local/share/rsyncdl/venv`;
3. crea i comandi `rsyncdl` e `rsyncdl-gui` in `~/.local/bin` e la voce nel menu delle applicazioni.

Si può rilanciare per aggiornare. Opzioni utili:

| Opzione | Effetto |
|---|---|
| `--cli-only` | solo riga di comando (NAS, LXC, server, Alpine) |
| `--no-system-packages` | non tocca i pacchetti di sistema |
| `--dry-run` | mostra cosa farebbe |
| `--uninstall` | rimuove tutto tranne la configurazione |

> Su **Alpine** (musl) PySide6 non è disponibile: lo script installa in automatico solo la CLI.

### Windows

1. Installa **rsync**, scegliendo una di queste strade:
   - [cwRsync](https://www.itefix.net/cwrsync), consigliato perché include `ssh.exe` (anche `choco install rsync`);
   - MSYS2: `pacman -S rsync openssh`;
   - WSL: `wsl --install`, poi nella distro `sudo apt install rsync openssh-client`.
2. Installa Python 3.9+ (es. `winget install -e --id Python.Python.3.13`).
3. Nella cartella del progetto:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1
```

Trovi **RsyncDownloader** nel menu Start. Il programma cerca da solo cwRsync, MSYS2 e WSL; puoi forzare la scelta da *Strumenti → rsync locale…*.

> Con cwRsync e WSL la chiave privata deve avere permessi stretti. Se ssh la rifiuta («UNPROTECTED PRIVATE KEY»), copiala nella home di quell'ambiente: `~/.ssh` dentro WSL, oppure la cartella `.ssh` del profilo per cwRsync.

### Versioni pronte (Releases)

Nella pagina [Releases](https://github.com/KonjikiNoYami1991/RsyncDownloader/releases) trovi gli eseguibili già compilati:
- Windows x64: `.zip`;
- macOS Apple Silicon e Intel: `.dmg` o `.tar.gz`;
- Linux x86_64 e ARM64: `.tar.gz`.

Ognuno ha il suo checksum SHA256. rsync va installato a parte, come sopra.

Ogni archivio ha anche un'**attestazione di provenienza** firmata con Sigstore: prova che il file è stato costruito da questo repository con GitHub Actions e non è stato modificato. Per verificarla serve la [GitHub CLI](https://cli.github.com/):

```bash
gh attestation verify RsyncDownloader-1.5.0-windows-x64.zip -R KonjikiNoYami1991/RsyncDownloader
```

Le note di ogni release dicono se gli eseguibili macOS e Windows sono firmati (vedi [Firma digitale](#firma-digitale-degli-eseguibili)). Se non lo sono:
- su **macOS**, se compare «danneggiato», esegui `xattr -dr com.apple.quarantine /Applications/RsyncDownloader.app`;
- su **Windows**, SmartScreen chiede conferma: «Ulteriori informazioni» → «Esegui comunque».

Le release le crea GitHub Actions (`.github/workflows/release.yml`). A ogni push esegue i test su Linux e macOS e costruisce e prova gli eseguibili su tutte e cinque le piattaforme. Quando si pubblica un tag `vX.Y.Z`, uguale a `__version__`, crea la release con le note prese dal changelog.

### Eseguibili da compilare

Con `build.sh` (Linux/macOS) o `build.bat`/`build.ps1` (Windows) ottieni una cartella con `RsyncDownloader` (GUI) e `rsyncdl` (CLI), più archivio e SHA256. Vedi [Creare gli eseguibili](#creare-gli-eseguibili).

## Preparare la VM

1. **Chiave SSH** (consigliata rispetto alla password):

   ```bash
   ssh-keygen -t ed25519
   ```

   ```bash
   ssh-copy-id utente@ip-della-vm
   ```

2. **rsync sulla VM**: `sudo apt install rsync` (oppure dnf, zypper, apk…).

3. **Permessi di lettura.** I dati di Nextcloud appartengono a `www-data`. Le strade possibili, dalla più sicura:

   - **ACL in sola lettura** (consigliata: niente sudo, nessun permesso di scrittura):

     ```bash
     sudo setfacl -R -m u:utente:rX /percorso/della/data
     ```

   - **sudo senza password solo per rsync**: in quel caso spunta *Usa sudo*. Crea la regola con `sudo visudo -f /etc/sudoers.d/rsyncdl`:

     ```text
     utente ALL=(root) NOPASSWD: /usr/bin/rsync
     ```

     ⚠️ rsync come root può leggere **e scrivere** qualunque file: è una regola potente. Toglila a recupero finito, con `sudo rm /etc/sudoers.d/rsyncdl`.

## Uso dell'interfaccia grafica

1. **Connetti**: inserisci host, utente e (se serve) la chiave nella barra in alto, spunta *Usa sudo* se necessario e premi **Connetti**. Con *File → Gestione siti* (Ctrl+S) salvi i profili come in FileZilla.
2. **Naviga a sinistra** nella VM: Invio o doppio clic per entrare, Backspace per salire, Ctrl+L per scrivere un percorso.
3. **Scegli a destra** la cartella locale di destinazione: il badge mostra lo spazio libero.
4. **Scarica**: trascina da sinistra a destra, oppure seleziona e premi **Scarica ▶** o Ctrl+D. Con il tasto destro hai anche *Scarica in…*, *Calcola dimensione* e *Copia percorso*.
5. **Coda**: avanzamento, velocità, tempo rimasto e file corrente. Pausa, Riprendi (anche per ritentare i falliti), Annulla e Apri log. Alla fine parte la verifica a checksum.

### Scorciatoie da tastiera

| Tasto | Azione |
|---|---|
| Ctrl+D | scarica la selezione nella cartella locale aperta |
| Alt+1 / Alt+2 / Alt+3 | vai al pannello remoto / locale / alla coda |
| Invio | apri cartella (o scarica il file) |
| Backspace | cartella superiore |
| F5 | aggiorna il pannello remoto |
| Ctrl+L | scrivi un percorso remoto |
| Maiusc+F10 | menu contestuale |
| Ctrl+S | gestione siti |
| Alt+lettera sottolineata | vai al campo corrispondente |
| F1 | guida rapida |

### Opzioni rsync (scheda «Opzioni rsync»)

| Opzione | Quando usarla |
|---|---|
| Trasferimenti simultanei + Dividi le cartelle | LAN veloce e CPU con più core: 3-4 rsync in parallelo |
| Limite di banda | non saturare rete o disco di una VM in produzione |
| Compressione | solo su Internet/VPN lente; foto e video non si comprimono |
| Copia senza delta | LAN gigabit o più veloce |
| Ripresa accodando | file enormi (immagini disco, video) |
| Scansione completa | percentuale precisa (avvio più lento con milioni di file) |
| Verifica a checksum al termine | attiva di default: è la garanzia che i dati sono integri |
| Prova | vedere cosa verrebbe copiato senza scrivere nulla |

## Uso da riga di comando

```bash
rsyncdl ls admin@10.0.0.5:/var/www/nextcloud/data --sudo
```

```bash
rsyncdl nc-info admin@10.0.0.5 --sudo
```

```bash
rsyncdl get admin@10.0.0.5:/var/www/nextcloud/data/alice ~/recupero --sudo --nc-auto --jobs 4 --split
```

```bash
rsyncdl get --profile vm-nextcloud /mnt/ncdata ~/recupero --maintenance --occ "sudo -n -u www-data php /var/www/nextcloud/occ"
```

`rsyncdl --help` e `rsyncdl get --help` mostrano tutte le opzioni. I messaggi seguono la lingua del sistema; si può forzare con `--lang it|en`.

Codici di uscita:

| Codice | Significato |
|---|---|
| 0 | tutto ok |
| 1 | errore |
| 4 | alcuni trasferimenti falliti |
| 5 | la verifica ha trovato differenze |
| 130 | interrotto (Ctrl+C): rilanciando lo stesso comando si riprende |

Per trasferimenti lunghi via SSH su un server, conviene lanciare la CLI dentro `tmux` o `screen`.

## Destinazioni: direttamente dove servono

Nel pannello di destra scegli il **tipo di destinazione**. Con «Cartella locale» vedi il navigatore dei file; con gli altri tipi compare un modulo con i soli campi necessari. Puoi anche scrivere un **indirizzo rapido** (es. `smb://nas/share/cartella`) e premere Invio: i campi si compilano da soli. Le destinazioni si salvano, password escluse, e **«Prova destinazione»** controlla che siano raggiungibili e scrivibili e dice quale metodo verrà usato.

In nessun caso i file vengono scritti sul disco del computer locale per poi essere ricopiati.

![Modulo destinazione: server SSH](docs/screenshot-it-light-destinazione.png)

| Destinazione | Come viene fatta la copia | Da dove passano i dati |
|---|---|---|
| Cartella locale | rsync | VM → questo computer |
| Share SMB o NFS **montata** (o `\\server\share` su Windows) | rsync sulla share, con opzioni adatte al filesystem | VM → questo computer → share, in streaming |
| Server SSH con rsync | rsync lanciato **sulla destinazione**, che preleva dalla VM | **diretta**: VM → destinazione · **ponte**: VM → tunnel nel computer → destinazione |
| SFTP, FTP/FTPS, WebDAV, S3, SMB non montata, remote rclone | [rclone](https://rclone.org) legge la VM via SFTP e scrive sulla destinazione | VM → questo computer → destinazione, in streaming |

### Server SSH: copia diretta o ponte

rsync [non copia direttamente tra due host remoti](https://manpages.debian.org/trixie/rsync/rsync.1.en.html), quindi il programma lo lancia sul server di destinazione:

- **diretta**: la destinazione si collega da sola alla VM e i dati non passano dal tuo computer. È la più veloce. Serve che la destinazione raggiunga la VM in rete.
- **ponte**: se la destinazione non vede la VM, un tunnel SSH inverso (`ssh -R`) fa passare la connessione dal tuo computer, che fa solo da tramite.
- **automatica** (predefinita): prova la diretta e, se non funziona, usa il ponte.

Per entrare nella VM, la destinazione usa il tuo **agente SSH inoltrato** (`ssh -A`): carica prima la chiave con `ssh-add`. In alternativa indica una chiave che si trova **sulla destinazione**.

> ⚠️ Con l'agente inoltrato, chi è root sulla destinazione può usare la tua chiave finché la connessione è aperta (la chiave non viene copiata). Usa questa modalità solo verso server fidati, oppure una chiave dedicata sulla destinazione.

La ripresa funziona come in locale: i file parziali restano sulla destinazione in `.rsync-partial`. Anche la verifica a checksum viene eseguita sulla destinazione.

### Share montate e filesystem particolari

Se la destinazione è una share SMB (CIFS) o un disco FAT/exFAT/NTFS, il programma lo riconosce e adatta rsync:
- `--modify-window=1`: le date hanno una risoluzione grossolana (2 s su FAT), senza tolleranza tutto verrebbe ricopiato;
- link simbolici saltati, perché questi filesystem non li supportano;
- permessi Unix ignorati;
- su FAT32 i file da 4 GiB in su vengono saltati, perché non possono esistere.

Le share NFS vanno montate prima, perché il mount richiede i permessi di amministratore. Il programma trova da solo il punto di mount, anche quando la share è aperta dal file manager (gvfs su Linux).

### Con rclone

Per SFTP-only, FTP/FTPS, WebDAV, S3 e SMB non montata serve **rclone** installato sul computer locale:
- Linux: dal gestore pacchetti;
- macOS: `brew install rclone`;
- Windows: `winget install Rclone.Rclone`.

Come funziona:
- rclone legge la VM via SFTP con le stesse credenziali del profilo. Con *Usa sudo* avvia `sudo -n sftp-server` sulla VM.
- Le password passano a rclone tramite variabili d'ambiente, offuscate con `rclone obscure -`: non compaiono mai sulla riga di comando.
- Per servizi con autenticazione particolare (Google Drive, OneDrive…) configura un remote con `rclone config` e scegli «Remote rclone configurato».
- La verifica usa `rclone check`: confronta gli hash se sorgente e destinazione ne hanno uno in comune, altrimenti le dimensioni. Con «Decidi cosa copiare con checksum» rilegge il contenuto.

#### Ripresa dei file grandi con rclone

Da solo rclone non riprende i file interrotti: se un trasferimento fallisce cancella il parziale e la volta dopo riparte da zero. Per questo i file grandi (soglia predefinita 64 MiB, modificabile in *Opzioni rsync*) non passano da rclone ma da un motore di ripresa che usa i comandi nativi di ogni protocollo. La VM viene letta dal punto giusto con `rclone cat --offset`, sempre in streaming. I file piccoli restano a rclone, che è più efficiente.

| Destinazione | Ripresa | Come |
|---|---|---|
| FTP / FTPS | dal byte esatto | `SIZE` del parziale, poi `APPE` (accoda); alla fine `RNFR/RNTO` e `MFMT` per la data |
| SFTP con shell (la maggior parte dei server SSH) | dal byte esatto | `cat >> file.rsyncdl-partial` via SSH, poi `mv` e `touch` |
| WebDAV Nextcloud | dall'ultimo blocco completo | [upload a blocchi v2](https://github.com/nextcloud/documentation/blob/master/developer_manual/client_apis/WebDAV/chunking.rst): i blocchi già inviati restano sul server per 24 ore e il server li assembla |
| S3 e compatibili (AWS, MinIO, Ceph, Wasabi, Cloudflare R2…) | dall'ultima parte completa | upload multipart: le parti già caricate restano sul server, il programma le elenca e riparte dalla prima mancante |
| WebDAV generico che supporta [TUS](https://tus.io), [SabreDAV PATCH](https://sabre.io/dav/http-patch/) o `PUT` con `Content-Range` (es. Apache mod_dav) | dall'ultimo segmento confermato | il metodo si sceglie interrogando il server; `Content-Range` si usa solo se una prova su un file temporaneo dimostra che il server accoda davvero |
| WebDAV senza nessuno di questi metodi (es. nginx), SMB non montata, SFTP senza shell | file intero | il protocollo non permette di accodare: il file riparte da capo |

- Il file in corso si chiama `<nome>.rsyncdl-partial` e prende il nome vero solo a copia finita, così nessuno vede file troncati col nome definitivo.
- Se la sorgente cambia dimensione nel frattempo, il parziale viene scartato.
- **WebDAV generico**: i dati partono a segmenti da 16 MiB e ogni segmento confermato dal server resta acquisito. Con TUS l'indirizzo dell'upload viene ricordato tra un avvio e l'altro. Provato su Apache 2.4 (mod_dav) e su nginx, dove viene correttamente riconosciuto come «senza ripresa».
- **S3**:
  - parti da almeno 5 MiB (il minimo di S3), al massimo 1000 per file, quindi un'interruzione fa perdere al massimo una parte;
  - serve la coppia di chiavi, nel modulo oppure in `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY`; con credenziali da ruolo IAM la ripresa non è disponibile;
  - in **pausa** le parti restano sul server e occupano spazio (a pagamento); **annullando**, l'upload viene abortito e le parti cancellate;
  - per sicurezza conviene una regola di lifecycle `AbortIncompleteMultipartUpload` sul bucket.
- «Prova destinazione» dice se la ripresa è disponibile.
- Da riga di comando: `--resume-threshold MiB` per cambiare la soglia, `--no-resume-large` per disattivarla.

### Da riga di comando

```bash
rsyncdl get admin@vm:/srv/dati backup@server2:/srv/backup --sudo --dest-mode auto
```

```bash
rsyncdl get admin@vm:/srv/dati "smb://DOMINIO;utente@nas/share/backup" --sudo --dest-password-env SMB_PASS
```

```bash
rsyncdl get admin@vm:/srv/dati webdavs://cloud.example.com/remote.php/dav/files/utente/backup --webdav-vendor nextcloud --dest-password-env DAV_PASS
```

```bash
rsyncdl get admin@vm:/srv/dati s3://bucket/backup --s3-provider Other --s3-endpoint https://s3.example.com
```

Altri indirizzi accettati:
- `sftp://utente@host/dir`;
- `ftp://`, `ftpes://` (FTPS esplicito), `ftps://` (implicito);
- `nfs://host/export/dir` (se montata);
- `rclone:nome-remote:percorso`.

Le chiavi S3 si leggono da `AWS_ACCESS_KEY_ID` e `AWS_SECRET_ACCESS_KEY`.

## Recuperare i dati di Nextcloud

1. Collegati con *Usa sudo* (o con l'ACL di sola lettura), apri la scheda **Nextcloud** e premi **Rileva**. Il programma:
   - legge `config.php` nei percorsi più comuni e ricava `datadirectory`;
   - elenca gli utenti (le cartelle che contengono `files/`) e le Group folders;
   - **avvisa se è attiva la cifratura lato server**. In quel caso i file sul disco sono cifrati e vanno prima decifrati con `occ encryption:decrypt-all`, oppure scaricati dal client Nextcloud.
2. Scegli cosa includere:
   - versioni precedenti (`files_versions`);
   - cestino (`files_trashbin`);
   - Group folders.

   Il preset esclude sempre `appdata_*` (anteprime, rigenerabili e spesso enormi), `<utente>/cache`, `<utente>/uploads` e i file `*.ocTransferId*.part`.
3. Per una **copia coerente**, imposta il comando `occ` e spunta *Attivala all'avvio della coda e disattivala alla fine*. Gli utenti resteranno bloccati durante la copia. Esempi di comando:
   - installazione classica: `sudo -n -u www-data php /var/www/nextcloud/occ`
   - Docker: `docker exec -u www-data nextcloud php occ`
   - Snap: `sudo -n nextcloud.occ`
4. Premi **Scarica gli utenti spuntati**: i dati arrivano in `<cartella locale>/nextcloud-<host>/<utente>/files/…`, come normali file.

> I file su **storage esterni** (SMB, S3…) non sono nella data directory: vanno presi alla fonte. Se un giorno ricarichi i file in un Nextcloud, dopo la copia serve `occ files:scan --all`.

## Velocità: consigli per 50 GB e oltre

- **LAN gigabit o più veloce**:
  - cifrario `aes128-gcm@openssh.com` nel sito (CPU con AES-NI);
  - «Copia senza delta»;
  - 3-4 trasferimenti simultanei con «Dividi le cartelle».

  Un solo flusso SSH usa un solo core per la cifratura e spesso è quello il collo di bottiglia, non la rete.
- **Internet o VPN**: compressione attiva (rsync negozia zstd o lz4) e, se la VM è in produzione, un limite di banda.
- **Molti file piccoli** (foto, documenti): conviene dividere in parallelo. **Pochi file enormi**: meglio un solo rsync con «Ripresa accodando».
- La **verifica a checksum** rilegge tutti i dati sui due lati. Su 50 GB richiede tempo, ma è ciò che garantisce che la copia sia integra.

## Accessibilità

Progettata seguendo le WCAG 2.1/2.2 livello AA.

- **Contrasto** del testo almeno 4.5:1 in ogni tema; nel tema **Alto contrasto** almeno 7:1. Lo verifica un test automatico (`tests/test_theme.py`).
- **Tastiera**:
  - tutto è raggiungibile senza mouse, con un ordine di tabulazione logico;
  - etichette con scorciatoia Alt+lettera;
  - il trascinamento ha sempre un'alternativa da tastiera (Ctrl+D, pulsante «Scarica»).
- **Focus visibile**: bordo di 2 px in un colore dedicato su ogni controllo.
- **Screen reader**:
  - nome e descrizione accessibili su ogni controllo, comprese le icone senza testo;
  - testo accessibile per righe e percentuali;
  - annunci a fine operazione (Qt ≥ 6.8).
- **Non solo colore**: gli esiti hanno sempre testo e simbolo (✔ ⚠ ✖).
- **Dimensione del testo**: si rispetta quella di sistema; titoli e interfaccia scalano con lo zoom dell'OS.
- **Bersagli ampi**: pulsanti alti almeno 32 px.
- **Animazioni** brevi e disattivabili (*Visualizza → Animazioni*).

## Lingua e temi

- **Lingua**: italiano o inglese, scelta in automatico dalla lingua del sistema. Si cambia da *Visualizza → Lingua / Language* (il programma propone il riavvio). Per la CLI c'è `--lang`; per entrambe vale anche la variabile `RSYNCDL_LANG=it|en`.
- **Temi**: Segui il sistema, Chiaro, Intermedio (grigio medio, riposante), Scuro, Alto contrasto. Si cambiano al volo da *Visualizza → Tema*.

## Creare gli eseguibili

| Sistema | Comando | Risultato |
|---|---|---|
| Linux / macOS | `./build.sh` | `dist/RsyncDownloader-<ver>-<os>-<arch>/` + `.tar.gz` + `.sha256` |
| Windows | `build.bat` (doppio clic) o `build.ps1` | `dist\RsyncDownloader-<ver>-windows-x64\` + `.zip` + `.sha256` |

- Senza opzioni installa le versioni esatte di `requirements.lock`, quindi la build è riproducibile.
- Con `--update` / `-Update` aggiorna le dipendenze. Se la build o il selftest falliscono, il lock precedente viene ripristinato.
- Ogni eseguibile viene provato con `--selftest` prima di creare l'archivio.
- La build usa PyInstaller in modalità `--onedir` senza UPX, quindi viene segnalata meno spesso dagli antivirus. La soluzione definitiva è la [firma digitale](#firma-digitale-degli-eseguibili).
- rsync **non** è incluso: si usa quello del sistema.

## Firma digitale degli eseguibili

Il workflow di release firma gli eseguibili **solo se trova i segreti** del repository (Settings → Secrets and variables → Actions). Senza segreti quei passi vengono saltati e la build resta uguale, non firmata. La firma avviene solo per le release (tag `vX.Y.Z` o avvio manuale con il campo «tag»).

| Cosa | Sempre attivo? | Cosa serve |
|---|---|---|
| Attestazione di provenienza Sigstore (tutti gli archivi) | sì | niente: è gratuita per i repository pubblici |
| macOS: firma Developer ID + hardened runtime | con i segreti | iscrizione all'Apple Developer Program (99 USD/anno) |
| macOS: notarizzazione Apple del `.dmg` | con i segreti | una chiave API di App Store Connect |
| Windows: firma Authenticode | con i segreti | un certificato di firma del codice (servizio cloud o token) |

**macOS** — segreti:

| Segreto | Contenuto |
|---|---|
| `MACOS_CERT_P12_BASE64` | il certificato «Developer ID Application» esportato in `.p12`, in base64 (`base64 -i cert.p12`) |
| `MACOS_CERT_PASSWORD` | la password del `.p12` |
| `MACOS_SIGN_IDENTITY` | facoltativo: il nome dell'identità, es. `Developer ID Application: Nome (TEAMID)`; se manca viene letto dal certificato |
| `MACOS_NOTARY_KEY_BASE64` | la chiave API `AuthKey_XXXXXX.p8` di App Store Connect, in base64 |
| `MACOS_NOTARY_KEY_ID` | l'ID della chiave |
| `MACOS_NOTARY_ISSUER` | l'Issuer ID del team |

Il certificato viene importato in un portachiavi temporaneo, cancellato a fine job. PyInstaller firma app e CLI con hardened runtime e marca temporale; le eccezioni necessarie a Python e Qt sono in `packaging/macos/entitlements.plist`. Poi `packaging/notarize_macos.sh` invia il `.dmg` ad Apple, attende l'esito e allega il ticket al `.dmg` e all'app (staple), così Gatekeeper la apre anche offline.

In locale: `MACOS_SIGN_IDENTITY="Developer ID Application: …" ./build.sh`, poi `packaging/notarize_macos.sh dist/<nome>.dmg` con `MACOS_NOTARY_KEY` (percorso del `.p8`), `MACOS_NOTARY_KEY_ID` e `MACOS_NOTARY_ISSUER`.

**Windows** — la firma usa [jsign](https://ebourg.github.io/jsign/), open source, che supporta quasi tutti i fornitori. Dal 2023 i certificati di firma del codice devono stare su hardware protetto (token o HSM cloud): un semplice `.pfx` vale solo per certificati di prova o interni. Segreti:

| Segreto | Esempio con Azure Artifact Signing | Esempio con un `.pfx` |
|---|---|---|
| `WINDOWS_SIGN_STORETYPE` | `TRUSTEDSIGNING` | `PKCS12` |
| `WINDOWS_SIGN_KEYSTORE` | endpoint, es. `weu.codesigning.azure.net` | — |
| `WINDOWS_SIGN_KEYSTORE_BASE64` | — | il file `.pfx` in base64 |
| `WINDOWS_SIGN_STOREPASS` | — (si usano i tre segreti `AZURE_*`) | la password del `.pfx` |
| `WINDOWS_SIGN_ALIAS` | `<account>/<profilo del certificato>` | l'alias nel `.pfx` |
| `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET` | l'app registrata con il ruolo «Code Signing Certificate Profile Signer» (il nome indicato da jsign) | — |

Altri fornitori (SignPath, SSL.com eSigner, DigiCert KeyLocker, Certum, Azure Key Vault, …) si configurano allo stesso modo con lo `storetype` di jsign corrispondente. Il workflow scarica jsign 7.6 controllandone lo SHA256, firma `RsyncDownloader.exe` e `rsyncdl.exe` con marca temporale RFC 3161, verifica la firma con `Get-AuthenticodeSignature`, rigenera lo `.zip` e il suo `.sha256`. La password non compare mai sulla riga di comando: jsign la legge dalla variabile d'ambiente.

In locale, dopo `build.ps1`: imposta `JSIGN_JAR` e le variabili `WINDOWS_SIGN_*` e lancia `python packaging\sign_windows.py dist\RsyncDownloader-<ver>-windows-x64`.

Note sui costi e sulla disponibilità (dicembre 2026): Azure Artifact Signing costa da 9,99 USD/mese, ma per i singoli sviluppatori è disponibile solo negli Stati Uniti e in Canada (le organizzazioni anche nell'UE e nel Regno Unito). In alternativa ci sono certificati OV su token o cloud di altri fornitori, oppure, per i progetti open source con licenza approvata da OSI, [SignPath Foundation](https://signpath.org/): è gratuito, ma serve un'approvazione e il certificato è intestato alla fondazione, non al progetto.

## Risoluzione dei problemi

| Messaggio | Causa e soluzione |
|---|---|
| *Autenticazione rifiutata* | utente, chiave o password errati; prova `ssh utente@host` da terminale |
| *La chiave dell'host è cambiata* | VM reinstallata? Verifica, poi `ssh-keygen -R <host>` |
| *sudo chiede la password* | manca la regola NOPASSWD (vedi [Preparare la VM](#preparare-la-vm)) |
| *Permesso negato su …* | i file sono di `www-data`: attiva *Usa sudo* o l'ACL di sola lettura |
| *rsync non è installato sulla VM* | `sudo apt install rsync` sulla VM |
| *Trovato openrsync* (macOS) | `brew install rsync` |
| *Nessun rsync utilizzabile* (Windows) | installa cwRsync, MSYS2 o WSL; poi *Strumenti → rsync locale…* |
| *Could not load the Qt platform plugin "xcb"* (Linux) | manca `libxcb-cursor0` (Debian/Ubuntu) o `xcb-util-cursor` (Fedora/Arch); `install.sh` prova a installarlo |
| *trasferimento parziale: file spariti* (codice 24) | normale su un Nextcloud in uso; per evitarlo usa la manutenzione |
| *Verifica: N file diversi* | seleziona gli elementi e premi **Riprendi**: rsync riallinea solo ciò che serve |

- **Log**: *Strumenti → Apri cartella dei log*. Ogni trasferimento ha il suo log rsync con l'elenco completo dei file.
  - Linux: `~/.local/state/rsyncdl/logs`
  - macOS: `~/Library/Application Support/RsyncDownloader/logs`
  - Windows: `%LOCALAPPDATA%\RsyncDownloader\logs`
- **Configurazione**: `config.json` nella cartella di configurazione (Linux: `~/.config/rsyncdl`). Le password non vengono mai salvate.

## Sviluppo

```text
rsyncdl/
  core.py      motore: backend rsync, SSH, elenco remoto, lavori, Nextcloud, config (solo stdlib)
  dest.py      destinazioni: server SSH (diretto/ponte), SMB/NFS, rclone (SFTP, FTP, WebDAV, S3...)
  resume.py    ripresa dei file grandi per FTP/FTPS, SFTP con shell, WebDAV (Nextcloud, TUS, SabreDAV, Content-Range), S3 (multipart)
  cli.py       riga di comando
  gui.py       interfaccia PySide6
  theme.py     palette, icone SVG, foglio di stile, contrasti
  i18n.py      traduzioni (frasi sorgente in italiano) + i18n_en.py
tests/         test unitari e end-to-end con un finto ssh (tests/fakessh.sh)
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

`check.sh` esegue `bash -n`, ShellCheck, ruff e pytest. I test end-to-end usano rsync reale e un finto `ssh` che esegue il comando «remoto» in locale. Coprono navigazione, download, ripresa dopo pausa, retry dopo caduta di SSH, esclusioni Nextcloud, verifica e GUI in modalità offscreen. Le frasi nuove vanno marcate con `_()` e tradotte in `rsyncdl/i18n_en.py`: un test verifica che non ne manchi nessuna.

## Fonti

- [rsync(1) — pagina man (Debian)](https://manpages.debian.org/trixie/rsync/rsync.1.en.html): opzioni e codici di uscita
- [Nextcloud — Backup](https://docs.nextcloud.com/server/stable/admin_manual/maintenance/backup.html) e [comandi occ di sistema](https://docs.nextcloud.com/server/latest/admin_manual/occ_system.html): data directory e modalità manutenzione
- [macOS Sequoia: rsync sostituito da openrsync (heise)](https://heise.de/-10350663) e [approfondimento di M. Tsai](https://mjtsai.com/blog/2025/06/06/sequoias-new-rsync/)
- [Documentazione di rclone (sorgente su GitHub)](https://github.com/rclone/rclone/tree/master/docs/content): backend SFTP/SMB/FTP/WebDAV/S3, `rclone obscure`, `rclone check`, codici di uscita
- [Amazon S3: upload multipart e limiti](https://docs.aws.amazon.com/AmazonS3/latest/userguide/qfacts.html) e [firma Signature Version 4](https://docs.aws.amazon.com/AmazonS3/latest/API/sig-v4-authenticating-requests.html)
- [cwRsync](https://www.itefix.net/cwrsync/) e [MSYS2 — percorsi del filesystem](https://www.msys2.org/docs/filesystem-paths/)
- [Qt ≥ 6.5 richiede libxcb-cursor0 (forum Qt)](https://forum.qt.io/topic/163623/library-problem-libxcb-cursor0-libxcb-cursor-dev/5)
- [WCAG 2.2](https://www.w3.org/TR/WCAG22/): linee guida di accessibilità
- Firma: [GitHub — artifact attestations](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations), [jsign](https://ebourg.github.io/jsign/), [Microsoft — opzioni di firma del codice](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options), [Apple — notarizzazione](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution) e [hardened runtime](https://developer.apple.com/documentation/security/hardened-runtime), [GitHub — certificato Apple sui runner macOS](https://docs.github.com/en/actions/how-tos/deploy/deploy-to-third-party-platforms/sign-xcode-applications)
