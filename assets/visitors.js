/* /visitors: draw a dot per country from www.mycoasia.in's visitor counts (see build.py visitors_page) */
(function () {
  var meta = JSON.parse(document.getElementById("map-meta").textContent);
  var dots = document.querySelector(".world-map .dots");
  var summary = document.querySelector(".visit-summary");
  var table = document.querySelector(".visit-table");
  var tbody = table.querySelector("tbody");
  var NS = "http://www.w3.org/2000/svg";
  var fmt = function (n) { return n.toLocaleString("en-GB"); };
  var name = function (c) { return c === "--" ? "Unknown" : (meta.names[c] || c); };

  function draw(data) {
    var rows = data.countries || [], total = data.total || 0;
    var known = rows.filter(function (r) { return r[0] !== "--"; });
    var top = known.reduce(function (m, r) { return Math.max(m, r[1]); }, 0);
    summary.innerHTML = total
      ? "<b>" + fmt(total) + "</b> visitor" + (total === 1 ? "" : "s") + " from <b>" + known.length + "</b> countr" + (known.length === 1 ? "y" : "ies") + "."
      : "No visitors counted yet for this period.";
    while (dots.firstChild) dots.removeChild(dots.firstChild);
    known.map(function (r) { return [r, 3 + 9 * Math.sqrt(r[1] / top)]; })
      .sort(function (a, b) { return b[1] - a[1]; })  /* big dots first, small ones on top */
      .forEach(function (x) {
        var c = meta.centres[x[0][0]]; if (!c) return;
        var dot = document.createElementNS(NS, "circle");
        dot.setAttribute("cx", c[0]); dot.setAttribute("cy", c[1]); dot.setAttribute("r", x[1].toFixed(1));
        var t = document.createElementNS(NS, "title");
        t.textContent = name(x[0][0]) + ": " + fmt(x[0][1]) + " visitor" + (x[0][1] === 1 ? "" : "s");
        dot.appendChild(t); dots.appendChild(dot);
      });
    tbody.innerHTML = "";
    rows.forEach(function (r) {
      var tr = document.createElement("tr");
      [name(r[0]), fmt(r[1]), (100 * r[1] / total).toFixed(1) + "%"].forEach(function (v) {
        var td = document.createElement("td"); td.textContent = v; tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    table.hidden = !rows.length;
  }

  function load(period) {
    document.querySelectorAll(".visit-periods button").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.period === period));
    });
    fetch("https://www.mycoasia.in/api/visitor-map" + (period === "all" ? "" : "?period=" + period), { credentials: "omit" })
      .then(function (r) { if (!r.ok) throw r; return r.json(); })
      .then(draw)
      .catch(function () { summary.textContent = "Visitor numbers are not available right now. Please try again later."; });
  }

  document.querySelectorAll(".visit-periods button").forEach(function (b) {
    b.addEventListener("click", function () { load(b.dataset.period); });
  });
  load("all");
})();
