/* Subscription form: shows the end date and price of the chosen plan, and fills in the
   payment amount. This is only a preview - the server calculates the real values again. */
(function () {
  "use strict";
  var plan = document.getElementById("f_plan_id");
  var start = document.getElementById("f_start_date");
  var preview = document.getElementById("plan-preview");
  var amount = document.getElementById("f_amount");
  var method = document.getElementById("f_method");
  var payNow = document.getElementById("f_pay_now");
  if (!plan || !start || !preview) { return; }

  var amountEdited = !!(amount && amount.value);   // do not overwrite a value that is already there
  if (amount) { amount.addEventListener("input", function () { amountEdited = true; }); }

  function formatDate(date) {
    return date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  }

  function update() {
    var option = plan.options[plan.selectedIndex];
    if (!option || !option.value) { preview.textContent = "Choose a plan to see the end date and price."; return; }
    var days = parseInt(option.getAttribute("data-days"), 10);
    var price = parseFloat(option.getAttribute("data-price"));
    var parts = start.value.split("-");
    var text = "Price: " + price.toLocaleString("en-US") + " " + preview.getAttribute("data-currency") + ". ";
    if (parts.length === 3 && parts[0].length === 4) {
      var begin = Date.UTC(parseInt(parts[0], 10), parseInt(parts[1], 10) - 1, parseInt(parts[2], 10));
      var end = new Date(begin + (days - 1) * 86400000);   // the end day is included
      text += "Runs " + formatDate(new Date(begin)) + " to " + formatDate(end) + " (" + days + " days).";
    }
    preview.textContent = text;
    if (amount && !amountEdited) { amount.value = price; }
  }

  function togglePayment() {
    if (!payNow) { return; }
    [amount, method].forEach(function (field) { if (field) { field.disabled = !payNow.checked; } });
  }

  plan.addEventListener("change", function () { amountEdited = false; update(); });
  start.addEventListener("input", update);
  if (payNow) { payNow.addEventListener("change", togglePayment); }
  update();
  togglePayment();
})();
