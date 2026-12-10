// Camera scanning for check-in. Without JS (or a camera) the manual form still works.
(function () {
  var form = document.getElementById("code-form");
  // After each check, clear the box for the next code (was an inline hx-on handler; inline
  // code is blocked by the Content Security Policy).
  if (form) {
    form.addEventListener("htmx:afterRequest", function () { form.reset(); form.code.focus(); });
  }
  var button = document.getElementById("start-scan");
  var reader = document.getElementById("reader");
  if (!form || !window.Html5Qrcode || !navigator.mediaDevices) return;
  button.classList.remove("hidden");
  var last = "", lastAt = 0, scanner = null;

  function submit(code) {
    var now = Date.now();
    if (code === last && now - lastAt < 4000) return; // ignore repeat frames of the same QR
    last = code; lastAt = now;
    form.code.value = code;
    if (window.htmx) { htmx.trigger(form, "submit"); } else { form.submit(); }
    if (navigator.vibrate) navigator.vibrate(80);
  }

  button.addEventListener("click", function () {
    reader.classList.remove("hidden");
    button.classList.add("hidden");
    scanner = new Html5Qrcode("reader");
    scanner.start({ facingMode: "environment" }, { fps: 8, qrbox: 220 }, submit, function () {})
      .catch(function () {
        reader.classList.add("hidden");
        button.textContent = "Camera unavailable: type the code below";
        button.classList.remove("hidden");
        button.disabled = true;
      });
  });
})();
