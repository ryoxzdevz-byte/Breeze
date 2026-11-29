[![License: CC BY-NC-SA 4.0](https://img.shields.io/badge/License-CC%20BY--NC--SA%204.0-lightgrey)](./LICENSE)

# Crafty

**Crafty è la fusione di [Minecraft Server Creator](https://github.com/ddavidel/minecraft-server-creator) (MCSC) e [CraftIP](https://craftip.net/):** l'interfaccia Qt di MCSC, tutti i suoi strumenti per i server Minecraft e il tunnel CraftIP integrato nella stessa applicazione.

> **Nota**: l'app è in sviluppo; possono esserci ancora alcune imperfezioni.

## Funzionalità

- **Più server**: crea, avvia, riavvia, ferma e monitora più server Minecraft da un'unica interfaccia, con un pulsante Restart sia nella home sia nella panoramica del server.
- **Console in tempo reale**: leggi l'output e invia comandi dal terminale dedicato o direttamente dalla panoramica del server.
- **Editor delle configurazioni**: modifica `server.properties` e i file specifici del fork (`purpur.yml`, configurazioni Folia/Forge/NeoForge/Magma/Fabric/Quilt, ...) con spiegazioni in linguaggio semplice, tooltip e interruttori per i valori booleani.
- **Fork supportati**: Vanilla, Paper, Purpur, Pufferfish, Leaves, Folia, Spigot, CraftBukkit, Fabric, Forge, NeoForge, Quilt, Mohist e Magma.
- **CraftIP integrato**: assegna a ogni server un indirizzo stabile `nome.t.crafty.net`, scegli la porta Minecraft e il limite di banda, e collega i giocatori tramite relay locale o esterno. La panoramica segnala quando il server è spento: CraftIP si collega solo a un server avviato e in modalità online.
- **Mods e Plugins separati**: due sezioni distinte mostrano i progetti Modrinth come schede in due colonne, con immagine, titolo, descrizione e pulsante **Add**. L'app filtra internamente i file usando versione di Minecraft e fork del server: vedi solo ciò che è davvero installabile, senza testi tecnici nelle schede. Gli install vengono verificati con SHA-512.
- **Installed**: una sezione a parte elenca tutti i plugin e i mod già presenti, anche entrambi sui server ibridi. Il pulsante **Uninstall** li segna per la rimozione, che avviene quando il server si riavvia o si ferma.
- **Logs**: dal menu dell'app apri tutti i log di Crafty e dei server Minecraft, ordinati dal più recente; selezioni un file e leggi le ultime righe dal più nuovo al più vecchio, compresi i log `.gz` ruotati.
- **Cambio versione**: con il server spento puoi cambiare versione di Minecraft da Impostazioni server. Mondi, addon e configurazioni vengono conservati e viene creato un backup "Prima dell'aggiornamento".
- **Backup ed export**: backup manuali o automatici all'avvio/arresto, ripristino, export/import in un singolo `.zip`.
- **Sempre attiva**: chiudendo la finestra l'app resta nell'area di notifica con i server accesi; può partire con Windows e avviare automaticamente i server scelti.
- **Giocatori online e statistiche**: conteggio e nomi dei giocatori, storico di CPU, RAM e giocatori sotto forma di grafici.
- **Impostazioni in stile Play Hosting**: raggruppate in sezioni Mob, Tick, Redstone, World e Players, oltre a backup, avvio e integrazione Crafty. La finestra ha dimensioni fisse e la rotella del mouse non cambia più valori in caselle menu o slider.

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
