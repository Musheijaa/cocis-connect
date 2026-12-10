// Record payment: show only the field for what the payment is for (order, donation or
// sponsorship). Without JavaScript all three show and the server picks the right one.
(function () {
  var form = document.querySelector("[data-paid-for-form]");
  if (!form) return;
  var map = { order: "order_ref", donation: "donation_ref", sponsorship: "sponsorship" };
  function sync() {
    var checked = form.querySelector('input[name="paid_for"]:checked');
    var want = checked ? map[checked.value] : "order_ref";
    Object.keys(map).forEach(function (k) {
      var box = form.querySelector('[data-field="' + map[k] + '"]');
      if (box) box.hidden = map[k] !== want;
    });
  }
  form.addEventListener("change", function (e) { if (e.target.name === "paid_for") sync(); });
  sync();
})();
