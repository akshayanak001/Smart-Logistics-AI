// Progressive enhancement only — every page works without JavaScript.
(function () {
  // Swap start/destination.
  var swap = document.getElementById("swap-locations");
  if (swap) {
    swap.addEventListener("click", function () {
      var a = document.getElementById("start_location");
      var b = document.getElementById("destination");
      var tmp = a.value; a.value = b.value; b.value = tmp;
    });
  }

  // Prevent double-submits and show progress on slow external lookups.
  document.querySelectorAll("form[data-loading]").forEach(function (form) {
    form.addEventListener("submit", function () {
      var btn = form.querySelector("button[type=submit]");
      if (btn) {
        btn.disabled = true;
        btn.textContent = form.getAttribute("data-loading");
      }
    });
  });

  // Default the delivery date to today.
  var dateInput = document.getElementById("delivery_date");
  if (dateInput && !dateInput.value) {
    var today = new Date();
    var iso = today.getFullYear() + "-" +
      String(today.getMonth() + 1).padStart(2, "0") + "-" +
      String(today.getDate()).padStart(2, "0");
    dateInput.value = iso;
    dateInput.min = iso;
  }
})();
