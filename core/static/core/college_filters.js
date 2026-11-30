// Keep the fields accessible without JavaScript. On phones and tablets, start with the
// results in view and keep validation errors expanded. The width matches the
// point where the filters move above the results (app.css).
const filterPanel = document.querySelector(".filter-panel");
if (filterPanel && !filterPanel.hasAttribute("data-has-errors")) {
  const mobile = window.matchMedia("(max-width: 980px)");
  filterPanel.open = !mobile.matches;
  mobile.addEventListener("change", event => { filterPanel.open = !event.matches; });
}
