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

// Home page: a live comparison of the example schools. The chips choose which
// are compared (one to four); the dial, the cells and each question's answer
// follow at once. Everything is server-rendered; this only shows, hides and
// re-decides who comes out ahead among the ones chosen.
(function () {
  "use strict";
  var reader = document.querySelector("[data-reader]");
  if (!reader) return;
  var chips = Array.prototype.slice.call(reader.querySelectorAll(".reader-chip"));
  var still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var full = reader.querySelector("[data-reader-full]");
  var MAX = 4;
  var on = {};
  chips.forEach(function (chip, i) { on[chip.dataset.series] = i < 2; }); // start with two

  function chosen() { return chips.filter(function (chip) { return on[chip.dataset.series]; }); }

  function who(cell) {
    var span = document.createElement("span");
    span.className = "cmp-who series s" + cell.dataset.series;
    span.textContent = cell.dataset.name;
    return span;
  }

  function decide(q) {
    var cells = Array.prototype.slice.call(q.querySelectorAll(".reader-cell")).filter(function (cell) { return on[cell.dataset.series]; });
    var verdict = q.querySelector("[data-verdict]");
    var better = q.dataset.better;
    q.querySelectorAll(".reader-cell").forEach(function (cell) { cell.classList.remove("is-best"); });
    verdict.textContent = "";
    var reported = cells.filter(function (cell) { return cell.dataset.value !== ""; });
    if (cells.length < 2) {
      if (cells.length === 1) verdict.appendChild(who(cells[0]));
      verdict.appendChild(document.createTextNode(cells.length === 1 ? ": add another school to compare." : ""));
      return;
    }
    if (reported.length < 2) { verdict.textContent = "Not enough reported to compare."; return; }
    var value = function (cell) { return parseFloat(cell.dataset.value); };
    if (!better) { // size: neither bigger nor smaller is better, so give the range
      reported.sort(function (a, b) { return value(a) - value(b); });
      var low = reported[0], high = reported[reported.length - 1];
      verdict.appendChild(document.createTextNode("From " + Math.round(value(low)).toLocaleString("en-US") + " students at "));
      verdict.appendChild(who(low));
      verdict.appendChild(document.createTextNode(" to " + Math.round(value(high)).toLocaleString("en-US") + " at "));
      verdict.appendChild(who(high));
      verdict.appendChild(document.createTextNode("."));
      return;
    }
    var pick = better === "high" ? Math.max : Math.min;
    var top = pick.apply(null, reported.map(value));
    var winners = reported.filter(function (cell) { return value(cell) === top; });
    if (winners.length > 1) { verdict.textContent = "Too close to call on this one."; return; }
    winners[0].classList.add("is-best");
    verdict.appendChild(who(winners[0]));
    // "Your best chance" only when every chosen school has your chance worked out; otherwise the values
    // mix chances and plain admit rates, so the server has already ranked by admit rate alone.
    var personal = q.dataset.axis === "selective" && reported.every(function (cell) { return cell.dataset.personal; });
    verdict.appendChild(document.createTextNode(personal ? " is your best chance of the " + (["", "", "two", "three", "four"][cells.length] || cells.length) + "." : q.dataset.tail));
  }

  function render(added) {
    chips.forEach(function (chip) { chip.setAttribute("aria-pressed", on[chip.dataset.series] ? "true" : "false"); });
    reader.querySelectorAll(".shape-compare .series, .reader-cell").forEach(function (el) {
      el.classList.toggle("is-off", !on[el.dataset.series]);
    });
    if (added && !still) { // a newly chosen school's outline opens from the centre again
      var layer = reader.querySelector('.shape-compare .series[data-series="' + added + '"]');
      if (layer) { layer.style.animation = "none"; void layer.getBoundingClientRect(); layer.style.animation = ""; }
    }
    var count = chosen().length;
    reader.dataset.count = String(count);
    chips.forEach(function (chip) { chip.disabled = !on[chip.dataset.series] && count >= MAX; });
    reader.querySelectorAll(".reader-q").forEach(decide);
    if (full) {
      var ids = chosen().map(function (chip) { return "ids=" + chip.dataset.unitid; });
      full.href = full.href.split("?")[0] + "?" + ids.join("&");
      full.textContent = count >= 2 ? "Open the full comparison" : "Open the full comparison page";
    }
  }

  chips.forEach(function (chip) {
    chip.addEventListener("click", function () {
      var series = chip.dataset.series;
      if (on[series] && chosen().length === 1) return; // keep at least one
      on[series] = !on[series];
      render(on[series] ? series : null);
    });
    // Point at a school and its outline and cells stand out.
    chip.addEventListener("pointerenter", function () { focus(chip.dataset.series); });
    chip.addEventListener("pointerleave", function () { focus(null); });
    chip.addEventListener("focus", function () { focus(chip.dataset.series); });
    chip.addEventListener("blur", function () { focus(null); });
  });

  function focus(series) {
    reader.querySelectorAll(".shape-compare .series, .reader-cell, .reader-chip").forEach(function (el) {
      el.classList.toggle("is-focus", series !== null && el.dataset.series === series);
    });
    reader.classList.toggle("has-focus", series !== null && on[series]);
  }

  render(null);
})();

// Home page: each blank in the sentence opens our own menu instead of the
// system one. The real <select> stays in the form (hidden) and is what gets
// submitted, so without this script the plain dropdowns still work.
(function () {
  "use strict";
  var selects = Array.prototype.slice.call(document.querySelectorAll(".blank select"));
  if (!selects.length) return;
  var still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var open = null; // the menu that is open now, if any

  selects.forEach(function (select, n) {
    var blank = select.parentNode;
    var button = document.createElement("button");
    button.type = "button";
    button.className = "blank-button";
    button.setAttribute("aria-haspopup", "listbox");
    button.setAttribute("aria-expanded", "false");
    button.setAttribute("aria-label", select.getAttribute("aria-label") + ": " + select.options[select.selectedIndex].text);
    button.textContent = select.options[select.selectedIndex].text;
    blank.classList.add("is-custom");
    select.tabIndex = -1;
    select.setAttribute("aria-hidden", "true");
    blank.appendChild(button);

    var menu = document.createElement("div");
    menu.className = "blank-menu";
    menu.hidden = true;
    var long = select.options.length > 12;
    var filter = null;
    if (long) {
      filter = document.createElement("input");
      filter.type = "text";
      filter.className = "blank-filter";
      filter.placeholder = "Type to narrow";
      filter.setAttribute("aria-label", "Narrow the list");
      filter.autocomplete = "off";
      menu.appendChild(filter);
    }
    var list = document.createElement("ul");
    list.className = "blank-list";
    list.id = "blank-list-" + n;
    list.setAttribute("role", "listbox");
    list.setAttribute("aria-label", select.getAttribute("aria-label"));
    Array.prototype.forEach.call(select.options, function (option, i) {
      var item = document.createElement("li");
      item.setAttribute("role", "option");
      item.id = list.id + "-" + i;
      item.dataset.index = String(i);
      item.textContent = option.text;
      list.appendChild(item);
    });
    menu.appendChild(list);
    blank.appendChild(menu);
    var items = Array.prototype.slice.call(list.children);
    var active = select.selectedIndex;

    function visible() { return items.filter(function (item) { return !item.hidden; }); }

    function mark() {
      items.forEach(function (item, i) {
        item.setAttribute("aria-selected", i === select.selectedIndex ? "true" : "false");
        item.classList.toggle("is-active", i === active);
      });
      var current = items[active];
      if (current && !current.hidden) {
        current.scrollIntoView({ block: "nearest" });
        (filter || button).setAttribute("aria-activedescendant", current.id);
      }
    }

    function choose(index) {
      select.selectedIndex = index;
      select.dispatchEvent(new Event("change", { bubbles: true }));
      button.textContent = select.options[index].text;
      button.setAttribute("aria-label", select.getAttribute("aria-label") + ": " + select.options[index].text);
      close(true);
    }

    function show() {
      if (open && open !== api) open.close(false);
      open = api;
      active = select.selectedIndex;
      if (filter) { filter.value = ""; items.forEach(function (item) { item.hidden = false; }); }
      menu.hidden = false;
      // Open upward if there isn't room below.
      var room = window.innerHeight - blank.getBoundingClientRect().bottom;
      menu.classList.toggle("is-up", room < 300 && blank.getBoundingClientRect().top > room);
      if (!still) { menu.classList.remove("is-in"); void menu.offsetWidth; menu.classList.add("is-in"); }
      button.setAttribute("aria-expanded", "true");
      mark();
      if (filter) filter.focus();
    }

    function close(focus) {
      menu.hidden = true;
      button.setAttribute("aria-expanded", "false");
      if (open === api) open = null;
      if (focus) button.focus();
    }

    function move(step) {
      var shown = visible();
      if (!shown.length) return;
      var at = shown.indexOf(items[active]);
      at = at === -1 ? 0 : Math.max(0, Math.min(shown.length - 1, at + step));
      active = Number(shown[at].dataset.index);
      mark();
    }

    var typed = "", typedTimer = null;
    function keys(event) {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        if (menu.hidden) { show(); return; }
        move(event.key === "ArrowDown" ? 1 : -1);
      } else if (event.key === "Enter" || (event.key === " " && event.target === button)) {
        event.preventDefault();
        if (menu.hidden) show(); else if (!items[active].hidden) choose(active);
      } else if (event.key === "Escape" && !menu.hidden) {
        event.preventDefault();
        close(true);
      } else if (event.key === "Tab" && !menu.hidden) {
        close(false);
      } else if (!filter && event.key.length === 1 && !menu.hidden) {
        // Jump to the first option that starts with what was typed.
        typed += event.key.toLowerCase();
        clearTimeout(typedTimer);
        typedTimer = setTimeout(function () { typed = ""; }, 600);
        var hit = items.find(function (item) { return item.textContent.toLowerCase().indexOf(typed) === 0; });
        if (hit) { active = Number(hit.dataset.index); mark(); }
      }
    }

    button.addEventListener("click", function () { if (menu.hidden) show(); else close(true); });
    button.addEventListener("keydown", keys);
    if (filter) {
      filter.addEventListener("keydown", keys);
      filter.addEventListener("input", function () {
        var text = filter.value.trim().toLowerCase();
        items.forEach(function (item, i) {
          item.hidden = i > 0 && text !== "" && item.textContent.toLowerCase().indexOf(text) === -1;
        });
        var first = visible()[text ? 1 : 0] || visible()[0];
        if (first) active = Number(first.dataset.index);
        mark();
      });
    }
    list.addEventListener("click", function (event) {
      var item = event.target.closest("[role=option]");
      if (item) choose(Number(item.dataset.index));
    });
    list.addEventListener("pointermove", function (event) {
      var item = event.target.closest("[role=option]");
      if (item && Number(item.dataset.index) !== active) { active = Number(item.dataset.index); mark(); }
    });
    // The page restored from Back keeps the select's value; show it.
    window.addEventListener("pageshow", function () { button.textContent = select.options[select.selectedIndex].text; });

    var api = { close: close };
  });

  document.addEventListener("click", function (event) {
    if (open && !event.target.closest(".blank")) open.close(false);
  });
})();

// College search: the describe bar is one element in two places. It sits under
// the title; scroll past it and the same bar flies to the bottom of the screen,
// and back when you return.
//
// The flight is a spring, not a timed animation: one number (0 = at home under
// the title, 1 = parked at the bottom) is pulled toward its target with some
// mass, so it overshoots a little and settles, and it can turn round mid-flight
// if you change direction. Home is read from the page every frame, so the bar
// also follows the page while it is in the air.
(function () {
  "use strict";
  var bar = document.querySelector("[data-ask-bar]");
  var slot = document.querySelector("[data-ask-slot]");
  if (!bar || !slot) return;
  var root = document.documentElement;
  var still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var panel = document.querySelector("details.filter-panel");
  var filtersButton = bar.querySelector("[data-dock-filters]");
  var STIFFNESS = 150, DAMPING = 17; // a soft spring: quick, with a small overshoot
  var pos = 0, vel = 0, target = 0, frame = null, last = 0;
  var floating = false, sheetOpen = false, backdrop = null;

  root.classList.add("has-dock");
  var ghost = document.createElement("div");
  ghost.className = "ask-ghost";
  ghost.setAttribute("aria-hidden", "true");
  document.body.appendChild(ghost);

  function lift() {
    if (floating) return;
    var rect = bar.getBoundingClientRect();
    slot.style.minHeight = rect.height + "px"; // hold the gap it leaves
    ghost.style.height = rect.height + "px";
    floating = true;
    bar.classList.add("is-floating");
  }

  function land() {
    floating = false;
    bar.classList.remove("is-floating", "is-docked");
    bar.style.left = bar.style.top = bar.style.width = bar.style.transform = "";
    slot.style.minHeight = "";
  }

  function place() {
    var home = slot.getBoundingClientRect();
    var dock = ghost.getBoundingClientRect();
    var t = pos; // may run a little past 0 or 1: that is the overshoot
    // Park by the bar's own height right now, so the gap under it is the same
    // however tall its content is.
    var dockTop = dock.bottom - bar.offsetHeight;
    bar.style.left = (home.left + (dock.left - home.left) * t) + "px";
    bar.style.top = (home.top + (dockTop - home.top) * t) + "px";
    bar.style.width = (home.width + (dock.width - home.width) * t) + "px";
    // Squash and stretch with speed, a few percent at most, gone when it stops.
    var k = Math.max(-0.05, Math.min(0.05, vel * 0.012));
    bar.style.transform = k ? "scale(" + (1 - Math.abs(k) * 0.6) + "," + (1 + Math.abs(k)) + ")" : "";
    bar.classList.toggle("is-docked", pos > 0.6);
  }

  function step(now) {
    var dt = Math.min(0.032, (now - last) / 1000 || 0.016);
    last = now;
    var accel = -STIFFNESS * (pos - target) - DAMPING * vel;
    vel += accel * dt;
    pos += vel * dt;
    var resting = Math.abs(pos - target) < 0.0015 && Math.abs(vel) < 0.02;
    if (resting) { pos = target; vel = 0; }
    place();
    if (resting) {
      frame = null;
      if (target === 0) land();
      return;
    }
    frame = requestAnimationFrame(step);
  }

  function go(next) {
    if (next === target && (frame || pos === next)) return;
    target = next;
    if (next === 1) lift();
    if (still) { pos = next; vel = 0; if (next) place(); else land(); return; }
    if (!frame) { last = performance.now(); frame = requestAnimationFrame(step); }
  }

  function check() {
    // Leave on the first bit of scrolling, long before the bar gets near the
    // nav, so the two never crowd each other. Come home only at the very top.
    // The gap between the two numbers stops it flipping back and forth.
    var y = window.scrollY;
    if (target === 0 && y > 24) go(1);
    else if (target === 1 && y < 6 && !sheetOpen) go(0);
    else if (floating && !frame) place(); // parked: keep it on its spot if the window changes
  }
  window.addEventListener("scroll", check, { passive: true });
  window.addEventListener("resize", check);
  check();

  bar.querySelector("[data-dock-top]").addEventListener("click", function () {
    window.scrollTo({ top: 0, behavior: still ? "auto" : "smooth" });
  });

  function closeSheet() {
    if (!sheetOpen) return;
    sheetOpen = false;
    panel.classList.remove("is-sheet");
    panel.open = false;
    if (backdrop) { backdrop.remove(); backdrop = null; }
    filtersButton.setAttribute("aria-expanded", "false");
    check();
  }

  if (filtersButton && panel) {
    filtersButton.addEventListener("click", function () {
      if (sheetOpen) { closeSheet(); filtersButton.focus(); return; }
      sheetOpen = true;
      panel.open = true;
      panel.classList.add("is-sheet");
      backdrop = document.createElement("div");
      backdrop.className = "sheet-backdrop";
      backdrop.addEventListener("click", closeSheet);
      document.body.appendChild(backdrop);
      filtersButton.setAttribute("aria-expanded", "true");
      var first = panel.querySelector("input:not([type=hidden]), select");
      if (first) first.focus({ preventScroll: true });
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && sheetOpen) { closeSheet(); filtersButton.focus(); }
    });
    // If the window grows past the point where the filters are a column again, drop the sheet.
    window.matchMedia("(min-width: 981px)").addEventListener("change", function (event) { if (event.matches) closeSheet(); });
  }
})();

// College search: the state map. Tiles are plain checkboxes, so choosing and
// submitting work without this. The script adds: the names of what is chosen
// on the closed button, whole-region buttons, Clear and Done, and closing the
// panel when you click away from it.
(function () {
  "use strict";
  var picker = document.querySelector("[data-state-picker]");
  if (!picker) return;
  var boxes = Array.prototype.slice.call(picker.querySelectorAll('input[name="state"]'));
  var summary = picker.querySelector("[data-state-summary]");
  var regions = picker.querySelector("[data-state-regions]");
  var clear = picker.querySelector("[data-state-clear]");
  var done = picker.querySelector("[data-state-done]");

  function refresh() {
    var chosen = boxes.filter(function (box) { return box.checked; });
    var names = chosen.map(function (box) { return box.getAttribute("data-name"); });
    summary.textContent = !names.length ? "Anywhere" : names.length <= 3 ? names.join(", ") : names.slice(0, 2).join(", ") + " +" + (names.length - 2);
    clear.hidden = !chosen.length;
    regions.querySelectorAll("[data-region]").forEach(function (button) {
      var mine = boxes.filter(function (box) { return box.getAttribute("data-region") === button.getAttribute("data-region") && !box.disabled; });
      button.setAttribute("aria-pressed", mine.length && mine.every(function (box) { return box.checked; }) ? "true" : "false");
    });
  }

  regions.hidden = false;
  done.hidden = false;
  picker.addEventListener("change", refresh);
  regions.addEventListener("click", function (event) {
    var button = event.target.closest("[data-region]");
    if (!button) return;
    var mine = boxes.filter(function (box) { return box.getAttribute("data-region") === button.getAttribute("data-region") && !box.disabled; });
    var all = mine.every(function (box) { return box.checked; });
    mine.forEach(function (box) { box.checked = !all; });
    refresh();
  });
  clear.addEventListener("click", function () { boxes.forEach(function (box) { box.checked = false; }); refresh(); });
  done.addEventListener("click", function () { picker.open = false; picker.querySelector("summary").focus(); });
  document.addEventListener("click", function (event) { if (picker.open && !picker.contains(event.target)) picker.open = false; });
  document.addEventListener("keydown", function (event) { if (event.key === "Escape" && picker.open) { picker.open = false; picker.querySelector("summary").focus(); } });
  refresh();
})();

// The describe bar: while it is empty, example sentences flip past one at a
// time so people can see what to type. Typing anything hides them.
(function () {
  "use strict";
  var hint = document.querySelector("[data-ask-hints]");
  if (!hint) return;
  var input = hint.parentNode.querySelector("input");
  var lines = (hint.getAttribute("data-ask-hints") || "").split("|").filter(Boolean);
  var still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var index = 0, timer = null;

  document.documentElement.classList.add("has-hints"); // the real placeholder steps aside
  function sync() { hint.hidden = input.value !== ""; }
  input.addEventListener("input", sync);
  sync();
  if (still || lines.length < 2) return; // the first example simply stays put

  function flip() {
    if (hint.hidden || document.hidden) return;
    var current = hint.querySelector(".ask-hint-line:not(.is-above)");
    index = (index + 1) % lines.length;
    var next = document.createElement("span");
    next.className = "ask-hint-line is-below";
    next.textContent = lines[index];
    hint.appendChild(next);
    void next.offsetWidth;            // start from below, then let it rise into place
    next.classList.remove("is-below");
    if (current) {
      current.classList.add("is-above");
      setTimeout(function () { current.remove(); }, 550);
    }
  }
  timer = setInterval(flip, 2800);
  // Hold still while someone is typing in the box.
  input.addEventListener("focus", function () { clearInterval(timer); });
  input.addEventListener("blur", function () { clearInterval(timer); timer = setInterval(flip, 2800); });
})();

// Condition chips under the describe bar (#82, #83): a click adds an example
// phrase the search can filter on, so people see what makes results precise.
// Without this script the chips would do nothing, so they start hidden.
(function () {
  "use strict";
  var input = document.getElementById("ai-search-text");
  var guides = document.querySelectorAll("[data-ask-guide]");
  if (!input || !guides.length) return;
  guides.forEach(function (guide) { guide.hidden = false; });
  document.addEventListener("click", function (event) {
    var chip = event.target.closest("[data-ask-add]");
    if (!chip) return;
    var phrase = chip.getAttribute("data-ask-add");
    var text = input.value.trim().replace(/[,，]\s*$/, "");
    if (text.toLowerCase().indexOf(phrase.toLowerCase()) === -1) {
      text = text ? text + ", " + phrase : phrase;
    }
    input.value = text.slice(0, input.maxLength > 0 ? input.maxLength : text.length);
    input.dispatchEvent(new Event("input", { bubbles: true })); // hides the rotating hint
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
  });
})();

// Shortlist: pick two to four schools to compare. The boxes and the bar are a
// plain form, so it works without this. The script counts the picks, stops at
// four, and only shows the bar once something is picked.
(function () {
  "use strict";
  var bar = document.querySelector("[data-compare-bar]");
  if (!bar) return;
  var boxes = Array.prototype.slice.call(document.querySelectorAll("[data-pick]"));
  var count = bar.querySelector("[data-compare-count]");
  var go = bar.querySelector("[data-compare-go]");
  var max = parseInt(bar.getAttribute("data-max"), 10) || 4;

  document.documentElement.classList.add("can-pick");
  function refresh() {
    var picked = boxes.filter(function (box) { return box.checked; });
    boxes.forEach(function (box) { box.disabled = !box.checked && picked.length >= max; });
    bar.classList.toggle("is-on", picked.length > 0);
    go.disabled = picked.length < 2;
    go.textContent = picked.length >= 2 ? "Compare " + picked.length + " schools" : "Compare";
    count.textContent = picked.length === 0 ? "Pick two to four schools to compare"
      : picked.length === 1 ? "1 picked. Pick one more"
      : picked.length === max ? max + " picked, the most at once" : picked.length + " picked";
  }
  document.addEventListener("change", function (event) { if (event.target.matches("[data-pick]")) refresh(); });
  window.addEventListener("pageshow", refresh); // boxes can still be ticked after Back
  refresh();
})();

// Compare: point at a school and its outline, dots and answers stand out; the others step back.
(function () {
  "use strict";
  var scope = document.querySelector("[data-compare]");
  if (!scope) return;
  function focus(series) {
    scope.querySelectorAll("[data-series]").forEach(function (el) {
      el.classList.toggle("is-focus", series !== null && el.getAttribute("data-series") === series);
    });
    scope.classList.toggle("has-focus", series !== null);
  }
  scope.addEventListener("pointerover", function (event) {
    var el = event.target.closest(".cmp-school, .cmp-cell, .cmp-dot");
    if (el) focus(el.getAttribute("data-series"));
  });
  scope.addEventListener("pointerout", function (event) {
    var el = event.target.closest(".cmp-school, .cmp-cell, .cmp-dot");
    if (el && !el.contains(event.relatedTarget)) focus(null);
  });
  scope.addEventListener("focusin", function (event) {
    var el = event.target.closest(".cmp-school");
    if (el) focus(el.getAttribute("data-series"));
  });
  scope.addEventListener("focusout", function () { focus(null); });
})();

// Compare: as you type a college's name, matches appear under the box; pick one
// and it joins the comparison. Without this, the Search button lists matches.
(function () {
  "use strict";
  var form = document.querySelector("[data-cmp-search]");
  if (!form) return;
  var input = form.querySelector("input[name=find]");
  var list = form.querySelector("[data-cmp-results]");
  var lookup = form.getAttribute("data-lookup");
  var have = Array.prototype.map.call(form.querySelectorAll('input[name="ids"]'), function (box) { return box.value; });
  var timer = null, active = -1, last = "";

  function addUrl(unitid) {
    var params = new URLSearchParams();
    have.concat([String(unitid)]).forEach(function (id) { params.append("ids", id); });
    return form.getAttribute("action") + "?" + params.toString();
  }

  function render(results) {
    list.innerHTML = "";
    active = -1;
    results.forEach(function (school) {
      var li = document.createElement("li");
      var link = document.createElement("a");
      link.href = addUrl(school.unitid);
      link.setAttribute("role", "option");
      var name = document.createElement("b");
      name.textContent = school.name;
      var place = document.createElement("small");
      place.textContent = school.place;
      link.appendChild(name);
      link.appendChild(place);
      li.appendChild(link);
      list.appendChild(li);
    });
    if (!results.length && input.value.trim().length >= 2) {
      var none = document.createElement("li");
      none.className = "cmp-add-none";
      none.textContent = "No college matches that name.";
      list.appendChild(none);
    }
    list.hidden = !list.children.length;
  }

  function search() {
    var text = input.value.trim();
    if (text === last) return;
    last = text;
    if (text.length < 2) { render([]); return; }
    var params = new URLSearchParams({ q: text });
    have.forEach(function (id) { params.append("not", id); });
    fetch(lookup + "?" + params.toString(), { credentials: "same-origin" })
      .then(function (response) { return response.ok ? response.json() : { results: [] }; })
      .then(function (data) { if (input.value.trim() === text) render(data.results || []); })
      .catch(function () { /* the Search button still works */ });
  }

  input.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(search, 180); });
  input.addEventListener("keydown", function (event) {
    var options = list.querySelectorAll("a");
    if (!options.length) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      active = (active + (event.key === "ArrowDown" ? 1 : -1) + options.length) % options.length;
      options.forEach(function (option, i) { option.setAttribute("aria-selected", i === active ? "true" : "false"); });
      options[active].scrollIntoView({ block: "nearest" });
    } else if (event.key === "Enter" && active >= 0) {
      event.preventDefault();
      window.location.href = options[active].href;
    } else if (event.key === "Escape") {
      list.hidden = true;
    }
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
    // Keyboard: with the handle focused, the up and down arrow keys move the school.
    list.addEventListener("keydown", function (event) {
      var handle = event.target.closest(".drag-handle");
      if (!handle || (event.key !== "ArrowUp" && event.key !== "ArrowDown")) return;
      event.preventDefault();
      var row = handle.closest(".ranked-row");
      var all = rows(list);
      var index = all.indexOf(row);
      var other = all[event.key === "ArrowUp" ? index - 1 : index + 1];
      if (!other) return;
      settle(list, function () {
        if (event.key === "ArrowUp") list.insertBefore(row, other);
        else list.insertBefore(other, row);
      });
      renumber(list);
      row.classList.remove("just-moved");
      void row.offsetWidth;
      row.classList.add("just-moved");
      handle.focus();
      save(list, row);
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
      if (form.classList.contains("bookmark-form") && window.flipBookmark) {
        dialog.close();
        window.flipBookmark(form);
        return;
      }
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

// Saving or un-saving from a list flips the bookmark in place, so you keep your
// place on the page. If the request fails, the form posts the normal way.
(function () {
  "use strict";
  if (!window.fetch) return;
  var LABELS = { true: "Remove from shortlist", false: "Add to shortlist" };

  window.flipBookmark = function (form) {
    var button = form.querySelector(".save");
    var name = form.getAttribute("data-school") || "";
    form.classList.add("is-busy");
    fetch(form.action, { method: "POST", body: new FormData(form), headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" })
      .then(function (response) { if (!response.ok) throw new Error(response.status); return response.json(); })
      .then(function (data) {
        form.action = data.action;
        form.classList.toggle("is-saved", data.saved);
        var confirm = form.querySelector("input[name=confirm]");
        if (confirm) confirm.remove();
        if (data.saved) form.setAttribute("data-confirm-remove", name);
        else form.removeAttribute("data-confirm-remove");
        button.title = LABELS[data.saved];
        var hidden = button.querySelector(".visually-hidden");
        if (hidden) hidden.textContent = LABELS[data.saved] + " · " + name;
        form.classList.remove("is-busy");
        if (data.saved) { form.classList.add("just-saved"); setTimeout(function () { form.classList.remove("just-saved"); }, 500); }
      })
      .catch(function () { form.setAttribute("data-confirmed", ""); form.submit(); });
  };

  document.addEventListener("submit", function (event) {
    var form = event.target.closest && event.target.closest("form.bookmark-form");
    if (!form || form.hasAttribute("data-confirm-remove") || form.hasAttribute("data-confirmed")) return;
    event.preventDefault();
    if (!form.classList.contains("is-busy")) window.flipBookmark(form);
  });
})();
