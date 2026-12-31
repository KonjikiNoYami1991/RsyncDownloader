"""Traduzione inglese delle frasi di RsyncDownloader (chiave = frase italiana nel codice).

Generato a partire dalle frasi marcate con _() / N_(); tests/test_i18n.py verifica che sia completo.
"""

EN: dict[str, str] = {
    'connessione':
        'connection',
    'trasferimento':
        'transfer',
    'destinazione remota':
        'remote destination',
    'Destinazione remota non valida: {target} (formato: utente@host:/percorso)':
        'Invalid remote target: {target} (format: user@host:/path)',
    'usa un profilo salvato dalla GUI (Gestione siti)':
        'use a profile saved in the GUI (Site manager)',
    'porta SSH (predefinita 22)':
        'SSH port (default 22)',
    'chiave privata SSH':
        'SSH private key',
    "legge i file remoti con 'sudo -n rsync'":
        "read remote files with 'sudo -n rsync'",
    "comando rsync remoto con sudo (predefinito: 'sudo -n rsync')":
        "remote rsync command with sudo (default: 'sudo -n rsync')",
    'cifrario SSH, es. aes128-gcm@openssh.com (veloce con AES-NI)':
        'SSH cipher, e.g. aes128-gcm@openssh.com (fast with AES-NI)',
    'opzione ssh aggiuntiva, ripetibile':
        'extra ssh option, repeatable',
    "nome della variabile d'ambiente con la password SSH (meglio le chiavi)":
        'name of the environment variable holding the SSH password (keys are better)',
    "percorso o comando rsync locale (es. 'wsl.exe -e rsync')":
        "local rsync path or command (e.g. 'wsl.exe -e rsync')",
    'percorso del client ssh da usare':
        'path of the ssh client to use',
    'Totale: {size} in {files} file e {dirs} cartelle':
        'Total: {size} in {files} files and {dirs} folders',
    'Data directory: {path}':
        'Data directory: {path}',
    'Utenti:         {users}':
        'Users:          {users}',
    'Indica il percorso remoto, es. utente@host:/var/www/nextcloud/data/alice':
        'Give the remote path, e.g. user@host:/var/www/nextcloud/data/alice',
    'Connesso. rsync remoto: {ver}':
        'Connected. Remote rsync: {ver}',
    'Avvio {n} trasferimenti, {p} in parallelo -> {dest}':
        'Starting {n} transfers, {p} in parallel -> {dest}',
    'Fine in {dur}: {ok} ok, {warn} con avvisi, {failed} falliti.':
        'Finished in {dur}: {ok} ok, {warn} with warnings, {failed} failed.',
    '{app} {ver} - download via rsync over SSH':
        '{app} {ver} - download via rsync over SSH',
    "verifica l'installazione ed esce":
        'check the installation and exit',
    'lingua dei messaggi (predefinita: del sistema)':
        'message language (default: system language)',
    'elenca una cartella remota':
        'list a remote folder',
    'utente@host:/percorso  (o percorso, con --profile)':
        'user@host:/path  (or path, with --profile)',
    'calcola la dimensione di una cartella remota':
        'compute the size of a remote folder',
    'trova data directory e utenti di Nextcloud':
        'find the Nextcloud data directory and users',
    'utente@host[:datadir]':
        'user@host[:datadir]',
    'scarica una cartella o un file':
        'download a folder or a file',
    'destinazione: cartella locale oppure utente@server:/dir, smb://, nfs://, sftp://, ftp:// ftpes:// ftps://, webdavs://, s3://bucket/dir, rclone:remote:dir':
        'destination: local folder or user@server:/dir, smb://, nfs://, sftp://, ftp:// ftpes:// ftps://, webdavs://, s3://bucket/dir, rclone:remote:dir',
    'rsync in parallelo (con --split)':
        'rsync processes in parallel (with --split)',
    'divide la cartella in sottocartelle parallele':
        'split the folder into parallel subfolders',
    'limite di banda, es. 20M (KiB/s senza suffisso)':
        'bandwidth limit, e.g. 20M (KiB/s without suffix)',
    'compressione (solo linee lente)':
        'compression (slow links only)',
    'ripresa dei file grandi accodando':
        'resume big files by appending',
    'confronto a checksum invece che data+dimensione':
        'compare by checksum instead of date+size',
    'niente delta (LAN veloce)':
        'no delta (fast LAN)',
    'conserva permessi/proprietari (-a)':
        'keep permissions/owners (-a)',
    'pattern da escludere, ripetibile':
        'pattern to exclude, repeatable',
    'mostra cosa farebbe, senza scrivere':
        'show what would be done, without writing',
    'salta la verifica finale a checksum':
        'skip the final checksum verification',
    'salta il calcolo iniziale della dimensione':
        'skip the initial size calculation',
    'niente --no-inc-recursive (%% meno precisa)':
        'no --no-inc-recursive (%% less accurate)',
    'non chiedere conferme':
        'do not ask for confirmation',
    "variabile d'ambiente con la password della destinazione":
        'environment variable holding the destination password',
    'chiave privata per la destinazione (ssh, sftp)':
        'private key for the destination (ssh, sftp)',
    'server SSH: copia diretta tra i server o ponte tramite questo computer':
        'SSH server: direct server-to-server copy or bridge through this computer',
    'nome della VM come la raggiunge la destinazione (modalità diretta)':
        'name of the VM as the destination reaches it (direct mode)',
    'chiave privata SULLA destinazione per entrare nella VM':
        'private key ON the destination to log into the VM',
    'comando ssh sulla destinazione (predefinito: ssh)':
        'ssh command on the destination (default: ssh)',
    'comando rsync sulla destinazione (predefinito: rsync)':
        'rsync command on the destination (default: rsync)',
    'provider S3 (Other, AWS, Cloudflare, Wasabi, Minio...); chiavi da AWS_ACCESS_KEY_ID e AWS_SECRET_ACCESS_KEY':
        'S3 provider (Other, AWS, Cloudflare, Wasabi, Minio...); keys from AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY',
    'accetta certificati non verificati (FTPS)':
        'accept unverified certificates (FTPS)',
    'percorso di rclone (predefinito: dal PATH)':
        'path of rclone (default: from PATH)',
    'data directory (attiva il preset di esclusioni)':
        'data directory (enables the exclusion preset)',
    'cerca la data directory leggendo config.php':
        'find the data directory by reading config.php',
    'non escludere anteprime, cache, upload':
        'do not exclude previews, caches, uploads',
    'salta il cestino (files_trashbin)':
        'skip the trash bin (files_trashbin)',
    'salta le versioni (files_versions)':
        'skip versions (files_versions)',
    'manutenzione ON durante la copia, poi OFF':
        'maintenance ON during the copy, then OFF',
    "comando occ, es. 'sudo -n -u www-data php /var/www/nextcloud/occ'":
        "occ command, e.g. 'sudo -n -u www-data php /var/www/nextcloud/occ'",
    "Profilo '{name}' non trovato. Profili: {names}":
        "Profile '{name}' not found. Profiles: {names}",
    'La variabile {var} è vuota.':
        'The variable {var} is empty.',
    'Group folders:  sì (__groupfolders)':
        'Group folders:  yes (__groupfolders)',
    'Interruzione: fermo rsync (i file parziali restano per la ripresa)... Premi di nuovo Ctrl+C per uscire subito.':
        'Interrupted: stopping rsync (partial files are kept for resuming)... Press Ctrl+C again to quit immediately.',
    'Calcolo la dimensione (scansione remota)...':
        'Computing the size (remote scan)...',
    'Da scaricare al massimo: {size} in {files} file':
        'At most {size} in {files} files to download',
    'Nextcloud in modalità manutenzione...':
        'Nextcloud in maintenance mode...',
    'Interrotto. Rilancia lo stesso comando per riprendere da dove si era fermato.':
        'Interrupted. Run the same command again to resume where it stopped.',
    'Verifica a checksum (rilegge i dati su entrambi i lati, può richiedere tempo)...':
        'Checksum verification (re-reads the data on both sides, it may take a while)...',
    'cartella log non scrivibile: {err}':
        'log folder not writable: {err}',
    'Errore: {err}':
        'Error: {err}',
    'Nextcloud: data directory {path}':
        'Nextcloud: data directory {path}',
    'Non avviato':
        'Not started',
    'Verifica: {n} file diversi o mancanti. Rilancia il comando per riallinearli.':
        'Verification: {n} files differ or are missing. Run the command again to bring them in line.',
    'Verifica: tutti i file coincidono. ✔':
        'Verification: all files match. ✔',
    'Disattivo la modalità manutenzione...':
        'Turning maintenance mode off...',
    'mostra i rsync locali trovati':
        'show the local rsync installations found',
    "apre l'interfaccia grafica":
        'open the graphical interface',
    'Nextcloud non rilevato ({err})':
        'Nextcloud not detected ({err})',
    'ATTENZIONE: ':
        'WARNING: ',
    '[{label}] {msg} (tentativi: {n}, {dur}) log: {path}':
        '[{label}] {msg} (attempts: {n}, {dur}) log: {path}',
    'ATTENZIONE: impossibile disattivare la manutenzione: {err}':
        'WARNING: could not turn maintenance mode off: {err}',
    'Continuo lo stesso? [s/N] ':
        'Continue anyway? [y/N] ',
    'completato':
        'completed',
    'errore di sintassi o di utilizzo':
        'syntax or usage error',
    'protocollo incompatibile':
        'protocol incompatibility',
    'errore nella selezione di file o cartelle in ingresso/uscita':
        'error selecting input/output files or folders',
    'azione non supportata (opzione non disponibile su uno dei due lati?)':
        'requested action not supported (option missing on one side?)',
    "errore all'avvio del protocollo client-server":
        'error starting the client-server protocol',
    'errore di I/O sul socket (rete caduta?)':
        'socket I/O error (network down?)',
    'errore di I/O su file (disco pieno o permessi?)':
        'file I/O error (disk full or permissions?)',
    'errore nel flusso dati del protocollo (connessione interrotta?)':
        'error in the protocol data stream (connection dropped?)',
    'errore nella diagnostica del programma':
        'errors with program diagnostics',
    'errore nel codice IPC':
        'error in IPC code',
    'interrotto da segnale (annullato)':
        'interrupted by signal (cancelled)',
    'errore restituito da waitpid()':
        'error returned by waitpid()',
    'errore di allocazione memoria':
        'memory allocation error',
    'trasferimento parziale: alcuni file non sono stati letti (permessi?)':
        'partial transfer: some files could not be read (permissions?)',
    'trasferimento parziale: alcuni file sono spariti durante la copia':
        'partial transfer: some files vanished during the copy',
    'raggiunto il limite --max-delete':
        '--max-delete limit reached',
    "timeout durante l'invio/ricezione dati":
        'timeout while sending/receiving data',
    'timeout in attesa della connessione':
        'timeout waiting for the connection',
    'comando non trovato (rsync assente sul server o nel PATH?)':
        'command not found (rsync missing on the server or from PATH?)',
    'errore SSH (host irraggiungibile, autenticazione o chiave host)':
        'SSH error (host unreachable, authentication or host key)',
    'Nessun rsync trovato. Installa con il gestore pacchetti della tua distro, es.:\n Debian/Ubuntu: sudo apt install rsync openssh-client\n Fedora/RHEL: sudo dnf install rsync openssh-clients\n Arch: sudo pacman -S rsync openssh\n openSUSE: sudo zypper install rsync openssh-clients\n Alpine: sudo apk add rsync openssh-client':
        "No rsync found. Install it with your distro's package manager, e.g.:\n Debian/Ubuntu: sudo apt install rsync openssh-client\n Fedora/RHEL: sudo dnf install rsync openssh-clients\n Arch: sudo pacman -S rsync openssh\n openSUSE: sudo zypper install rsync openssh-clients\n Alpine: sudo apk add rsync openssh-client",
    'codice di uscita {rc}':
        'exit code {rc}',
    'Nessun rsync utilizzabile trovato. Su Windows installa UNA di queste opzioni:\n - cwRsync (consigliato, include ssh.exe): https://www.itefix.net/cwrsync\n   oppure: choco install rsync\n - MSYS2: pacman -S rsync openssh\n - WSL: wsl --install, poi nella distro: sudo apt install rsync openssh-client':
        'No usable rsync found. On Windows install ONE of these:\n - cwRsync (recommended, includes ssh.exe): https://www.itefix.net/cwrsync\n   or: choco install rsync\n - MSYS2: pacman -S rsync openssh\n - WSL: wsl --install, then inside the distro: sudo apt install rsync openssh-client',
    'Nessun rsync 3.x trovato. Installa con Homebrew: brew install rsync':
        'No rsync 3.x found. Install it with Homebrew: brew install rsync',
    'I file su storage esterni (SMB, S3...) non sono nella data directory.':
        'Files on external storage (SMB, S3...) are not in the data directory.',
    'Errore rsync {rc}: {text}':
        'rsync error {rc}: {text}',
    'In pausa: riprendendo, rsync continua dai file parziali.':
        'Paused: when resumed, rsync continues from the partial files.',
    'Spazio libero insufficiente in {path}: servono circa {need}, disponibili {free} (i file già presenti non vengono riscaricati).':
        'Not enough free space in {path}: about {need} needed, {free} available (files already present are not downloaded again).',
    'Trovato openrsync (il rsync di sistema di macOS 15.4+), che non supporta --partial-dir, --info=progress2, --log-file e altre opzioni necessarie. Installa rsync 3.x con Homebrew: brew install rsync':
        'Found openrsync (the system rsync of macOS 15.4+), which does not support --partial-dir, --info=progress2, --log-file and other required options. Install rsync 3.x with Homebrew: brew install rsync',
    "Output di 'rsync --version' non riconosciuto: {text}":
        "Unrecognised 'rsync --version' output: {text}",
    'rsync {ver} è troppo vecchio: serve 3.1.0 o successivo (su macOS: brew install rsync).':
        'rsync {ver} is too old: 3.1.0 or later is required (on macOS: brew install rsync).',
    'Limite di banda non valido: usa un numero in KiB/s o con suffisso K/M/G (es. 20M).':
        'Invalid bandwidth limit: use a number in KiB/s or with a K/M/G suffix (e.g. 20M).',
    'Autenticazione rifiutata: controlla utente, chiave privata o password.':
        'Authentication refused: check user, private key or password.',
    "La chiave dell'host è cambiata rispetto a known_hosts (VM reinstallata?). Verifica e poi rimuovi la vecchia voce con: ssh-keygen -R <host>":
        'The host key changed compared to known_hosts (VM reinstalled?). Check it, then remove the old entry with: ssh-keygen -R <host>',
    "Nome host non risolto: prova con l'indirizzo IP.":
        'Host name not resolved: try the IP address.',
    'Connessione rifiutata: SSH non è attivo sulla VM o la porta è sbagliata.':
        'Connection refused: SSH is not running on the VM or the port is wrong.',
    'Host irraggiungibile: rete, firewall o VM spenta.':
        'Host unreachable: network, firewall or VM switched off.',
    'sudo chiede la password: aggiungi sulla VM una regola NOPASSWD per rsync (vedi README) oppure collegati come un utente che può leggere i file.':
        'sudo asks for a password: add a NOPASSWD rule for rsync on the VM (see README) or connect as a user who can read the files.',
    'rsync non è installato sulla VM: installalo (es. sudo apt install rsync).':
        'rsync is not installed on the VM: install it (e.g. sudo apt install rsync).',
    "Permessi della chiave privata troppo larghi: su Linux/macOS chmod 600; con WSL/cwRsync copia la chiave nella home dell'ambiente.":
        "Private key permissions too open: on Linux/macOS chmod 600; with WSL/cwRsync copy the key into that environment's home.",
    'Connessione riuscita, ma rsync non è installato sulla VM.\nInstallalo sulla VM, es.: sudo apt install rsync  (oppure dnf/zypper/apk)':
        'Connected, but rsync is not installed on the VM.\nInstall it on the VM, e.g.: sudo apt install rsync  (or dnf/zypper/apk)',
    "Data directory di Nextcloud non trovata. Indicala a mano (vedi 'datadirectory' in config/config.php). Se è un'installazione Docker o Snap, cerca il volume dei dati sull'host.":
        "Nextcloud data directory not found. Enter it manually (see 'datadirectory' in config/config.php). For a Docker or Snap install, look for the data volume on the host.",
    "ATTENZIONE: sembra attiva la cifratura lato server. I file nella data directory sono cifrati: prima di copiarli decifra con 'occ encryption:decrypt-all' (serve spazio libero) oppure scaricali dal client Nextcloud.":
        "WARNING: server-side encryption seems to be enabled. Files in the data directory are encrypted: decrypt them first with 'occ encryption:decrypt-all' (needs free space) or download them with the Nextcloud client.",
    'Imposta il comando occ, es.:\nsudo -n -u www-data php /var/www/nextcloud/occ\n(Docker: docker exec -u www-data nextcloud php occ ; Snap: sudo -n nextcloud.occ)':
        'Set the occ command, e.g.:\nsudo -n -u www-data php /var/www/nextcloud/occ\n(Docker: docker exec -u www-data nextcloud php occ ; Snap: sudo -n nextcloud.occ)',
    'Destinazione {fs}: date con tolleranza di 1 s, link simbolici saltati, permessi Unix ignorati.':
        'Destination {fs}: 1 s timestamp tolerance, symbolic links skipped, Unix permissions ignored.',
    'FAT32: i file da 4 GiB in su non possono essere scritti e vengono saltati.':
        'FAT32: files of 4 GiB or more cannot be written and are skipped.',
    'I nomi con caratteri non ammessi da Windows (< > : " \\ | ? *) non potranno essere scritti: rsync li segnala nel log e il trasferimento termina «con avvisi».':
        'Names with characters Windows does not allow (< > : " \\ | ? *) cannot be written: rsync reports them in the log and the transfer ends «with warnings».',
    'Con il backend WSL le cartelle di rete UNC (\\\\server\\share) non sono raggiungibili direttamente: mappale come lettera di unità (es. Z:) oppure usa il backend cwRsync.':
        'With the WSL backend UNC network folders (\\\\server\\share) are not directly reachable: map them to a drive letter (e.g. Z:) or use the cwRsync backend.',
    'rsync non trovato: {path}':
        'rsync not found: {path}',
    'rsync non risponde: {cmd}':
        'rsync does not respond: {cmd}',
    "Inserisci l'host (nome o indirizzo IP della VM).":
        'Enter the host (name or IP address of the VM).',
    'Host non valido.':
        'Invalid host.',
    'Nome utente non valido.':
        'Invalid user name.',
    'Porta non valida (1-65535).':
        'Invalid port (1-65535).',
    'La chiave privata non esiste: {path}':
        'The private key does not exist: {path}',
    'Valore non supportato nelle opzioni ssh (apici misti): {value}':
        'Unsupported value in the ssh options (mixed quotes): {value}',
    'Connessione SSH non riuscita: ':
        'SSH connection failed: ',
    'rsync remoto non risponde: ':
        'Remote rsync does not respond: ',
    'La cartella remota non esiste: {path}':
        'The remote folder does not exist: {path}',
    'Impossibile elencare {path}: ':
        'Cannot list {path}: ',
    'Programma non trovato: {path}':
        'Program not found: {path}',
    'Scansione di {path} fallita: ':
        'Scan of {path} failed: ',
    'Comando occ fallito: ':
        'occ command failed: ',
    'Nessuna sorgente selezionata.':
        'No source selected.',
    'Nessuna risposta entro {secs} s: {host}':
        'No answer within {secs} s: {host}',
    'Dettagli:':
        'Details:',
    'Data directory letta da {path}':
        'Data directory read from {path}',
    'config.php trovato in {cfg} senza datadirectory: uso {data}':
        'config.php found in {cfg} without datadirectory: using {data}',
    'Completato con avvisi: ':
        'Completed with warnings: ',
    ' - controlla nel log i file non letti':
        ' - check the log for the files that could not be read',
    'Errore {rc}: {text}':
        'Error {rc}: {text}',
    'Verifica fallita: ':
        'Verification failed: ',
    '{base}/ (file sciolti)':
        '{base}/ (loose files)',
    "SSH funziona ma 'sudo rsync' non parte senza password.":
        "SSH works but 'sudo rsync' does not start without a password.",
    'Data directory {path} non leggibile: {err}':
        'Data directory {path} not readable: {err}',
    'Annullato.':
        'Cancelled.',
    'Completato':
        'Completed',
    'Uscito con {rc} ({text}). Nuovo tentativo {n}/{tot} tra {secs} s...':
        'Exited with {rc} ({text}). Retry {n}/{tot} in {secs} s...',
    ' (prova, nessun file scritto)':
        ' (dry run, no file written)',
    "Permesso negato su {path}. I dati di Nextcloud appartengono di solito a www-data: attiva 'Usa sudo' nel profilo.":
        "Permission denied on {path}. Nextcloud data usually belongs to www-data: enable 'Use sudo' in the profile.",
    'Cartella locale':
        'Local folder',
    'Server SSH (rsync)':
        'SSH server (rsync)',
    'Share SMB / Windows':
        'SMB / Windows share',
    'Export NFS':
        'NFS export',
    'Server SFTP':
        'SFTP server',
    'Server FTP / FTPS':
        'FTP / FTPS server',
    'WebDAV (Nextcloud, ownCloud…)':
        'WebDAV (Nextcloud, ownCloud…)',
    'Object storage S3':
        'S3 object storage',
    'Remote rclone configurato':
        'Configured rclone remote',
    'Per questa destinazione serve rclone (https://rclone.org). Installalo, ad esempio:\n Linux: dal gestore pacchetti (apt/dnf/pacman install rclone)\n macOS: brew install rclone\n Windows: winget install Rclone.Rclone  (oppure scoop/choco install rclone)':
        'This destination needs rclone (https://rclone.org). Install it, for example:\n Linux: from the package manager (apt/dnf/pacman install rclone)\n macOS: brew install rclone\n Windows: winget install Rclone.Rclone  (or scoop/choco install rclone)',
    'errore non classificato (rete o autenticazione?)':
        'uncategorised error (network or authentication?)',
    'cartella non trovata':
        'directory not found',
    'file non trovato':
        'file not found',
    'errore temporaneo (altri tentativi possono risolverlo)':
        'temporary error (more retries may fix it)',
    'errori minori su alcuni file':
        'minor errors on some files',
    'errore fatale (es. account sospeso o permessi)':
        'fatal error (e.g. account suspended or permissions)',
    'superato il limite di trasferimento':
        'transfer limit exceeded',
    'nessun file da trasferire':
        'no files to transfer',
    'superato il limite di durata':
        'duration limit exceeded',
    'superato il limite di errori':
        'error limit exceeded',
    'Protocollo di destinazione non supportato: {scheme}':
        'Unsupported destination protocol: {scheme}',
    'In pausa: riprendendo, i file già completi vengono saltati.':
        'Paused: when resumed, files already complete are skipped.',
    'Destinazione vuota.':
        'Empty destination.',
    'rclone obscure non riuscito: {err}':
        'rclone obscure failed: {err}',
    'Errore rclone {rc}: {text}':
        'rclone error {rc}: {text}',
    'sftp-server non trovato sulla VM: per questa destinazione rclone legge la VM via SFTP. Installa il server OpenSSH completo (es. openssh-sftp-server).':
        'sftp-server not found on the VM: for this destination rclone reads the VM over SFTP. Install the full OpenSSH server (e.g. openssh-sftp-server).',
    'Copia server → server ({mode}): i dati non passano dal disco di questo computer.':
        "Server → server copy ({mode}): the data does not touch this computer's disk.",
    'Le opzioni ssh aggiuntive del profilo (es. ProxyJump) non valgono per rclone.':
        "The profile's extra ssh options (e.g. ProxyJump) do not apply to rclone.",
    'Cartella scrivibile: {path} (filesystem {fs}, liberi {free})':
        'Writable folder: {path} (file system {fs}, {free} free)',
    'Tipo di destinazione sconosciuto: {kind}':
        'Unknown destination type: {kind}',
    'Destinazione: inserisci un host valido.':
        'Destination: enter a valid host.',
    'Destinazione: nome utente non valido.':
        'Destination: invalid user name.',
    'Destinazione: scegli una cartella.':
        'Destination: choose a folder.',
    'Destinazione: il percorso remoto deve essere assoluto (iniziare con /).':
        'Destination: the remote path must be absolute (start with /).',
    'Destinazione SMB: indica almeno il nome della share (es. dati/backup).':
        'SMB destination: enter at least the share name (e.g. data/backup).',
    "Destinazione WebDAV: l'URL deve iniziare con https:// (o http://).":
        'WebDAV destination: the URL must start with https:// (or http://).',
    'Destinazione S3: indica almeno il bucket.':
        'S3 destination: enter at least the bucket.',
    'Destinazione rclone: indica il nome del remote, es. backup:':
        'rclone destination: enter the remote name, e.g. backup:',
    'Trasporto rclone: i file già completi vengono saltati; un file interrotto riparte da capo.':
        'rclone transport: files already complete are skipped; an interrupted file starts over.',
    "L'export NFS {host}:{path} non risulta montato su questo computer. Montarlo richiede i permessi di amministratore, es.:\nsudo mount -t nfs {host}:{path} /mnt/backup\npoi scegli /mnt/backup come cartella locale.":
        'The NFS export {host}:{path} does not seem to be mounted on this computer. Mounting it needs administrator rights, e.g.:\nsudo mount -t nfs {host}:{path} /mnt/backup\nthen choose /mnt/backup as the local folder.',
    'In alternativa monta la share e scegli la cartella montata come destinazione locale.':
        'Alternatively mount the share and choose the mounted folder as a local destination.',
    'La cartella non è scrivibile: {path}':
        'The folder is not writable: {path}',
    'Destinazione raggiungibile, rsync presente, liberi {free}':
        'Destination reachable, rsync present, {free} free',
    'Modalità: {mode}':
        'Mode: {mode}',
    'Destinazione raggiungibile via rclone {ver}':
        'Destination reachable via rclone {ver}',
    'Nessun hash in comune tra sorgente e destinazione: confronto per dimensione. Per confrontare il contenuto attiva «Decidi cosa copiare con checksum».':
        'No common hash between source and destination: comparing by size. To compare contents enable «Decide what to copy by checksum».',
    'Scrivo direttamente sulla share montata: {path}':
        'Writing directly to the mounted share: {path}',
    'Attenzione: nessun agente SSH attivo. Carica la chiave con «ssh-add» oppure indica una chiave sulla destinazione, altrimenti la destinazione non potrà autenticarsi sulla VM.':
        'Warning: no SSH agent running. Load the key with «ssh-add» or set a key on the destination, otherwise the destination cannot authenticate to the VM.',
    'Lettura dalla VM con sudo tramite: {cmd}':
        'Reading the VM with sudo through: {cmd}',
    'diretta':
        'direct',
    'ponte tramite tunnel SSH':
        'bridge through an SSH tunnel',
    'Destinazione SSH non utilizzabile: ':
        'SSH destination not usable: ',
    'Destinazione non raggiungibile: ':
        'Destination not reachable: ',
    'diretta (la destinazione raggiunge la VM)':
        'direct (the destination reaches the VM)',
    'ponte tramite tunnel SSH (la destinazione non raggiunge la VM)':
        'bridge through an SSH tunnel (the destination cannot reach the VM)',
    'In coda':
        'Queued',
    'In corso':
        'Running',
    'Riprovo…':
        'Retrying…',
    'In pausa':
        'Paused',
    '✔ Completato':
        '✔ Completed',
    '⚠ Con avvisi':
        '⚠ With warnings',
    '✖ Fallito':
        '✖ Failed',
    'Annullato':
        'Cancelled',
    'Elemento':
        'Item',
    'Destinazione':
        'Destination',
    'Dimensione':
        'Size',
    'Avanzamento':
        'Progress',
    'Velocità':
        'Speed',
    'Tempo rimasto':
        'Time left',
    'Stato':
        'Status',
    'File corrente':
        'Current file',
    'non connesso':
        'not connected',
    'Caricamento in corso':
        'Loading',
    'Cartella superiore':
        'Parent folder',
    'Cartella superiore (Backspace)':
        'Parent folder (Backspace)',
    'Home remota':
        'Remote home',
    "Cartella iniziale dell'utente SSH":
        'Home folder of the SSH user',
    'Aggiorna':
        'Refresh',
    "Aggiorna l'elenco (F5)":
        'Refresh the list (F5)',
    '/percorso/sulla/vm':
        '/path/on/the/vm',
    'Percorso remoto':
        'Remote path',
    'Percorso remoto: scrivilo e premi Invio (Ctrl+L per arrivarci dalla tastiera)':
        'Remote path: type it and press Enter (Ctrl+L to get there with the keyboard)',
    'Data directory Nextcloud':
        'Nextcloud data directory',
    'Vai alla data directory di Nextcloud (rilevala nella scheda Nextcloud)':
        'Go to the Nextcloud data directory (detect it in the Nextcloud tab)',
    'File remoti':
        'Remote files',
    'Invio o doppio clic per aprire una cartella. Trascina a destra, premi Ctrl+D o «Scarica» per scaricare. Menu contestuale: tasto destro o Maiusc+F10.':
        'Enter or double-click to open a folder. Drag to the right, press Ctrl+D or «Download» to download. Context menu: right click or Shift+F10.',
    '{dirs} cartelle, {files} file ({size} in questa cartella)':
        '{dirs} folders, {files} files ({size} in this folder)',
    'Impossibile aprire la cartella remota':
        'Cannot open the remote folder',
    'Scarica in…':
        'Download to…',
    'Calcola dimensione (con esclusioni attive)':
        'Compute size (with active exclusions)',
    'Copia percorso':
        'Copy path',
    'Destinazioni salvate':
        'Saved destinations',
    'Scegli una destinazione salvata':
        'Choose a saved destination',
    'Indirizzo rapido':
        'Quick address',
    'Scrivi la destinazione come indirizzo e premi Invio: compila i campi da solo. Esempi: utente@server:/srv/backup, smb://nas/share/cartella, sftp://, ftpes://, webdavs://, s3://, rclone:remote:percorso':
        'Type the destination as an address and press Enter: the fields fill in by themselves. Examples: user@server:/srv/backup, smb://nas/share/folder, sftp://, ftpes://, webdavs://, s3://, rclone:remote:path',
    '&Server':
        '&Server',
    'Nome o indirizzo IP del server di destinazione':
        'Name or IP address of the destination server',
    'predefinita':
        'default',
    'P&orta':
        'P&ort',
    'Porta del servizio; «predefinita» usa quella standard':
        'Service port; «default» uses the standard one',
    '&URL WebDAV':
        'WebDAV &URL',
    'Indirizzo del server WebDAV, es. https://cloud.example.com':
        'Address of the WebDAV server, e.g. https://cloud.example.com',
    '&Tipo di server':
        'Server &type',
    'Tipo di server WebDAV: con nextcloud/owncloud si conservano date e checksum':
        'WebDAV server type: with nextcloud/owncloud dates and checksums are preserved',
    'U&tente':
        'U&ser',
    'Utente sul server di destinazione':
        'User on the destination server',
    'Pass&word':
        'Pass&word',
    'Password: resta solo in memoria, non viene mai salvata':
        'Password: kept in memory only, never saved',
    'chiave privata (opzionale)':
        'private key (optional)',
    'C&hiave':
        '&Key',
    'Chiave privata':
        'Private key',
    'Chiave privata per entrare nella destinazione':
        'Private key to log into the destination',
    '&Dominio':
        '&Domain',
    'Dominio Windows/Active Directory (opzionale)':
        'Windows/Active Directory domain (optional)',
    'Ci&fratura':
        'En&cryption',
    'Cifratura della connessione FTP':
        'FTP connection encryption',
    'Accetta certificati non verificati (self-signed)':
        'Accept unverified certificates (self-signed)',
    'Solo per server interni con certificato autofirmato':
        'Only for internal servers with a self-signed certificate',
    '&Provider S3':
        'S3 &provider',
    'Fornitore S3 (Other per MinIO, Ceph, Garage e altri compatibili)':
        'S3 provider (Other for MinIO, Ceph, Garage and other compatible ones)',
    '&Endpoint':
        '&Endpoint',
    'Endpoint S3, es. https://s3.example.com (vuoto per AWS)':
        'S3 endpoint, e.g. https://s3.example.com (empty for AWS)',
    'Re&gione':
        'Re&gion',
    'Regione S3, es. eu-south-1 (opzionale)':
        'S3 region, e.g. eu-south-1 (optional)',
    'Access &key':
        'Access &key',
    "Access key ID; vuoto = credenziali dall'ambiente (AWS_*)":
        'Access key ID; empty = credentials from the environment (AWS_*)',
    'Secret ke&y':
        'Secret ke&y',
    'Secret access key: resta solo in memoria':
        'Secret access key: kept in memory only',
    '&Remote rclone':
        'rclone &remote',
    'Nome di un remote configurato con «rclone config», es. backup:':
        'Name of a remote configured with «rclone config», e.g. backup:',
    '&Percorso':
        'Pat&h',
    'Cartella sulla destinazione. SMB: share/cartella; S3: bucket/cartella; SSH/NFS: percorso assoluto':
        'Folder on the destination. SMB: share/folder; S3: bucket/folder; SSH/NFS: absolute path',
    '&Modalità':
        '&Mode',
    'Come la destinazione raggiunge la VM. In entrambi i casi i dati non vengono scritti sul disco di questo computer':
        "How the destination reaches the VM. In both cases the data is not written to this computer's disk",
    'VM vista dalla destinazione':
        'VM as seen by the destination',
    'Nome o IP della VM come lo raggiunge la destinazione (vuoto = lo stesso usato da qui)':
        'Name or IP of the VM as the destination reaches it (empty = the same one used from here)',
    'Chiave sulla destinazione':
        'Key on the destination',
    'Percorso di una chiave privata SULLA destinazione per entrare nella VM. Vuoto = si inoltra il tuo agente SSH (ssh-add)':
        'Path of a private key ON the destination to log into the VM. Empty = your SSH agent is forwarded (ssh-add)',
    'rsync sulla destinazione':
        'rsync on the destination',
    'Comando rsync sul server di destinazione':
        'rsync command on the destination server',
    'Trascina qui gli elementi dal pannello remoto, oppure premi Ctrl+D.':
        'Drop items from the remote pane here, or press Ctrl+D.',
    'Chiave privata SSH':
        'SSH private key',
    '(nuova destinazione)':
        '(new destination)',
    'Salva destinazione':
        'Save destination',
    'Nome:':
        'Name:',
    'Destinazione «{name}» salvata (senza password).':
        'Destination «{name}» saved (without password).',
    'Tipo di destinazione':
        'Destination type',
    'Dove finiscono i file: questo computer, una share di rete o un altro server. I dati vanno direttamente a destinazione, senza essere salvati qui e poi ricopiati.':
        'Where the files go: this computer, a network share or another server. Data goes straight to the destination, without being saved here and copied again.',
    'Cartella locale superiore':
        'Parent local folder',
    'Cartella locale di destinazione':
        'Local destination folder',
    'Cartella locale di destinazione: i download finiscono qui. Scrivi un percorso e premi Invio.':
        'Local destination folder: downloads end up here. Type a path and press Enter.',
    'File locali':
        'Local files',
    'Invio o doppio clic per aprire una cartella. Rilascia qui gli elementi trascinati dal pannello remoto: finiscono nella cartella sotto il mouse o in quella aperta.':
        'Enter or double-click to open a folder. Drop here the items dragged from the remote pane: they go into the folder under the mouse or into the open one.',
    'Spazio libero: {free} su {total}':
        'Free space: {free} of {total}',
    '{free} liberi':
        '{free} free',
    'Cartella di destinazione':
        'Destination folder',
    'Nuova cartella':
        'New folder',
    '{pct} per cento':
        '{pct} percent',
    'Leggi i file con &sudo (necessario per i dati di Nextcloud di www-data)':
        'Read files with &sudo (needed for Nextcloud data owned by www-data)',
    'Usa sudo':
        'Use sudo',
    "Avvia rsync sulla VM con 'sudo -n rsync': serve una regola NOPASSWD in sudoers (vedi README)":
        "Run rsync on the VM with 'sudo -n rsync': needs a NOPASSWD rule in sudoers (see README)",
    '&Nome':
        '&Name',
    'Nome del sito, come nel Site Manager di FileZilla':
        'Site name, as in the FileZilla Site Manager',
    '&Host':
        '&Host',
    'Nome o indirizzo IP della VM (anche un alias di ~/.ssh/config)':
        'Name or IP address of the VM (an alias from ~/.ssh/config works too)',
    '&Porta':
        '&Port',
    'Porta SSH, di solito 22':
        'SSH port, usually 22',
    '&Utente':
        '&User',
    "Utente SSH. Vuoto = quello di ~/.ssh/config o l'utente locale":
        'SSH user. Empty = the one from ~/.ssh/config or the local user',
    '&Chiave privata':
        'Private &key',
    'Chiave privata (es. ~/.ssh/id_ed25519). Vuoto = chiavi predefinite o ssh-agent':
        'Private key (e.g. ~/.ssh/id_ed25519). Empty = default keys or ssh-agent',
    'Comando s&udo':
        's&udo command',
    'Comando rsync remoto quando sudo è attivo':
        'Remote rsync command when sudo is enabled',
    'C&ifrario SSH':
        'SSH c&ipher',
    'Cifrario SSH. aes128-gcm è il più veloce su CPU con AES-NI; vuoto = predefinito':
        'SSH cipher. aes128-gcm is the fastest on CPUs with AES-NI; empty = default',
    '&Opzioni ssh':
        'ssh &options',
    'Opzioni ssh aggiuntive, es. -o ProxyJump=bastione':
        'Extra ssh options, e.g. -o ProxyJump=bastion',
    'Cartella i&niziale':
        'S&tart folder',
    'Cartella remota aperta dopo la connessione (vuoto = home)':
        'Remote folder opened after connecting (empty = home)',
    '&Data dir Nextcloud':
        'Nextcloud &data dir',
    'Data directory di Nextcloud: attiva il preset di esclusioni (si può rilevare)':
        'Nextcloud data directory: enables the exclusion preset (can be detected)',
    'Comando o&cc':
        'o&cc command',
    'Comando occ, es. sudo -n -u www-data php /var/www/nextcloud/occ':
        'occ command, e.g. sudo -n -u www-data php /var/www/nextcloud/occ',
    'Con questo rsync (Windows) si usano solo chiavi SSH: password non supportata.':
        'With this rsync (Windows) only SSH keys work: passwords are not supported.',
    'Gestione siti':
        'Site manager',
    'Siti salvati':
        'Saved sites',
    'Siti salvati. Invio o doppio clic per connettersi.':
        'Saved sites. Enter or double-click to connect.',
    ' (copia)':
        ' (copy)',
    'rsync locale':
        'Local rsync',
    'rsync trovati':
        'rsync found',
    'vuoto = ricerca automatica':
        'empty = automatic search',
    'vuoto = ssh dello stesso pacchetto di rsync':
        'empty = ssh from the same package as rsync',
    '&Preferenza':
        '&Preference',
    'Preferenza di backend. Su Windows: cwRsync o MSYS2 usano il loro ssh.exe, WSL usa ssh e chiavi della distro Linux':
        'Backend preference. On Windows: cwRsync or MSYS2 use their own ssh.exe, WSL uses the ssh and keys of the Linux distro',
    '&rsync personalizzato':
        'Custom &rsync',
    'Percorso di rsync da usare al posto di quello trovato (es. /opt/homebrew/bin/rsync)':
        'Path of the rsync to use instead of the detected one (e.g. /opt/homebrew/bin/rsync)',
    '&ssh personalizzato':
        'Custom &ssh',
    'Percorso del client ssh da usare':
        'Path of the ssh client to use',
    'Ricerca in corso…':
        'Searching…',
    'Informazioni su {app}':
        'About {app}',
    'Icona del programma':
        'Application icon',
    'Changelog':
        'Changelog',
    'Scarica':
        'Download',
    'Scarica gli elementi selezionati a sinistra nella cartella locale aperta a destra (Ctrl+D)':
        'Download the items selected on the left into the local folder open on the right (Ctrl+D)',
    'Coda trasferimenti':
        'Transfer queue',
    'Log':
        'Log',
    'Messaggi del programma e riepiloghi di rsync':
        'Program messages and rsync summaries',
    'Stato della connessione':
        'Connection status',
    'Avanzamento complessivo della coda':
        'Overall queue progress',
    '{app} {ver} avviato. Log dei trasferimenti in {path}':
        '{app} {ver} started. Transfer logs in {path}',
    '&File':
        '&File',
    'Gestione siti…':
        'Site manager…',
    'Esci':
        'Quit',
    '&Visualizza':
        '&View',
    'Tema':
        'Theme',
    'Lingua / Language':
        'Lingua / Language',
    'Animazioni':
        'Animations',
    'Brevi dissolvenze quando cambia il contenuto dei pannelli':
        'Short fades when the pane contents change',
    '&Strumenti':
        '&Tools',
    'rsync locale…':
        'Local rsync…',
    'Apri cartella dei log':
        'Open the log folder',
    '&Aiuto':
        '&Help',
    'Guida rapida':
        'Quick guide',
    'Informazioni…':
        'About…',
    'utente':
        'user',
    'Usa s&udo':
        'Use s&udo',
    "Legge i file con 'sudo -n rsync' (serve per i dati Nextcloud di www-data)":
        "Reads files with 'sudo -n rsync' (needed for Nextcloud data owned by www-data)",
    'Gestione siti (Ctrl+S)':
        'Site manager (Ctrl+S)',
    'Connetti':
        'Connect',
    'Avvia subito':
        'Start immediately',
    'Avvia la coda appena aggiungi un download':
        'Start the queue as soon as you add a download',
    'La coda è vuota.\nSeleziona file o cartelle nel pannello remoto a sinistra e trascinali a destra, oppure premi Ctrl+D.':
        'The queue is empty.\nSelect files or folders in the remote pane on the left and drag them to the right, or press Ctrl+D.',
    '&Trasferimenti simultanei':
        '&Simultaneous transfers',
    'Quanti rsync insieme. Su LAN veloce 3-4 sfruttano più core per la cifratura SSH. Con una sola cartella grande attiva anche «Dividi le cartelle».':
        'How many rsync processes at once. On a fast LAN 3-4 use more cores for SSH encryption. With a single big folder also enable «Split folders».',
    '&Dividi le cartelle in sottocartelle parallele':
        'Split folders into parallel su&bfolders',
    'Ogni sottocartella diventa un trasferimento a sé (più grandi prima), così i rsync simultanei lavorano davvero in parallelo':
        'Each subfolder becomes its own transfer (largest first), so simultaneous rsync processes really work in parallel',
    'nessun limite':
        'no limit',
    '&Limite di banda':
        '&Bandwidth limit',
    'Limite di banda per ogni rsync: numero in KiB/s o con suffisso K/M/G (es. 20M). Utile per non saturare la rete o il disco della VM in produzione':
        'Bandwidth limit for each rsync: a number in KiB/s or with a K/M/G suffix (e.g. 20M). Useful to avoid saturating the network or the disk of a production VM',
    '&Compressione (zstd/lz4 se disponibili)':
        '&Compression (zstd/lz4 when available)',
    'Utile solo su linee lente (VPN, Internet). In LAN rallenta; foto e video non si comprimono':
        'Useful only on slow links (VPN, Internet). On a LAN it slows things down; photos and videos do not compress',
    'Scansione completa prima di copiare (% &precisa)':
        'Full scan before copying (&accurate %)',
    "--no-inc-recursive: la percentuale è precisa ma l'avvio è più lento con milioni di file":
        '--no-inc-recursive: the percentage is accurate but start-up is slower with millions of files',
    'Ripresa &accodando ai file parziali':
        'Resume by appending to partial &files',
    '--append-verify: per file enormi (VM, video) riprende in coda e verifica alla fine':
        '--append-verify: for huge files (VMs, videos) resumes at the end and verifies when done',
    'Copia senza delta (LAN &veloce)':
        'Copy without delta (fast &LAN)',
    '--whole-file: non calcola le differenze, conviene in LAN gigabit o più veloce':
        '--whole-file: skips the difference calculation, worth it on gigabit or faster LANs',
    'Pre-alloca lo spazio dei file':
        'Pre-allocate file space',
    '--preallocate: meno frammentazione sul disco locale':
        '--preallocate: less fragmentation on the local disk',
    '&Verifica a checksum al termine':
        '&Verify with checksum when done',
    'Dopo la copia rilegge tutto su entrambi i lati e segnala i file diversi (sola lettura)':
        'After the copy re-reads everything on both sides and reports differing files (read-only)',
    'Decidi cosa copiare con c&hecksum':
        'Decide what to copy by c&hecksum',
    '--checksum: confronta il contenuto invece di data+dimensione. Molto più lento':
        '--checksum: compares content instead of date+size. Much slower',
    'Conserva permessi e proprietari (-a)':
        'Keep permissions and owners (-a)',
    'Di solito non serve per un recupero: i file diventano tuoi con permessi standard':
        'Usually not needed for a recovery: files become yours with standard permissions',
    'Conserva ACL e attributi estesi':
        'Keep ACLs and extended attributes',
    '-A -X: solo tra filesystem Linux che li supportano':
        '-A -X: only between Linux file systems that support them',
    'P&rova (non scrive nulla)':
        'D&ry run (writes nothing)',
    '--dry-run: mostra cosa verrebbe copiato':
        '--dry-run: shows what would be copied',
    'Tentati&vi in caso di errore':
        'Retr&ies on error',
    'Quante volte riprovare dopo rete caduta, timeout o SSH interrotto':
        'How many times to retry after a dropped network, timeout or interrupted SSH',
    'Attesa iniziale tra i tentativi':
        'Initial wait between retries',
    'Raddoppia a ogni tentativo, fino a 5 minuti':
        'Doubles at every attempt, up to 5 minutes',
    'Timeout di I/&O':
        'I/&O timeout',
    '--timeout: dopo quanti secondi senza dati la connessione si considera persa (0 = mai)':
        '--timeout: after how many seconds without data the connection is considered lost (0 = never)',
    'un pattern per riga, es. *.tmp':
        'one pattern per line, e.g. *.tmp',
    '&Esclusioni personalizzate':
        'Custom &exclusions',
    'Esclusioni personalizzate':
        'Custom exclusions',
    'Pattern da escludere (sintassi --exclude di rsync), uno per riga':
        'Patterns to exclude (rsync --exclude syntax), one per line',
    'opzioni rsync aggiuntive (esperti)':
        'extra rsync options (experts)',
    'Opzioni a&ggiuntive':
        'Extra o&ptions',
    'Opzioni aggiuntive':
        'Extra options',
    'Aggiunte in fondo al comando rsync, es. --max-size=10G':
        'Appended to the rsync command, e.g. --max-size=10G',
    'data directory (vuoto = rileva da config.php)':
        'data directory (empty = detect from config.php)',
    '&Data directory':
        '&Data directory',
    'Data directory':
        'Data directory',
    'Data directory di Nextcloud. Vuoto: la cerco leggendo config/config.php nei percorsi più comuni':
        'Nextcloud data directory. Empty: I look for it by reading config/config.php in the most common paths',
    'Utenti Nextcloud':
        'Nextcloud users',
    'Spunta gli utenti da scaricare (barra spaziatrice)':
        'Tick the users to download (space bar)',
    'Collegati e premi «Rileva».':
        'Connect and press «Detect».',
    'Escludi anteprime, cache e upload incompleti':
        'Exclude previews, caches and incomplete uploads',
    'Salta appdata_*, <utente>/cache, <utente>/uploads e i file *.part: sono rigenerabili o temporanei e spesso pesano decine di GB':
        'Skips appdata_*, <user>/cache, <user>/uploads and *.part files: they are regenerable or temporary and often weigh tens of GB',
    'Includi le versioni precedenti (files_versions)':
        'Include previous versions (files_versions)',
    'Includi il cestino (files_trashbin)':
        'Include the trash bin (files_trashbin)',
    'Includi le Group folders':
        'Include Group folders',
    'Comando occ':
        'occ command',
    'Comando occ sulla VM. Docker: docker exec -u www-data nextcloud php occ ; Snap: sudo -n nextcloud.occ':
        'occ command on the VM. Docker: docker exec -u www-data nextcloud php occ ; Snap: sudo -n nextcloud.occ',
    "Attivala all'avvio della coda e disattivala alla fine":
        'Turn it on when the queue starts and off at the end',
    'ERRORE - {title}: {msg}':
        'ERROR - {title}: {msg}',
    'La lingua cambierà al prossimo avvio. Riavviare ora?':
        'The language will change at the next start. Restart now?',
    'Coda: {pct}%':
        'Queue: {pct}%',
    'Connessione…':
        'Connecting…',
    'Disconnesso.':
        'Disconnected.',
    'Preparo la destinazione {dest}…':
        'Preparing the destination {dest}…',
    'Prova in corso…':
        'Testing…',
    'Calcolo della dimensione in corso…':
        'Computing the size…',
    'ATTENZIONE':
        'WARNING',
    'Si è verificato un errore imprevisto. Il programma prova a continuare.\n\nDettagli salvati in:\n{path}':
        'An unexpected error occurred. The program will try to continue.\n\nDetails saved in:\n{path}',
    'Nome':
        'Name',
    'Modificato':
        'Modified',
    'Permessi':
        'Permissions',
    'cartella':
        'folder',
    'Scarica nella cartella locale aperta':
        'Download into the open local folder',
    'Salva':
        'Save',
    'Salva questa destinazione (le password non vengono salvate)':
        'Save this destination (passwords are not saved)',
    'Elimina':
        'Delete',
    'Elimina la destinazione salvata scelta':
        'Delete the chosen saved destination',
    'Compila':
        'Fill in',
    "Compila i campi dall'indirizzo":
        'Fill in the fields from the address',
    'Sfoglia…':
        'Browse…',
    'Scegli il file della chiave privata':
        'Choose the private key file',
    'FTPS esplicito (consigliato)':
        'Explicit FTPS (recommended)',
    'FTPS implicito':
        'Implicit FTPS',
    'Nessuna cifratura (sconsigliato)':
        'No encryption (not recommended)',
    'Automatica: diretta se possibile, altrimenti ponte':
        'Automatic: direct if possible, otherwise bridge',
    'Diretta: la destinazione si collega alla VM':
        'Direct: the destination connects to the VM',
    'Ponte: tunnel SSH attraverso questo computer':
        'Bridge: SSH tunnel through this computer',
    'Prova destinazione':
        'Test destination',
    'Controlla che la destinazione sia raggiungibile e scrivibile, e quale metodo verrà usato':
        'Check that the destination is reachable and writable, and which method will be used',
    'Home locale':
        'Local home',
    'La tua cartella home':
        'Your home folder',
    'Crea una nuova cartella qui':
        'Create a new folder here',
    'Scegli cartella':
        'Choose folder',
    'Scegli la cartella di destinazione':
        'Choose the destination folder',
    'Apri nel file manager':
        'Open in file manager',
    'Apri la cartella nel file manager del sistema':
        'Open the folder in the system file manager',
    'La cartella non esiste: {path}':
        'The folder does not exist: {path}',
    'Sorgente: {src}':
        'Source: {src}',
    'Destinazione: {dst}':
        'Destination: {dst}',
    'Coda':
        'Queue',
    'Collegati prima alla VM.':
        'Connect to the VM first.',
    '[{label}] {msg} - tentativi {n}, durata {dur}. Log rsync: {path}':
        '[{label}] {msg} - attempts {n}, duration {dur}. rsync log: {path}',
    '[{label}] ERRORE: {msg}':
        '[{label}] ERROR: {msg}',
    'Nuovo':
        'New',
    'Crea un nuovo sito':
        'Create a new site',
    'Duplica':
        'Duplicate',
    'Copia il sito selezionato':
        'Copy the selected site',
    'Elimina il sito selezionato':
        'Delete the selected site',
    'Chiudi':
        'Close',
    'Chiudi senza connettersi':
        'Close without connecting',
    'Salva i siti':
        'Save the sites',
    'Salva e connetti':
        'Save and connect',
    'Salva e connettiti al sito selezionato':
        'Save and connect to the selected site',
    'Due siti hanno lo stesso nome: rinominane uno.':
        'Two sites have the same name: rename one.',
    'rsync trovati su questo computer':
        'rsync installations found on this computer',
    "Il primo dell'elenco è quello usato in automatico.":
        'The first one in the list is used automatically.',
    'Automatico':
        'Automatic',
    'Nativo (Linux/macOS)':
        'Native (Linux/macOS)',
    'Log: {path}':
        'Log: {path}',
    'Non connesso':
        'Not connected',
    'Automatica (lingua del sistema)':
        'Automatic (system language)',
    'Porta SSH':
        'SSH port',
    'Chiave privata SSH. Vuoto = chiavi predefinite o ssh-agent':
        'SSH private key. Empty = default keys or ssh-agent',
    'Avvia coda':
        'Start queue',
    'Avvia i trasferimenti in coda':
        'Start the queued transfers',
    'Pausa':
        'Pause',
    'Riprendi':
        'Resume',
    'Annulla':
        'Cancel',
    'Rimuovi conclusi':
        'Remove finished',
    'Toglie dalla lista i trasferimenti completati o annullati':
        'Remove completed or cancelled transfers from the list',
    'Apri log':
        'Open log',
    "Apre il log rsync dell'elemento selezionato (elenco completo dei file copiati)":
        'Open the rsync log of the selected item (full list of copied files)',
    'Rileva':
        'Detect',
    'Trova data directory e utenti, e controlla se è attiva la cifratura lato server':
        'Find data directory and users, and check whether server-side encryption is enabled',
    'Scarica gli utenti spuntati':
        'Download ticked users',
    'Scarica gli utenti spuntati in <cartella locale>/nextcloud-<host>/<utente>':
        'Download the ticked users into <local folder>/nextcloud-<host>/<user>',
    '<b>Modalità manutenzione</b> (blocca gli utenti: copia coerente)':
        '<b>Maintenance mode</b> (locks users out: consistent copy)',
    'Attiva':
        'Turn on',
    'occ maintenance:mode --on':
        'occ maintenance:mode --on',
    'Disattiva':
        'Turn off',
    'occ maintenance:mode --off':
        'occ maintenance:mode --off',
    'La lingua cambierà al prossimo avvio.':
        'The language will change at the next start.',
    "Nessun log per l'elemento selezionato (non ancora avviato?)":
        'No log for the selected item (not started yet?)',
    'rsync locale: {ver} [{kind}] {label}':
        'Local rsync: {ver} [{kind}] {label}',
    'rsync non disponibile':
        'rsync not available',
    'Disconnetti':
        'Disconnect',
    'Connesso a {host}. rsync remoto: {ver}':
        'Connected to {host}. Remote rsync: {ver}',
    'Connesso a {host}':
        'Connected to {host}',
    'Connessione non riuscita':
        'Connection failed',
    'Download':
        'Download',
    'Seleziona prima file o cartelle nel pannello remoto.':
        'Select files or folders in the remote pane first.',
    '1 elemento aggiunto alla coda':
        '1 item added to the queue',
    '{n} elementi aggiunti alla coda':
        '{n} items added to the queue',
    'Collegati prima alla VM: la prova controlla anche il percorso tra la VM e la destinazione.':
        'Connect to the VM first: the test also checks the path between the VM and the destination.',
    'Destinazione pronta ✔':
        'Destination ready ✔',
    'In coda: {src} -> {dst}':
        'Queued: {src} -> {dst}',
    '{path}: {size} in {files} file':
        '{path}: {size} in {files} files',
    'Totale: {size} in {files} file (esclusioni attive applicate)':
        'Total: {size} in {files} files (active exclusions applied)',
    'Coda terminata: {n} trasferimenti falliti. Seleziona e premi Riprendi per ritentare.':
        'Queue finished: {n} transfers failed. Select them and press Resume to retry.',
    'Verifica a checksum di {n} trasferimenti (rilegge i dati, può richiedere tempo)…':
        'Checksum verification of {n} transfers (re-reads the data, it may take a while)…',
    'Verifica a checksum in corso…':
        'Checksum verification running…',
    'Nextcloud: {n} utenti trovati':
        'Nextcloud: {n} users found',
    'Collegati e premi prima «Rileva».':
        'Connect and press «Detect» first.',
    'Nessun utente spuntato.':
        'No user ticked.',
    'Manutenzione':
        'Maintenance',
    'Uscire?':
        'Quit?',
    'Errore imprevisto: {err}\nDettagli in {path}':
        'Unexpected error: {err}\nDetails in {path}',
    'collegamento':
        'link',
    'file':
        'file',
    'Indirizzo non valido':
        'Invalid address',
    'Esito: {msg} (tentativi: {n})':
        'Result: {msg} (attempts: {n})',
    'Manutenzione automatica richiesta ma il comando occ è vuoto: proseguo senza.':
        'Automatic maintenance requested but the occ command is empty: continuing without it.',
    'Nuovo sito {n}':
        'New site {n}',
    'Elimina sito':
        'Delete site',
    'Eliminare il sito «{name}»?':
        'Delete the site «{name}»?',
    'Impossibile salvare la configurazione: {err}':
        'Cannot save the configuration: {err}',
    'Limite di banda':
        'Bandwidth limit',
    'solo chiavi SSH':
        'SSH keys only',
    'Connessione':
        'Connection',
    'Ci sono trasferimenti in corso: metterli in pausa e disconnettersi?':
        'Transfers are running: pause them and disconnect?',
    'Divido {path} in sottocartelle…':
        'Splitting {path} into subfolders…',
    'Prova destinazione: ':
        'Destination test: ',
    'Spazio su disco':
        'Disk space',
    'Dimensione: ':
        'Size: ',
    'Totale: {size}':
        'Total: {size}',
    'Verifica':
        'Verification',
    'Coda completata ✔':
        'Queue completed ✔',
    'Nextcloud: cifratura lato server':
        'Nextcloud: server-side encryption',
    'Manutenzione attivata: {out}':
        'Maintenance turned on: {out}',
    'Manutenzione disattivata: {out}':
        'Maintenance turned off: {out}',
    'Nextcloud: manutenzione ATTIVA':
        'Nextcloud: maintenance ON',
    'Nextcloud: manutenzione disattivata':
        'Nextcloud: maintenance off',
    'Disattivo la manutenzione: {out}':
        'Turning maintenance off: {out}',
    'Attivo la modalità manutenzione prima di iniziare…':
        'Turning maintenance mode on before starting…',
    '(senza nome)':
        '(no name)',
    'Verifica completata: tutti i file coincidono ✔':
        'Verification completed: all files match ✔',
    'Tutto scaricato e verificato ✔':
        'Everything downloaded and verified ✔',
    'Data directory: <b>{path}</b> - {n} utenti':
        'Data directory: <b>{path}</b> - {n} users',
    'Impossibile disattivarla: {err}':
        'Could not turn it off: {err}',
    'Divisione cartella':
        'Folder split',
    '[{label}] dimensione non calcolata: {err}':
        '[{label}] size not computed: {err}',
    '{label}: {n} file diversi o mancanti':
        '{label}: {n} files differ or are missing',
    'Seleziona gli elementi e premi Riprendi per riallinearli.':
        'Select the items and press Resume to bring them in line.',
    'Build {date}':
        'Build {date}',
    'Segui il sistema':
        'Follow the system',
    'Chiaro':
        'Light',
    'Intermedio':
        'Medium',
    'Scuro':
        'Dark',
    'Alto contrasto':
        'High contrast',
    'vuoto = rclone dal PATH':
        'empty = rclone from PATH',
    'r&clone':
        'r&clone',
    'Percorso di rclone, usato per FTP, SFTP, WebDAV, S3 e SMB non montate':
        'Path of rclone, used for FTP, SFTP, WebDAV, S3 and unmounted SMB',
    'rclone: niente ripresa dei file grandi (ripartono da capo)':
        'rclone: no resume for large files (they start over)',
    'rclone: dimensione da cui un file usa la ripresa (predefinita 64)':
        'rclone: size from which a file uses resume (default 64)',
    'File da {mb} MiB in su: ripresa dal punto esatto ({method}); file più piccoli: rclone.':
        'Files of {mb} MiB and up: resume from the exact point ({method}); smaller files: rclone.',
    'Elenco dei file grandi non riuscito: {err}':
        'Listing of large files failed: {err}',
    'Ripresa dei file grandi: sì ({method})':
        'Resume for large files: yes ({method})',
    'Ripresa dei file grandi: non disponibile per questa destinazione, un file interrotto riparte da capo.':
        'Resume for large files: not available for this destination, an interrupted file starts over.',
    'Completato con ripresa: {name}':
        'Completed with resume: {name}',
    'Ripresa dei file grandi non disponibile: {err}':
        'Resume for large files not available: {err}',
    'In pausa: riprendendo, i file grandi continuano dal punto in cui erano.':
        'Paused: when resumed, large files continue from where they stopped.',
    'Ripresa di {name} da {done} su {total}':
        'Resuming {name} from {done} of {total}',
    'Lettura dalla VM interrotta (rclone cat).':
        'Reading from the VM was interrupted (rclone cat).',
    '{name}: {err}':
        '{name}: {err}',
    '{name}: {err}. Nuovo tentativo {n}/{tot} tra {secs} s, dal punto raggiunto...':
        '{name}: {err}. Retry {n}/{tot} in {secs} s, from the point reached...',
    'Ripresa dei file grandi anche con rclone':
        'Resume large files with rclone too',
    'Soglia dei file grandi':
        'Large file threshold',
    'Da questa dimensione un file usa la ripresa; i più piccoli li copia rclone':
        'From this size a file uses resume; smaller ones are copied by rclone',
    "Dimensione inattesa dopo l'invio di {name}: {got} invece di {total}":
        'Unexpected size after sending {name}: {got} instead of {total}',
    'Scrittura sulla destinazione non riuscita: {err}':
        'Writing to the destination failed: {err}',
    'Rinomina finale non riuscita: {err}':
        'Final rename failed: {err}',
    'WebDAV: risposta inattesa {status} a PROPFIND':
        'WebDAV: unexpected response {status} to PROPFIND',
    'Ripresa WebDAV non allineata ai blocchi.':
        'WebDAV resume not aligned to chunks.',
    'WebDAV: impossibile creare la cartella di upload ({status}).':
        'WebDAV: cannot create the upload folder ({status}).',
    'WebDAV: assemblaggio del file non riuscito ({status}).':
        'WebDAV: assembling the file failed ({status}).',
    'La sorgente si è interrotta prima della fine del file.':
        'The source stopped before the end of the file.',
    'WebDAV: invio del blocco {n} non riuscito ({status}).':
        'WebDAV: sending chunk {n} failed ({status}).',
    'S3: elenco degli upload in corso non riuscito ({err}).':
        'S3: listing ongoing uploads failed ({err}).',
    'S3: risposta inattesa {status}.':
        'S3: unexpected response {status}.',
    'Ripresa S3 non allineata alle parti.':
        'S3 resume not aligned to parts.',
    "S3: completamento dell'upload non riuscito ({err}).":
        'S3: completing the upload failed ({err}).',
    'S3: elenco delle parti non riuscito ({err}).':
        'S3: listing parts failed ({err}).',
    "S3: avvio dell'upload non riuscito ({err}).":
        'S3: starting the upload failed ({err}).',
    'S3: invio della parte {n} non riuscito ({err}).':
        'S3: sending part {n} failed ({err}).',
    'FTP/FTPS, SFTP con shell, WebDAV (Nextcloud, TUS, SabreDAV, Apache) e S3: un file grande interrotto riparte dal punto raggiunto invece che da capo':
        'FTP/FTPS, SFTP with a shell, WebDAV (Nextcloud, TUS, SabreDAV, Apache) and S3: an interrupted large file continues from the point reached instead of starting over',
    'WebDAV: risposta inattesa {status} a HEAD':
        'WebDAV: unexpected response {status} to HEAD',
    'Questo server WebDAV non permette la ripresa.':
        'This WebDAV server does not allow resuming.',
    'WebDAV: invio del segmento non riuscito ({status}).':
        'WebDAV: sending the segment failed ({status}).',
    "TUS: creazione dell'upload non riuscita ({status}).":
        'TUS: creating the upload failed ({status}).',
    'TUS: invio non accettato ({status}).':
        'TUS: upload not accepted ({status}).',
    'WebDAV: rinomina finale non riuscita ({status}).':
        'WebDAV: final rename failed ({status}).',
    'Tipo di rete non riconosciuto: uso le opzioni indicate a mano.':
        'Network type not recognised: using the options set by hand.',
    'Rete locale: copio senza compressione, fino a {n} trasferimenti insieme.':
        'Local network: copying without compression, up to {n} transfers at once.',
    'Internet o VPN: copio con compressione, fino a {n} trasferimenti insieme.':
        'Internet or VPN: copying with compression, up to {n} transfers at once.',
    "Scrivi l'indirizzo del server, es. utente@192.168.1.10":
        'Type the server address, e.g. user@192.168.1.10',
    'Indirizzo non riconosciuto: {text}. Scrivilo come utente@server oppure utente@server:porta.':
        'Address not recognised: {text}. Write it as user@server or user@server:port.',
    'Nel comando incollato manca il server (es. ssh utente@server).':
        'The pasted command has no server (e.g. ssh user@server).',
    "<h3>Nessun server collegato</h3><p>Scrivi l'indirizzo nella barra in alto, per esempio <b>utente@192.168.1.10</b>,<br>e premi <b>Invio</b>. I server già usati li trovi nell'elenco dello stesso campo.</p><p>Al resto pensa il programma: chiede la password solo se serve, propone sudo<br>se una cartella è protetta e riconosce da solo Nextcloud.</p><p>Poi trascina file e cartelle verso destra per scaricarli.</p>":
        '<h3>No server connected</h3><p>Type the address in the top bar, for example <b>user@192.168.1.10</b>,<br>and press <b>Enter</b>. Servers you have used are listed in the same field.</p><p>The program takes care of the rest: it asks for the password only when needed, offers sudo<br>if a folder is protected and recognises Nextcloud by itself.</p><p>Then drag files and folders to the right to download them.</p>',
    'Opzioni':
        'Options',
    "utente@server, oppure scegli dall'elenco un server già usato":
        'user@server, or pick a server you have used from the list',
    '&Dettagli':
        '&Details',
    'Dettagli':
        'Details',
    "Collegati al server (Invio nel campo dell'indirizzo)":
        'Connect to the server (Enter in the address field)',
    'Se&rver':
        'Se&rver',
    'Server':
        'Server',
    "Indirizzo del server: utente@server, utente@server:porta, oppure il comando ssh incollato. Nell'elenco trovi i server già usati e quelli di ~/.ssh/config. Invio per collegarti.":
        'Server address: user@server, user@server:port, or a pasted ssh command. The list holds the servers you have used and those in ~/.ssh/config. Press Enter to connect.',
    'Password':
        'Password',
    "Elenco dei download. Pausa, Riprendi e Annulla agiscono sulle righe selezionate, o su tutte se non ce n'è nessuna selezionata; Invio apre il log.":
        'List of downloads. Pause, Resume and Cancel act on the selected rows, or on all of them when none is selected; Enter opens the log.',
    'Scegli da solo &compressione e trasferimenti simultanei (consigliato)':
        'Pick &compression and simultaneous transfers automatically (recommended)',
    'Il programma guarda se il server è in rete locale o oltre Internet/VPN e regola da solo compressione e numero di trasferimenti simultanei. Togli la spunta per deciderli a mano nelle opzioni avanzate.':
        'The program checks whether the server is on the local network or across the Internet/VPN and sets compression and the number of simultaneous transfers by itself. Untick to set them by hand in the advanced options.',
    'Dopo la connessione qui leggi cosa è stato scelto.':
        'After connecting, this line says what was chosen.',
    'Opzioni &avanzate':
        '&Advanced options',
    'Opzioni avanzate':
        'Advanced options',
    'Mostra o nasconde le opzioni tecniche di rsync. I valori predefiniti vanno bene quasi sempre.':
        'Shows or hides the technical rsync options. The defaults are fine almost always.',
    'Nessuna cartella locale da aprire per questo elemento.':
        'No local folder to open for this item.',
    'Cartella protetta: controllo se sul server si può usare sudo…':
        'Protected folder: checking whether sudo can be used on the server…',
    'Da ora i file di questo server si leggono con sudo.':
        'From now on the files on this server are read with sudo.',
    '<b>Nextcloud trovato</b>: {n} utenti in {path}. Anteprime e cache verranno saltate.':
        '<b>Nextcloud found</b>: {n} users in {path}. Previews and caches will be skipped.',
    "Chiudi l'avviso":
        'Close the notice',
    'Nasconde questo avviso':
        'Hides this notice',
    "Utente SSH. Vuoto = quello scritto nell'indirizzo o in ~/.ssh/config":
        'SSH user. Empty = the one in the address or in ~/.ssh/config',
    'Scegli la chiave':
        'Choose the key',
    'Ferma i trasferimenti selezionati, o tutti se non ne hai selezionato nessuno: riprendendo si continua dai file parziali':
        'Stops the selected transfers, or all of them if none is selected: resuming continues from the partial files',
    'Riprende o ritenta i selezionati; senza selezione, tutti quelli in pausa o falliti':
        'Resumes or retries the selected ones; with no selection, all paused or failed ones',
    'Annulla i selezionati, o tutti se non ne hai selezionato nessuno (i file già scaricati restano)':
        'Cancels the selected ones, or all of them if none is selected (files already downloaded are kept)',
    'Apri cartella':
        'Open folder',
    "Apre la cartella in cui sono arrivati i file dell'elemento selezionato (o dell'ultimo scaricato)":
        'Opens the folder where the files of the selected item (or of the last download) arrived',
    'Compressione e trasferimenti simultanei si decidono nelle opzioni avanzate.':
        'Compression and simultaneous transfers are set in the advanced options.',
    'Nextcloud trovato: {n} utenti in {path}':
        'Nextcloud found: {n} users in {path}',
    'Da ~/.ssh/config':
        'From ~/.ssh/config',
    "Server ricordato come «{name}»: la prossima volta lo trovi nell'elenco.":
        'Server remembered as «{name}»: next time you will find it in the list.',
    'Cartella protetta':
        'Protected folder',
    'Questa cartella si può leggere solo come amministratore, e su questo server sudo funziona senza password.\n\nVuoi che il programma legga i file con sudo? La scelta viene ricordata per questo server; il programma non modifica e non cancella mai nulla sul server.':
        'This folder can only be read as administrator, and on this server sudo works without a password.\n\nShould the program read files with sudo? The choice is remembered for this server; the program never changes or deletes anything on the server.',
    'Va bene: niente sudo per questa connessione.':
        'All right: no sudo for this connection.',
    'Ho provato anche con sudo, ma sul server «sudo -n rsync» chiede la password. Per permetterlo, sul server esegui «sudo visudo -f /etc/sudoers.d/rsyncdl» e aggiungi la riga:\n{user} ALL=(root) NOPASSWD: /usr/bin/rsync':
        'I also tried sudo, but on the server «sudo -n rsync» asks for a password. To allow it, on the server run «sudo visudo -f /etc/sudoers.d/rsyncdl» and add the line:\n{user} ALL=(root) NOPASSWD: /usr/bin/rsync',
    'Il server non ha accettato la chiave SSH.':
        'The server did not accept the SSH key.',
    'Password non accettata.':
        'Password not accepted.',
    'Apri i dati':
        'Open the data',
    'Apre la data directory di Nextcloud nel pannello del server':
        'Opens the Nextcloud data directory in the server pane',
    'Scegli gli utenti…':
        'Choose users…',
    'Apre la scheda Nextcloud per scegliere quali utenti scaricare':
        'Opens the Nextcloud tab to choose which users to download',
    'Su questo server sembra esserci <b>Nextcloud</b>, ma i suoi dati si leggono solo con sudo.':
        'This server seems to host <b>Nextcloud</b>, but its data can only be read with sudo.',
    'Password di {user}:':
        'Password for {user}:',
    'Controlla che sudo funzioni senza password e lo usa per leggere i file':
        'Checks that sudo works without a password and uses it to read the files',
    'tuoutente':
        'youruser',
    'password (vuoto = chiave SSH)':
        'password (empty = SSH key)',
    "Password SSH, per chi non usa le chiavi: resta solo in memoria e non viene mai salvata. Lasciala vuota se entri con una chiave; se serve e non l'hai scritta, il programma la chiede da solo.":
        'SSH password, for those who do not use keys: kept in memory only and never saved. Leave it empty if you log in with a key; if it is needed and you have not typed it, the program asks for it.',
    "Mostra o nasconde utente, porta, chiave e sudo. Di solito non servono: bastano l'indirizzo e Invio.":
        'Shows or hides user, port, key and sudo. Usually not needed: the address and Enter are enough.',
    'Misuro {path} per decidere come scaricarla…':
        'Measuring {path} to decide how to download it…',
    '{path} è grande: divisa in {n} trasferimenti paralleli.':
        '{path} is large: split into {n} parallel transfers.',
    'Per riprendere questi download collegati a: {sites}':
        'To resume these downloads connect to: {sites}',
    'Ritrovati {n} download non conclusi ({sites}): collegati e riprenderanno da dove erano.':
        'Found {n} unfinished downloads ({sites}): connect and they will resume where they stopped.',
    'Download da riprendere':
        'Downloads to resume',
    'Ci sono {n} download di questo server rimasti a metà. Li riprendo? I file già arrivati non vengono riscaricati.':
        'There are {n} unfinished downloads for this server. Resume them? Files that already arrived are not downloaded again.',
    'Restano in pausa nella coda: per riprenderli premi Riprendi.':
        'They stay paused in the queue: press Resume to continue them.',
    'Ci sono trasferimenti in corso. Metterli in pausa e uscire? Al prossimo avvio li ritrovi nella coda e riprendono dai file parziali.':
        'Transfers are running. Pause them and quit? On the next start you will find them in the queue and they resume from the partial files.',
    '{base}/ ({n} cartelle, da {first})':
        '{base}/ ({n} folders, from {first})',
}
