// Ask AI (/chat/): show a waiting state while the server looks up data and asks the model. Owner: C.
(function () {
  var form = document.querySelector("[data-chat-form]");
  if (!form) return;
  form.addEventListener("submit", function (event) {
    var busy = form.querySelector("[data-chat-busy]");
    var trigger = event.submitter;
    var text = form.querySelector("textarea");
    if (!(trigger && trigger.name === "example") && text && !text.value.trim()) return;
    if (busy) busy.hidden = false;
    // Disable after this tick so the clicked example button's value is still sent.
    window.setTimeout(function () {
      form.querySelectorAll("button").forEach(function (button) { button.disabled = true; });
    }, 0);
  });
  var latest = document.getElementById("latest");
  if (latest && window.location.hash === "#latest") latest.scrollIntoView({ block: "start" });
})();
