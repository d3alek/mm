// List pages (talks, articles, recipes, products): filter rows by words and by <select data-key>,
// matching the select's value against the row's data-<key> ("|"-separated for several values).
// data-gate="<id>" on #count: rows stay hidden, and element <id> shows instead, until something is typed or
// picked, or the address has ?all=1 (the "All recipes" tile).
(function () {
  var q = document.getElementById("q");
  var count = document.getElementById("count");
  var selects = Array.prototype.slice.call(document.querySelectorAll("select[data-key]"));
  var rows = Array.prototype.slice.call(document.querySelectorAll("#list li"));
  var gate = count.dataset.gate && document.getElementById(count.dataset.gate);
  var params = new URLSearchParams(location.search);
  var all = params.get("all") || "";
  q.value = params.get("q") || "";
  selects.forEach(function (s) { s.value = params.get(s.dataset.param) || ""; });

  // Bulgarian lists (data-stem on #count): "картофи" also finds "картоф", "картофено"; "ябълки" finds "ябълка".
  var ENDING = /(ове|еве|ите|ата|ята|ът|ят|та|то|те|и|а|я|о|е|у)$/;
  function stem(w) {
    if (!count.dataset.stem) return w;
    var s = w.replace(ENDING, "");
    return s.length >= 4 ? s : w;
  }

  function has(li, key, value) {
    return ("|" + (li.dataset[key] || "") + "|").indexOf("|" + value + "|") !== -1;
  }

  function apply() {
    selects.forEach(function (s) {
      var parent = s.dataset.parent && document.getElementById(s.dataset.parent);
      if (!parent) return;
      Array.prototype.forEach.call(s.options, function (o) {
        o.hidden = !!(parent.value && o.value && o.dataset.p !== parent.value);
      });
      if (s.value && s.selectedOptions[0].hidden) s.value = "";
    });
    var words = q.value.toLowerCase().split(/\s+/).filter(Boolean).map(stem);
    var shown = 0;
    var closed = gate && !words.length && !all && selects.every(function (s) { return !s.value; });
    rows.forEach(function (li) {
      var text = li.textContent.toLowerCase();
      var ok = !closed && selects.every(function (s) { return !s.value || has(li, s.dataset.key, s.value); }) &&
        words.every(function (w) { return text.indexOf(w) !== -1; });
      li.hidden = !ok;
      if (ok) shown++;
    });
    if (gate) gate.hidden = !closed;
    count.textContent = closed ? "" : shown + " " + (count.dataset.of || "of") + " " + rows.length + " " + count.dataset.noun;
    var url = new URL(location.href);
    [["q", q.value], ["all", all]].concat(selects.map(function (s) { return [s.dataset.param, s.value]; })).forEach(function (kv) {
      if (kv[1]) url.searchParams.set(kv[0], kv[1]); else url.searchParams.delete(kv[0]);
    });
    history.replaceState(null, "", url);
  }
  [q].concat(selects).forEach(function (e) { e.addEventListener("input", apply); });
  apply();
})();
