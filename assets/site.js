(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  function toast(msg) {
    var t = document.createElement("div");
    t.className = "toast"; t.textContent = msg; t.setAttribute("role", "status");
    document.body.appendChild(t);
    setTimeout(function () { t.remove(); }, 2200);
  }

  // mobile menu
  var mb = $(".menu-btn"), head = $(".site-head");
  function placeNav() {  // the menu panel starts right under the header, wherever the header is now
    if (head) document.documentElement.style.setProperty("--nav-top", Math.max(0, head.getBoundingClientRect().bottom) + "px");
  }
  function setNav(open) {
    if (open) placeNav();
    document.body.classList.toggle("nav-open", open);
    if (mb) mb.setAttribute("aria-expanded", open ? "true" : "false");
  }
  if (mb) mb.addEventListener("click", function () { setNav(!document.body.classList.contains("nav-open")); });
  window.addEventListener("resize", function () { if (window.innerWidth > 1100) setNav(false); else placeNav(); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") setNav(false); });
  $$("#nav a").forEach(function (a) { a.addEventListener("click", function () { setNav(false); }); });
  $$(".has-sub > button").forEach(function (b) {
    b.addEventListener("click", function () {
      var li = b.parentNode, open = li.classList.toggle("open");
      b.setAttribute("aria-expanded", open ? "true" : "false");
    });
  });
  document.addEventListener("click", function (e) {
    $$(".has-sub.open").forEach(function (li) { if (!li.contains(e.target) && window.innerWidth > 1100) li.classList.remove("open"); });
  });

  // copy buttons
  function copyText(text, btn) {
    var done = function () {
      if (btn) { var o = btn.textContent; btn.textContent = "Copied"; btn.classList.add("done");
        setTimeout(function () { btn.textContent = o; btn.classList.remove("done"); }, 1600); }
    };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, function () { fallback(); });
    else fallback();
    function fallback() {
      var ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy"); done(); } catch (e) {} ta.remove();
    }
  }
  $$(".copy").forEach(function (b) {
    b.addEventListener("click", function () {
      var t = b.getAttribute("data-copy");
      if (!t && b.getAttribute("data-copy-el")) t = document.getElementById(b.getAttribute("data-copy-el")).innerText.trim();
      copyText(t, b);
    });
  });

  // share
  $$(".share").forEach(function (b) {
    b.addEventListener("click", function () {
      var url = b.getAttribute("data-url"), title = b.getAttribute("data-title");
      if (navigator.share) navigator.share({ title: title, url: url }).catch(function () {});
      else { copyText(url); toast("Link copied to clipboard"); }
    });
  });

  // citation export
  var cd = $("#cite-data");
  if (cd) {
    var c = JSON.parse(cd.textContent);
    var splitName = function (n) {
      n = n.replace(/\s+/g, " ").trim();
      var parts = n.split(" ");
      if (parts.length === 1) return { family: n, given: "" };
      // "Kumata A" / "Shenoy BD" style: last token is initials
      var last = parts[parts.length - 1];
      if (/^[A-Z]{1,3}$/.test(last)) return { family: parts.slice(0, -1).join(" "), given: last.split("").join(". ") + "." };
      return { family: last, given: parts.slice(0, -1).join(" ") };
    };
    var dl = function (name, text, type) {
      var blob = new Blob([text], { type: type }), a = document.createElement("a");
      a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
    };
    $$(".dl").forEach(function (b) {
      b.addEventListener("click", function () {
        var fmt = b.getAttribute("data-fmt"), names = c.authors.map(splitName);
        if (fmt === "bib") {
          var key = (names[0].family.replace(/[^A-Za-z]/g, "") || "mycoasia") + c.year + "_" + c.id;
          var bib = "@article{" + key + ",\n  title = {" + c.title + "},\n  author = {" +
            names.map(function (n) { return n.given ? n.family + ", " + n.given : "{" + n.family + "}"; }).join(" and ") +
            "},\n  journal = {MycoAsia},\n  year = {" + c.year + "},\n  pages = {" + c.number + "},\n  doi = {" + c.doi +
            "},\n  url = {" + c.url + "},\n  issn = {2582-7278}\n}\n";
          dl("mycoasia-" + c.id + ".bib", bib, "application/x-bibtex");
        } else {
          var ris = ["TY  - JOUR", "TI  - " + c.title].concat(
            names.map(function (n) { return "AU  - " + n.family + (n.given ? ", " + n.given : ""); }),
            ["JO  - MycoAsia", "PY  - " + c.year, "DA  - " + c.date.replace(/-/g, "/"), "SP  - " + c.number,
             "SN  - 2582-7278", "DO  - " + c.doi, "UR  - " + c.url, "ER  - ", ""]).join("\r\n");
          dl("mycoasia-" + c.id + ".ris", ris, "application/x-research-info-systems");
        }
      });
    });
  }

  // highlight current section in "On this page"
  var tocLinks = $$(".toc a");
  if (tocLinks.length && "IntersectionObserver" in window) {
    var map = {};
    tocLinks.forEach(function (a) { map[a.getAttribute("href").slice(1)] = a; });
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        if (e.isIntersecting) { tocLinks.forEach(function (a) { a.classList.remove("on"); }); var a = map[e.target.id]; if (a) { a.classList.add("on"); var box = a.closest(".art-toc"); if (box && box.scrollHeight > box.clientHeight) box.scrollTop = a.offsetTop - box.clientHeight / 2; } }
      });
    }, { rootMargin: "-20% 0px -70% 0px" });
    Object.keys(map).forEach(function (id) { var el = document.getElementById(id); if (el) io.observe(el); });
  }

  // article contents: folded on small screens, where the list comes before the text
  var tocBox = $(".art-toc details");
  if (tocBox && window.matchMedia("(max-width: 1000px)").matches) tocBox.removeAttribute("open");

  // figures open full size (click, or Enter from the keyboard); any click or Esc closes
  var figs = $$(".ft-fig img");
  if (figs.length && window.HTMLDialogElement) {
    var dlg = document.createElement("dialog"), big = document.createElement("img");
    dlg.className = "fig-zoom"; dlg.setAttribute("aria-label", "Figure, full size");
    dlg.appendChild(big); document.body.appendChild(dlg);
    dlg.addEventListener("click", function () { dlg.close(); });
    figs.forEach(function (im) {
      if (im.closest("a")) return;
      im.tabIndex = 0; im.setAttribute("role", "button"); im.title = "Open full size";
      var open = function () { big.src = im.currentSrc || im.src; big.alt = im.alt; dlg.showModal(); };
      im.addEventListener("click", open);
      im.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
    });
  }

  // archive search + year filter
  var q = $("#arch-q");
  if (q) {
    var items = $$(".arch-item"), years = $$(".arch-year"), chips = $$(".chip"), count = $(".arch-count"), empty = $(".arch-empty");
    var year = "";
    var params = new URLSearchParams(location.search);
    if (params.get("q")) q.value = params.get("q");
    var m = location.hash.match(/^#y(\d{4})$/);
    if (m) year = m[1];
    var run = function () {
      var terms = q.value.toLowerCase().trim().split(/\s+/).filter(Boolean), shown = 0;
      items.forEach(function (it) {
        var hay = it.getAttribute("data-hay");
        var ok = (!year || it.getAttribute("data-year") === year) && terms.every(function (t) { return hay.indexOf(t) !== -1; });
        it.hidden = !ok; if (ok) shown++;
      });
      years.forEach(function (y) { y.hidden = !$$(".arch-item", y).some(function (i) { return !i.hidden; }); });
      chips.forEach(function (c) { c.classList.toggle("on", c.getAttribute("data-year") === year); });
      empty.hidden = shown > 0;
      count.textContent = (terms.length || year) ? shown + " of " + items.length + " articles" : "";
    };
    q.addEventListener("input", run);
    chips.forEach(function (c) { c.addEventListener("click", function () { year = c.getAttribute("data-year"); run(); }); });
    run();
    if (year) { var el = document.getElementById("y" + year); if (el) setTimeout(function(){ el.scrollIntoView(); }, 0); }
  }
  // ---- editorial board finder ----
  var bq = $("#board-q");
  if (bq) {
    var people = $$(".person[data-hay]"), subs = $$(".board-sub"), bcount = $(".board-count"), bempty = $(".board-empty");
    var brun = function () {
      var terms = bq.value.toLowerCase().trim().split(/\s+/).filter(Boolean), shown = 0;
      people.forEach(function (p) {
        var ok = terms.every(function (t) { return p.getAttribute("data-hay").indexOf(t) !== -1; });
        p.hidden = !ok; if (ok) shown++;
      });
      $$(".people").forEach(function (ul) {
        var any = $$(".person", ul).some(function (p) { return !p.hidden; });
        ul.hidden = !any;
        var h = ul.previousElementSibling;
        if (h && h.classList.contains("board-sub")) h.hidden = !any;
      });
      $$(".board-group").forEach(function (g) { g.hidden = !$$(".person", g).some(function (p) { return !p.hidden; }); });
      bempty.hidden = shown > 0;
      bcount.textContent = terms.length ? shown + " of " + people.length + " editors" : "";
    };
    bq.addEventListener("input", brun);
  }
  // ---- polish: header shadow, reading progress, scroll reveal, new since last visit ----
  var sh = $(".site-head");
  var bar = null;
  if ($(".art-body") || $(".prose")) { bar = document.createElement("div"); bar.className = "read-progress"; bar.setAttribute("aria-hidden", "true"); document.body.appendChild(bar); }
  var onScroll = function () {
    if (sh) sh.classList.toggle("scrolled", window.scrollY > 8);
    if (bar) { var h = document.documentElement.scrollHeight - window.innerHeight; bar.style.transform = "scaleX(" + (h > 0 ? Math.min(1, window.scrollY / h) : 0) + ")"; }
  };
  window.addEventListener("scroll", onScroll, { passive: true }); onScroll();

  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!reduce && "IntersectionObserver" in window) {
    var rvs = $$(".section-head, .feature-card, .mini-card, .why, .scope-grid > *, .lead-grid > *, .news, .person, .arch-year h2, .stats-grid > div");
    document.documentElement.classList.add("js-reveal");
    var rio = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("in"); rio.unobserve(e.target); } });
    }, { rootMargin: "0px 0px -8% 0px" });
    rvs.forEach(function (el, i) {
      var r = el.getBoundingClientRect();
      if (r.top < window.innerHeight) return;            // already on screen: never hide it
      el.classList.add("rv"); el.style.transitionDelay = (i % 3) * 70 + "ms"; rio.observe(el);
    });
  }

  try {
    var since = sessionStorage.getItem("ma-since");
    if (since === null) {
      since = localStorage.getItem("ma-last-visit") || "";
      sessionStorage.setItem("ma-since", since);
      localStorage.setItem("ma-last-visit", new Date().toISOString().slice(0, 10));
    }
    if (since) {
      var fresh = $$("[data-pub]").filter(function (el) { var d = el.getAttribute("data-pub"); return d && d > since; });
      fresh.forEach(function (el) {
        var pill = document.createElement("span"); pill.className = "since-pill"; pill.textContent = "New since your last visit";
        var h3 = $("h3", el);
        if (h3) h3.parentNode.insertBefore(pill, h3);
      });
      var lh = $(".latest-grid");
      var n = $$(".arch-item").length ? 0 : fresh.length;
      if (lh && n) { var p = document.createElement("p"); p.className = "since-note"; p.innerHTML = "Welcome back: <b>" + n + " new article" + (n > 1 ? "s" : "") + "</b> since your last visit."; lh.parentNode.insertBefore(p, lh); }
    }
  } catch (e) {}
})();

/* Footer visitor number: counted (once a day per visitor, no cookies) and returned by www.mycoasia.in */
(function () {
  var box = document.querySelector(".site-foot .visitors");
  if (!box || !window.fetch || location.hostname.indexOf("mycoasia.org") < 0) return;
  fetch("https://www.mycoasia.in/api/visits", { credentials: "omit", cache: "no-store" })
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (d) {
      if (d && d.visitors) { box.querySelector("b").textContent = d.visitors.toLocaleString("en-GB"); box.hidden = false; }
    }).catch(function () {});
})();
