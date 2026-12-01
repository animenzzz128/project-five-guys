/* "Add another" for the activity and honor rows on /profile/edit/ (#55).
   Without JavaScript the page still works: it always shows one blank row,
   and saving adds another. */
(function () {
  document.querySelectorAll("[data-formset]").forEach(function (set) {
    var prefix = set.dataset.prefix;
    var max = parseInt(set.dataset.max, 10);
    var total = set.querySelector("#id_" + prefix + "-TOTAL_FORMS");
    var rows = set.querySelector("[data-rows]");
    var template = set.querySelector("template[data-empty-row]");
    var button = set.querySelector("[data-add-row]");
    if (!total || !rows || !template || !button) return;

    function update() { button.hidden = parseInt(total.value, 10) >= max; }

    button.addEventListener("click", function () {
      var index = parseInt(total.value, 10);
      if (index >= max) return;
      var html = template.innerHTML.replace(/__prefix__/g, String(index));
      rows.insertAdjacentHTML("beforeend", html);
      total.value = String(index + 1);
      update();
      var first = rows.lastElementChild && rows.lastElementChild.querySelector("input:not([type=hidden]), select");
      if (first) first.focus();
    });
    update();
  });
})();

/* Resume upload: the AI can take a while, so say so and stop double submits. */
(function () {
  var form = document.querySelector("[data-import-form]");
  if (!form) return;
  form.addEventListener("submit", function () {
    var button = form.querySelector("[data-import-submit]");
    var busy = form.querySelector("[data-import-busy]");
    if (button) { button.disabled = true; button.textContent = "Reading…"; }
    if (busy) busy.hidden = false;
  });
})();
