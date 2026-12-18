/* Small helpers for forms: a search box that narrows a long drop-down list. */
(function () {
  "use strict";

  // <input data-filter-select="#f_member_id"> narrows the options of that <select> as you type.
  document.querySelectorAll("input[data-filter-select]").forEach(function (input) {
    var select = document.querySelector(input.getAttribute("data-filter-select"));
    if (!select) { return; }
    var allOptions = Array.prototype.slice.call(select.options);
    var info = input.parentElement.querySelector(".filter-info");

    input.addEventListener("input", function () {
      var text = input.value.trim().toLowerCase();
      var selectedValue = select.value;
      var shown = allOptions.filter(function (option) {
        return option.value === "" || option.value === selectedValue || option.textContent.toLowerCase().indexOf(text) !== -1;
      });
      select.replaceChildren.apply(select, shown);
      var matches = shown.filter(function (option) { return option.value !== ""; });
      if (info) { info.textContent = text ? matches.length + " match" + (matches.length === 1 ? "" : "es") : ""; }
      // Exactly one real match: choose it, so the user can just press Tab.
      if (text && matches.length === 1 && matches[0].value !== selectedValue) {
        select.value = matches[0].value;
        select.dispatchEvent(new Event("change", { bubbles: true }));
      }
    });
  });
})();
