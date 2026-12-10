// Home page: the header sits transparent over the hero and turns solid once you scroll.
// Without JavaScript it simply scrolls away with the hero.
(function () {
  var header = document.querySelector(".site-header--overlay");
  if (!header) return;
  function update() { header.classList.toggle("is-solid", window.scrollY > 80); }
  update();
  window.addEventListener("scroll", update, { passive: true });
})();

// Print buttons: <button data-print> (no inline onclick, for the Content Security Policy).
document.addEventListener("click", function (e) {
  if (e.target.closest && e.target.closest("[data-print]")) window.print();
});
