/* المعيار/ — moved out of the page so the page can run under script-src 'self'. */
(function(){
  "use strict";

  async function loadJson(elId, path){
    try {
      const res = await fetch(path, { cache: "no-store" });
      if (!res.ok) throw new Error(String(res.status));
      return await res.json();
    } catch (e) {
      return JSON.parse(document.getElementById(elId).textContent);
    }
  }

  const esc = MiqyasUtil.escapeHtml;
  function ltr(s){ return '<span dir="ltr">' + esc(s) + '</span>'; }
  const NA = "لم يُقَس بعد";

  const LADDER_ORDER = ["l1b-f16", "l1b-q8", "l1b-q5", "l1b-q4"];

  // ── receipts: model+prompt+week(+think) -> run path ────
  function buildRunIndex(runs){
    const idx = {};
    runs.runs.forEach(r => {
      if (r.run_type !== "quality") return;
      const thinkKey = r.config.think === false ? "nothink" : "default";
      idx[r.week + "|" + r.model.id + "|" + r.prompt.id + "|" + thinkKey] = r.path;
    });
    return idx;
  }
  function scoreConfigKey(s){ return s.config === "think:false" ? "nothink" : "default"; }
  function receiptCell(s, runIndex){
    const key = s.week + "|" + s.model + "|" + s.prompt + "|" + scoreConfigKey(s);
    const path = runIndex[key];
    const value = esc(String(s.value)) + '<span class="pm">/' + esc(String(s.max)) + "</span>";
    if (!path || !/^runs\/[A-Za-z0-9._\/-]+\.json$/.test(path)) return '<td class="num measured">' + value + "</td>";
    return '<td class="num measured"><a class="score-link" href="../' + esc(path) + '" target="_blank" rel="noopener">' + value + "</a></td>";
  }
  const RECEIPT_HINT = '<p class="hint">اضغط أي رقم لرؤية الإيصال الخام — الطلب، الناتج الكامل، وعدد الرموز، وسبب التوقف، والإعداد، والبيئة. <span dir="ltr">فحص ↗</span> · <a class="methodology-link" href="#methodology-panel">رتبة التقييم والمنهجية ↓</a></p>';

  // ── tabs ──────────────────────────────────────────────
  function initTabs(){
    const tabs = document.querySelectorAll(".week-tab");
    tabs.forEach(tab => {
      tab.addEventListener("click", () => {
        tabs.forEach(t => {
          const selected = t === tab;
          t.setAttribute("aria-selected", String(selected));
          document.getElementById(t.getAttribute("aria-controls")).hidden = !selected;
        });
      });
    });
  }

  function initMethodologyLinks(){
    document.querySelectorAll("a.methodology-link").forEach(a => {
      a.addEventListener("click", () => {
        const details = document.getElementById("methodology-details");
        if (details) details.open = true;
      });
    });
  }

  // ── methodology panel ───────────────────────────────────
  function renderMethodology(rubric, benchmarks){
    const dimsEl = document.getElementById("methodology-rubric");
    dimsEl.innerHTML = rubric.dimensions.map(d =>
      "<div><b>" + esc(d.ar) + "</b> " + ltr(d.id) + " — " + esc(d.desc_ar) + "</div>"
    ).join("") + "<div>المقياس: " + rubric.scale.min + "–" + rubric.scale.max + "</div>";

    const excEl = document.getElementById("methodology-exceptions");
    excEl.innerHTML = '<h3 class="subhead">الاستثناءات</h3>'
      + rubric.exceptions.map(e =>
        '<div class="exception-block"><b>' + ltr(e.prompt_id) + "</b> — " + esc(e.rule_ar) + "</div>"
      ).join("");

    const protoEl = document.getElementById("methodology-protocol");
    const proto = (benchmarks.benchmarks || [])[0];
    if (proto){
      protoEl.innerHTML = '<h3 class="subhead">بروتوكول الجلسة المعزولة</h3>'
        + "<p>قياسات السرعة في سلّم التكميم (الأسبوع ٢) اتّبعت بروتوكولًا موحّدًا لكل مستوى:</p>"
        + '<div class="citation-box">' + esc(proto.protocol_note_en) + "</div>";
    }

    const limEl = document.getElementById("methodology-limitations");
    limEl.innerHTML = '<h3 class="subhead">القيود المعروفة</h3>'
      + '<div class="rubric-key">' + rubric.known_limitations.map(l => "<div>" + esc(l.ar) + "</div>").join("") + "</div>";
  }

  // ── strip ─────────────────────────────────────────────
  function renderStrip(machines, runs){
    document.getElementById("n").textContent = runs.runs.length;
    const modelIds = new Set(runs.runs.map(r => r.model.id));
    document.getElementById("models-count").textContent = modelIds.size;
    document.getElementById("hw").innerHTML = machines.machines.map(m => esc(m.label_ar)).join(" · ");
    const timestamps = runs.runs.map(r => r.timestamp).filter(Boolean).sort();
    const latest = timestamps[timestamps.length - 1];
    if (latest){
      const d = latest.slice(0,4) + "-" + latest.slice(4,6) + "-" + latest.slice(6,8);
      document.getElementById("d").textContent = d;
    }
  }

  // ── ladder table ──────────────────────────────────────
  function renderLadder(benchmarks){
    const area = document.getElementById("ladder-area");
    const byModel = {};
    benchmarks.benchmarks.forEach(b => { byModel[b.model.id] = b; });
    const rows = LADDER_ORDER.filter(id => byModel[id]).map(id => {
      const b = byModel[id];
      const pp = b.metrics.pp512_tok_s, tg = b.metrics.tg128_tok_s;
      return "<tr><td>" + ltr(b.model.quantization) + "</td>"
        + '<td class="num">' + esc(String(b.model.size_mib)) + " " + ltr("MiB") + "</td>"
        + '<td class="num measured">' + esc(String(pp.mean)) + ' <span class="pm">± ' + esc(String(pp.stdev)) + "</span></td>"
        + '<td class="num measured">' + esc(String(tg.mean)) + ' <span class="pm">± ' + esc(String(tg.stdev)) + "</span></td>"
        + "</tr>";
    }).join("");
    area.innerHTML = '<table class="data-table"><thead><tr>'
      + "<th>المستوى</th><th>الحجم</th><th>" + ltr("pp512") + " (رمز/ث)</th><th>" + ltr("tg128") + " (رمز/ث)</th>"
      + "</tr></thead><tbody>" + rows + "</tbody></table>"
      + '<p class="hint">' + ltr("llama-bench") + "، خمس تكرارات لكل مستوى، جلسة معزولة على جهاز بارد. المصدر: " + esc(benchmarks.benchmarks[0] ? benchmarks.benchmarks[0].build : "")
      + ' · <a class="methodology-link" href="#methodology-panel">بروتوكول الجلسة المعزولة ↓</a></p>';
  }

  // ── thermal finding ───────────────────────────────────
  function renderThermal(benchmarks){
    const finding = (benchmarks.findings || [])[0];
    const area = document.getElementById("thermal-area");
    const intro = document.getElementById("thermal-intro");
    if (!finding){
      intro.textContent = "";
      area.innerHTML = '<p class="empty">' + NA + "</p>";
      return;
    }
    intro.innerHTML = "نفس الملف (" + ltr(finding.model.id + " · " + finding.model.quantization)
      + ")، خمس قياسات تحت ظروف حرارية وذاكرة تخزين مؤقت مختلفة. " + esc(finding.note_en);

    const rows = finding.measurements.map(m => {
      const cls = m.valid ? "" : " row-invalid";
      const tag = m.valid
        ? '<span class="valid-tag ok">صالح</span>'
        : '<span class="valid-tag bad">غير صالح</span>';
      return '<tr class="' + cls.trim() + '">'
        + "<td>" + esc(m.condition_ar) + "<div class=\"cond-note\">" + esc(m.condition_en) + "</div></td>"
        + '<td class="num' + (m.valid ? " measured" : "") + '">' + esc(String(m.tg128)) + " " + ltr("tg128") + "</td>"
        + '<td class="num">' + '<span class="pm">± ' + esc(String(m.stdev)) + "</span></td>"
        + "<td>" + tag + "</td>"
        + "</tr>";
    }).join("");

    let discardedRows = "";
    (finding.discarded || []).forEach(d => {
      discardedRows += '<tr class="row-invalid">'
        + "<td>" + esc(d.measurement) + "<div class=\"cond-note\">" + esc(d.reason_en) + "</div></td>"
        + '<td class="num">' + esc(String(d.value)) + " " + ltr("pp512") + "</td>"
        + '<td class="num"><span class="pm">± ' + esc(String(d.stdev)) + "</span></td>"
        + '<td><span class="valid-tag bad">مستبعد</span></td>'
        + "</tr>";
    });

    area.innerHTML = '<table class="data-table"><thead><tr>'
      + "<th>الظرف</th><th>القياس</th><th>الانحراف</th><th>الصلاحية</th>"
      + "</tr></thead><tbody>" + rows + discardedRows + "</tbody></table>"
      + '<p class="hint">الفارق بين أعلى قيمة وأدنى قيمة لنفس الملف: ٢٫٢×، من رتبة أثر التكميم نفسه الذي يقيسه سلّم التكميم أعلاه.'
      + ' · <a class="methodology-link" href="#methodology-panel">بروتوكول الجلسة المعزولة ↓</a></p>';
  }

  // ── week 2 quality table ──────────────────────────────
  function renderW2Quality(scores, findings, prompts, runIndex){
    const promptOrder = ["P1","P2","P3","P4","P5"];
    const promptById = {};
    (prompts.prompts || []).forEach(p => { promptById[p.id] = p; });

    const w2scores = scores.scores.filter(s => s.week === 2);
    const byPromptModel = {};
    w2scores.forEach(s => {
      byPromptModel[s.prompt + "|" + s.model] = s;
    });

    const totals = {};
    LADDER_ORDER.forEach(id => { totals[id] = { sum: 0, max: 0 }; });

    const bodyRows = promptOrder.map(pid => {
      const p = promptById[pid];
      const label = p ? esc(p.category) + " <span class=\"en\">" + esc(pid) + "</span>" : esc(pid);
      const cells = LADDER_ORDER.map(modelId => {
        const s = byPromptModel[pid + "|" + modelId];
        if (!s) return '<td class="num">' + NA + "</td>";
        totals[modelId].sum += s.value;
        totals[modelId].max += s.max;
        return receiptCell(s, runIndex);
      }).join("");
      return "<tr><td>" + label + "</td>" + cells + "</tr>";
    }).join("");

    const totalRow = "<tr><td><b>الإجمالي</b></td>" + LADDER_ORDER.map(modelId => {
      const t = totals[modelId];
      return '<td class="num measured"><b>' + t.sum + '<span class="pm">/' + t.max + "</span></b></td>";
    }).join("") + "</tr>";

    const headModels = LADDER_ORDER.map(id => "<th>" + ltr(id) + "</th>").join("");

    const area = document.getElementById("w2-quality-area");
    area.innerHTML = '<table class="data-table"><thead><tr><th>الموجّه</th>' + headModels + "</tr></thead><tbody>"
      + bodyRows + totalRow + "</tbody></table>" + RECEIPT_HINT;

    const f = (findings.findings || []).find(x => x.slug === "quantization-arabic-inconclusive");
    const banner = document.getElementById("w2-quality-banner");
    if (f){
      banner.innerHTML = '<div class="banner">'
        + "<p><b>" + esc(f.title_ar) + "</b></p>"
        + "<p>" + esc(f.summary_ar) + "</p>"
        + '<p class="caution">هذا نتيجة غير حاسمة، لا دليل على أن التكميم غير ضار بالعربية — العيّنة صغيرة (خمسة موجّهات) والنموذج غير المكمّم (' + ltr("F16") + ') نفسه سجّل أدنى إجمالي، ما يشير إلى فشل في سعة النموذج الأساسي (١B) قبل أي أثر للتكميم، لا إلى أن التكميم بريء. يُعاد الاختبار على نموذج أكبر في الأسبوع الثامن.</p>'
        + "</div>";
    }
  }

  // ── week 1 quality table ──────────────────────────────
  function renderW1Quality(scores, prompts, runIndex){
    const promptOrder = ["P1","P2","P3","P4","P5","P6","P7"];
    const promptById = {};
    (prompts.prompts || []).forEach(p => { promptById[p.id] = p; });

    const columns = [
      { model: "qwen3:8b", config: "think:false", label: "qwen3:8b", sub: "think:false" },
      { model: "llama3.2:3b", config: "default", label: "llama3.2:3b", sub: "افتراضي" },
    ];

    const byKey = {};
    scores.scores.filter(s => s.week === 1).forEach(s => {
      byKey[s.prompt + "|" + s.model + "|" + s.config] = s;
    });

    const bodyRows = promptOrder.map(pid => {
      const p = promptById[pid];
      const label = p ? esc(p.category) + ' <span class="en">' + esc(pid) + "</span>" : esc(pid);
      const cells = columns.map(col => {
        const s = byKey[pid + "|" + col.model + "|" + col.config];
        if (!s) return '<td class="num">' + NA + "</td>";
        return receiptCell(s, runIndex);
      }).join("");
      return "<tr><td>" + label + "</td>" + cells + "</tr>";
    }).join("");

    const headModels = columns.map(col =>
      "<th>" + ltr(col.label) + '<div class="cond-note">' + ltr(col.sub) + "</div></th>"
    ).join("");

    const area = document.getElementById("w1-quality-area");
    area.innerHTML = '<table class="data-table"><thead><tr><th>الموجّه</th>' + headModels + "</tr></thead><tbody>"
      + bodyRows + "</tbody></table>" + RECEIPT_HINT;
  }

  // ── week 1 speed table ─────────────────────────────────
  function median(arr){
    if (!arr.length) return null;
    const sorted = arr.slice().sort((a, b) => a - b);
    const mid = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  }

  const MODEL_ORDER = ["llama3.2:1b", "qwen3:1.7b", "llama3.2:3b", "qwen3:8b"];
  const MACHINE_ORDER = ["machine-a", "machine-b"];

  const STATE_LABEL = { clean: "نظيف", loaded: "محمّل" };
  const STATE_ORDER = ["clean", "loaded", "na"];

  function renderW1Speed(runs, machines){
    const machineLabel = {};
    machines.machines.forEach(m => { machineLabel[m.id] = m.label_ar; });

    const timing = runs.runs.filter(r => r.week === 1 && r.run_type === "timing");
    const groups = {};
    timing.forEach(r => {
      const thinkKey = r.config.think === false ? "nothink" : "default";
      const stateKey = r.machine_state || "na";
      const key = r.model.id + "|" + r.machine + "|" + thinkKey + "|" + stateKey;
      if (!groups[key]) groups[key] = { model: r.model.id, machine: r.machine, think: r.config.think, state: stateKey, main: [], corroborating: [] };
      (r.protocol === "corroborating" ? groups[key].corroborating : groups[key].main).push(r);
    });

    const keys = Object.keys(groups).sort((ka, kb) => {
      const a = groups[ka], b = groups[kb];
      const mi = MODEL_ORDER.indexOf(a.model) - MODEL_ORDER.indexOf(b.model);
      if (mi) return mi;
      const mai = MACHINE_ORDER.indexOf(a.machine) - MACHINE_ORDER.indexOf(b.machine);
      if (mai) return mai;
      const si = STATE_ORDER.indexOf(a.state) - STATE_ORDER.indexOf(b.state);
      if (si) return si;
      return (a.think === false ? 1 : 0) - (b.think === false ? 1 : 0);
    });

    const rows = keys.map(key => {
      const g = groups[key];
      const rates = g.main.map(r => r.metrics.eval_rate);
      const med = median(rates);
      const medDisplay = med == null ? NA : Math.round(med * 100) / 100;
      const thinkTag = g.think === false ? '<div class="cond-note">' + ltr("think:false") + "</div>" : "";
      const stateCell = g.state === "na" ? "—" : STATE_LABEL[g.state];
      let html = "<tr><td>" + ltr(g.model) + thinkTag + "</td>"
        + "<td>" + esc(machineLabel[g.machine] || g.machine) + "</td>"
        + "<td>" + stateCell + "</td>"
        + '<td class="num measured">' + medDisplay + "</td>"
        + '<td class="num">' + g.main.length + "</td></tr>";
      g.corroborating.forEach(r => {
        html += '<tr class="row-invalid"><td>' + ltr(g.model) + ' <span class="valid-tag bad">مساندة</span></td>'
          + "<td>" + esc(machineLabel[g.machine] || g.machine) + "</td>"
          + "<td>" + stateCell + "</td>"
          + '<td class="num measured">' + esc(String(r.metrics.eval_rate)) + '<div class="cond-note">خارج نافذة الوسيط الثلاثي (' + esc(r.timestamp) + ")؛ لا تُحتسب فيه</div></td>"
          + '<td class="num">—</td></tr>';
      });
      return html;
    }).join("");

    const area = document.getElementById("w1-speed-area");
    area.innerHTML = '<table class="data-table"><thead><tr>'
      + "<th>النموذج</th><th>الجهاز</th><th>حالة الجهاز</th><th>الوسيط (" + ltr("eval_rate") + "، رمز/ث)</th><th>عدد التشغيلات</th>"
      + "</tr></thead><tbody>" + rows + "</tbody></table>"
      + '<p class="hint">مبني على تشغيلات ' + ltr("P5") + " فقط — الموجّه الوحيد المصمَّم لقياس التوقيت. صفوف "
      + esc(STATE_LABEL.loaded) + " على " + ltr("machine-a") + " (تطبيقات خلفية نشطة) مقاسة بمعزل عن صفوف "
      + esc(STATE_LABEL.clean) + "، ولا تُقارَن بالجهاز الآخر — انظر أثر التطبيقات الخلفية على السرعة."
      + ' <a class="methodology-link" href="#methodology-panel">المنهجية ↓</a></p>';
  }

  Promise.all([
    loadJson("machines-data", "../data/machines.json"),
    loadJson("runs-data", "../data/runs.json"),
    loadJson("benchmarks-data", "../data/benchmarks.json"),
    loadJson("findings-data", "../data/findings.json"),
    loadJson("scores-data", "../data/scores.json"),
    loadJson("prompts-data", "../data/prompts.json"),
    loadJson("rubric-data", "../data/rubric.json"),
  ]).then(([machines, runs, benchmarks, findings, scores, prompts, rubric]) => {
    const runIndex = buildRunIndex(runs);
    renderStrip(machines, runs);
    renderLadder(benchmarks);
    renderThermal(benchmarks);
    renderW2Quality(scores, findings, prompts, runIndex);
    renderW1Quality(scores, prompts, runIndex);
    renderW1Speed(runs, machines);
    renderMethodology(rubric, benchmarks);
    initTabs();
    initMethodologyLinks();
  });
})();
