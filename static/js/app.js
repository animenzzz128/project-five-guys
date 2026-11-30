// Site-wide behaviour. Two small things only: the light/dark switch, and
// bringing a form error into view. Nothing here writes page text, so
// server-rendered content such as the A/B button is never touched.
(function () {
  "use strict";

  var root = document.documentElement;

  /* ---------- Theme switch ---------- */
  function currentTheme() {
    return root.getAttribute("data-theme") === "dark" ? "dark" : "light";
  }

  function syncSwitches() {
    var dark = currentTheme() === "dark";
    document.querySelectorAll("[data-theme-switch]").forEach(function (el) {
      el.setAttribute("aria-checked", dark ? "true" : "false");
    });
  }

  document.querySelectorAll("[data-theme-switch]").forEach(function (el) {
    el.addEventListener("click", function () {
      var next = currentTheme() === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try {
        localStorage.setItem("theme", next);
      } catch (e) {
        /* private mode: the choice just isn't remembered */
      }
      syncSwitches();
    });
  });
  syncSwitches();

  /* ---------- After a failed form submit, bring the problem into view ----------
     Fields don't autofocus (on phones that would skip the intro), so when the
     server sends a form back with errors, scroll to and focus the first one. */
  var firstProblem = document.querySelector(".form-alert, .field-invalid");
  if (firstProblem) {
    var form = firstProblem.closest("form");
    var input = form && (form.querySelector(".field-invalid input") || form.querySelector(".field input"));
    var reveal = function () {
      // after "load", so the browser's own scroll restoration doesn't undo it
      firstProblem.scrollIntoView({ block: "center", behavior: "instant" });
      if (input) input.focus({ preventScroll: true });
    };
    if (document.readyState === "complete") reveal();
    else window.addEventListener("load", function () { setTimeout(reveal, 0); });
  }
})();

// Home page: switch the example school. The first school is fully rendered by
// the server; this only swaps which panel shows and redraws the shape.
(function () {
  "use strict";
  var reader = document.querySelector("[data-reader]");
  if (!reader) return;

  var tabs = Array.prototype.slice.call(reader.querySelectorAll('[role="tab"]'));
  var panels = Array.prototype.slice.call(reader.querySelectorAll('[role="tabpanel"]'));
  var stage = reader.querySelector("[data-reader-shape]");
  var place = reader.querySelector("[data-reader-place]");
  var bars = stage ? Array.prototype.slice.call(stage.querySelectorAll(".shape-bar")) : [];
  var still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var frame = null;

  function parse(points) {
    return points.trim().split(/\s+/).map(function (pair) { return pair.split(",").map(Number); });
  }

  function current() {
    return bars.map(function (bar) { return [Number(bar.getAttribute("x2")), Number(bar.getAttribute("y2"))]; });
  }

  function draw(points) {
    bars.forEach(function (bar, i) {
      bar.setAttribute("x2", points[i][0].toFixed(1));
      bar.setAttribute("y2", points[i][1].toFixed(1));
    });
  }

  // Each arm grows or shrinks to the next school's length, one after another.
  function morph(to) {
    var from = current();
    if (still || from.length !== to.length) { draw(to); return; }
    var start = null;
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(function step(now) {
      if (start === null) start = now;
      var done = true;
      draw(from.map(function (p, i) {
        var t = Math.max(0, Math.min(1, (now - start - i * 60) / 420));
        if (t < 1) done = false;
        var e = 1 - Math.pow(1 - t, 3);
        return [p[0] + (to[i][0] - p[0]) * e, p[1] + (to[i][1] - p[1]) * e];
      }));
      if (!done) frame = requestAnimationFrame(step);
    });
  }

  function select(index) {
    tabs.forEach(function (tab, i) {
      tab.setAttribute("aria-selected", i === index ? "true" : "false");
      tab.tabIndex = i === index ? 0 : -1;
      panels[i].classList.toggle("is-on", i === index);
    });
    var tab = tabs[index];
    stage.className = "reader-shape " + tab.getAttribute("data-region");
    place.textContent = tab.getAttribute("data-place");
    morph(parse(tab.getAttribute("data-points")));
  }

  tabs.forEach(function (tab, index) {
    tab.addEventListener("click", function () { select(index); });
    tab.addEventListener("keydown", function (event) {
      var move = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
      if (!move) return;
      var next = (index + move + tabs.length) % tabs.length;
      select(next);
      tabs[next].focus();
    });
  });
})();

// Home page: each blank in the sentence is only as wide as the words in it.
// Browsers with CSS field-sizing do this themselves; this covers the rest.
(function () {
  "use strict";
  if (window.CSS && CSS.supports && CSS.supports("field-sizing", "content")) return;
  var ruler = document.createElement("span");
  ruler.style.cssText = "position:absolute;visibility:hidden;white-space:nowrap;left:-9999px";
  document.querySelectorAll(".blank select").forEach(function (select) {
    function fit() {
      var style = getComputedStyle(select);
      ruler.style.font = style.font;
      ruler.style.letterSpacing = style.letterSpacing;
      ruler.textContent = select.options[select.selectedIndex].text;
      document.body.appendChild(ruler);
      select.style.width = Math.ceil(ruler.getBoundingClientRect().width + parseFloat(style.paddingLeft) + parseFloat(style.paddingRight) + 2) + "px";
      ruler.remove();
    }
    select.addEventListener("change", fit);
    window.addEventListener("resize", fit);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(fit);
    fit();
  });
})();
