// GoatCounter events next to its page views (the page carries count.js when the site is built with
// GOATCOUNTER_CODE): links out of the site ("out: youtube.com"), the PDF ("download: PDF"), the header
// menu ("nav: Рецепти"), and what people type into a search or filter box ("search: potato"), sent once
// typing pauses.
(function () {
  function send(path, title) {
    if (window.goatcounter && window.goatcounter.count) {
      window.goatcounter.count({ path: path.slice(0, 120), title: (title || "").slice(0, 120), event: true });
    }
  }

  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[href]");
    if (!a) return;
    var label = (a.textContent.trim() || a.title || "").replace(/\s+/g, " ");
    if (/\.pdf$/i.test(a.pathname)) send("download: PDF", location.pathname);
    else if (a.host !== location.host) send("out: " + a.hostname.replace(/^www\./, ""), label === "▶" ? a.title : label);
    else if (a.closest("header.top")) send("nav: " + label, location.pathname);
  });

  var timer, last = "";
  document.addEventListener("input", function (e) {
    if (e.target.type !== "search") return;
    clearTimeout(timer);
    timer = setTimeout(function () {
      var q = e.target.value.trim().toLowerCase().replace(/\s+/g, " ");
      if (q.length < 3 || q === last) return;
      last = q;
      send("search: " + q, location.pathname);
    }, 2000);
  });
})();
