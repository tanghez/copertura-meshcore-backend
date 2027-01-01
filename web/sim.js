// Pannello "Simula ripetitore" sulla mappa di copertura.
const SIM = {avvia(mappa, c, siti) {
  const box = L.DomUtil.create("div", "sim", mappa.getContainer());
  box.innerHTML = `<style>.sim{position:absolute;z-index:1001;right:10px;bottom:30px;width:290px;max-height:60%;overflow:auto;
    background:#fff;color:#111;border-radius:8px;box-shadow:0 2px 10px #0004;padding:10px;font:13px system-ui}
    .sim input,.sim select{width:64px;margin:2px 6px 2px 0}.sim td{padding:3px 5px;cursor:pointer}.sim tr.on{background:#dbeafe}</style>
    <button id="s-apri">Simula un ripetitore</button><div id="s-corpo" hidden>
    <p id="s-stato">Tocca la mappa per scegliere la posizione.</p>
    Antenna (m) <input id="s-h" type="number" value="5" min="0.5" max="3000" step="0.5"><br>
    Potenza (dBm) <input id="s-p" type="number" value="${c.ptx}"> dBi <input id="s-g" type="number" value="${c.g_tx}"><br>
    <select id="s-q" style="width:auto"><option value="1,300">Rapida</option><option value="${c.azimut},${c.passo}">Precisa (come la mappa)</option></select>
    <button id="s-via" disabled>Calcola</button><table id="s-tab"></table><div id="s-link"></div></div>`;
  L.DomEvent.disableClickPropagation(box); L.DomEvent.disableScrollPropagation(box);
  const $ = id => box.querySelector("#" + id), strati = L.layerGroup().addTo(mappa), prove = [];
  let punto, segno, occupato = false;
  $("s-apri").onclick = () => { $("s-corpo").hidden = !$("s-corpo").hidden;
    if ($("s-corpo").hidden) { strati.clearLayers(); if (segno) segno.remove(); segno = punto = null; $("s-via").disabled = true; } };
  mappa.on("click", e => {
    if ($("s-corpo").hidden || occupato) return;
    punto = e.latlng;
    segno ? segno.setLatLng(punto) : segno = L.circleMarker(punto, {radius: 9, color: "#fff", fillColor: "#dc2626", fillOpacity: 1}).addTo(mappa);
    $("s-via").disabled = false;
    $("s-stato").textContent = punto.lat.toFixed(4) + ", " + punto.lng.toFixed(4);
  });

  function mostra(p) {
    strati.clearLayers(); segno.setLatLng(p.dove);
    L.imageOverlay(p.img, p.angoli, {opacity: .8}).addTo(strati);
    $("s-link").textContent = p.link.length ? "Ripetitori raggiunti:" : "Nessun ripetitore raggiunto.";
    p.link.forEach(([nome, la, lo, km, dbm]) => {
      const limite = dbm < c.sens + 10;
      const t = `${nome}, ${km.toFixed(1)} km, ${Math.round(dbm)} dBm${limite ? " (al limite)" : ""}`;
      L.polyline([p.dove, [la, lo]], {color: limite ? "#d97706" : "#dc2626", weight: 2, dashArray: limite ? "5 6" : null}).addTo(strati);
      $("s-link").appendChild(document.createElement("div")).textContent = t;
    });
    [...$("s-tab").rows].forEach((r, i) => r.className = prove[i] === p ? "on" : "");
  }

  // Disegna il risultato e lo confronta con le tessere della rete attuale
  async function disegna(raggi, az, passo, lat, lon) {
    const z = c.zoom, n256 = 256 * 2 ** z, R = Math.PI / 180;
    const cx = (lon + 180) / 360 * n256, cy = (1 - Math.asinh(Math.tan(lat * R)) / Math.PI) / 2 * n256;
    const mpp = 156543.03392 * Math.cos(lat * R) / 2 ** z, n = Math.floor(c.raggio * 1000 / mpp);
    const x0 = Math.floor(cx) - n, y0 = Math.floor(cy) - n, L_ = 2 * n + 1;
    const ll = (x, y) => [Math.atan(Math.sinh(Math.PI * (1 - 2 * y / n256))) / R, x / n256 * 360 - 180];
    const tela = () => Object.assign(document.createElement("canvas"), {width: L_, height: L_});
    const rete = tela().getContext("2d", {willReadFrequently: true}), attesa = [];
    for (let tx = x0 >> 8; tx <= (x0 + L_) >> 8; tx++) for (let ty = y0 >> 8; ty <= (y0 + L_) >> 8; ty++)
      attesa.push(new Promise(ok => { const i = new Image();
        i.onload = () => { rete.drawImage(i, tx * 256 - x0, ty * 256 - y0); ok(); }; i.onerror = ok;
        i.src = `copertura_tiles/segnale/${z}/${tx}/${ty}.png`; }));
    await Promise.all(attesa);
    const italia = tela().getContext("2d", {willReadFrequently: true});
    const anelli = await fetch("confini.json").then(r => r.ok ? r.json() : null);
    if (anelli) { italia.beginPath(); anelli.forEach(a => a.forEach(([lo, la]) => italia.lineTo(
        (lo + 180) / 360 * n256 - x0, (1 - Math.asinh(Math.tan(la * R)) / Math.PI) / 2 * n256 - y0) ) || italia.closePath());
      italia.fill(); } else italia.fillRect(0, 0, L_, L_);
    const vecchia = rete.getImageData(0, 0, L_, L_).data, terra = italia.getImageData(0, 0, L_, L_).data;
    const g = tela().getContext("2d"), img = g.createImageData(L_, L_), na = raggi.length;
    let totale = 0, nuova = 0;
    for (let y = 0; y < L_; y++) {
      const km2 = (156543.03392 * Math.cos(ll(0, y0 + y + .5)[0] * R) / 2 ** z / 1000) ** 2;
      for (let x = 0; x < L_; x++) {
        const dx = x0 + x + .5 - cx, dy = y0 + y + .5 - cy, r = Math.hypot(dx, dy) * mpp / passo;
        if (r >= raggi[0].length - 1) continue;
        const t = (Math.atan2(dy, dx) / (2 * Math.PI) + 1) * na % na, r0 = r | 0, t0 = t | 0;
        const a = raggi[t0], b = raggi[(t0 + 1) % na], fr = r - r0, ft = t - t0;
        const dbm = (a[r0] * (1 - fr) + a[r0 + 1] * fr) * (1 - ft) + (b[r0] * (1 - fr) + b[r0 + 1] * fr) * ft;
        if (dbm < c.sens) continue;
        const i = 4 * (y * L_ + x), nuovo = !vecchia[i + 3];
        if (terra[i + 3] > 127) { totale += km2; if (nuovo) nuova += km2; }
        img.data.set(nuovo ? [22, 163, 74, 220] : [37, 99, 235, 90], i);
      }
    }
    g.putImageData(img, 0, 0);
    return {totale, nuova, img: g.canvas.toDataURL(), angoli: [ll(x0, y0), ll(x0 + L_, y0 + L_)]};
  }

  $("s-via").onclick = () => {
    const h = +$("s-h").value, ptx = +$("s-p").value, gtx = +$("s-g").value;
    if (!(h >= .5 && h <= 3000)) return $("s-stato").textContent = "L'altezza deve essere tra 0,5 e 3000 m.";
    const [az, passo] = $("s-q").value.split(",").map(Number), {lat, lng: lon} = punto;
    const parti = Math.max(1, Math.min((navigator.hardwareConcurrency || 2) - 1, 8)), na = Math.round(360 / az);
    const raggi = [], link = [], lavori = []; let fatti = 0, finiti = 0;
    occupato = $("s-via").disabled = true;
    const chiudi = testo => { lavori.forEach(w => w.terminate()); occupato = $("s-via").disabled = false; $("s-stato").textContent = testo; };
    for (let parte = 0; parte < parti; parte++) {
      const w = new Worker("web/sim-worker.js"); lavori.push(w);
      w.onerror = () => chiudi("Calcolo non avviato: ricarica la pagina.");
      w.onmessage = async ({data: d}) => {
        if (d.errore) return chiudi("Errore: " + d.errore);
        if (d.avanza) return $("s-stato").textContent = `Calcolo ${Math.round(100 * ++fatti / na)}%`;
        d.fine.raggi.forEach(([a, v]) => raggi[a] = v); link.push(...d.fine.link);
        if (++finiti < parti) return;
        try {
          const p = await disegna(raggi, az, passo, lat, lon);
          p.dove = [lat, lon]; p.link = link.sort((a, b) => a[3] - b[3]); prove.push(p);
          const riga = $("s-tab").insertRow(); riga.onclick = () => mostra(p);
          [`${h} m`, `${Math.round(p.totale)} km²`, `+${p.nuova.toFixed(1)} km²`, `${link.length} rpt`]
            .forEach(t => riga.insertCell().textContent = t);
          mostra(p); chiudi("Verde: copertura nuova. Blu: già coperta.");
        } catch (e) { chiudi("Errore: " + e.message); }
      };
      w.postMessage({c, siti, lat, lon, h, ptx, gtx, az, passo, parte, parti});
    }
  };
}};
