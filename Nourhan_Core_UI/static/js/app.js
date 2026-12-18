/* Behaviour shared by all pages: confirmation dialogs and auto-hiding messages. */
(function () {
  "use strict";

  // 1) Confirmation dialog for destructive actions.
  //    Any form with data-confirm="Question?" asks first (see layout.html).
  var modalElement = document.getElementById("confirmModal");
  if (modalElement) {
    var modal = new bootstrap.Modal(modalElement);
    var okButton = document.getElementById("confirmModalOk");
    var pendingForm = null;

    document.addEventListener("submit", function (event) {
      var form = event.target;
      if (!form.matches || !form.matches("form[data-confirm]")) { return; }
      event.preventDefault();
      pendingForm = form;
      document.getElementById("confirmModalBody").textContent = form.getAttribute("data-confirm");
      modal.show();
    });

    okButton.addEventListener("click", function () {
      if (pendingForm) {
        var form = pendingForm;
        pendingForm = null;
        modal.hide();
        form.submit();   // submit() does not fire the "submit" event again
      }
    });
  }

  // 2) Filter drop-downs submit their form as soon as a choice is made.
  document.querySelectorAll("select[data-autosubmit]").forEach(function (select) {
    select.addEventListener("change", function () { select.form.submit(); });
  });

  // 3) "Print" buttons (no inline handlers: the Content-Security-Policy forbids them).
  document.querySelectorAll("[data-print]").forEach(function (button) {
    button.addEventListener("click", function () { window.print(); });
  });

  // 4) Success / info messages disappear by themselves.
  document.querySelectorAll(".alert[data-autohide]").forEach(function (alertElement) {
    var delay = parseInt(alertElement.getAttribute("data-autohide"), 10) || 5000;
    setTimeout(function () {
      bootstrap.Alert.getOrCreateInstance(alertElement).close();
    }, delay);
  });
})();
