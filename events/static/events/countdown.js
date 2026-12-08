// Progressive enhancement: refreshes server-rendered countdowns every 30 s.
(function () {
  function plural(n, word) { return n + " " + word + (n === 1 ? "" : "s"); }
  function text(ms) {
    var s = Math.floor(ms / 1000);
    if (s <= 0) return "Happening now";
    var d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
    if (d) return "Starts in " + plural(d, "day") + (h ? ", " + plural(h, "hour") : "");
    if (h) return "Starts in " + plural(h, "hour") + (m ? ", " + plural(m, "minute") : "");
    return "Starts in " + plural(Math.max(m, 1), "minute");
  }
  function tick() {
    document.querySelectorAll("[data-countdown]").forEach(function (el) {
      el.textContent = text(new Date(el.getAttribute("data-countdown")) - new Date());
    });
  }
  setInterval(tick, 30000);
})();
