/* المعجم/ — moved out of the page so the page can run under script-src 'self'. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const norm = (s) => (s || "")
    .replace(/[​-‏‪-‮⁦-⁩﻿]/g, "")
    .replace(/[ً-ْـ]/g, "")
    .replace(/[أإآ]/g, "ا").replace(/ى/g, "ي").replace(/ة/g, "ه")
    .replace(/[؟?«»]/g, "").toLowerCase().trim();
  const pad = (i) => String(i).padStart(2, "0");
  // English names and numbers inside Arabic text: Plex Mono, left to right (brand book §4)
  const fmt = (s) => String(s).split(/([A-Za-z0-9][A-Za-z0-9.,\-\/ ]*[A-Za-z0-9]|[A-Za-z0-9])/)
    .map((p, i) => (i % 2 ? '<span class="lt">' + esc(p) + "</span>" : esc(p))).join("");

  let D, T = {}, ORDER = [], sel = null, hits = null;

  async function load() {
    try {
      const r = await fetch("../data/glossary.json", { cache: "no-store" });
      if (!r.ok) throw new Error(r.status);
      return await r.json();
    } catch (e) {
      return JSON.parse($("glossary-data").textContent);
    }
  }

  function search(q) {
    const n = norm(q);
    if (!n) return null;
    const words = n.split(/\s+/);
    return ORDER.filter((id) => {
      const t = T[id];
      const hay = norm([t.ar, t.en, t.plain, t.analogy, t.why, (t.questions || []).join(" "), (t.aliases || []).join(" ")].join(" "));
      return words.every((w) => hay.includes(w));
    });
  }

  function btn(id, kind, num) {
    const t = T[id];
    const on = id === sel ? "true" : "false";
    const fade = hits && !hits.includes(id) ? " faded" : "";
    if (kind === "big") {
      return '<button type="button" class="big' + fade + '" data-id="' + esc(id) + '" aria-pressed="' + on + '">'
        + '<span class="row"><span class="node" aria-hidden="true"></span><span class="num">' + num + '</span></span>'
        + '<span class="ar">' + esc(t.ar) + '</span><span class="lat">' + esc(t.en) + '</span></button>';
    }
    return '<button type="button" class="small' + fade + '" data-id="' + esc(id) + '" aria-pressed="' + on + '">'
      + '<span class="node" aria-hidden="true"></span><span class="ar">' + esc(t.ar) + '</span><span class="lat">' + esc(t.en) + '</span></button>';
  }

  function render() {
    const P = D.path;
    $("stations").innerHTML = P.stations.map((s, i) => {
      let h = '<div class="station"><div class="tick"></div>' + btn(s.id, "big", pad(i + 1));
      if (s.inside) h += '<div class="inside"><span>' + esc(P.inside_label) + '</span>' + s.inside.map((x) => btn(x, "small")).join("") + '</div>';
      return h + '</div>';
    }).join("");
    $("before").innerHTML = '<span>' + esc(P.before.label) + ':</span>' + btn(P.before.id, "small") + '<span>' + esc(P.before.note) + '</span>';

    const t = T[sel];
    const si = P.stations.findIndex((s) => s.id === sel);
    const host = P.stations.find((s) => (s.inside || []).includes(sel));
    const meta = si >= 0 ? '<span class="n">' + pad(si + 1) + '</span> · ' + esc(P.stations[si].where)
      : host ? esc(P.inside_label) : esc(P.before.label);
    $("reader").innerHTML =
      '<div class="top"><div><p class="meta">' + meta + '</p><h2 id="term">' + esc(t.ar) + '</h2><p class="lat">' + esc(t.en) + '</p></div>'
      + '<div class="nav"><button type="button" id="prev">→ السابق</button><button type="button" class="next" id="next">التالي ←</button></div></div>'
      + '<p class="plain">' + fmt(t.plain) + '</p>'
      + '<div class="two"><div><h3>تشبيه</h3><p>' + fmt(t.analogy) + '</p></div><div><h3>لماذا يهمك؟</h3><p>' + fmt(t.why) + '</p></div></div>'
      + '<div class="qs"><h3>أسئلة تقودك إلى هنا</h3><ul>' + (t.questions || []).map((q) => '<li>' + fmt(q) + '</li>').join("") + '</ul></div>';
  }

  function pick(id, push) {
    if (!T[id]) return;
    sel = id;
    render();
    if (push) history.replaceState(null, "", "#" + id);
  }

  document.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-id]");
    if (b) { pick(b.dataset.id, true); return; }
    if (e.target.closest("#prev")) pick(ORDER[(ORDER.indexOf(sel) + ORDER.length - 1) % ORDER.length], true);
    if (e.target.closest("#next")) pick(ORDER[(ORDER.indexOf(sel) + 1) % ORDER.length], true);
  });

  $("q").addEventListener("input", (e) => {
    hits = search(e.target.value);
    const n = $("note");
    if (!hits) n.textContent = "";
    else if (hits.length) { n.textContent = hits.length + " من " + ORDER.length + " · الأقرب: " + T[hits[0]].ar; sel = hits[0]; }
    else n.textContent = "لا يوجد مصطلح مطابق بعد. اقترحه علينا من الرابط في الأسفل.";
    render();
  });

  window.addEventListener("hashchange", () => pick(location.hash.slice(1), false));

  load().then((data) => {
    D = data;
    data.terms.forEach((t) => { T[t.id] = t; });
    const P = data.path;
    P.stations.forEach((s) => { ORDER.push(s.id); (s.inside || []).forEach((x) => ORDER.push(x)); });
    ORDER.push(P.before.id);
    const h = decodeURIComponent(location.hash.slice(1));
    sel = T[h] ? h : "token";
    render();
  });
})();
