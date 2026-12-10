// Site images form: show the chosen file before saving. The form works without this.
document.querySelectorAll('form input[type="file"]:not([accept*="pdf"])').forEach((input) => {
  input.addEventListener("change", () => {
    const file = input.files && input.files[0];
    const img = document.getElementById("img-preview");
    const empty = document.getElementById("img-empty");
    if (!file || !img) return;
    img.src = URL.createObjectURL(file);
    img.hidden = false;
    if (empty) empty.hidden = true;
  });
});
