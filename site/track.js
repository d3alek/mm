// GoatCounter page views and click events, sent by hand rather than with GoatCounter's count.js, which
// sends location.search and the full referrer: the search boxes keep their words in ?q=, and visitors'
// searches are about their health, so they must never leave the browser (CLAUDE.md).
// Sent: the page path without its query, an external referrer without its query, and events for links
// out of the site ("out: youtube.com"), the PDF ("download: PDF") and the header menu ("nav: Рецепти").
(function () {
  var endpoint = document.currentScript && document.currentScript.dataset.goatcounter;
  if (!endpoint || /^(localhost|127\.|\[::1\])/.test(location.hostname)) return;

  function send(data) {
    data.s = window.screen.width;
    if (navigator.webdriver) data.b = 153;
    data.rnd = Math.random().toString(36).slice(2, 7);
    var qs = Object.keys(data).filter(function (k) { return data[k] !== "" && data[k] != null; })
      .map(function (k) { return encodeURIComponent(k) + "=" + encodeURIComponent(data[k]); }).join("&");
    var url = endpoint + "?" + qs;
    if (!navigator.sendBeacon || !navigator.sendBeacon(url)) new Image().src = url;
  }

  function event(path, title) {
    send({ p: path.slice(0, 120), t: (title || "").slice(0, 120), e: true });
  }

  var ref = "";
  try {
    var r = new URL(document.referrer);
    if (r.host !== location.host) ref = r.origin + r.pathname;
  } catch (e) { /* no referrer */ }
  send({ p: location.pathname, t: document.title, r: ref });

  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[href]");
    if (!a) return;
    var label = (a.textContent.trim() || a.title || "").replace(/\s+/g, " ");
    if (/\.pdf$/i.test(a.pathname)) event("download: PDF", location.pathname);
    else if (a.host !== location.host) event("out: " + a.hostname.replace(/^www\./, ""), label === "▶" ? a.title : label);
    else if (a.closest("header.top")) event("nav: " + label, location.pathname);
  });
})();
