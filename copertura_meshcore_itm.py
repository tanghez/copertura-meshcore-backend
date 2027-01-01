#!/usr/bin/env python3
"""Copertura radio MeshCore con il modello ITM (Longley-Rice) della NTIA.

  py -m pip install numpy pillow requests folium
  Serve la DLL ITM (itm.dll, 64 bit) accanto allo script:
      https://github.com/NTIA/itm/releases

  py copertura_meshcore_itm.py                     (usa i valori di CONFIG)
  py copertura_meshcore_itm.py --raggio 50 --zoom 10
  py copertura_meshcore_itm.py --bbox 45 9 46 11
  py copertura_meshcore_itm.py --aggiorna          (riscarica i nodi)
  py copertura_meshcore_itm.py --help

Guida completa: README.md
"""
import argparse, csv, ctypes, faulthandler, functools, gzip, hashlib, heapq, io, itertools, json, math, os, pathlib, re, sys, threading, time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, as_completed, wait
import numpy as np
import requests
from PIL import Image

# ===== CONFIG: modifica qui, oppure usa le opzioni da riga di comando =====
CONFIG = dict(
    nodi="nodi.json",
    bbox=[35.5, 6.6, 47.1, 18.5],   # latmin lonmin latmax lonmax (Italia)
    raggio=75.0,        # km: distanza massima calcolata
    zoom=11,            # 10 = ~100 m, 11 = ~50 m, 12 = ~27 m (solo aree piccole)
    processi=3,
    freq=869.618,       # MHz default EU
    h_tx=2.0,           # m, antenna ripetitore
    h_rx=1.5,           # m, ricevitore
    ptx=20.0,           # dBm, potenza media dei ripetitori
    g_tx=2.0,          # dBi
    g_rx=2.0,          # dBi
    perdite=2.0,        # dB, cavo (come Site Planner)
    sens=-120.0,        # dBm, sotto non si colora nulla
    ostacoli=0.0,       # dB sottratti per alberi, edifici, evanescenze
    scala_min=-130.0,   # dBm, colore blu
    scala_max=-60.0,    # dBm, colore giallo
    azimut=0.5,         # gradi tra un raggio e l'altro
    passo=150.0,        # m tra due punti calcolati lungo il raggio
    profilo=75.0,      # m, campionamento del terreno
    clima=5,            # 5 = continentale temperato
    tempo=90.0, luoghi=50.0, situazioni=50.0,   # percentuali di affidabilita' ITM
    giorni=7.0,         # scarta i nodi non visti da N giorni (0 = tieni tutti)
    escludi="433",      # regex sui nomi da scartare
    unisci=100.0,       # m: apparati piu' vicini di cosi' contano come un solo sito
    confine=True,       # True = limita la mappa all'Italia (False = tutto il bbox)
    margine_confine=15.0,   # km di copertura mostrati oltre il confine
    max_collegamento=250.0,  # km: oltre, probabile errore di attribuzione (0 = mostra tutti)
    itm="itm.dll",
    nascondi_deboli=0.0,   # frazione dei collegamenti meno usati da non mostrare (0 = tutti)
    dorsale_km=40.0,       # dorsale: lunga almeno cosi'...
    dorsale_passaggi=9.0,  # ...e con almeno questi passaggi medi in 6 ore
    dorsale_centralita=0.10,  # oppure: nella frazione di tratte piu' centrali (0 = no)
    aggiorna=True,     # True/False = riscarica i nodi a ogni avvio
)
# ===========================================================================
TILES = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
CACHE = pathlib.Path("dem_cache")
CACHE_RPT = pathlib.Path("cache_rpt")     # risultato ITM di ogni ripetitore
# parametri che, se cambiano, obbligano a rifare l'ITM (gli altri si applicano dopo)
CHIAVI_ITM = ("raggio", "zoom", "freq", "h_tx", "h_rx", "azimut", "passo", "profilo",
              "clima", "tempo", "luoghi", "situazioni")
R_TERRA = 6371000
SNAPSHOT = "https://livemapnew.meshcoreitalia.it/snapshot"
LIVEMAP = "https://livemapnew.meshcoreitalia.it/"
MESHCORE_TELEGRAM = "https://t.me/meshcoreitalia"
MESHCORE_SITO = "https://www.meshcoreitalia.it/"
ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/{}/MapServer/tile/{{z}}/{{y}}/{{x}}"


def load_nodes(path, default_h):
    """Restituisce (lista di (nome, lat, lon, h, last_seen), collegamenti osservati)."""
    text = pathlib.Path(path).read_text(encoding="utf-8-sig")
    if path.lower().endswith(".csv"):
        return [(r["name"], float(r["lat"]), float(r["lon"]),
                 float(r.get("height") or default_h), None)
                for r in csv.DictReader(io.StringIO(text))], []
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise SystemExit(f"JSON incompleto o non valido ({e}). Scarica /snapshot per intero, "
                         "non copiarlo dall'inspector.")
    out = {}

    def walk(o, key=""):
        if isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, dict):
            loc = o.get("location") if isinstance(o.get("location"), dict) else o
            lat = loc.get("latitude", loc.get("lat"))
            lon = loc.get("longitude", loc.get("lon"))
            roles = data.get("roles", {}) if isinstance(data, dict) else {}
            role = str(o.get("device_role") or o.get("role")
                       or roles.get(o.get("device_id") or o.get("public_key") or key) or "").lower()
            if lat is not None and lon is not None:
                lat, lon = float(lat), float(lon)
                if role in ("2", "repeater") and (abs(lat) > 0.01 or abs(lon) > 0.01):
                    ident = o.get("public_key") or o.get("device_id") or key or (lat, lon)
                    out[ident] = (o.get("name") or str(ident)[:8], lat, lon, default_h,
                                  o.get("last_seen_ts") or o.get("ts"))
            else:
                for k, v in o.items():
                    walk(v, k)

    walk(data)
    edges = data.get("history_edges", []) if isinstance(data, dict) else []
    return list(out.values()), edges


def dist_m(a, b, c, d):
    p1, p2 = math.radians(a), math.radians(c)
    h = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2)
    return 2 * R_TERRA * math.asin(math.sqrt(h))


def unisci_siti(nodes, soglia):
    """Più apparati sullo stesso traliccio contano come un solo sito."""
    siti = []
    for n in sorted(nodes, key=lambda r: -r[3]):
        if not any(dist_m(n[1], n[2], s[1], s[2]) <= soglia for s in siti):
            siti.append(n)
    return siti


def to_px(lat, lon, z):
    n = 256 * 2 ** z
    x = (lon + 180) / 360 * n
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return x, y


def to_ll(x, y, z):
    n = 256 * 2 ** z
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n)))), x / n * 360 - 180


def m_per_px(lat, z):
    return 40075016.7 * math.cos(math.radians(lat)) / (256 * 2 ** z)


_locale = threading.local()


def scarica(url):
    """GET con connessione riutilizzata e 4 tentativi."""
    if not hasattr(_locale, "s"):
        _locale.s = requests.Session()
    for prova in range(1, 5):
        try:
            r = _locale.s.get(url, timeout=(10, 20))
            r.raise_for_status()
            return r.content
        except requests.RequestException as e:
            if prova == 4:
                raise
            print(f"  rete: {type(e).__name__}, riprovo ({prova}/3)", flush=True)
            time.sleep(2 * prova)


def file_tile(z, x, y):
    f = CACHE / f"{z}_{x}_{y}.png"
    if not f.exists():
        dati = scarica(TILES.format(z=z, x=x, y=y))
        CACHE.mkdir(exist_ok=True)
        tmp = f.with_suffix(f".{os.getpid()}.tmp")    # più processi: scrittura sicura
        tmp.write_bytes(dati)
        try:
            os.replace(tmp, f)
        except PermissionError:    # già creata da un altro processo
            tmp.unlink()
    return f


def precarica(siti, z, raggio):
    """Scarica in parallelo, prima del calcolo, tutte le tessere DEM che servono."""
    servono = set()
    for r in siti:
        cx, cy = to_px(r[1], r[2], z)
        n = int(raggio / m_per_px(r[1], z))
        x0, y0 = int(cx) - n, int(cy) - n
        for ty in range(y0 // 256, (y0 + 2 * n) // 256 + 1):
            for tx in range(x0 // 256, (x0 + 2 * n) // 256 + 1):
                servono.add((z, tx, ty))
    mancano = [t for t in sorted(servono) if not (CACHE / "{}_{}_{}.png".format(*t)).exists()]
    print(f"Terreno: {len(servono)} tessere, {len(mancano)} da scaricare", flush=True)
    inizio = time.monotonic()
    with ThreadPoolExecutor(8) as pool:
        lavori = [pool.submit(file_tile, *t) for t in mancano]
        for i, lavoro in enumerate(as_completed(lavori), 1):
            lavoro.result()
            if i % 50 == 0 or i == len(lavori):
                resto = (time.monotonic() - inizio) / i * (len(lavori) - i)
                print(f"  scaricate {i}/{len(lavori)} - restano circa {durata(resto)}", flush=True)


@functools.lru_cache(maxsize=512)
def tile(z, x, y):
    f = file_tile(z, x, y)
    a = np.asarray(Image.open(f).convert("RGB"), dtype=np.float32)
    q = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    return np.maximum(q, 0)     # le tile hanno i fondali: il mare va a quota 0


_itm = None


def carica_itm(percorso):
    global _itm
    if _itm is None:
        p = pathlib.Path(percorso)
        if not p.exists():
            p = pathlib.Path(__file__).parent / percorso
        if not p.exists():
            raise SystemExit(f"Non trovo {percorso}: scaricala da https://github.com/NTIA/itm/releases")
        f = ctypes.CDLL(str(p.resolve())).ITM_P2P_TLS
        d, i = ctypes.c_double, ctypes.c_int
        f.restype = i
        f.argtypes = [d, d, ctypes.POINTER(d), i, d, d, i, d, d, i, d, d, d,
                      ctypes.POINTER(d), ctypes.POINTER(ctypes.c_long)]
        _itm = f
    return _itm


def quote(xs, ys, z):
    """Quote del terreno per matrici di pixel globali."""
    q = np.empty(xs.shape, np.float64)
    tx, ty = xs // 256, ys // 256
    chiave = tx * 1_000_000 + ty
    for k in np.unique(chiave):
        m = chiave == k
        t = tile(z, int(k) // 1_000_000, int(k) % 1_000_000)
        q[m] = t[ys[m] % 256, xs[m] % 256]
    return q


def posizione(lat, lon):
    return f"{lat:.4f}_{lon:.4f}"


def file_cache(lat, lon, c):
    firma = hashlib.sha1(repr([c[k] for k in CHIAVI_ITM]).encode()).hexdigest()[:10]
    return CACHE_RPT / f"{posizione(lat, lon)}_{firma}.npz"


def perdite_itm(lat, lon, c):
    """Attenuazione ITM (dB, 0-255) in coordinate polari: dalla cache o calcolata."""
    f = file_cache(lat, lon, c)
    if f.exists():
        try:
            with np.load(f) as d:
                return d["perdite"]
        except Exception:      # file rovinato (interruzione): si ricalcola
            pass
    itm = carica_itm(c["itm"])
    z, raggio = c["zoom"], c["raggio"] * 1000
    cx, cy = to_px(lat, lon, z)
    mpp = m_per_px(lat, z)
    ogni = max(1, round(c["passo"] / c["profilo"]))     # punti di profilo per risultato
    dp = c["passo"] / ogni
    nr = int(raggio // c["passo"])
    na = int(round(360 / c["azimut"]))
    ang = np.arange(na) * 2 * math.pi / na
    dist = np.arange(nr * ogni + 1) * dp / mpp          # in pixel
    xs = np.floor(cx + np.outer(np.cos(ang), dist)).astype(np.int64)
    ys = np.floor(cy + np.outer(np.sin(ang), dist)).astype(np.int64)
    terreno = quote(xs, ys, z)

    polare = np.zeros((na, nr + 1), np.uint8)
    buf = (ctypes.c_double * (terreno.shape[1] + 2))()
    vista = np.ctypeslib.as_array(buf)
    perdita, avvisi = ctypes.c_double(), ctypes.c_long()
    for a in range(na):
        vista[2:] = terreno[a]
        buf[1] = dp
        for r in range(1, nr + 1):
            buf[0] = r * ogni                           # ITM legge solo fin qui
            esito = itm(c["h_tx"], c["h_rx"], buf, c["clima"], 301.0, c["freq"],
                        1, 15.0, 0.005, 12, c["tempo"], c["luoghi"], c["situazioni"],
                        ctypes.byref(perdita), ctypes.byref(avvisi))
            if esito not in (0, 1):                     # 1 = riuscito con avvisi
                raise RuntimeError(f"ITM errore {esito}: controlla i parametri")
            polare[a, r] = min(max(int(round(perdita.value)), 0), 255)
    polare[:, 0] = polare[:, 1]

    CACHE_RPT.mkdir(exist_ok=True)
    tmp = f.with_suffix(f".{os.getpid()}.tmp")
    with open(tmp, "wb") as out:
        np.savez_compressed(out, perdite=polare)
    os.replace(tmp, f)
    return polare


def copertura_sito(lat, lon, c):
    """Restituisce (x0, y0, livello): livello = dBm + 200 (uint8), 0 = nessun segnale."""
    z, raggio = c["zoom"], c["raggio"] * 1000
    cx, cy = to_px(lat, lon, z)
    mpp = m_per_px(lat, z)
    n = int(raggio / mpp)
    x0, y0 = int(cx) - n, int(cy) - n
    nr = int(raggio // c["passo"])
    na = int(round(360 / c["azimut"]))
    bilancio = c["ptx"] + c["g_tx"] + c["g_rx"] - c["perdite"] - c["ostacoli"]
    minimo = c["sens"]
    polare = bilancio - perdite_itm(lat, lon, c).astype(np.float32)    # dBm

    # da coordinate polari ai pixel della mappa
    asse = np.arange(2 * n + 1, dtype=np.float32) + np.float32(x0 - cx + 0.5)
    assey = np.arange(2 * n + 1, dtype=np.float32) + np.float32(y0 - cy + 0.5)
    scala_r = np.float32(mpp / c["passo"])
    scala_t = np.float32(na / (2 * math.pi))

    # l'interpolazione non supera mai il piu' forte dei 4 vicini: se sono tutti sotto
    # la soglia il pixel e' vuoto e si salta (0.01 dB di margine per gli arrotondamenti)
    forte = polare >= minimo - 0.01
    forte = forte[:, :-1] | forte[:, 1:]
    utile = forte | np.roll(forte, -1, axis=0)
    anelli = np.flatnonzero(utile.any(axis=0))
    if not len(anelli):
        return x0, y0, np.zeros((1, 1), np.uint8)
    # ritaglia il riquadro alla distanza massima raggiunta
    lato = (anelli[-1] + 1) / scala_r + 1
    ix, iy = np.flatnonzero(np.abs(asse) <= lato), np.flatnonzero(np.abs(assey) <= lato)
    x0, y0, asse, assey = x0 + int(ix[0]), y0 + int(iy[0]), asse[ix], assey[iy]

    livello = np.zeros((len(assey), len(asse)), np.uint8)
    polare, utile = polare.ravel(), utile.ravel()     # indici piatti: accesso piu' veloce
    righe_per_blocco = 32                             # meno chiamate NumPy, RAM limitata
    for inizio in range(0, len(assey), righe_per_blocco):
        righe = slice(inizio, inizio + righe_per_blocco)
        dy = assey[righe]
        r = (np.hypot(asse, dy[:, None]) * scala_r).ravel()
        k = np.flatnonzero(r <= nr)
        r = r[k]
        t = np.arctan2(dy[k // len(asse)], asse[k % len(asse)]) * scala_t
        t += (t < 0) * np.float32(na)
        r0 = np.minimum(r.astype(np.int32), nr - 1)
        t0 = t.astype(np.int32)
        ft = t - t0
        t0 %= na
        s = np.flatnonzero(utile[t0 * nr + r0])
        k, r, r0, t0, ft = k[s], r[s], r0[s], t0[s], ft[s]
        # interpolazione bilineare tra i raggi e i punti vicini: niente scacchi
        fr = r - r0
        a = t0 * (nr + 1) + r0
        b = (t0 + 1) % na * (nr + 1) + r0
        dbm = ((polare[a] * (1 - fr) + polare[a + 1] * fr) * (1 - ft)
               + (polare[b] * (1 - fr) + polare[b + 1] * fr) * ft)
        blocco = livello[righe].reshape(-1)           # vista, non copia
        blocco[k] = np.where(dbm >= minimo, np.clip(np.rint(dbm) + 200, 1, 255), 0)
    return x0, y0, livello


def calcola(siti, c):
    """Genera (sito, copertura) appena pronti: l'ordine non conta per massimo e conteggio."""
    if c["processi"] <= 1:
        for s in siti:
            yield s, copertura_sito(s[1], s[2], c)
        return
    coda = iter(siti)
    with ProcessPoolExecutor(c["processi"]) as pool:
        attivi = {pool.submit(copertura_sito, s[1], s[2], c): s
                  for s in itertools.islice(coda, c["processi"] * 3)}
        while attivi:
            for lavoro in wait(attivi, return_when=FIRST_COMPLETED).done:
                sito = attivi.pop(lavoro)
                for s in itertools.islice(coda, 1):    # un lavoro finito, uno nuovo
                    attivi[pool.submit(copertura_sito, s[1], s[2], c)] = s
                yield sito, lavoro.result()


# palette "plasma" (matplotlib), la stessa indicata dal Meshtastic Site Planner
SCALA = tuple(tuple(bytes.fromhex(h)) for h in
              "0d0887 46039f 7201a8 9c179e bd3786 d8576b ed7953 fb9f3a fdca26 f0f921".split())
POSIZIONI = tuple(i / (len(SCALA) - 1) for i in range(len(SCALA)))    # passaggio graduale


def colori_segnale(c):
    """Tabella livello -> colore: blu (debole), viola, arancio, giallo (forte)."""
    tab = np.zeros((256, 4), np.uint8)
    t = np.clip((np.arange(256) - 200 - c["scala_min"]) / (c["scala_max"] - c["scala_min"]), 0, 1)
    for k in range(3):
        tab[:, k] = np.interp(t, POSIZIONI, [col[k] for col in SCALA])
    tab[1:, 3] = 160
    return tab


def colori_numero():
    tab = np.zeros((256, 4), np.uint8)
    tab[1] = (158, 202, 225, 150)
    tab[2] = (107, 174, 214, 160)
    tab[3:5] = (49, 130, 189, 170)
    tab[5:10] = (8, 81, 156, 180)
    tab[10:] = (84, 39, 143, 190)
    return tab


def durata(secondi):
    m, s = divmod(int(secondi), 60)
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m {s:02d}s"


def salva_tessere(dati, gx0, gy0, z, colori, cartella, processi):
    # La palette conserva gli stessi RGBA senza espandere i pixel a quattro canali.
    # Se bastano 16 colori, rimappa i soli indici PNG per usare 4 bit per pixel.
    palette, indici = np.unique(colori, axis=0, return_inverse=True)
    bits = 8
    if len(palette) <= 16:
        bits = 4
        indici = indici.reshape(-1).astype(np.uint8)
    else:
        palette = colori
    rgb = palette[:, :3].tobytes()
    alfa = palette[:, 3].tobytes()

    def salva(f, pezzo, riga, colonna):
        """Scrive una tessera solo se e' cambiata; True se l'ha scritta."""
        blocco = np.zeros((256, 256), np.uint8)
        blocco[riga:riga + pezzo.shape[0], colonna:colonna + pezzo.shape[1]] = pezzo
        pixel = indici[blocco] if bits == 4 else blocco
        immagine = Image.frombytes("P", (256, 256), pixel.tobytes())
        immagine.putpalette(rgb)
        buf = io.BytesIO()
        immagine.save(buf, "PNG", bits=bits, transparency=alfa)
        nuovo = buf.getvalue()
        if f.exists() and f.read_bytes() == nuovo:
            return False
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(nuovo)
        return True

    # niente cancellazione in blocco: si riscrive solo cio' che cambia
    create = {}
    x0, y0 = gx0, gy0
    with ThreadPoolExecutor(max(processi, 1)) as pool:    # la compressione PNG libera il GIL
        for liv in range(z, 4, -1):
            print(f"{cartella}: zoom {liv}", flush=True)
            h, w = dati.shape
            for ty in range(y0 // 256, (y0 + h - 1) // 256 + 1):
                for tx in range(x0 // 256, (x0 + w - 1) // 256 + 1):
                    ox, oy = tx * 256 - x0, ty * 256 - y0
                    xa, xb = max(ox, 0), min(ox + 256, w)
                    ya, yb = max(oy, 0), min(oy + 256, h)
                    pezzo = dati[ya:yb, xa:xb]
                    if pezzo.any():
                        f = pathlib.Path(cartella, str(liv), str(tx), f"{ty}.png")
                        create[f] = pool.submit(salva, f, pezzo, ya - oy, xa - ox)
            # dimezza per il livello successivo, allineato alla griglia
            dati = np.pad(dati, ((y0 % 2, (y0 + h) % 2), (x0 % 2, (x0 + w) % 2)))
            alto, basso = dati[::2], dati[1::2]
            dati = np.maximum(np.maximum(alto[:, ::2], alto[:, 1::2]),
                              np.maximum(basso[:, ::2], basso[:, 1::2]))
            x0, y0 = x0 // 2, y0 // 2
        scritte = sum(lavoro.result() for lavoro in create.values())
    vecchie = [f for f in pathlib.Path(cartella).glob("*/*/*.png") if f not in create]
    print(f"{cartella}: {scritte} tessere scritte, {len(vecchie)} vecchie da eliminare", flush=True)
    bloccate = 0
    for i, f in enumerate(vecchie, 1):
        try:
            f.unlink()
        except OSError:
            bloccate += 1
        if i % 500 == 0:
            print(f"  eliminate {i}/{len(vecchie)}", flush=True)
    if bloccate:
        print(f"  ATTENZIONE: {bloccate} file bloccati, non eliminati")


def argomenti():
    p = argparse.ArgumentParser(description="Copertura MeshCore con ITM")
    p.add_argument("nodi", nargs="?", default=CONFIG["nodi"])
    p.add_argument("--bbox", nargs=4, type=float, default=CONFIG["bbox"],
                   metavar=("LATMIN", "LONMIN", "LATMAX", "LONMAX"))
    for nome, val in CONFIG.items():
        if nome not in ("nodi", "bbox", "aggiorna", "confine"):
            p.add_argument("--" + nome.replace("_", "-"), type=type(val), default=val,
                           help=f"(default {val})")
    p.add_argument("--aggiorna", action=argparse.BooleanOptionalAction, default=CONFIG["aggiorna"],
                   help="riscarica i nodi (--no-aggiorna per non farlo)")
    p.add_argument("--confine", action=argparse.BooleanOptionalAction, default=CONFIG["confine"],
                   help="limita la mappa ai confini italiani")
    p.add_argument("--pulisci", action="store_true",
                   help="elimina dalla cache anche i calcoli fatti con parametri superati")
    return vars(p.parse_args())


CONFINI = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/"
           "master/geojson/ne_10m_admin_0_countries.geojson")    # Natural Earth, pubblico dominio


def carica_confini(percorso=pathlib.Path("confini.json")):
    """Anelli (lon, lat) di Italia, San Marino e Vaticano; scaricati una sola volta."""
    if not percorso.exists():
        anelli = []
        for f in json.loads(scarica(CONFINI))["features"]:
            if f["properties"].get("ADM0_A3") in ("ITA", "SMR", "VAT"):
                g = f["geometry"]
                parti = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
                anelli += [parte[0] for parte in parti]
        if not anelli:
            raise SystemExit("Confini non trovati nel file scaricato")
        percorso.write_text(json.dumps(anelli))
    return json.loads(percorso.read_text())


def maschera(anelli, gx0, gy0, w, h, z, km, passo=8):
    """Italia allargata di km, a risoluzione ridotta di 'passo' (poca memoria)."""
    from PIL import ImageDraw
    img = Image.new("L", (w // passo + 1, h // passo + 1), 0)
    d = ImageDraw.Draw(img)
    r = km * 1000 / m_per_px(42, z) / passo
    for anello in anelli:
        punti = []
        for lon, lat in anello:
            x, y = to_px(lat, lon, z)
            punti.append(((x - gx0) / passo, (y - gy0) / passo))
        d.polygon(punti, fill=1)
        if r >= 1:
            d.line(punti, fill=1, width=int(2 * r))
            for x, y in punti:    # angoli arrotondati
                d.ellipse([x - r, y - r, x + r, y + r], fill=1)
    return np.asarray(img, dtype=np.uint8)


def dentro(m, lat, lon, gx0, gy0, z, passo=8):
    x, y = to_px(lat, lon, z)
    i, j = int((y - gy0) // passo), int((x - gx0) // passo)
    return 0 <= i < m.shape[0] and 0 <= j < m.shape[1] and bool(m[i, j])


def centralita(archi):
    """Per ogni collegamento, quanti percorsi migliori lo attraversano (algoritmo di Brandes).
    Il costo di una tratta e' 1/radice(passaggi): le piu' usate vengono preferite."""
    chiavi = [((round(a, 3), round(b, 3)), (round(d, 3), round(e, 3))) for a, b, d, e, _ in archi]
    rete = {}
    for (u, v), x in zip(chiavi, archi):
        costo = 1 / math.sqrt(max(x[4], 0.1))
        rete.setdefault(u, {})[v] = costo
        rete.setdefault(v, {})[u] = costo
    totale = {}
    for origine in rete:
        dist, vie, prima, ordine = {origine: 0.0}, {origine: 1}, {}, []
        coda, fatti = [(0.0, origine)], set()
        while coda:
            d, u = heapq.heappop(coda)
            if u in fatti:
                continue
            fatti.add(u)
            ordine.append(u)
            for v, costo in rete[u].items():
                nd = d + costo
                if v not in dist or nd < dist[v] - 1e-12:
                    dist[v], vie[v], prima[v] = nd, vie[u], [u]
                    heapq.heappush(coda, (nd, v))
                elif v not in fatti and abs(nd - dist[v]) <= 1e-12:
                    vie[v] += vie[u]
                    prima[v].append(u)
        peso = dict.fromkeys(ordine, 0.0)
        for v in reversed(ordine):
            for u in prima.get(v, ()):
                quota = vie[u] / vie[v] * (1 + peso[v])
                peso[u] += quota
                arco = frozenset((u, v))
                totale[arco] = totale.get(arco, 0.0) + quota
    return [totale.get(frozenset(k), 0.0) for k in chiavi]


def carica_traffico(c, cartella=pathlib.Path("traffico")):
    """Media dei passaggi per finestra di 6 ore di ogni collegamento, sui campioni salvati."""
    campioni = sorted(cartella.glob("*.json.gz"))
    somma = {}
    for f in campioni:
        with gzip.open(f, "rt", encoding="utf-8") as fin:
            for a, b, d, e, n in json.load(fin):
                somma[a, b, d, e] = somma.get((a, b, d, e), 0) + n
    s, w, nord, est = c["bbox"]
    italia = None
    if c["confine"]:    # stessa maschera usata per mostrare i ripetitori
        z = c["zoom"]
        gx0, gy0 = map(int, to_px(nord, w, z))
        gx1, gy1 = map(int, to_px(s, est, z))
        italia = maschera(carica_confini(), gx0, gy0, gx1 - gx0, gy1 - gy0, z, c["margine_confine"])
    out = []
    for (a, b, d, e), n in somma.items():
        if c["max_collegamento"] and dist_m(a, b, d, e) > c["max_collegamento"] * 1000:
            continue
        estremi = ((a, b), (d, e))
        if italia is None:
            visibile = any(s <= la <= nord and w <= lo <= est for la, lo in estremi)
        else:    # entrambi gli estremi entro il confine (piu' il margine)
            visibile = all(dentro(italia, la, lo, gx0, gy0, z) for la, lo in estremi)
        if visibile:
            out.append([round(a, 5), round(b, 5), round(d, 5), round(e, 5),
                        round(n / len(campioni), 1)])
    print(f"Collegamenti: {len(out)} da {len(campioni)} campioni")
    out.sort(key=lambda x: x[4])    # i piu' usati disegnati per ultimi
    if out and c["nascondi_deboli"] > 0:
        soglia = np.quantile([x[4] for x in out], min(c["nascondi_deboli"], 1))
        out = [x for x in out if x[4] >= soglia]
        print(f"  mostrati {len(out)} collegamenti (almeno {soglia:.1f} passaggi)")
    # sesto valore: 1 se la tratta e' tra le piu' centrali della rete
    valori = centralita(out)
    quante = int(len(out) * c["dorsale_centralita"])
    soglia = sorted(valori, reverse=True)[quante - 1] if quante > 0 else math.inf
    return [x + [int(v >= soglia and v > 0)] for x, v in zip(out, valori)]


def pulisci_cache(nodes, c):
    """Elimina i risultati dei ripetitori spariti (e, con --pulisci, quelli superati)."""
    if len(nodes) < 100 or not CACHE_RPT.exists():    # snapshot sospetto: non toccare
        return
    presenti = {posizione(n[1], n[2]) for n in nodes}
    firma = file_cache(0, 0, c).stem.rsplit("_", 1)[1]    # parametri attuali
    vecchi = []
    for f in CACHE_RPT.glob("*.npz"):
        dove, sua = f.stem.rsplit("_", 1)
        if dove not in presenti or (c["pulisci"] and sua != firma):
            vecchi.append(f)
    for f in vecchi:
        f.unlink()
    if vecchi:
        print(f"Cache: eliminati {len(vecchi)} file non piu' utili")


def aggiorna_nodi(c):
    """Scarica lo snapshot, se richiesto o se manca."""
    path = pathlib.Path(c["nodi"])
    if c["aggiorna"] or not path.exists():
        try:
            dati = scarica(SNAPSHOT)
            json.loads(dati)
            path.write_bytes(dati)
            print("Nodi aggiornati")
        except (requests.RequestException, ValueError) as e:
            print(f"Aggiornamento non riuscito: {e}")


def filtra_nodi(nodes, c):
    """Tiene i nodi recenti, non esclusi e abbastanza vicini alla zona da mostrare."""
    visti = [r[4] for r in nodes if r[4]]
    if c["giorni"] and visti:
        limite = max(visti) - c["giorni"] * 86400
        nodes = [r for r in nodes if not r[4] or r[4] >= limite]
    if c["escludi"]:
        nodes = [r for r in nodes if not re.search(c["escludi"], r[0])]
    s, w, n_, e = c["bbox"]
    dlat = c["raggio"] / 111
    dlon = c["raggio"] / (111 * math.cos(math.radians(max(abs(s), abs(n_)))))
    nodes = [r for r in nodes if s - dlat <= r[1] <= n_ + dlat and w - dlon <= r[2] <= e + dlon]
    if not nodes:
        raise SystemExit("Nessun ripetitore trovato: controlla il file e --bbox")
    if c["confine"]:
        anelli = carica_confini()
        z = c["zoom"]
        # griglia piu' larga del bbox, per includere i ripetitori esterni
        ax0, ay0 = map(int, to_px(n_ + dlat, w - dlon, z))
        ax1, ay1 = map(int, to_px(s - dlat, e + dlon, z))
        utili = maschera(anelli, ax0, ay0, ax1 - ax0, ay1 - ay0, z, c["margine_confine"] + c["raggio"])
        nodes = [r for r in nodes if dentro(utili, r[1], r[2], ax0, ay0, z)]
        if not nodes:
            raise SystemExit("Nessun ripetitore in Italia nella zona scelta")
    return nodes


def main():
    c = argomenti()
    # la scala dei colori (e la legenda) non parte mai sotto la sensibilita'
    c["scala_min"] = max(c["scala_min"], c["sens"])
    aggiorna_nodi(c)

    nodes, _ = load_nodes(c["nodi"], c["h_tx"])
    pulisci_cache(nodes, c)
    nodes = filtra_nodi(nodes, c)
    siti = unisci_siti(nodes, c["unisci"])
    print(f"{len(nodes)} apparati, {len(siti)} siti")

    z = c["zoom"]
    s, w, n_, e = c["bbox"]
    gx0, gy0 = map(int, to_px(n_, w, z))
    gx1, gy1 = map(int, to_px(s, e, z))
    if (gx1 - gx0) * (gy1 - gy0) > 450_000_000:
        raise SystemExit("Area troppo grande: riduci --bbox o --zoom")
    migliore = np.zeros((gy1 - gy0, gx1 - gx0), np.uint8)
    numero = np.zeros_like(migliore)

    nuovi = [x for x in siti if not file_cache(x[1], x[2], c).exists()]
    print(f"{len(nuovi)} ripetitori da calcolare, {len(siti) - len(nuovi)} gia' in cache")
    if nuovi:
        carica_itm(c["itm"])
        precarica(nuovi, z, c["raggio"] * 1000)
    print(f"Calcolo ITM su {c['processi']} processi", flush=True)
    inizio = time.monotonic()
    for i, (sito, (x0, y0, m)) in enumerate(calcola(siti, c), 1):
        resto = (time.monotonic() - inizio) / i * (len(siti) - i)
        stima = f" - restano circa {durata(resto)}" if i >= min(c["processi"] * 2, len(siti)) else ""
        print(f"[{i}/{len(siti)}] {sito[0]}{stima}", flush=True)
        xa, ya = max(x0, gx0), max(y0, gy0)
        xb, yb = min(x0 + m.shape[1], gx1), min(y0 + m.shape[0], gy1)
        if xa < xb and ya < yb:
            pezzo = m[ya - y0:yb - y0, xa - x0:xb - x0]
            zona = (slice(ya - gy0, yb - gy0), slice(xa - gx0, xb - gx0))
            np.maximum(migliore[zona], pezzo, out=migliore[zona])
            numero[zona] += (pezzo > 0) & (numero[zona] < 255)

    # se la fase finale si blocca, ogni 60 s scrive dove si trova
    faulthandler.dump_traceback_later(60, repeat=True)
    print("Calcolo finito, preparo le tessere...", flush=True)
    visibili = siti
    if c["confine"]:
        print("Ritaglio sui confini...", flush=True)
        h_, w_ = migliore.shape
        m = maschera(carica_confini(), gx0, gy0, w_, h_, z, c["margine_confine"])
        for i in range(m.shape[0]):
            riga = np.repeat(m[i], 8)[:w_]
            migliore[i * 8:(i + 1) * 8] *= riga
            numero[i * 8:(i + 1) * 8] *= riga
        visibili = [x for x in siti if dentro(m, x[1], x[2], gx0, gy0, z)]
    salva_tessere(migliore, gx0, gy0, z, colori_segnale(c), "copertura_tiles/segnale", c["processi"])
    salva_tessere(numero, gx0, gy0, z, colori_numero(), "copertura_tiles/numero", c["processi"])
    print("Creo l'HTML...", flush=True)
    salva_html(visibili, c, gx0, gy0, gx1, gy1)
    faulthandler.cancel_dump_traceback_later()
    print(f"Creato copertura.html in {durata(time.monotonic() - inizio)}")


STILE = """<style>
.leaflet-container .leaflet-control-attribution{font-size:9px;background:rgba(255,255,255,.5);color:#6b7280}
.mc{position:fixed;top:12px;left:12px;z-index:1100;width:250px;max-height:calc(100% - 24px);overflow:auto;
 border-radius:14px;background:rgba(255,255,255,.95);color:#111827;font:12px system-ui,Segoe UI,sans-serif;
 box-shadow:0 4px 20px rgba(0,0,0,.18)}
.mc header{display:flex;justify-content:space-between;align-items:center;padding:8px 10px;cursor:pointer}
.mc header b{font-size:13px}
.mc main{padding:0 10px 10px}
.mc.chiuso{width:auto}.mc.chiuso main{display:none}.mc.chiuso header{gap:14px}
.mc label{display:block;margin:8px 0 3px;font-size:11px;font-weight:600;color:#6b7280;text-transform:uppercase}
.mc select{box-sizing:border-box;width:100%;padding:4px 8px;border:1px solid #d1d5db;
 border-radius:8px;background:#fff;color:#111827;font:inherit}
.mc .op{font-size:11px;color:#6b7280}.mc input[type=range]{width:90px;height:12px;accent-color:#2563eb}
.mc .seg{display:flex;background:#f3f4f6;border-radius:9px;padding:3px;gap:3px}
.mc button{border:0;border-radius:7px;padding:5px 3px;background:transparent;color:inherit;font:inherit;cursor:pointer}
.mc .seg button{flex:1}
.mc .seg button.on{background:#fff;box-shadow:0 1px 4px rgba(0,0,0,.15);font-weight:600}
.mc .riga{display:flex;align-items:center;gap:6px;margin-top:6px}
.mc label.voce{display:flex;align-items:center;gap:4px;margin:0 8px 0 0;text-transform:none;font-weight:400;color:inherit}
.mc .voce i{display:inline-block;width:14px}
.mc .barra{height:8px;border-radius:4px;margin-top:10px}
.mc .tacche{display:flex;justify-content:space-between;font-size:11px;color:#6b7280;margin-top:3px}
.mc .tacche i{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:3px}
.mc .nota{margin-top:8px;font-size:10px;color:#9ca3af}
@media (max-width:600px){.mc{top:auto;bottom:44px;left:8px;right:8px;width:auto;max-height:calc(60% - 60px)}
 .mc.chiuso{right:auto}}
</style>"""

PANNELLO = """<div class="mc" id="mc">
<header id="mc-testa"><b>Copertura MeshCore</b><span id="mc-freccia">&#9650;</span></header>
<main>
 <div class="seg"><button id="mc-segnale" class="on">Segnale</button><button id="mc-numero">Numero</button>
  <button id="mc-link" class="on">Link</button><button id="mc-rpt" class="on">RPT</button></div>
 <div id="mc-leg0"><div class="barra" style="background:linear-gradient(90deg,__GRAD__)"></div>
  <div class="tacche"><span>__MIN__ dBm</span><span>__MED__</span><span>&ge; __MAX__</span></div></div>
 <div id="mc-leg1" class="tacche" style="margin-top:10px;display:none">__NUMERI__</div>
 <div class="riga op"><span>Opacit&agrave;</span><input type="range" id="mc-op" min="0" max="100" value="100"></div>
 <label>Sfondo</label><select id="mc-sfondo"></select>
 <div class="riga" id="mc-leg-link"><label class="voce"><input type="checkbox" id="mc-dorsali" checked><i style="background:#dc2626;height:3px"></i>Dorsali</label>
  <label class="voce"><input type="checkbox" id="mc-locali" checked><i style="background:#059669;height:2px"></i>Locali</label></div>
 <div class="nota">Stima, non garanzia di copertura.<br>__N__ ripetitori &middot; <span id="mc-data"></span><br>
    <div style="font-size:9px;white-space:nowrap">
    <a href="https://github.com/tanghez/copertura-meshcore-backend" target="_blank" rel="noopener">GitHub</a> 
    <a href="https://livemapnew.meshcoreitalia.it/" target="_blank" rel="noopener">Livemap</a> 
    <a href="https://www.meshcoreitalia.it/" target="_blank" rel="noopener">MeshCore Italia</a> 
    <a href="https://t.me/meshcoreitalia" target="_blank" rel="noopener">Telegram</a></div></div>
</main></div>"""

SCRIPT = """<script>
window.addEventListener("load", function () {
  var mappa = __MAPPA__, strati = [__STRATI__], siti = __SITI__;
  var sfondi = {"Chiara": __S0__, "Stradale": __S1__, "Rilievo": __S2__, "OpenStreetMap": __OSM__};
  function $(id) { return document.getElementById(id); }
  var box = $("mc");
  L.DomEvent.disableClickPropagation(box);
  L.DomEvent.disableScrollPropagation(box);
  L.control.zoom({position: "topright"}).addTo(mappa);

  // sfondo
  var scelta = location.protocol === "https:" ? "OpenStreetMap" : "Chiara";
  function sfondo(nome) {
    Object.keys(sfondi).forEach(function (k) { mappa.removeLayer(sfondi[k]); });
    sfondi[nome].addTo(mappa).bringToBack();
  }
  Object.keys(sfondi).forEach(function (k) { $("mc-sfondo").add(new Option(k, k, false, k === scelta)); });
  $("mc-sfondo").onchange = function () { sfondo(this.value); };
  sfondo(scelta);

  // copertura: ogni pulsante accende o spegne il suo strato, anche insieme agli altri
  [["mc-segnale", "mc-leg0"], ["mc-numero", "mc-leg1"]].forEach(function (v, i) {
    var strato = strati[i].setZIndex(2 + i);
    function aggiorna() {
      var on = $(v[0]).classList.contains("on");
      if (on) strato.addTo(mappa); else mappa.removeLayer(strato);
      $(v[1]).style.display = on ? "" : "none";
    }
    $(v[0]).onclick = function () { this.classList.toggle("on"); aggiorna(); };
    aggiorna();
  });
  $("mc-op").oninput = function () {
    var v = this.value / 100;
    strati.forEach(function (t) { t.setOpacity(v); });
  };

  // collegamenti: dorsali (lunghi e molto usati) e locali (tutti gli altri)
  var link = __LINK__, telaLink = L.canvas();
  var dorsali = L.layerGroup(), locali = L.layerGroup(), linee = [];
  function nome(lat, lon) {
    var trovato = "?", min = 300;    // metri
    siti.forEach(function (s) {
      var d = mappa.distance([lat, lon], [s[1], s[2]]);
      if (d < min) { min = d; trovato = s[0]; }
    });
    return trovato;
  }
  link.forEach(function (l) {
    var km = mappa.distance([l[0], l[1]], [l[2], l[3]]) / 1000;
    var lunga = km >= __DKM__ && l[4] >= __DPASS__, ponte = l[5] === 1;
    var dorsale = lunga || ponte;
    var motivo = lunga && ponte ? "lunga, trafficata e ponte" : lunga ? "lunga e trafficata"
                 : ponte ? "ponte" : "locale";
    var linea = L.polyline([[l[0], l[1]], [l[2], l[3]]], {renderer: telaLink,
        color: dorsale ? "#dc2626" : "#059669", opacity: dorsale ? 0.8 : 0.55});
    linea.bindTooltip(function () {
      var t = document.createElement("span");
      t.textContent = nome(l[0], l[1]) + " \u2194 " + nome(l[2], l[3]) + " \u00b7 "
                      + Math.round(km) + " km \u00b7 " + l[4] + " passaggi/6 h (" + motivo + ")";
      return t;
    }, {sticky: true}).addTo(dorsale ? dorsali : locali);
    linee.push([linea, dorsale]);
  });
  function spessore() {    // sottili da lontano, piu' marcati da vicino
    var f = mappa.getZoom() < 8 ? 0.6 : 1;
    linee.forEach(function (x) { x[0].setStyle({weight: f * (x[1] ? 2.2 : 1.2)}); });
  }
  function collegamenti() {
    var on = $("mc-link").classList.contains("on");
    [[locali, "mc-locali"], [dorsali, "mc-dorsali"]].forEach(function (g) {
      if (on && $(g[1]).checked) g[0].addTo(mappa); else mappa.removeLayer(g[0]);
    });
    $("mc-leg-link").style.display = on ? "" : "none";
  }
  mappa.on("zoomend", spessore);
  spessore();
  collegamenti();
  if (!link.length) { $("mc-link").style.display = "none"; $("mc-leg-link").style.display = "none"; }

  // ripetitori
  var gruppo = L.layerGroup().addTo(mappa);
  var punti = siti.map(function (s) {
    var testo = document.createElement("span");
    testo.textContent = s[0];
    var p = L.circleMarker([s[1], s[2]], {renderer: telaLink, color: "#fff", weight: 1.5,
                                          fillColor: "#16a34a", fillOpacity: 1})
             .bindTooltip(testo).addTo(gruppo);
    return p;
  });
  function misura() {
    var r = Math.max(2, Math.min(7, mappa.getZoom() - 5));
    punti.forEach(function (p) { p.setRadius(r); });
  }
  mappa.on("zoomend", misura);
  misura();
  function sopra() {
    if (mappa.hasLayer(gruppo)) punti.forEach(function (p) { p.bringToFront(); });
  }
  $("mc-link").onclick = function () {
    this.classList.toggle("on"); collegamenti(); sopra();
    if (!link.length) $("mc-leg-link").style.display = "none";
  };
  $("mc-dorsali").onchange = $("mc-locali").onchange = function () { collegamenti(); sopra(); };
  $("mc-rpt").onclick = function () {
    if (this.classList.toggle("on")) { gruppo.addTo(mappa); sopra(); } else mappa.removeLayer(gruppo);
  };
  // apri / chiudi
  function apri(si) {
    box.classList.toggle("chiuso", !si);
    $("mc-freccia").innerHTML = si ? "&#9650;" : "&#9660;";
  }
  $("mc-testa").onclick = function () { apri(box.classList.contains("chiuso")); };
  apri(window.innerWidth > 600);
  $("mc-data").textContent = "aggiornata il " + new Date(__ORA__).toLocaleString("it-IT",
    {timeZone: "Europe/Rome", dateStyle: "short", timeStyle: "short"});
});
</script>"""


def salva_html(siti, c, gx0, gy0, gx1, gy1):
    import folium
    z = c["zoom"]
    north, west = to_ll(gx0, gy0, z)
    south, east = to_ll(gx1, gy1, z)
    m = folium.Map(tiles=None, zoom_control=False)
    sfondi = [folium.TileLayer(tiles=ESRI.format(servizio), attr="Tiles &copy; Esri", name=nome,
                               max_zoom=18, max_native_zoom=16).add_to(m)
              for nome, servizio in (("Chiara", "Canvas/World_Light_Gray_Base"),
                                     ("Stradale", "World_Street_Map"), ("Rilievo", "World_Topo_Map"))]
    osm = folium.TileLayer("OpenStreetMap", referrer_policy="strict-origin-when-cross-origin").add_to(m)
    coperture = [folium.TileLayer(
        tiles="copertura_tiles/" + cartella + "/{z}/{x}/{y}.png",
        attr='ITM NTIA | Terrain Tiles AWS | <a href="https://www.meshcoreitalia.it/">MeshCore Italia</a> | <a href="https://github.com/tanghez/copertura-meshcore-backend">GitHub</a>',
        name=cartella, overlay=True, max_zoom=18, min_native_zoom=5, max_native_zoom=z).add_to(m)
        for cartella in ("segnale", "numero")]

    dati = json.dumps([[n, round(la, 5), round(lo, 5)] for n, la, lo, _, _ in siti]).replace("<", "\\u003c")
    valori = {
        "__GRAD__": ",".join("#%02x%02x%02x %.0f%%" % (*col, x * 100) for col, x in zip(SCALA, POSIZIONI)),
        "__MIN__": f'{c["scala_min"]:.0f}', "__MAX__": f'{c["scala_max"]:.0f}',
        "__MED__": f'{(c["scala_min"] + c["scala_max"]) / 2:.0f}',
        "__NUMERI__": "".join(f'<span><i style="background:{col}"></i>{t}</span>' for col, t in (
            ("#9ecae1", "1"), ("#6baed6", "2"), ("#3182bd", "3-4"), ("#08519c", "5-9"), ("#54278f", "10+"))),
        "__N__": str(len(siti)), "__ORA__": str(int(time.time() * 1000)),
        "__MAPPA__": m.get_name(), "__STRATI__": ",".join(t.get_name() for t in coperture),
        "__LINK__": json.dumps(carica_traffico(c)),
        "__DKM__": str(c["dorsale_km"]), "__DPASS__": str(c["dorsale_passaggi"]),
        "__S0__": sfondi[0].get_name(), "__S1__": sfondi[1].get_name(), "__S2__": sfondi[2].get_name(),
        "__OSM__": osm.get_name(), "__SITI__": dati,    # per ultimo: contiene testo esterno
    }
    html = PANNELLO + SCRIPT
    for chiave, valore in valori.items():
        html = html.replace(chiave, valore)
    m.get_root().header.add_child(folium.Element(
        '<meta name="viewport" content="width=device-width, initial-scale=1">' + STILE))
    # simulazione di un nuovo ripetitore nel browser (cartella web/)
    chiavi = CHIAVI_ITM + ("ptx", "g_tx", "g_rx", "perdite", "ostacoli", "sens", "unisci",
                         "scala_min", "scala_max")
    html += ('<script src="web/sim.js"></script><script>window.addEventListener("load", function () {'
             f'SIM.avvia({m.get_name()}, '
             f'{json.dumps(dict({k: c[k] for k in chiavi}, scala=["#%02x%02x%02x" % col for col in SCALA]))}, '
             f'{dati});}});</script>')
    m.get_root().html.add_child(folium.Element(html))
    m.fit_bounds([[south, west], [north, east]])
    m.save("copertura.html")


if __name__ == "__main__":
    main()
