/* الأداة/ — moved out of the page so the page can run under script-src 'self'. */
(function(){
  "use strict";

  let DATA = null;
  let worker = null;
  let ready = false;
  let loadingStarted = false;
  let debounceTimer = null;
  let pendingText = null;
  let lastReqId = 0;
  let lastResult = null;
  const progressById = {};

  const SAMPLE_TEXT = "الذكاء الاصطناعي التوليدي يغيّر طريقة عملنا، لكن أغلب الأدوات لا تزال تُقاس بالإنجليزية فقط.";

  const els = {
    textarea: document.getElementById("input"),
    wordCount: document.getElementById("word-count"),
    loading: document.getElementById("loading"),
    resultNumber: document.getElementById("result-number"),
    resultLabel: document.getElementById("result-tokenizer"),
    resultSub: document.getElementById("result-sub"),
    chips: document.getElementById("chips"),
    chipsLabel: document.getElementById("chips-label"),
    tbody: document.getElementById("table-body"),
    cardBtn: document.getElementById("card-btn"),
    sampleBtn: document.getElementById("sample-btn"),
  };

  async function loadData(){
    try {
      const res = await fetch("../data/tokenizers.json", { cache: "no-store" });
      if (!res.ok) throw new Error(String(res.status));
      return await res.json();
    } catch (e) {
      return JSON.parse(document.getElementById("tokenizers-data").textContent);
    }
  }

  function wordCount(text){
    const words = text.trim().split(/\s+/).filter(Boolean);
    return words.length;
  }

  function defaultTokenizer(){
    return DATA.tokenizers.find(t => t.id === DATA.default_tokenizer) || DATA.tokenizers[0];
  }

  function ensureWorker(){
    if (worker) return;
    worker = new Worker("./tokenizer-worker.js", { type: "module" });
    worker.onmessage = onWorkerMessage;
  }

  function startLoading(){
    if (loadingStarted) return;
    loadingStarted = true;
    ensureWorker();
    els.loading.hidden = false;
    renderLoadingStatus();
    const list = DATA.tokenizers.map(t => ({ id: t.id, hf: t.hf_model, rev: t.hf_revision || null })).filter(t => t.hf);
    worker.postMessage({ type: "init", tokenizers: list });
  }

  function renderLoadingStatus(){
    const total = DATA.tokenizers.filter(t => t.hf_model).length;
    const done = Object.values(progressById).filter(p => p.status === "ready" || p.status === "error").length;
    els.loading.textContent = "جارٍ تحميل المقسّمات لأول مرة… (" + done + "/" + total + ") — تُحمَّل مرة واحدة وتبقى في المتصفح";
  }

  function onWorkerMessage(e){
    const msg = e.data;
    if (msg.type === "progress") {
      progressById[msg.id] = msg;
      renderLoadingStatus();
    } else if (msg.type === "init-done") {
      ready = true;
      els.loading.hidden = true;
      if (pendingText !== null) runTokenize(pendingText);
    } else if (msg.type === "tokenize-result") {
      renderResults(msg);
    }
  }

  function onInput(){
    const text = els.textarea.value;
    els.wordCount.textContent = wordCount(text);
    clearTimeout(debounceTimer);
    if (!text.trim()) {
      clearResults();
      return;
    }
    debounceTimer = setTimeout(() => {
      if (!DATA) { pendingText = text; return; } // tokenizers.json still loading — try again once it lands
      if (!loadingStarted) startLoading();
      if (ready) runTokenize(text);
      else pendingText = text;
    }, 450);
  }

  function runTokenize(text){
    pendingText = null;
    const reqId = ++lastReqId;
    worker.postMessage({ type: "tokenize", reqId, text, chipsFor: DATA.default_tokenizer });
  }

  function renderResults(msg){
    if (msg.reqId !== lastReqId) return; // stale response
    const words = wordCount(els.textarea.value);
    lastResult = { words, counts: msg.counts, errors: msg.errors, chips: msg.chips };

    let rows = "";
    DATA.tokenizers.forEach(t => {
      const count = msg.counts[t.id];
      const err = msg.errors[t.id];
      const tpw = (count != null && words > 0) ? (count / words) : null;
      const ratio = (tpw != null && t.english_tokens_per_word) ? (tpw / t.english_tokens_per_word) : null;
      rows += "<tr>"
        + "<td>" + MiqyasUtil.escapeHtml(t.name) + "</td>"
        + '<td class="num">' + (err ? "تعذّر التحميل" : (count != null ? count : "—")) + "</td>"
        + '<td class="num">' + (tpw != null ? tpw.toFixed(2) : "—") + "</td>"
        + '<td class="num">' + (ratio != null ? ("×" + ratio.toFixed(2)) : "لم يُقَس بعد") + "</td>"
        + "</tr>";
    });
    els.tbody.innerHTML = rows;

    const def = defaultTokenizer();
    const defCount = msg.counts[def.id];
    const defTpw = (defCount != null && words > 0) ? (defCount / words) : null;
    const defRatio = (defTpw != null && def.english_tokens_per_word) ? (defTpw / def.english_tokens_per_word) : null;

    els.resultLabel.textContent = "النسبة إلى الإنجليزية · " + def.name;
    els.resultNumber.textContent = defRatio != null ? ("×" + defRatio.toFixed(2)) : "لم يُقَس بعد";
    els.resultSub.textContent = defTpw != null
      ? ("رموز لكل كلمة (عربي، مقاس الآن): " + defTpw.toFixed(2) + " — الكلمات: " + words + " — الرموز: " + defCount)
      : "اكتب نصًا لقياس الرموز.";

    if (msg.chips && msg.chips.length) {
      els.chipsLabel.hidden = false;
      els.chips.innerHTML = msg.chips.map(t => '<span class="token-chip">' + MiqyasUtil.escapeHtml(t) + "</span>").join("");
    } else {
      els.chipsLabel.hidden = true;
      els.chips.innerHTML = "";
    }
  }

  function clearResults(){
    els.tbody.innerHTML = "";
    els.chips.innerHTML = "";
    els.chipsLabel.hidden = true;
    els.resultNumber.textContent = "—";
    els.resultSub.textContent = "اكتب نصًا لقياس الرموز.";
    lastResult = null;
  }

  els.textarea.addEventListener("input", onInput);
  els.sampleBtn.addEventListener("click", () => {
    els.textarea.value = SAMPLE_TEXT;
    onInput();
    els.textarea.focus();
  });

  els.cardBtn.addEventListener("click", async () => {
    if (!DATA) return;
    const def = defaultTokenizer();
    const cv = document.getElementById("cv");
    const words = lastResult ? lastResult.words : 0;
    const count = lastResult ? lastResult.counts[def.id] : null;
    const tpw = (lastResult && words > 0 && count != null) ? count / words : null;
    const ratio = (tpw != null && def.english_tokens_per_word) ? tpw / def.english_tokens_per_word : null;
    const ratioText = ratio != null ? ("×" + ratio.toFixed(2)) : "لم يُقَس بعد";

    await MiqyasCard.renderCard({
      canvas: cv,
      label: "مقياس · الأداة   " + def.name,
      footerUrl: "miqyaslab.com/الأداة",
      draw(ctx, g){
        let y = 300;
        ctx.font = "700 150px 'IBM Plex Mono'";
        ctx.fillStyle = g.colors.signal;
        ctx.direction = "ltr"; ctx.textAlign = "right";
        ctx.fillText(ratioText, g.right, y);
        ctx.direction = "rtl";
        y += 110;

        ctx.font = "500 42px 'IBM Plex Sans Arabic'";
        ctx.fillStyle = g.colors.dim;
        ctx.fillText("النسبة إلى الإنجليزية · " + def.name, g.right, y);
        y += 110;

        ctx.font = "400 38px 'IBM Plex Mono'";
        ctx.fillStyle = g.colors.ink;
        ctx.direction = "ltr"; ctx.textAlign = "right";
        ctx.fillText("words " + words + "   tokens " + (count != null ? count : "—"), g.right, y);
        ctx.direction = "rtl";
      },
    });
    MiqyasCard.downloadCanvas(cv, "miqyas-tokenizer-" + def.id + ".png");
  });

  loadData().then(data => {
    DATA = data;
    document.getElementById("v").textContent = "v" + DATA.version;
    document.getElementById("n").textContent = DATA.tokenizers.length;
    document.getElementById("d").textContent = DATA.updated || "لم يُحدَّث بعد";
    let rows = "";
    DATA.tokenizers.forEach(t => {
      rows += "<tr><td>" + MiqyasUtil.escapeHtml(t.name) + "</td><td class=\"num\">—</td><td class=\"num\">—</td><td class=\"num\">—</td></tr>";
    });
    els.tbody.innerHTML = rows;
    els.resultLabel.textContent = "النسبة إلى الإنجليزية · " + defaultTokenizer().name;
    if (pendingText !== null) {
      if (!loadingStarted) startLoading();
      // startLoading() is async under the hood (worker init); tokenize fires
      // once "init-done" arrives, same as the normal onInput path.
    }
  });
})();
