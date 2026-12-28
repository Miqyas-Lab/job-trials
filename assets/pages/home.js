/* Home pages: the "who we serve" picture. The page shows all three audiences and the first shape without this file;
   here the same 36 strokes move between a skyline, a gauge and a page of text, one shape for each audience. */
(function () {
  "use strict";
  var root = document.querySelector(".who");
  if (!root) return;
  var groups = [].slice.call(root.querySelectorAll("[data-who]"));
  var strokes = [].slice.call(root.querySelectorAll(".who-s"));
  var still = window.matchMedia("(prefers-reduced-motion: reduce)");
  var who = 0, held = false, timer = null;
  var starts = [0, 6, 18, 28];
  var rows = [[26, 14, 20, 15], [15, 24, 12, 24], [20, 17, 25, 13], [14, 9, 16, 10], [17, 27, 13, 18], [24, 12, 22, 17], [13, 21, 16, 25], [22, 18, 23, 12], [12, 17, 9, 14]];

  // x, y, length (in hundredths of the picture's width) and angle of stroke i; stroke 17 is the red one
  function place(shape, i) {
    if (shape === 0) {
      var c = i < 6 ? 0 : i < 18 ? 1 : i < 28 ? 2 : 3;
      return [14 + c * 24, 90 - (i - starts[c]) * 7, 19, 0];
    }
    if (shape === 1) {
      if (i === 17) return [62, 40, 34, -45];
      var deg = 135 + 270 * (i < 17 ? i : i - 1) / 34, a = deg * Math.PI / 180;
      return [50 + 40 * Math.cos(a), 52 + 40 * Math.sin(a), 13, deg];
    }
    var r = Math.floor(i / 4), k = i % 4, right = 92;
    for (var j = 0; j < k; j++) right -= rows[r][j] + 3;
    return [right - rows[r][k] / 2, 12 + r * 9.5, rows[r][k], 0];
  }

  function show(i) {
    who = i;
    groups.forEach(function (g, n) {
      g.querySelector("button").setAttribute("aria-pressed", n === i ? "true" : "false");
      g.querySelector(".who-m").style.width = n === i ? "72px" : "18px";
    });
    strokes.forEach(function (s, n) {
      var p = place(i, n);
      s.style.width = p[2] + "cqw";
      s.style.transform = "translate(" + p[0].toFixed(2) + "cqw," + p[1].toFixed(2) + "cqw) translate(-50%,-50%) rotate(" + p[3].toFixed(1) + "deg)";
    });
  }

  function choose(i) {                    // the reader picked one: stop turning
    held = true;
    clearInterval(timer);
    if (i !== who) show(i);
  }

  function sync() {
    clearInterval(timer);
    if (!still.matches && !held) timer = setInterval(function () { show((who + 1) % 3); }, 4800);
  }

  groups.forEach(function (g, i) {
    g.addEventListener("mouseenter", function () { choose(i); });
    g.querySelector("button").addEventListener("click", function () { choose(i); });
  });
  if (still.addEventListener) still.addEventListener("change", sync);
  sync();
})();
