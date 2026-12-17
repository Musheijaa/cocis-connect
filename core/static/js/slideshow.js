// Home hero slideshow: a new photo every 6 s (time to read its caption), no visible controls. Pauses while the pointer
// or keyboard focus is in the hero; never autoplays for reduced-motion users; a pause button
// appears on keyboard focus (WCAG 2.2.2). Only advances once the next photo has loaded.
(function () {
  var root = document.querySelector("[data-slideshow]");
  if (!root) return;
  var slides = root.querySelectorAll("[data-slide]");
  if (slides.length < 2) return;
  var toggle = root.querySelector("[data-slide-toggle]");
  var hero = root.closest("section") || root;
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var INTERVAL = 6000;
  var current = 0, timer = null, userPaused = reduce, hovering = false;

  function load(i) {
    var img = slides[i].querySelector("img[data-src]");
    if (!img) return;
    if (img.dataset.srcset) img.srcset = img.dataset.srcset;
    img.src = img.dataset.src;
    img.removeAttribute("data-src");
    img.removeAttribute("data-srcset");
  }
  function show(i) {
    i = (i + slides.length) % slides.length;
    load(i);
    load((i + 1) % slides.length); // fetch the next two photos ahead of time
    load((i + 2) % slides.length);
    slides.forEach(function (s, n) {
      s.classList.toggle("opacity-0", n !== i);
      if (n === i) s.removeAttribute("aria-hidden"); else s.setAttribute("aria-hidden", "true");
      var link = s.querySelector("a");
      if (link) { if (n === i) link.removeAttribute("tabindex"); else link.setAttribute("tabindex", "-1"); }
    });
    current = i;
  }
  function advance() {
    var next = (current + 1) % slides.length, img = slides[next].querySelector("img");
    load(next);
    if (img && !img.complete) return; // slow connection: wait rather than fade to blank
    show(next);
  }
  function schedule() {
    clearInterval(timer);
    timer = !userPaused && !hovering ? setInterval(advance, INTERVAL) : null;
  }
  function setPaused(paused) {
    userPaused = paused;
    if (toggle) {
      toggle.textContent = paused ? "Play slideshow" : "Pause slideshow";
      toggle.setAttribute("aria-label", toggle.textContent);
    }
    schedule();
  }

  if (toggle) {
    toggle.hidden = false;
    toggle.addEventListener("click", function () { setPaused(!userPaused); });
  }
  hero.addEventListener("mouseenter", function () { hovering = true; schedule(); });
  hero.addEventListener("mouseleave", function () { hovering = false; schedule(); });
  hero.addEventListener("focusin", function () { hovering = true; schedule(); });
  hero.addEventListener("focusout", function (e) {
    if (!hero.contains(e.relatedTarget)) { hovering = false; schedule(); }
  });
  document.addEventListener("visibilitychange", function () {
    hovering = document.hidden; schedule(); // don't burn data in a background tab
  });
  setPaused(userPaused);
  show(0);
})();
