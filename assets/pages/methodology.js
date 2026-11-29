/* المنهجية/ — moved out of the page so the page can run under script-src 'self'. */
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

  function renderRubric(rubric){
    const el = document.getElementById("rubric-key");
    el.innerHTML = rubric.dimensions.map(d =>
      "<div><b>" + MiqyasUtil.escapeHtml(d.ar) + "</b> <span class=\"en\">" + MiqyasUtil.escapeHtml(d.id) + "</span> — " + MiqyasUtil.escapeHtml(d.desc_ar || "") + "</div>"
    ).join("")
      + rubric.exceptions.map(e =>
        "<div><b>" + MiqyasUtil.escapeHtml(e.prompt_id) + "</b> — " + MiqyasUtil.escapeHtml(e.rule_ar) + "</div>"
      ).join("")
      + "<div>المقياس لكل بُعد: " + rubric.scale.min + "–" + rubric.scale.max + "</div>";
  }

  function renderSampleSizes(prompts, runs, contributors){
    const el = document.getElementById("sample-sizes");
    el.innerHTML = "<div><b>طلبات التقييم:</b> " + (prompts.prompts || []).length + "</div>"
      + "<div><b>تشغيلات منشورة:</b> " + (runs.runs || []).length + "</div>"
      + "<div><b>مساهمون:</b> " + (contributors.contributors || []).length + "</div>";
  }

  function renderCitation(version){
    const url = location.origin + location.pathname;
    const today = new Date().toISOString().slice(0, 10);
    document.getElementById("citation-ar").textContent =
      "مقياس (miqyas). مرجع عربي مفتوح لتشغيل نماذج الذكاء الاصطناعي محليًا. الإصدار " + version + ". "
      + url + " (تاريخ الوصول: " + today + ")";
    document.getElementById("citation-en").textContent =
      "miqyas. An open Arabic reference for local AI inference. Version " + version + ". "
      + url + " (accessed " + today + ")";
  }

  Promise.all([
    loadJson("results-data", "../data/results.json"),
    loadJson("glossary-data", "../data/glossary.json"),
    loadJson("rubric-data", "../data/rubric.json"),
    loadJson("prompts-data", "../data/prompts.json"),
    loadJson("runs-data", "../data/runs.json"),
  ]).then(([results, glossary, rubric, prompts, runs]) => {
    document.getElementById("v").textContent = "v" + glossary.version;
    document.getElementById("prompt-count").textContent = (prompts.prompts || []).length;
    document.getElementById("run-count").textContent = (runs.runs || []).length;
    renderRubric(rubric);
    renderSampleSizes(prompts, runs, results);
    renderCitation(glossary.version);
  });
})();
