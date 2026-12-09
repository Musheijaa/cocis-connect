// Home hero slideshow: fades between photos every 2 s (waits if the next photo hasn't loaded). Pause/play, previous/next and dot
// buttons; pauses on hover or keyboard focus; never autoplays for reduced-motion users.
(function () {
  var root = document.querySelector("[data-slideshow]");
  if (!root) return;
  var slides = root.querySelectorAll("[data-slide]");
  if (slides.length < 2) return;
  var controls = root.querySelector("[data-slide-controls]");
  var caption = root.querySelector("[data-slide-caption]");
  var captionText = caption.querySelector("[data-caption-text]");
  var creditText = caption.querySelector("[data-credit-text]");
  var toggle = root.querySelector("[data-slide-toggle]");
  var dots = root.querySelectorAll("[data-slide-dot]");
  var counter = root.querySelector("[data-slide-count]");
  var INTERVAL = 2000;
  var hero = root.closest("section") || root;
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var current = 0, timer = null, userPaused = reduce, hovering = false;

  function load(i) {
    var img = slides[i].querySelector("img[data-src]");
    if (!img) return;
    if (img.dataset.srcset) img.srcset = img.dataset.srcset;
    img.src = img.dataset.src;
    img.removeAttribute("data-src");
    img.removeAttribute("data-srcset");
  }
  function show(i, announce) {
    i = (i + slides.length) % slides.length;
    load(i);
    load((i + 1) % slides.length); // fetch the next two photos ahead of time
    load((i + 2) % slides.length);
    slides.forEach(function (s, n) {
      s.classList.toggle("opacity-0", n !== i);
      if (n === i) s.removeAttribute("aria-hidden"); else s.setAttribute("aria-hidden", "true");
    });
    dots.forEach(function (d, n) {
      if (n === i) d.setAttribute("aria-current", "true"); else d.removeAttribute("aria-current");
    });
    if (counter) counter.textContent = (i + 1) + " / " + slides.length;
    var d = slides[i].dataset, text = d.caption || "", credit = d.credit || "";
    captionText.textContent = text;
    creditText.textContent = "";
    if (credit) {
      var node = document.createElement(d.creditUrl ? "a" : "span");
      node.textContent = credit;
      if (d.creditUrl) { node.href = d.creditUrl; node.rel = "noopener"; node.className = "text-white underline"; }
      creditText.appendChild(node);
    }
    caption.classList.toggle("hidden", !text && !credit);
    caption.setAttribute("aria-live", announce ? "polite" : "off");
    current = i;
  }
  // Auto-advance only once the next photo is ready, so slow connections never fade to blank.
  function advance() {
    var next = (current + 1) % slides.length, img = slides[next].querySelector("img");
    load(next);
    if (img && !img.complete) return;
    show(next, false);
  }
  function running() { return !userPaused && !hovering; }
  function schedule() {
    clearInterval(timer);
    timer = running() ? setInterval(advance, INTERVAL) : null;
  }
  function setPaused(paused) {
    userPaused = paused;
    toggle.setAttribute("aria-label", paused ? "Play slideshow" : "Pause slideshow");
    toggle.querySelector("[data-icon-pause]").classList.toggle("hidden", paused);
    toggle.querySelector("[data-icon-play]").classList.toggle("hidden", !paused);
    schedule();
  }
  function go(i) { show(i, true); schedule(); }

  controls.hidden = false;
  root.querySelector("[data-slide-prev]").addEventListener("click", function () { go(current - 1); });
  root.querySelector("[data-slide-next]").addEventListener("click", function () { go(current + 1); });
  toggle.addEventListener("click", function () { setPaused(!userPaused); });
  dots.forEach(function (d) {
    d.addEventListener("click", function () { go(parseInt(d.dataset.slideDot, 10)); });
  });
  hero.addEventListener("mouseenter", function () { hovering = true; schedule(); });
  hero.addEventListener("mouseleave", function () { hovering = false; schedule(); });
  hero.addEventListener("focusin", function () { hovering = true; schedule(); });
  hero.addEventListener("focusout", function (e) {
    if (!hero.contains(e.relatedTarget)) { hovering = false; schedule(); }
  });
  setPaused(userPaused);
  show(0, false);
})();
