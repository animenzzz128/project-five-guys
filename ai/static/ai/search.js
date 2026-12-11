// One-sentence search: one click sends one search (#95). Owner: C.
// Every search POST calls the model, which takes a few seconds; without this a second click (or a quick
// Enter) while the first is still waiting sends another paid call and uses up another of the day's searches.
// Covers the search bar and the clarify suggestions (any form marked data-search-once). Without JavaScript the
// forms still submit normally.
(function () {
  "use strict";
  var forms = document.querySelectorAll("form[data-search-once]");
  if (!forms.length) return;
  var sent = false;

  function buttons() {
    return document.querySelectorAll("form[data-search-once] button[type=submit]");
  }

  forms.forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (sent) {  // a search is already on its way: drop this one
        event.preventDefault();
        return;
      }
      sent = true;
      var clicked = event.submitter || form.querySelector("button[type=submit]");
      if (clicked) {
        clicked.setAttribute("data-label", clicked.textContent);
        clicked.textContent = "Searching…";
        clicked.setAttribute("aria-busy", "true");
      }
      form.setAttribute("aria-busy", "true");
      // Disable after this tick, so the clicked suggestion's name and value are still sent.
      window.setTimeout(function () {
        buttons().forEach(function (button) { button.disabled = true; });
      }, 0);
    });
  });

  // Back from the results (back/forward cache): the page comes back as it was left, buttons disabled.
  window.addEventListener("pageshow", function (event) {
    if (!event.persisted) return;
    sent = false;
    buttons().forEach(function (button) {
      button.disabled = false;
      button.removeAttribute("aria-busy");
      if (button.hasAttribute("data-label")) {
        button.textContent = button.getAttribute("data-label");
        button.removeAttribute("data-label");
      }
    });
    forms.forEach(function (form) { form.removeAttribute("aria-busy"); });
  });
})();
