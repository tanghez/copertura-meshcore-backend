# Copertura MeshCore Italia

Genera una mappa interattiva della copertura stimata dei ripetitori MeshCore
in Italia, usando il modello radio ITM (Longley-Rice) della NTIA e dati di
elevazione del terreno. La mappa aggiornata è disponibile su
[copertura-meshcore-italia.tanghez.workers.dev](https://copertura-meshcore-italia.tanghez.workers.dev).

La mappa mostra il segnale stimato, il numero di siti ripetitori (apparati
vicini vengono raggruppati) e i collegamenti osservati. Include:

- segnali e conteggi su tessere separate, con legenda e opacità regolabile;
- sfondi Chiara, Stradale, Rilievo e OpenStreetMap;
- collegamenti locali e dorsali, separati e filtrabili;
- marker dei ripetitori, distanze e numero medio di passaggi nelle finestre
  di 6 ore;
- un simulatore interattivo per valutare un nuovo ripetitore direttamente nel
  browser;
- regole di cache che evitano di ricalcolare i ripetitori e i parametri
  radio invariati.

## Avvio rapido

Installa Python e le dipendenze:

```bash
python3 -m pip install numpy pillow requests folium
```

Su Windows usa `py` al posto di `python3`. Serve inoltre la libreria ITM:

- **Windows:** posiziona `itm.dll` accanto allo script; i rilasci sono nel
  [repository NTIA ITM](https://github.com/NTIA/itm).
- **Linux/macOS:** compila una libreria condivisa dal repository NTIA ITM e
  passane il percorso con `--itm`.

Avvia il calcolo:

```bash
python3 copertura_meshcore_itm.py --itm ./libitm.so
```

Su Windows, se `itm.dll` è accanto allo script:

```powershell
py copertura_meshcore_itm.py
```

`--help` elenca tutte le opzioni. I valori predefiniti sono definiti in
`CONFIG` all'inizio di `copertura_meshcore_itm.py`.

## Utilizzo e configurazione

Lo script scarica lo snapshot MeshCore, filtra i nodi in base ad area,
anzianità ed esclusioni, raggruppa apparati vicini e calcola la propagazione
ITM sul profilo del terreno. Combina quindi il segnale stimato e genera
tessere per il segnale e il numero di siti ripetitori.

Esempi:

```bash
# Scarica uno snapshot aggiornato e rigenera la mappa
python3 copertura_meshcore_itm.py --aggiorna

# Riutilizza lo snapshot già presente
python3 copertura_meshcore_itm.py --no-aggiorna

# Limita il calcolo a un'area, aumenta il dettaglio o limita il raggio
python3 copertura_meshcore_itm.py --bbox 45 9 46 11 --zoom 12
python3 copertura_meshcore_itm.py --raggio 30

# Usa quattro processi
python3 copertura_meshcore_itm.py --processi 4
```

Opzioni principali:

| Opzione | Effetto |
|---|---|
| `--bbox LATMIN LONMIN LATMAX LONMAX` | Limita l'area geografica |
| `--raggio KM`, `--zoom N`, `--processi N` | Raggio, dettaglio e parallelismo |
| `--freq MHZ`, `--h-tx M`, `--h-rx M` | Frequenza e altezze delle antenne |
| `--ptx DBM`, `--g-tx DBI`, `--g-rx DBI`, `--perdite DB`, `--ostacoli DB` | Parametri del bilancio radio |
| `--sens DBM`, `--scala-min DBM`, `--scala-max DBM` | Soglia e scala della legenda |
| `--giorni N`, `--escludi REGEX`, `--unisci METRI` | Filtri e raggruppamento nodi |
| `--confine`, `--margine-confine KM` | Ritaglio e margine oltre i confini italiani |
| `--max-collegamento KM`, `--nascondi-deboli FRAZIONE` | Filtri dei collegamenti mostrati |
| `--dorsale-km KM`, `--dorsale-passaggi N`, `--dorsale-centralita FRAZIONE` | Criteri per evidenziare le dorsali |
| `--itm PERCORSO` | Percorso a `itm.dll` o `libitm.so` |

Con uno snapshot di almeno 100 nodi, il programma elimina dalla cache i
ripetitori assenti; `--pulisci` rimuove anche i calcoli con parametri
superati. Per ricalcolare tutto da zero, elimina `cache_rpt/`.

## Simulare un nuovo ripetitore

Nella mappa pubblicata è disponibile il pannello **«Simula ripetitore»**:

1. apri il pannello in basso a destra;
2. tocca la mappa per scegliere la posizione;
3. imposta altezza dell'antenna, potenza e guadagno;
4. premi **Calcola**.

Ogni simulazione viene mantenuta in elenco e può essere mostrata o rimossa
singolarmente. Il risultato distingue il segnale totale del nuovo ripetitore
dalla copertura aggiunta rispetto alla rete già presente. Il pannello può
inoltre elencare i ripetitori collegabili, disegnare i relativi collegamenti
e mostrarli o nasconderli senza modificare i layer della rete principale.

Il calcolo nel browser usa ITM compilato in WebAssembly, Terrain Tiles AWS e
più worker per le direzioni radio. È disponibile solo nella mappa pubblicata
generata con il workflow di aggiornamento.

Per simulazioni da riga di comando, `simula.py` confronta più altezze d'antenna
e genera un unico file HTML:

```bash
python3 simula.py "45.54552367651256, 10.279795590132283" --altezze 2 5 10 20 --nome "Colle" --itm ./libitm.so
```

Le coordinate sono nel formato di Google Maps: clic destro sul punto, clic
sulle coordinate per copiarle e incollale tra virgolette subito dopo `simula.py`.

Per ogni altezza (in metri da terra) riporta la superficie coperta, quella
**nuova** rispetto alla rete attuale e i ripetitori raggiungibili, distinguendo
i collegamenti al limite (meno di 10 dB sopra la soglia). Crea
`simulazione.html`, una mappa in cui passare da un'altezza all'altra.

`--ptx` e `--g-tx` valgono solo per il nuovo ripetitore; gli altri parametri
sono quelli di `CONFIG`. `--aggiorna` riscarica i nodi, `--uscita` cambia il
nome del file. La prima esecuzione calcola la copertura di tutta la rete, le
successive la riusano finché non cambiano nodi o parametri. I calcoli restano
in `cache_sim/`, che si può eliminare, e non modificano `cache_rpt/`.

Le superfici contano solo la terra in Italia. I ripetitori esistenti sono
considerati tutti all'altezza predefinita (`h_tx`), perché quella reale non è
nota: se sono più alti, la copertura nuova è sovrastimata. I ripetitori
raggiungibili sono invece una stima prudente: tra i collegamenti osservati più
usati, il modello ne prevede circa la metà.

## Dati, crediti e output

I dati di ripetitori e collegamenti osservati provengono dagli observer che
alimentano la rete e sono raccolti tramite
[Livemap MeshCore Italia](https://livemapnew.meshcoreitalia.it/). Crediti e
risorse: [MeshCore Italia](https://www.meshcoreitalia.it/),
[Telegram](https://t.me/meshcoreitalia) e
[NTIA ITM](https://github.com/NTIA/itm). Le elevazioni provengono da Terrain
Tiles AWS; gli sfondi cartografici da Esri e OpenStreetMap.

Il calcolo usa `nodi.json` come snapshot predefinito (si può indicare anche
un file CSV o JSON come argomento) e produce `copertura.html` e le tessere in
`copertura_tiles/`. `dem_cache/` conserva le elevazioni scaricate;
`cache_rpt/` i risultati ITM per ripetitore. Le chiavi della cache dipendono
dai parametri di propagazione: modificandoli, i vecchi calcoli non vengono
riutilizzati. Per forzare il ricalcolo da zero, elimina le cache:

```bash
rm -rf dem_cache cache_rpt
```

La cartella `traffico/` contiene campioni compressi dei collegamenti osservati,
conservati per 30 giorni e usati per mostrare le statistiche dei link. Ogni
campione contiene soltanto coppie di coordinate e conteggi, non identificativi
dei pacchetti o altri dettagli dei dispositivi.

## Aggiornamento e pubblicazione

Il workflow `.github/workflows/aggiorna.yml` aggiorna la mappa ogni giorno
alle 02:00 UTC e può essere avviato manualmente da GitHub Actions. Scarica lo
snapshot, aggiorna le cache, prepara ITM nativo riutilizzandone la compilazione
quando disponibile e compila ITM WebAssembly. Pubblica su Cloudflare
Pages/Workers Assets riutilizzando i calcoli ITM già validi e solo se trova
più di 800 siti.

Il workflow `.github/workflows/raccogli.yml` campiona i collegamenti ogni
quattro ore tramite `raccogli.py` e aggiorna la cartella `traffico/`.

Per orientarsi nel codice: `load_nodes()` carica lo snapshot,
`perdite_itm()` e `copertura_sito()` gestiscono il calcolo radio, `calcola()`
coordina l'elaborazione, `salva_tessere()` genera le immagini e `salva_html()`
costruisce la mappa.

## Limitazioni

La mappa è una simulazione basata sui dati disponibili al momento
dell'esecuzione, non una garanzia di copertura. Altimetria, antenne, ostacoli
locali, ambienti interni e interferenze possono rendere il segnale reale
diverso da quello stimato.

## Licenza

Il codice originale di questo progetto è distribuito con la GNU Affero
General Public License v3.0 (`AGPL-3.0`); il testo completo è nel file
[`LICENSE`](LICENSE). L'uso commerciale è consentito. Se distribuisci una
versione modificata, devi renderne disponibile il codice sorgente con la
stessa licenza; lo stesso vale se offri ad altri l'accesso via rete a una
versione modificata. Le dipendenze, i dati e i servizi di terze parti restano
soggetti alle rispettive licenze e condizioni.
