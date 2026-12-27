# Guida al progetto

## Come viene calcolata la copertura

Lo script esegue questi passaggi:

1. scarica o legge lo snapshot dei nodi MeshCore;
2. filtra ripetitori fuori area, vecchi o esclusi per nome;
3. raggruppa apparecchi molto vicini in un unico sito;
4. scarica le tessere di elevazione del terreno;
5. calcola l'attenuazione ITM lungo raggi polari attorno a ogni sito;
6. combina i risultati scegliendo il segnale migliore in ogni pixel;
7. crea due serie di tessere: segnale stimato e numero di siti;
8. genera `copertura.html` con Folium/Leaflet.

## Origine dei dati

- `nodi.json`: snapshot MeshCore della rete;
- Terrain Tiles AWS: elevazione utilizzata dal modello;
- Esri/OpenStreetMap: sfondi cartografici della mappa;
- NTIA ITM: libreria usata per la stima della propagazione.

## Parametri principali

| Parametro | Effetto |
|---|---|
| `--bbox LATMIN LONMIN LATMAX LONMAX` | Limita l'area geografica |
| `--raggio KM` | Distanza massima calcolata da ogni ripetitore |
| `--zoom N` | Risoluzione della griglia e delle tessere |
| `--processi N` | Numero di processi paralleli |
| `--freq MHZ` | Frequenza radio |
| `--h-tx M` | Altezza dell'antenna ripetitore |
| `--h-rx M` | Altezza dell'antenna ricevente |
| `--ptx DBM` | Potenza trasmessa |
| `--perdite DB` | Perdite di cavo |
| `--ostacoli DB` | Margine aggiuntivo per ostacoli ed evanescenze |
| `--sens DBM` | Soglia minima mostrata |
| `--scala-min DBM` | Estremo blu della legenda |
| `--scala-max DBM` | Estremo giallo della legenda |
| `--giorni N` | Scarta nodi non aggiornati da piu di N giorni |
| `--escludi REGEX` | Esclude i nomi che corrispondono alla regex |
| `--unisci METRI` | Raggruppa apparati a meno della distanza indicata |
| `--itm PERCORSO` | Libreria `itm.dll` o `libitm.so` |

Gli argomenti sono visibili in modo completo con `--help`.

## Cache

`dem_cache/` conserva le tessere di elevazione scaricate. `cache_rpt/`
conserva i risultati ITM di ogni ripetitore.

La chiave della cache ITM cambia quando variano parametri che influenzano
direttamente il calcolo del terreno e della propagazione, tra cui raggio,
zoom, frequenza, altezze, campionamenti e condizioni climatiche.

Le cache possono essere eliminate se si vuole forzare un nuovo calcolo:

```bash
rm -rf dem_cache cache_rpt
```

Su Windows PowerShell:

```powershell
Remove-Item -Recurse -Force dem_cache, cache_rpt
```

Lo script elimina anche i risultati dei ripetitori che non compaiono piu
nello snapshot, purché lo snapshot contenga almeno 100 nodi.

## Dove modificare il codice

I punti principali sono:

- `CONFIG`: parametri predefiniti;
- `load_nodes()`: interpretazione dello snapshot e supporto CSV/JSON;
- `perdite_itm()`: interfaccia ctypes verso la libreria ITM;
- `copertura_sito()`: conversione da attenuazione e bilancio di potenza
  a segnale stimato;
- `calcola()`: esecuzione seriale o multiprocessing;
- `salva_tessere()`: generazione delle immagini PNG;
- `salva_html()`: costruzione della mappa Leaflet.

## Esportazione e pubblicazione

La cartella `copertura_tiles/` e il file `copertura.html` possono essere
pubblicati come sito statico.

Il workflow GitHub Actions:

1. installa Python e le dipendenze;
2. compila la libreria ITM per Linux;
3. scarica lo snapshot MeshCore;
4. calcola le mappe;
5. salva nella cache i nuovi risultati;
6. pubblica i file su Cloudflare usando i due secret indicati nel README.
