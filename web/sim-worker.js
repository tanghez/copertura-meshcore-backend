// Stessi calcoli di simula.py: ITM (WebAssembly) sul terreno Terrarium.
const TILES = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/";
const tessere = new Map();
const px = (la, lo, z) => { const n = 256 * 2 ** z, r = la * Math.PI / 180;
  return [(lo + 180) / 360 * n, (1 - Math.asinh(Math.tan(r)) / Math.PI) / 2 * n]; };
const dist = (a, b, c, d) => { const R = Math.PI / 180;
  return 12742000 * Math.asin(Math.sqrt(Math.sin((c - a) * R / 2) ** 2 +
    Math.cos(a * R) * Math.cos(c * R) * Math.sin((d - b) * R / 2) ** 2)); };
async function carica(punti, z) {
  const k = [...new Set(punti.map(([x, y]) => (x >> 8) + "/" + (y >> 8)))].filter(k => !tessere.has(k));
  for (let i = 0; i < k.length; i += 8) await Promise.all(k.slice(i, i + 8).map(async t => {
    const r = await fetch(TILES + z + "/" + t + ".png");
    if (!r.ok) throw new Error("terreno non scaricato (" + r.status + ")");
    const img = await createImageBitmap(await r.blob(), {colorSpaceConversion: "none", premultiplyAlpha: "none"});
    const g = new OffscreenCanvas(256, 256).getContext("2d"); g.drawImage(img, 0, 0);
    const d = g.getImageData(0, 0, 256, 256).data, q = new Float32Array(65536);
    for (let j = 0; j < 65536; j++) q[j] = d[4 * j] * 256 + d[4 * j + 1] + d[4 * j + 2] / 256 - 32768;
    tessere.set(t, q);
  }));
}
const quota = ([x, y]) => tessere.get((x >> 8) + "/" + (y >> 8))[(y & 255) * 256 + (x & 255)];

onmessage = async ({data: m}) => { try {
  const c = m.c, z = c.zoom;
  const zero = () => 0;
  const {instance} = await WebAssembly.instantiate(await (await fetch("itm.wasm")).arrayBuffer(),
    {wasi_snapshot_preview1: new Proxy({}, {get: () => zero})});
  const w = instance.exports; if (w._initialize) w._initialize();
  const buf = w.malloc(8 * 8003), out = w.malloc(16);
  const vista = () => new Float64Array(w.memory.buffer, buf, 8003);
  const perdita = (htx, hrx, n) => { vista()[0] = n;
    const e = w.ITM_P2P_TLS(htx, hrx, buf, c.clima, 301, c.freq, 1, 15, 0.005, 12,
      c.tempo, c.luoghi, c.situazioni, out, out + 8);
    if (e !== 0 && e !== 1) throw new Error("ITM errore " + e);
    return new Float64Array(w.memory.buffer, out, 1)[0]; };
  const [cx, cy] = px(m.lat, m.lon, z);
  const mpp = 156543.03392 * Math.cos(m.lat * Math.PI / 180) / 2 ** z;

  const link = [];
  if (m.parte === 0) {
    const bil = Math.min(m.ptx, c.ptx) + m.gtx + c.g_tx - 2 * c.perdite - c.ostacoli;
    for (const [nome, la, lo] of m.siti) {
      const d = dist(m.lat, m.lon, la, lo);
      if (d <= c.unisci || d > 2000 * c.raggio) continue;
      const n = Math.max(Math.round(d / c.profilo), 2), [qx, qy] = px(la, lo, z);
      const p = Array.from({length: n + 1}, (_, i) =>
        [Math.floor(cx + (qx - cx) * i / n), Math.floor(cy + (qy - cy) * i / n)]);
      await carica(p, z);
      const v = vista(); v[1] = d / n; p.forEach((q, i) => v[i + 2] = quota(q));
      const dbm = bil - perdita(m.h, c.h_tx, n);
      if (dbm >= c.sens) link.push([nome, la, lo, d / 1000, dbm]);
    }
  }

  const ogni = Math.max(1, Math.round(c.passo / c.profilo)), dp = c.passo / ogni;
  const nr = Math.floor(c.raggio * 1000 / c.passo), na = Math.round(360 / c.azimut);
  const bil = m.ptx + m.gtx + c.g_rx - c.perdite - c.ostacoli;
  const raggi = [];
  for (let a = m.parte; a < na; a += m.parti) {
    const t = a * 2 * Math.PI / na;
    const p = Array.from({length: nr * ogni + 1}, (_, i) =>
      [Math.floor(cx + Math.cos(t) * i * dp / mpp), Math.floor(cy + Math.sin(t) * i * dp / mpp)]);
    await carica(p, z);
    const v = vista(); v[1] = dp; p.forEach((q, i) => v[i + 2] = quota(q));
    const dbm = new Float32Array(nr + 1);
    for (let r = 1; r <= nr; r++) dbm[r] = bil - perdita(m.h, c.h_rx, r * ogni);
    dbm[0] = dbm[1];
    raggi.push([a, dbm]);
    postMessage({avanza: 1});
  }
  postMessage({fine: {raggi, link}});
} catch (e) { postMessage({errore: e.message}); } };
