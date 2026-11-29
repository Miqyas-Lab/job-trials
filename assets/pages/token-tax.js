/* findings/token-tax/ — moved out of the page so the page can run under script-src 'self'. */
(function(){
  "use strict";

  async function loadData(){
    try {
      const res = await fetch("../../data/tokenizers.json", { cache: "no-store" });
      if (!res.ok) throw new Error(String(res.status));
      return await res.json();
    } catch (e) {
      return JSON.parse(document.getElementById("tokenizers-data").textContent);
    }
  }

  const esc = s => MiqyasUtil.escapeHtml(String(s));
  const msa = t => (t.ratios && t.ratios.msa) ? t.ratios.msa : null;

  function renderChart(data){
    const rows = data.tokenizers.filter(t => msa(t)).sort((a, b) => msa(a).ratio - msa(b).ratio);
    const max = Math.max(...rows.map(t => msa(t).ci95[1])) * 1.08;
    const html = rows.map(t => {
      const m = msa(t);
      const pct = (m.ratio / max) * 100;
      const lo = (m.ci95[0] / max) * 100, hi = (m.ci95[1] / max) * 100;
      return "<tr>"
        + '<td class="bar-label">' + esc(t.name) + "</td>"
        + '<td class="bar-cell"><div class="bar-track has-value" style="position:relative">'
        +   '<div class="bar-fill" style="width:' + pct.toFixed(2) + '%"></div>'
        +   '<div style="position:absolute;top:0;height:100%;inset-inline-start:' + lo.toFixed(2) + '%;width:' + Math.max(0.4, hi - lo).toFixed(2) + '%;background:var(--ink);opacity:.35"></div>'
        + "</div></td>"
        + '<td class="bar-value measured">×' + m.ratio.toFixed(2) + ' <span class="ci">[' + m.ci95[0].toFixed(2) + '–' + m.ci95[1].toFixed(2) + ']</span></td>'
        + "</tr>";
    }).join("");
    document.getElementById("chart-area").innerHTML = '<table class="bar-table">'
      + '<caption>' + rows.length + ' مقسّمًا · ' + esc(data.method.sentences) + ' جملة · الفصحى ÷ الإنجليزية</caption>'
      + "<tbody>" + html + "</tbody></table>";
  }

  function renderDialects(data){
    const vars = data.varieties.filter(v => v.id !== "eng");
    const rows = data.tokenizers.filter(t => msa(t)).sort((a, b) => msa(a).ratio - msa(b).ratio);
    let h = '<table class="data-table"><thead><tr><th>المقسّم</th>' + vars.map(v => "<th>" + esc(v.label_ar) + "</th>").join("") + "</tr></thead><tbody>";
    for (const t of rows) {
      const best = Math.min(...vars.map(v => t.ratios[v.id] ? t.ratios[v.id].ratio : Infinity));
      h += "<tr><td>" + esc(t.name) + "</td>" + vars.map(v => {
        const r = t.ratios[v.id];
        return r ? '<td class="num' + (r.ratio === best ? " best" : "") + '">' + r.ratio.toFixed(2) + "</td>" : "<td>—</td>";
      }).join("") + "</tr>";
    }
    document.getElementById("dialect-area").innerHTML = h + "</tbody></table>";
  }

  loadData().then(data => {
    document.getElementById("d").textContent = data.updated || data.generated || "—";
    document.getElementById("n").textContent = String(data.tokenizers.length);
    renderChart(data);
    renderDialects(data);
  });
})();
