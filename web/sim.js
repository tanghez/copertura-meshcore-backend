// Pannello "Simula ripetitore" sulla mappa di copertura.
const SIM = {avvia(mappa, c, siti) {
  // stesso aspetto del pannello layer (classi .mc); qui solo posizione e parti proprie
  const box = L.DomUtil.create("div", "mc sim chiuso", mappa.getContainer());
  // stessa scala della copertura generale; colore unico per il contributo aggiuntivo
  const AGGIUNTA = "#06b6d4", ALFA = 160, COLORE_LINK = "#7c3aed";
  box.innerHTML = `<style>
    .leaflet-image-layer{image-rendering:pixelated}
    .mc.sim{top:auto;left:auto;right:12px;bottom:30px;max-height:calc(100% - 120px)}
    .sim .campi{display:flex;gap:6px}.sim .campi label{flex:1;text-transform:none}
    .sim input{box-sizing:border-box;width:100%;margin-top:3px;padding:4px 8px;border:1px solid #d1d5db;border-radius:8px;
     background:#fff;color:#111827;font:inherit}
    .sim .seg{margin-top:8px}.sim button:disabled{opacity:.45;cursor:default}
    .sim .seg #s-link-toggle{white-space:nowrap}
    .sim .voce-s{display:flex;align-items:stretch;gap:2px;margin-top:4px}
    .mc.sim .s-riga{flex:1;text-align:left;padding:5px 7px;background:#f3f4f6}
    .mc.sim .s-riga:hover,.mc.sim .s-x:hover{background:#e5e7eb}
    .mc.sim .on .s-riga{background:#dbeafe}
    .sim .s-x{color:#6b7280;padding:0 7px}
    .sim summary{cursor:pointer;margin-top:8px;font-weight:600}.sim .elenco{max-height:130px;overflow:auto}
    .sim .elenco div{padding:3px 0;border-bottom:1px solid #f3f4f6}
    .sim .chiave{display:flex;align-items:center;gap:6px;margin-top:4px;font-size:11px;color:#6b7280}
    .sim .chiave i{width:14px;height:10px;border-radius:2px;background:${AGGIUNTA}}
    .sim .chiave-rpt i{width:9px;height:9px;border-radius:50%;background:${COLORE_LINK}}
    @media (max-width:600px){.mc.sim{top:8px;bottom:auto;left:8px;right:54px;max-height:40%}.mc.sim.chiuso{right:auto}}
    </style>
    <header id="s-testa"><b>Simula ripetitore</b><span id="s-freccia">&#9660;</span></header><main>
    <div id="s-stato">Tocca la mappa per scegliere la posizione.</div>
    <div class="campi"><label>Antenna m<input id="s-h" type="number" value="5" min="0.5" max="3000" step="0.5"></label>
    <label>dBm<input id="s-p" type="number" value="${c.ptx}"></label>
    <label>dBi<input id="s-g" type="number" value="${c.g_tx}"></label></div>
    <div class="seg"><button id="s-via" class="on" disabled>Calcola</button>
    <button id="s-link-toggle" class="on" aria-pressed="true" disabled>Link RPT</button></div>
    <div id="s-leg" hidden><div id="s-leg-piena"><label>Segnale del nuovo ripetitore</label>
    <div class="barra" style="background:linear-gradient(90deg,${c.scala})"></div>
    <div class="tacche"><span>${Math.round(c.scala_min)} dBm</span><span>&ge; ${Math.round(c.scala_max)}</span></div></div>
    <div id="s-leg-nuova" class="chiave"><i></i>Copertura aggiunta alla rete</div></div>
    <div id="s-tab"></div><div id="s-link"></div></main>`;
  L.DomEvent.disableClickPropagation(box); L.DomEvent.disableScrollPropagation(box);
  const $ = id => box.querySelector("#" + id), strati = L.layerGroup().addTo(mappa);
  // sotto collegamenti e pallini dei ripetitori, sopra la copertura esistente
  mappa.createPane("sim").style.cssText = "z-index:350;pointer-events:none";
  const linkLinee = L.layerGroup(), linkPunti = L.layerGroup();
  let punto, segno, attiva, strato, occupato = false, numero = 0;
  const chiuso = () => box.classList.contains("chiuso");

  function posiziona(dove) {
    punto = L.latLng(dove);
    segno ? segno.setLatLng(punto) : segno = L.circleMarker(punto, {radius: 9, color: "#fff", fillColor: "#dc2626", fillOpacity: 1}).addTo(mappa);
    $("s-via").disabled = occupato;
  }
  function pulisci() {
    strati.clearLayers(); attiva = strato = null; $("s-link").textContent = ""; $("s-leg").hidden = true;
    mappa.removeLayer(linkLinee); mappa.removeLayer(linkPunti);
    linkLinee.clearLayers(); linkPunti.clearLayers(); $("s-link-toggle").disabled = true;
    $("s-tab").querySelectorAll(".on").forEach(r => r.classList.remove("on"));
  }
  function aggiornaLink() {
    if (attiva && $("s-link-toggle").classList.contains("on")) linkLinee.addTo(mappa);
    else mappa.removeLayer(linkLinee);
  }
  function aggiornaPuntiLink() {
    if (attiva && document.getElementById("mc-rpt").classList.contains("on") && linkPunti.getLayers().length)
      linkPunti.addTo(mappa);
    else mappa.removeLayer(linkPunti);
  }
  function misuraPuntiLink() {
    const r = Math.max(2, Math.min(7, mappa.getZoom() - 5));
    linkPunti.eachLayer(p => p.setRadius(r));
  }
  $("s-link-toggle").onclick = function () {
    this.classList.toggle("on");
    this.setAttribute("aria-pressed", this.classList.contains("on"));
    aggiornaLink();
  };
  document.getElementById("mc-rpt").addEventListener("click", aggiornaPuntiLink);
  mappa.on("zoomend", misuraPuntiLink);
  $("s-testa").onclick = () => {
    $("s-freccia").innerHTML = box.classList.toggle("chiuso") ? "&#9660;" : "&#9650;";
    if (chiuso()) { pulisci(); if (segno) segno.remove(); segno = punto = null; $("s-via").disabled = true; }
  };
  mappa.on("click", e => {
    if (chiuso() || occupato) return;
    posiziona(e.latlng);
    $("s-stato").textContent = punto.lat.toFixed(4) + ", " + punto.lng.toFixed(4);
  });

  // copertura generale accesa (Segnale o Numero): del nuovo ripetitore solo cio' che aggiunge
  const generali = ["mc-segnale", "mc-numero"].map(id => document.getElementById(id));
  const generale = () => generali.some(b => b.classList.contains("on"));
  function vista() {
    if (!attiva) return;
    const solo = generale();
    strato.setUrl(solo ? attiva.nuove : attiva.piena);
    strato.setOpacity(document.getElementById("mc-op").value / 100);
    $("s-leg-piena").hidden = solo; $("s-leg-nuova").style.display = solo ? "" : "none";
  }
  generali.forEach(b => b.addEventListener("click", vista));
  document.getElementById("mc-op").addEventListener("input", vista);

  function mostra(p) {
    pulisci(); posiziona(p.dove); attiva = p; p.voce.classList.add("on"); $("s-leg").hidden = false;
    $("s-link-toggle").disabled = false;
    strato = L.imageOverlay(p.piena, p.angoli, {pane: "sim", className: "leaflet-image-layer"}).addTo(strati);
    vista();
    $("s-stato").textContent = `Simulazione #${p.n}`;
    $("s-link").innerHTML = `${p.link.length ? '<div class="chiave chiave-rpt"><i></i>RPT collegabili</div>' : ""}
      <details><summary>Collegabili (${p.link.length})</summary><div class="elenco"></div></details>`;
    p.link.forEach(([nome, la, lo, km, dbm]) => {
      const limite = dbm < c.sens + 10;
      const t = `${nome}, ${km.toFixed(1)} km, ${Math.round(dbm)} dBm${limite ? " (al limite)" : ""}`;
      L.polyline([p.dove, [la, lo]], {color: limite ? "#d97706" : "#dc2626", weight: 2, dashArray: limite ? "5 6" : null}).addTo(linkLinee);
      L.circleMarker([la, lo], {radius: 5, color: "#fff", weight: 1.5, fillColor: COLORE_LINK, fillOpacity: 1})
        .bindTooltip(nome).addTo(linkPunti);
      $("s-link").querySelector(".elenco").appendChild(document.createElement("div")).textContent = t;
    });
    aggiornaLink(); aggiornaPuntiLink(); misuraPuntiLink();
  }

  function aggiungi(p) {
    p.voce = $("s-tab").appendChild(document.createElement("div")); p.voce.className = "voce-s";
    const riga = p.voce.appendChild(document.createElement("button")), via = p.voce.appendChild(document.createElement("button"));
    riga.className = "s-riga"; riga.title = "Mostra o nascondi sulla mappa";
    [`#${p.n} · ${p.h} m · ${p.gtx} dBi · ${p.ptx} dBm`,
     `${Math.round(p.totale)} km² · nuova +${p.nuova.toFixed(1)} km² · ${p.link.length} rpt`]
      .forEach(t => riga.appendChild(document.createElement("div")).textContent = t);
    riga.onclick = () => {
      if (attiva !== p) return mostra(p);
      pulisci(); $("s-stato").textContent = `Simulazione #${p.n} nascosta.`;
    };
    via.className = "s-x"; via.textContent = "✕"; via.title = `Cancella la simulazione #${p.n}`;
    via.onclick = () => {
      if (attiva === p) { pulisci(); if (segno) segno.remove(); segno = punto = null; $("s-via").disabled = true;
        $("s-stato").textContent = "Tocca la mappa per scegliere la posizione."; }
      p.voce.remove();
    };
  }

  // Disegna il risultato e lo confronta con le tessere della rete attuale
  async function disegna(raggi, lat, lon) {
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
    const na = raggi.length, piena = tela().getContext("2d"), nuove = tela().getContext("2d");
    const tutto = piena.createImageData(L_, L_), solo = nuove.createImageData(L_, L_);
    const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
    const fermi = c.scala.map(rgb), aggiunta = [...rgb(AGGIUNTA), ALFA];
    const colori = Array.from({length: 256}, (_, i) => { const v = i / 255 * (fermi.length - 1);
      const k = Math.min(v | 0, fermi.length - 2);
      return [...fermi[k].map((a, j) => a + (fermi[k + 1][j] - a) * (v - k)), ALFA]; });
    let totale = 0, nuova = 0;
    for (let y = 0; y < L_; y++) {
      const km2 = (156543.03392 * Math.cos(ll(0, y0 + y + .5)[0] * R) / 2 ** z / 1000) ** 2;
      for (let x = 0; x < L_; x++) {
        const dx = x0 + x + .5 - cx, dy = y0 + y + .5 - cy, r = Math.hypot(dx, dy) * mpp / c.passo;
        if (r >= raggi[0].length - 1) continue;
        const t = (Math.atan2(dy, dx) / (2 * Math.PI) + 1) * na % na, r0 = r | 0, t0 = t | 0;
        const a = raggi[t0], b = raggi[(t0 + 1) % na], fr = r - r0, ft = t - t0;
        const dbm = (a[r0] * (1 - fr) + a[r0 + 1] * fr) * (1 - ft) + (b[r0] * (1 - fr) + b[r0 + 1] * fr) * ft;
        if (dbm < c.sens) continue;
        const i = 4 * (y * L_ + x), nuovo = !vecchia[i + 3];
        if (terra[i + 3] > 127) { totale += km2; if (nuovo) nuova += km2; }
        tutto.data.set(colori[Math.round(255 * Math.min(1, Math.max(0, (dbm - c.scala_min) / (c.scala_max - c.scala_min))))], i);
        if (nuovo) solo.data.set(aggiunta, i);
      }
    }
    piena.putImageData(tutto, 0, 0); nuove.putImageData(solo, 0, 0);
    return {totale, nuova, x0, y0, piena: piena.canvas.toDataURL(), nuove: nuove.canvas.toDataURL(),
      angoli: [ll(x0, y0), ll(x0 + L_, y0 + L_)]};
  }

  $("s-via").onclick = () => {
    const h = +$("s-h").value, ptx = +$("s-p").value, gtx = +$("s-g").value;
    if (!(h >= .5 && h <= 3000)) return $("s-stato").textContent = "L'altezza deve essere tra 0,5 e 3000 m.";
    const {lat, lng: lon} = punto;
    const parti = Math.max(1, Math.min((navigator.hardwareConcurrency || 2) - 1, 8)), na = Math.round(360 / c.azimut);
    const raggi = [], link = [], lavori = []; let fatti = 0, finiti = 0;
    occupato = $("s-via").disabled = true;
    const chiudi = testo => { lavori.forEach(w => w.terminate()); occupato = false; $("s-via").disabled = !punto; $("s-stato").textContent = testo; };
    for (let parte = 0; parte < parti; parte++) {
      const w = new Worker("web/sim-worker.js"); lavori.push(w);
      w.onerror = () => chiudi("Calcolo non avviato: ricarica la pagina.");
      w.onmessage = async ({data: d}) => {
        if (d.errore) return chiudi("Errore: " + d.errore);
        if (d.avanza) return $("s-stato").textContent = `Calcolo ${Math.round(100 * ++fatti / na)}%`;
        d.fine.raggi.forEach(([a, v]) => raggi[a] = v); link.push(...d.fine.link);
        if (++finiti < parti) return;
        try {
          const p = await disegna(raggi, lat, lon);
          Object.assign(p, {n: ++numero, h, ptx, gtx, dove: [lat, lon], link: link.sort((a, b) => a[3] - b[3])});
          aggiungi(p); chiudi(`Simulazione #${p.n} pronta.`);
          if (!chiuso()) mostra(p);
        } catch (e) { chiudi("Errore: " + e.message); }
      };
      w.postMessage({c, siti, lat, lon, h, ptx, gtx, parte, parti});
    }
  };
}};
