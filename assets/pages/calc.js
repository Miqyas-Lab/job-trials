/* Miqyas Lab cost calculator v1 (CSO-ADR-007): reads /data/calculator.json, takes the reader's inputs and fills the
   three result cards. The arithmetic is in calc-math.js; the words for each language are below. */
(function () {
  "use strict";
  var AR = document.documentElement.lang === "ar";
  var T = AR ? {
    noFit: "لا يتّسع في ذاكرة 32 غيغابايت",
    notMeasured: "لم يُقَس بعد",
    needsInput: "أدخل سعر الجهاز واستهلاكه وسعر الكهرباء والصيانة",
    machines: function (n) { return n === 1 ? "جهاز واحد" : n === 2 ? "جهازان" : n + " أجهزة"; },
    gpus: function (n) { return n === 1 ? "بطاقة واحدة" : n === 2 ? "بطاقتان" : n + " بطاقات"; }
  } : {
    noFit: "Does not fit in 32 GB",
    notMeasured: "Not yet measured",
    needsInput: "Enter the machine price, power draw, electricity price and maintenance",
    machines: function (n) { return n === 1 ? "1 machine" : n + " machines"; },
    gpus: function (n) { return n === 1 ? "1 GPU" : n + " GPUs"; }
  };
  var D = null, HOURS = 730;

  function el(id) { return document.getElementById(id); }
  function num(id) { var v = parseFloat(el(id).value); return isFinite(v) ? v : null; }
  function money(x) {
    if (x === null || x === undefined || !isFinite(x)) return "—";
    var o = x >= 1 ? { minimumFractionDigits: 2, maximumFractionDigits: 2 } : { minimumSignificantDigits: 3, maximumSignificantDigits: 3 };
    return "$" + x.toLocaleString("en-US", o);
  }
  function put(id, text) { var e = el(id); if (e) e.textContent = text; }
  function byKey(list, key) { for (var i = 0; i < list.length; i++) if (list[i].key === key) return list[i]; return null; }

  function syncPrices() {
    var m = byKey(D.api, el("api-model").value), p = m.prices_usd_per_mtok;
    el("api-in").value = p.in; el("api-cached").value = p.cached; el("api-out").value = p.out;
  }

  function compute() {
    var conv = Math.max(num("conv") || 0, 0);
    // API
    var am = byKey(D.api, el("api-model").value);
    var prices = { in: num("api-in"), cached: num("api-cached"), out: num("api-out") };
    if ([prices.in, prices.cached, prices.out].every(isFinite)) {
      var a = MQCalc.api(am, conv, prices);
      put("api-monthly", money(a.monthly)); put("api-perconv", money(a.perConversation));
      put("api-typical", money(a.typical)); put("api-percompleted", money(a.perCompleted));
    }
    // rented RTX 4090
    var rm = byKey(D.local.models, el("rent-model").value);
    var r = MQCalc.rental(rm, conv, num("rent-rate") || 0, HOURS);
    if (r.status === "measured") {
      put("rent-machines", T.gpus(r.machines)); put("rent-alwayson", money(r.alwaysOn));
      put("rent-floor", money(r.floor)); put("rent-percompleted", money(r.perCompleted));
    } else {
      ["rent-machines", "rent-alwayson", "rent-floor", "rent-percompleted"].forEach(function (id) { put(id, T.notMeasured); });
    }
    // owned machine
    var machine = el("own-machine").value, om = byKey(D.local.models, el("own-model").value);
    el("own-cap-row").hidden = machine !== "custom";
    var status = "", perHour = null;
    if (machine === "custom") perHour = num("own-cap");
    else {
      var mc = om.machines[machine];
      if (!mc || mc.status === "does_not_fit") status = mc ? T.noFit : T.notMeasured;
      else if (mc.status !== "measured") status = T.notMeasured;
      else perHour = mc.conversations_per_hour;
    }
    var o = { price: num("own-price"), months: num("own-months"), watts: num("own-watts"), kwh: num("own-kwh"),
              maintHours: num("own-mhours"), maintRate: num("own-mrate") };
    var w = status ? { status: "blocked" } : MQCalc.owned(om, conv, perHour, o, HOURS);
    if (!status && w.status === "not_measured") status = T.notMeasured;
    if (!status && w.status === "needs_input") status = T.needsInput;
    put("own-status", status);
    put("own-machines", w.machines ? T.machines(w.machines) : "—");
    put("own-monthly", w.status === "ok" ? money(w.monthly) : "—");
    put("own-percompleted", w.status === "ok" ? money(w.perCompleted) : "—");
  }

  function init(d) {
    D = d; HOURS = d.local.hours_per_month;
    el("api-model").addEventListener("change", function () { syncPrices(); compute(); });
    document.querySelectorAll(".mq-calc input, .mq-calc select").forEach(function (x) {
      x.addEventListener("input", compute); x.addEventListener("change", compute);
    });
    compute();
  }

  fetch("/data/calculator.json").then(function (r) { return r.json(); }).then(init).catch(function () {
    var e = el("calc-error"); if (e) e.hidden = false;
  });
})();
