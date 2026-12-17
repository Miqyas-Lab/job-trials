/* Miqyas Lab cost calculator v1 (CSO-ADR-007): the arithmetic, kept apart from the page so the job-trials tests can
   run the same code (node) against their own hand computation. Every input number comes from data/calculator.json
   or from the reader; nothing here is a measurement. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.MQCalc = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  function finite(x) { return typeof x === "number" && isFinite(x); }

  /* API: the mean conversation's tokens at the given prices (per million tokens), times conversations a month.
     With the published prices this equals the mean billed cost of a jt-02 conversation. */
  function api(model, conversations, prices) {
    var p = prices || model.prices_usd_per_mtok, m = model.mean;
    var fresh = Math.max(m.input_tokens - m.cached_tokens, 0);
    var perConv = (fresh * p.in + m.cached_tokens * p.cached + m.output_tokens * p.out) / 1e6;
    var t = model.median;
    var typical = (Math.max(t.input_tokens, 0) * p.in + t.output_tokens * p.out) / 1e6;
    var monthly = perConv * conversations;
    return { perConversation: perConv, typical: typical, monthly: monthly,
             perCompleted: conversations > 0 ? monthly / (conversations * model.success_pct / 100) : null };
  }

  /* How many machines a month's conversations need, one conversation at a time, around the clock (a ceiling). */
  function machinesNeeded(conversations, perHour, hours) {
    if (!finite(perHour) || perHour <= 0) return null;
    return Math.max(1, Math.ceil(conversations / (perHour * hours)));
  }

  /* Rented RTX 4090: always-on dedicated rental (needed for live replies) beside the active-compute floor (a
     theoretical lower bound: only the seconds the model is answering). */
  function rental(model, conversations, rate, hours) {
    var mc = model.machines.rtx4090;
    if (!mc || mc.status !== "measured") return { status: mc ? mc.status : "not_measured" };
    var n = machinesNeeded(conversations, mc.conversations_per_hour, hours);
    var alwaysOn = n * rate * hours;
    return { status: "measured", machines: n, alwaysOn: alwaysOn,
             floor: rate * conversations * mc.active_s_mean / 3600,
             perCompleted: conversations > 0 ? alwaysOn / (conversations * model.success_pct / 100) : null };
  }

  /* An owned machine: its price spread over the months, electricity around the clock, times the machines needed,
     plus the maintenance hours. perHour: the measured capacity, or the reader's own for custom hardware. */
  function owned(model, conversations, perHour, o, hours) {
    var n = machinesNeeded(conversations, perHour, hours);
    if (n === null) return { status: "not_measured" };
    if (![o.price, o.months, o.watts, o.kwh, o.maintHours, o.maintRate].every(finite) || o.months <= 0)
      return { status: "needs_input", machines: n };
    var perMachine = o.price / o.months + (o.watts / 1000) * hours * o.kwh;
    var monthly = n * perMachine + o.maintHours * o.maintRate;
    return { status: "ok", machines: n, monthly: monthly,
             perCompleted: conversations > 0 ? monthly / (conversations * model.success_pct / 100) : null };
  }

  return { api: api, rental: rental, owned: owned, machinesNeeded: machinesNeeded };
});
