[![License: CC BY-NC-SA 4.0](https://img.shields.io/badge/License-CC%20BY--NC--SA%204.0-lightgrey)](./LICENSE)

# Crafty

**Crafty è la fusione di [Minecraft Server Creator](https://github.com/ddavidel/minecraft-server-creator) (MCSC) e [CraftIP](https://craftip.net/):** l'interfaccia Qt di MCSC, tutti i suoi strumenti per i server Minecraft e il tunnel CraftIP integrato nella stessa applicazione.

> **Nota**: l'app è in sviluppo; possono esserci ancora alcune imperfezioni.

## Funzionalità

- **Più server**: crea, avvia, riavvia, ferma e monitora più server Minecraft da un'unica interfaccia, con un pulsante Restart sia nella home sia nella panoramica del server.
- **Console in tempo reale**: leggi l'output e invia comandi dal terminale dedicato o direttamente dalla panoramica del server.
- **Editor delle configurazioni**: una pagina guidata raccoglie tutte le impostazioni modificabili del server in un unico luogo, raggruppate per scopo (Generale, Mondo, Rendering, Redstone, Mob, Prestazioni, Rete, RCON, Sicurezza/anti-cheat, Messaggi e Altro), senza alberi annidati; le configurazioni di plugin e mod restano fuori. La pagina avanzata **Configurazione** con `server.properties` e i file specifici del fork (`purpur.yml`, configurazioni Folia/Forge/NeoForge/Magma/Fabric/Quilt, ...) resta disponibile, con descrizioni affiancate, un solo interruttore per i booleani e un menu a tendina per le enumerazioni note. La guida spiega cos'è RCON e offre l'opzione redstone vanilla per Paper e Purpur.
- **Giocatori e whitelist**: la nuova scheda **Giocatori** permette di aggiungere utenti alla whitelist, dare i permessi OP, vedere chi si è collegato e chi è online con stato online/offline aggiornato in tempo reale e le facce delle skin di Crafatar; puoi bannare un giocatore o un IP. Una scheda **Whitelist** separata compare solo quando la whitelist è attiva e i nomi nuovi ricevono la faccia della skin dopo essersi collegati.
- **Editor MOTD**: scrivi titolo e descrizione con i codici colore di Minecraft, imposta l'icona del server da `server-icon.png` e vedi subito l'anteprima come nella lista server.
- **Fork supportati**: Vanilla, Paper, Purpur, Pufferfish, Leaves, Folia, Spigot, CraftBukkit, Fabric, Forge, NeoForge, Quilt, Mohist e Magma.
- **CraftIP integrato**: assegna a ogni server un indirizzo stabile `nome.t.craftip.net`, scegli la porta Minecraft e il limite di banda, e collega i giocatori tramite il relay pubblico preconfigurato o uno personalizzato. La panoramica segnala quando il server è spento: CraftIP si collega solo a un server avviato e in modalità online. Le vecchie impostazioni locali vengono migrate automaticamente.
- **Mods e Plugins separati**: due sezioni distinte mostrano i progetti Modrinth come schede in due colonne, con immagine, titolo, descrizione e pulsante **Add**. L'app filtra internamente i file usando versione di Minecraft e fork del server: vedi solo ciò che è davvero installabile, senza testi tecnici nelle schede. Se il fork non può caricare quel tipo di addon, la sezione lo spiega. Gli install vengono verificati con SHA-512 e, se il server è acceso o il file è bloccato, vengono applicati allo stop o al riavvio senza errori di permesso. Non ci sono più le strisce dei file installati nelle due sezioni: i risultati usano pagine **Next/Previous** da 8 elementi invece dello scorrimento infinito, mentre i file già presenti restano nella sezione **Installed**.
- **Installed**: una sezione a parte elenca tutti i plugin e i mod già presenti, anche entrambi sui server ibridi. Il pulsante **Uninstall** li segna per la rimozione, che avviene quando il server si riavvia o si ferma.
- **Logs**: ogni server ha una scheda **Logs** tra Backup e Impostazioni con i soli file di quel server (compresi i crash report e i `.gz` ruotati). I log dell'app si aprono da Impostazioni app.
- **Cambio versione**: con il server spento puoi cambiare versione di Minecraft da Impostazioni server. Mondi, addon e configurazioni vengono conservati e viene creato un backup "Prima dell'aggiornamento".
- **Backup ed export**: backup manuali o automatici all'avvio/arresto, ripristino, export/import in un singolo `.zip`.
- **Sempre attiva**: chiudendo la finestra l'app resta nell'area di notifica con i server accesi; può partire con Windows e avviare automaticamente i server scelti.
- **Giocatori online e statistiche**: conteggio e nomi dei giocatori, storico di CPU, RAM e giocatori sotto forma di grafici.
- **Leggerezza e rifiniture**: meno RAM usata a riposo e sotto carico, mantenendo il massimo configurato; solo il marchio Crafty in alto a sinistra, righe dei log più leggere e contornate e altri piccoli ritocchi al menu e all'interfaccia.
- **Impostazioni server essenziali**: solo `max-players`, `difficulty`, `gamemode`, `enable-command-block`, `hardcore` e `motd`; tutte le altre chiavi restano in Configurazione. La finestra ha dimensioni fisse e la rotella del mouse non cambia più valori in caselle menu o slider.

## Installazione su Windows

Scarica `crafty-setup-<versione>.exe` dalla [release più recente](https://github.com/ryoxzdevz-byte/crafty/releases/latest) e avvialo. L'installer include una copia privata di Python, non richiede diritti di amministratore e crea le scorciatoie nel menu Start e sul desktop. Per Java serve un'installazione separata.

L'app si aggiorna da sola: controlla la [release GitHub più recente](https://github.com/ryoxzdevz-byte/crafty/releases/latest) e, quando è disponibile una versione nuova, installa il sorgente della release e si riapre. Puoi anche aggiornare manualmente da *Impostazioni app*.

## Dal codice sorgente

Richiede Python 3.12+ e Java.

```bash
git clone https://github.com/ryoxzdevz-byte/crafty.git
cd crafty
pip install -e .
crafty
```

Oppure avvia `python scripts/start.py` (aggiungi `--debug` per vedere i log nella console).

## Struttura del progetto

- `src/mcsc_gui`: applicazione desktop (interfaccia Qt/PySide6, traduzioni, impostazioni, aggiornamenti).
- `src/mcsc`: libreria [pymcsc](https://pypi.org/project/pymcsc/) inclusa nel sorgente, importata come `mcsc` ed estesa con i fork aggiuntivi.
- `src/mcsc_gui/core/craftip`: protocollo e tunnel CraftIP.
- `installer`: script per creare l'installer Windows.
- `tests`: test automatici.

## Crediti e licenze

Crafty unisce il progetto MCSC di ddavidel e l'integrazione del protocollo CraftIP. I dettagli completi, le licenze e le attribuzioni sono in [NOTICE.md](NOTICE.md): MCSC è CC BY-NC-SA 4.0, il protocollo CraftIP è AGPL-3.0-only. Ogni mod e plugin scaricato da Modrinth conserva la propria licenza.

## Privacy

All'avvio Crafty invia un evento d'uso anonimo a `mcscreator.altervista.org` (ID casuale, nome evento, timestamp e versione dell'app): nessun dato personale, nessun file del server. Controlla GitHub per gli aggiornamenti, scarica i file dei server da Mojang/PaperMC e, solo se lo chiedi, contatta Modrinth o il relay CraftIP configurato.
