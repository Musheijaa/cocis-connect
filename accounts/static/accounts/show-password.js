// "Show password" on the sign-in and password forms. Without JavaScript the box stays hidden.
document.querySelectorAll("[data-show-password]").forEach((label) => {
  const form = label.closest("form");
  const fields = form ? form.querySelectorAll('input[type="password"]') : [];
  if (!fields.length) return;
  label.hidden = false;
  label.querySelector("input").addEventListener("change", (e) => {
    fields.forEach((f) => { f.type = e.target.checked ? "text" : "password"; });
  });
});
