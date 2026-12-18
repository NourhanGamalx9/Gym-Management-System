/* Payment form: choosing a subscription fills in its remaining balance. */
(function () {
  "use strict";
  var select = document.getElementById("f_subscription_id");
  var amount = document.getElementById("f_amount");
  var hint = document.getElementById("balance-hint");
  if (!select || !amount) { return; }

  var edited = !!amount.value;
  amount.addEventListener("input", function () { edited = true; });

  function update() {
    var option = select.options[select.selectedIndex];
    var balance = option ? option.getAttribute("data-balance") : null;
    if (hint) { hint.textContent = balance ? "Remaining balance: " + parseFloat(balance).toLocaleString("en-US") + " " + hint.getAttribute("data-currency") : ""; }
    if (balance && !edited) { amount.value = parseFloat(balance); }
  }

  select.addEventListener("change", function () { edited = false; update(); });
  update();
})();
