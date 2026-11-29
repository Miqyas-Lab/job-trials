/* الحاسبة/ — moved out of the page so the page can run under script-src 'self'. */
(function(){
  "use strict";

  let TOK_DATA = null;
  let RESULTS_DATA = null;
  let lastOutputs = null;

  async function loadJson(name, elId, path){
    try {
      const res = await fetch(path, { cache: "no-store" });
      if (!res.ok) throw new Error(String(res.status));
      return await res.json();
    } catch (e) {
      return JSON.parse(document.getElementById(elId).textContent);
    }
  }

  function num(id){
    const v = parseFloat(document.getElementById(id).value);
    return isFinite(v) ? v : 0;
  }

  function fmt(n){
    return n.toLocaleString("en-US", { maximumFractionDigits: 2 });
  }

  function currentTokenizer(){
    const id = document.getElementById("tokenizer-select").value;
    return TOK_DATA.tokenizers.find(t => t.id === id);
  }

  function suggestPowerDraw(){
    if (!RESULTS_DATA) return; // data still loading
    const size = num("model-size");
    const powerField = document.getElementById("power-draw");
    if (!size || powerField.value) return; // don't override a value the user already typed
    const profiles = (RESULTS_DATA.hardware_profiles || []).filter(p => p.model_size_b != null && p.power_draw_w != null);
    if (!profiles.length) return; // no measured profiles published yet — nothing to suggest
    let best = null, bestDiff = Infinity;
    profiles.forEach(p => {
      const diff = Math.abs(p.model_size_b - size);
      if (diff < bestDiff) { bestDiff = diff; best = p; }
    });
    if (best) powerField.placeholder = "مقترح من قياس منشور: " + best.power_draw_w + " (" + best.hardware_name + ")";
  }

  function compute(){
    if (!TOK_DATA) return; // data still loading
    const words = num("monthly-words");
    const utilPct = num("utilization");
    const hwBudget = num("hardware-budget");
    const amortMonths = num("amort-months") || 36;
    const powerW = num("power-draw");
    const elecPrice = num("electricity-price");
    const opsHours = num("ops-hours");
    const opsRate = num("ops-rate");
    const apiPrice = num("api-price");

    const tok = currentTokenizer();
    const arPerWord = tok ? tok.arabic_tokens_per_word : null;

    const hoursActive = (utilPct / 100) * 24 * 30;
    const elecCostMonth = (powerW / 1000) * hoursActive * elecPrice;
    const hwAmortMonth = hwBudget / amortMonths;
    const opsCostMonth = opsHours * opsRate;
    const localCostMonth = hwAmortMonth + elecCostMonth + opsCostMonth;

    let tokensMonth = null, apiCostMonth = null, crossoverWords = null, paybackMonths = null, paybackState = "unmeasured";

    if (arPerWord != null && words > 0) {
      tokensMonth = words * arPerWord;
    }
    if (tokensMonth != null && apiPrice > 0) {
      apiCostMonth = (tokensMonth / 1000) * apiPrice;
    }
    if (arPerWord != null && apiPrice > 0) {
      const crossoverTokens = localCostMonth / (apiPrice / 1000);
      crossoverWords = crossoverTokens / arPerWord;
    }
    if (apiCostMonth != null) {
      const monthlySavings = apiCostMonth - (elecCostMonth + opsCostMonth);
      if (monthlySavings > 0 && hwBudget > 0) {
        paybackMonths = hwBudget / monthlySavings;
        paybackState = "ok";
      } else if (hwBudget > 0) {
        paybackState = "never"; // computable, but local never recoups vs. API at these prices
      }
    }

    lastOutputs = { localCostMonth, apiCostMonth, crossoverWords, paybackMonths, paybackState, tokensMonth, words, tok };
    render(lastOutputs);
  }

  function render(o){
    document.getElementById("out-local").textContent = fmt(o.localCostMonth);
    document.getElementById("out-api").textContent = o.apiCostMonth != null ? fmt(o.apiCostMonth) : "لم يُقَس بعد";
    document.getElementById("out-crossover").textContent = o.crossoverWords != null ? fmt(Math.round(o.crossoverWords)) : "لم يُقَس بعد";

    const paybackEl = document.getElementById("out-payback");
    if (o.paybackState === "ok") paybackEl.textContent = fmt(o.paybackMonths);
    else if (o.paybackState === "never") paybackEl.textContent = "لا يتحقق ضمن هذا السيناريو";
    else paybackEl.textContent = "لم يُقَس بعد";
  }

  function toggleResidencyNote(){
    document.getElementById("residency-note").classList.toggle("show", document.getElementById("residency-toggle").checked);
  }

  function populateTokenizerSelect(){
    const sel = document.getElementById("tokenizer-select");
    sel.innerHTML = TOK_DATA.tokenizers.map(t =>
      '<option value="' + MiqyasUtil.escapeHtml(t.id) + '"' + (t.id === TOK_DATA.default_tokenizer ? " selected" : "") + ">" + MiqyasUtil.escapeHtml(t.name) + "</option>"
    ).join("");
  }

  document.querySelectorAll(".form-grid input, .form-grid select, #tokenizer-select").forEach(el => {
    el.addEventListener("input", () => { suggestPowerDraw(); compute(); });
  });
  document.getElementById("residency-toggle").addEventListener("change", toggleResidencyNote);

  document.getElementById("card-btn").addEventListener("click", async () => {
    if (!lastOutputs) return;
    const o = lastOutputs;
    const cv = document.getElementById("cv");

    await MiqyasCard.renderCard({
      canvas: cv,
      label: "مقياس · الحاسبة",
      footerUrl: "miqyaslab.com/الحاسبة",
      draw(ctx, g){
        let y = 240;
        ctx.font = "500 34px 'IBM Plex Sans Arabic'";
        ctx.fillStyle = g.colors.dim;
        ctx.fillText("التكلفة المحلية شهريًا", g.right, y);
        y += 90;
        ctx.font = "700 90px 'IBM Plex Mono'";
        ctx.fillStyle = g.colors.signal;
        ctx.direction = "ltr"; ctx.textAlign = "right";
        ctx.fillText(fmt(o.localCostMonth), g.right, y);
        ctx.direction = "rtl";
        y += 130;

        ctx.font = "500 34px 'IBM Plex Sans Arabic'";
        ctx.fillStyle = g.colors.dim;
        ctx.fillText("تكلفة الواجهة البرمجية شهريًا", g.right, y);
        y += 90;
        ctx.font = "700 90px 'IBM Plex Mono'";
        ctx.fillStyle = o.apiCostMonth != null ? g.colors.signal : g.colors.dim;
        ctx.direction = "ltr"; ctx.textAlign = "right";
        ctx.fillText(o.apiCostMonth != null ? fmt(o.apiCostMonth) : "n/a", g.right, y);
        ctx.direction = "rtl";
        y += 130;

        ctx.font = "400 34px 'IBM Plex Mono'";
        ctx.fillStyle = g.colors.ink;
        ctx.direction = "ltr"; ctx.textAlign = "right";
        const crossoverText = o.crossoverWords != null ? "crossover " + fmt(Math.round(o.crossoverWords)) + " words/mo" : "crossover n/a";
        ctx.fillText(crossoverText, g.right, y);
        y += 56;
        const paybackText = o.paybackState === "ok" ? "payback " + fmt(o.paybackMonths) + " months"
          : o.paybackState === "never" ? "payback: not within this scenario"
          : "payback n/a";
        ctx.fillText(paybackText, g.right, y);
        ctx.direction = "rtl";
      },
    });
    MiqyasCard.downloadCanvas(cv, "miqyas-calc.png");
  });

  Promise.all([
    loadJson("tokenizers", "tokenizers-data", "../data/tokenizers.json"),
    loadJson("results", "results-data", "../data/results.json"),
  ]).then(([tok, results]) => {
    TOK_DATA = tok;
    RESULTS_DATA = results;
    document.getElementById("v").textContent = "v" + TOK_DATA.version;
    document.getElementById("d").textContent = TOK_DATA.updated || "لم يُحدَّث بعد";
    populateTokenizerSelect();
    compute();
  });
})();
