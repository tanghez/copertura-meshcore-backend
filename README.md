# Copertura MeshCore Italia

Genera una mappa interattiva della copertura stimata dei ripetitori MeshCore
in Italia, usando il modello radio ITM (Longley-Rice) della NTIA e dati di
elevazione del terreno. La mappa aggiornata è disponibile su
[copertura-meshcore-italia.tanghez.workers.dev](https://copertura-meshcore-italia.tanghez.workers.dev).

La mappa mostra il segnale stimato, il numero di siti ripetitori (apparati
vicini vengono raggruppati) e i collegamenti osservati, con marker, legenda e
sfondi cartografici selezionabili.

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
conservati per 30 giorni e usati per mostrare le statistiche dei link.

## Aggiornamento e pubblicazione

Il workflow `.github/workflows/aggiorna.yml` aggiorna la mappa ogni lunedì
alle 02:00 UTC e può essere avviato manualmente da GitHub Actions. Scarica lo
snapshot, aggiorna le cache e pubblica su Cloudflare Pages/Workers Assets;
riutilizza i calcoli ITM già validi e pubblica solo se trova più di 800 siti.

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
