# Copertura MeshCore Italia

Questo progetto genera una mappa interattiva della copertura stimata dei
ripetitori MeshCore in Italia. Il calcolo usa il modello radio ITM
(Longley-Rice) della NTIA e dati di elevazione del terreno.

Il risultato include:

- mappe a tessere per il segnale stimato e il numero di ripetitori;
- marker dei ripetitori;
- legenda interattiva e livelli di zoom;
- aggiornamento automatico settimanale tramite GitHub Actions.

## Avvio rapido

### Windows

```powershell
py -m pip install numpy pillow requests folium
py copertura_meshcore_itm.py
```

Posiziona la libreria ITM `itm.dll` accanto allo script. Puoi trovare i
rilasci ufficiali nel
[repository NTIA ITM](https://github.com/NTIA/itm).

### Linux / macOS

Compila una libreria condivisa dal repository NTIA ITM, quindi avvia lo
script indicando il percorso:

```bash
python3 -m pip install numpy pillow requests folium
python3 copertura_meshcore_itm.py --itm ./libitm.so
```

Le opzioni disponibili possono essere visualizzate con:

```bash
python3 copertura_meshcore_itm.py --help
```

## Output

Il comando principale genera:

- `copertura.html`: pagina Leaflet/Folium della mappa;
- `copertura_tiles/segnale/`: tessere del segnale migliore;
- `copertura_tiles/numero/`: tessere che indicano quanti ripetitori coprono
  ciascuna area;
- `dem_cache/`: cache locale delle tessere di elevazione;
- `cache_rpt/`: cache dei calcoli ITM per ripetitore;
- `nodi.json`: snapshot scaricato dalla rete MeshCore.

Ricomputazione completa e aggiornamento dello snapshot:

```bash
python3 copertura_meshcore_itm.py --aggiorna
```

Uso ripetuto senza riscaricare i nodi:

```bash
python3 copertura_meshcore_itm.py --no-aggiorna
```

## Aggiornamento automatico

Il workflow `.github/workflows/aggiorna.yml` esegue il calcolo ogni lunedi
alle 02:00 UTC e puo essere avviato manualmente da GitHub Actions.

Per pubblicare su Cloudflare Pages/Workers Assets sono necessari i secret:

- `CLOUDFLARE_API_TOKEN`
- `CLOUDFLARE_ACCOUNT_ID`

## Configurazione

I valori predefiniti sono in `CONFIG`, all'inizio di
`copertura_meshcore_itm.py`. Possono essere modificati nel file oppure
sovrascritti da argomenti CLI.

Esempi:

```bash
# Analizza solo una zona, con un livello di dettaglio maggiore
python3 copertura_meshcore_itm.py --bbox 45 9 46 11 --zoom 12

# Calcola solo entro 30 km da ciascun ripetitore
python3 copertura_meshcore_itm.py --raggio 30

# Usa quattro processi per il calcolo
python3 copertura_meshcore_itm.py --processi 4
```

Per una spiegazione dei parametri, delle cache e dei flussi di
calcolo, consulta [LEGGIMI.md](LEGGIMI.md).

## Limitazioni

La mappa e una simulazione basata su dati disponibili al momento
dell'esecuzione. Altimetria, tipo di antenna, ostacoli locali, quote,
ambienti interni ed interferenze possono rendere il valore reale diverso
da quello stimato.
