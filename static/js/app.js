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
  var area = stage && stage.querySelector(".shape-area");
  var dots = stage ? Array.prototype.slice.call(stage.querySelectorAll(".shape-dot")) : [];
  var still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var frame = null;

  function parse(points) {
    return points.trim().split(/\s+/).map(function (pair) { return pair.split(",").map(Number); });
  }

  function current() {
    return parse(area.getAttribute("points"));
  }

  function draw(points) {
    area.setAttribute("points", points.map(function (p) { return p[0].toFixed(1) + "," + p[1].toFixed(1); }).join(" "));
    dots.forEach(function (dot, i) {
      dot.setAttribute("cx", points[i][0].toFixed(1));
      dot.setAttribute("cy", points[i][1].toFixed(1));
    });
  }

  // Each corner slides to the next school's position, one just after another.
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

// A school's chart and its answers are linked: point at (or tap, or tab to) an
// answer and its corner lights up, and the other way round.
(function () {
  "use strict";
  document.querySelectorAll("[data-shape-scope]").forEach(function (scope) {
    var pinned = null;

    function light(key) {
      scope.querySelectorAll("[data-axis]").forEach(function (el) {
        el.classList.toggle("is-lit", key !== null && el.getAttribute("data-axis") === key);
      });
      scope.classList.toggle("has-lit", key !== null);
    }

    scope.addEventListener("pointerover", function (event) {
      var el = event.target.closest("[data-axis]");
      if (el && scope.contains(el)) light(el.getAttribute("data-axis"));
    });
    scope.addEventListener("pointerout", function (event) {
      var el = event.target.closest("[data-axis]");
      if (el && !el.contains(event.relatedTarget)) light(pinned);
    });
    scope.addEventListener("focusin", function (event) {
      var el = event.target.closest("[data-axis]");
      if (el) light(el.getAttribute("data-axis"));
    });
    scope.addEventListener("focusout", function () { light(pinned); });
    // Tap to keep one lit (touch screens have no hover); tap it again to clear.
    scope.addEventListener("click", function (event) {
      var el = event.target.closest("[data-axis]");
      if (!el || event.target.closest("a, button")) return;
      var key = el.getAttribute("data-axis");
      pinned = pinned === key ? null : key;
      light(pinned);
    });
  });
})();

// Shortlist: drag a school by its handle to rank it. The up/down buttons do the
// same without this script (and for keyboards), so this is an extra, not a need.
(function () {
  "use strict";
  var lists = Array.prototype.slice.call(document.querySelectorAll("[data-ranked]"));
  if (!lists.length) return;
  var still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var tokenInput = document.querySelector("[data-reorder-token] input[name=csrfmiddlewaretoken]");
  var status = document.querySelector("[data-reorder-status]");

  function rows(list) { return Array.prototype.slice.call(list.querySelectorAll(".ranked-row")); }

  function renumber(list) {
    var all = rows(list);
    all.forEach(function (row, i) {
      row.querySelector(".rank-n").textContent = String(i + 1);
      var buttons = row.querySelectorAll(".move");
      if (buttons.length === 2) {
        buttons[0].disabled = i === 0;
        buttons[1].disabled = i === all.length - 1;
      }
    });
  }

  function save(list, moved) {
    var body = new URLSearchParams();
    body.set("order", rows(list).map(function (row) { return row.getAttribute("data-item"); }).join(","));
    fetch(list.getAttribute("data-reorder-url"), {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": tokenInput ? tokenInput.value : "", "X-Requested-With": "fetch" },
      body: body
    }).then(function (response) {
      if (!response.ok) throw new Error("save failed");
      if (status && moved) {
        var name = moved.querySelector("h3").textContent.trim();
        status.textContent = name + " is now number " + moved.querySelector(".rank-n").textContent + ".";
      }
    }).catch(function () {
      window.location.reload(); // show what the server really has rather than a ranking that wasn't saved
    });
  }

  // Slide the other rows into place instead of jumping (first/last/invert/play).
  function settle(list, change) {
    var before = new Map();
    rows(list).forEach(function (row) { before.set(row, row.getBoundingClientRect().top); });
    change();
    if (still) return;
    rows(list).forEach(function (row) {
      if (row.classList.contains("is-dragging")) return;
      var delta = before.get(row) - row.getBoundingClientRect().top;
      if (!delta) return;
      row.style.transition = "none";
      row.style.transform = "translateY(" + delta + "px)";
      requestAnimationFrame(function () {
        row.style.transition = "transform .2s cubic-bezier(.2, .8, .2, 1)";
        row.style.transform = "";
      });
    });
  }

  lists.forEach(function (list) {
    if (rows(list).length < 2) return;
    list.classList.add("can-drag");

    list.addEventListener("pointerdown", function (event) {
      var handle = event.target.closest(".drag-handle");
      if (!handle) return;
      var row = handle.closest(".ranked-row");
      var startOrder = rows(list).indexOf(row);
      var startY = event.clientY;
      var originTop = row.getBoundingClientRect().top;
      event.preventDefault();
      document.documentElement.classList.add("is-ranking"); // no text selection while dragging
      row.classList.add("is-dragging");

      function onMove(moveEvent) {
        var y = moveEvent.clientY;
        // Swap with a neighbour once the pointer passes its middle.
        var siblings = rows(list);
        var index = siblings.indexOf(row);
        var prev = siblings[index - 1], next = siblings[index + 1];
        if (prev) {
          var p = prev.getBoundingClientRect();
          if (y < p.top + p.height / 2) settle(list, function () { list.insertBefore(row, prev); });
        }
        if (next) {
          var n = next.getBoundingClientRect();
          if (y > n.top + n.height / 2) settle(list, function () { list.insertBefore(next, row); });
        }
        // Keep the dragged row under the pointer wherever it now sits in the list.
        row.style.transform = "";
        var naturalTop = row.getBoundingClientRect().top;
        row.style.transform = "translateY(" + (originTop + (y - startY) - naturalTop) + "px)";
      }

      function onUp() {
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onUp);
        window.removeEventListener("pointercancel", onUp);
        document.documentElement.classList.remove("is-ranking");
        row.classList.remove("is-dragging");
        row.style.transition = still ? "" : "transform .18s cubic-bezier(.2, .8, .2, 1)";
        row.style.transform = "";
        setTimeout(function () { row.style.transition = ""; }, 200);
        if (rows(list).indexOf(row) !== startOrder) {
          renumber(list);
          row.classList.remove("just-moved");
          void row.offsetWidth;
          row.classList.add("just-moved");
          save(list, row);
        }
      }

      // On the window, so the drag keeps working when the pointer leaves the handle.
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
      window.addEventListener("pointercancel", onUp);
    });
    // Stop the browser starting a text selection or a native drag from the handle.
    list.addEventListener("mousedown", function (event) {
      if (event.target.closest(".drag-handle")) event.preventDefault();
    });
  });

  // First visit: show the hint and nudge the top row once.
  var hint = document.querySelector("[data-drag-hint]");
  if (hint) {
    var seen = false;
    try { seen = localStorage.getItem("shortlist-hint") === "seen"; } catch (e) { /* private mode: show it */ }
    if (!seen) {
      hint.hidden = false;
      var first = document.querySelector("[data-ranked] .ranked-row");
      if (first && !still) first.classList.add("nudge");
      hint.querySelector("[data-drag-hint-close]").addEventListener("click", function () {
        hint.hidden = true;
        try { localStorage.setItem("shortlist-hint", "seen"); } catch (e) { /* not remembered */ }
      });
    }
  }
})();

// Removing a school asks first, in a small dialog over the page you are on.
// Without this script the server shows its own confirm page instead, so a
// school is never removed without a second step.
(function () {
  "use strict";
  if (typeof HTMLDialogElement === "undefined") return;
  var dialog = null, pending = null;

  function build() {
    dialog = document.createElement("dialog");
    dialog.className = "confirm-dialog";
    dialog.setAttribute("aria-labelledby", "confirm-remove-title");
    var title = document.createElement("h2");
    title.id = "confirm-remove-title";
    var text = document.createElement("p");
    text.textContent = "It comes off your shortlist. You can add it back any time.";
    var actions = document.createElement("div");
    actions.className = "confirm-actions";
    var keep = document.createElement("button");
    keep.type = "button"; keep.className = "key"; keep.textContent = "Keep it";
    var remove = document.createElement("button");
    remove.type = "button"; remove.className = "key key-danger"; remove.textContent = "Remove";
    actions.appendChild(keep); actions.appendChild(remove);
    dialog.appendChild(title); dialog.appendChild(text); dialog.appendChild(actions);
    document.body.appendChild(dialog);

    keep.addEventListener("click", function () { dialog.close(); });
    dialog.addEventListener("click", function (event) { if (event.target === dialog) dialog.close(); }); // click outside
    dialog.addEventListener("close", function () { pending = null; });
    remove.addEventListener("click", function () {
      var form = pending;
      if (!form) return;
      var confirm = document.createElement("input");
      confirm.type = "hidden"; confirm.name = "confirm"; confirm.value = "yes";
      form.appendChild(confirm);
      form.setAttribute("data-confirmed", "");
      form.submit();
    });
    dialog.titleNode = title;
    dialog.keepButton = keep;
  }

  document.addEventListener("submit", function (event) {
    var form = event.target.closest && event.target.closest("form[data-confirm-remove]");
    if (!form || form.hasAttribute("data-confirmed")) return;
    event.preventDefault();
    if (!dialog) build();
    pending = form;
    dialog.titleNode.textContent = "Remove " + form.getAttribute("data-confirm-remove") + "?";
    dialog.showModal();
    dialog.keepButton.focus(); // the safe choice has focus, so Enter keeps the school
  });
})();
