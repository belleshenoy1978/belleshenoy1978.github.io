/* Help chat (user, 11 Dec 2026: "add the help chat to mycoasia.org"). The answers come from the free help desk of
   the submission system, www.mycoasia.in/api/help (keyword matching, no AI): the same answers as the chat there.
   Nothing is stored in the browser; no cookies are sent. */
(function () {
  var API = "https://www.mycoasia.in/api/help", EMAIL = "contact@mycoasia.org";
  var role = "author", lastQ = "";
  var dock = document.createElement("div");
  dock.className = "help-dock";
  dock.innerHTML = '<button type="button" class="help-open" aria-controls="help-box" aria-expanded="false">' +
    '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M4 4h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-5 4v-4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z"/></svg>' +
    '<span>Help &amp; contact</span></button>';
  var box = document.createElement("section");
  box.id = "help-box"; box.className = "help-box"; box.hidden = true; box.setAttribute("aria-label", "Help chat");
  box.innerHTML =
    '<div class="help-head"><b>Questions? Ask here</b><button type="button" class="help-x" aria-label="Close help">&times;</button></div>' +
    '<div class="help-roles" role="group" aria-label="I am"><span>I am:</span>' +
    '<button type="button" data-role="author" class="on">an author</button>' +
    '<button type="button" data-role="reviewer">a reviewer</button>' +
    '<button type="button" data-role="editor">an editor</button></div>' +
    '<div class="help-log" aria-live="polite"><div class="help-msg bot">Hello! I can answer common questions about ' +
    'submitting, reviewing and editing for MycoAsia. Type a question or choose one below.</div></div>' +
    '<div class="help-chips"></div>' +
    '<form class="help-form" autocomplete="off"><input type="text" name="q" maxlength="500" placeholder="Type your question…" ' +
    'aria-label="Your question" required><button>Ask</button></form>' +
    '<div class="help-foot">A person can help: <a href="mailto:' + EMAIL + '?subject=MycoAsia%20question">Ask the Editorial Office</a> · ' +
    '<a href="mailto:' + EMAIL + '">' + EMAIL + '</a></div>';
  document.body.appendChild(dock);
  document.body.appendChild(box);
  var openBtn = dock.querySelector(".help-open"), log = box.querySelector(".help-log"),
      chips = box.querySelector(".help-chips"), form = box.querySelector(".help-form"), loaded = {};

  function get(params) {
    return fetch(API + "?" + new URLSearchParams(params), { credentials: "omit", cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); });
  }
  function add(cls, text) {
    var d = document.createElement("div");
    d.className = "help-msg " + cls;
    d.textContent = text;
    log.appendChild(d); log.scrollTop = log.scrollHeight;
    return d;
  }
  function setChips(list) {
    chips.textContent = "";
    (list || []).forEach(function (it) {
      var b = document.createElement("button");
      b.type = "button"; b.textContent = it.q;
      b.onclick = function () { ask(it.q, it.id); };
      chips.appendChild(b);
    });
  }
  function starters() {
    if (loaded[role]) { setChips(loaded[role]); return; }
    var want = role;
    get({ role: role }).then(function (d) { loaded[want] = d.starters; if (want === role) setChips(d.starters); })
      .catch(function () {});
  }
  function ask(text, fid) {
    lastQ = text;
    add("me", text);
    var wait = add("bot", "…");
    get({ q: fid ? "" : text, fid: fid || "", role: role }).then(function (d) {
      if (d.matched) {
        // the answer is the journal's own help text (HTML from www.mycoasia.in), not anything typed by a visitor
        wait.innerHTML = (fid ? "" : '<p class="help-q"></p>') + d.answer;
        if (!fid) wait.querySelector(".help-q").textContent = d.q;
      } else {
        wait.textContent = "Sorry, I don't have an answer for that yet. " + (d.related.length ? "Is it one of these? Otherwise, " : "");
        var a = document.createElement("a");
        a.href = "mailto:" + EMAIL + "?subject=MycoAsia%20question&body=" + encodeURIComponent(lastQ);
        a.textContent = "send your question to the Editorial Office";
        wait.appendChild(a);
        wait.appendChild(document.createTextNode("."));
      }
      setChips(d.related);
      log.scrollTop = log.scrollHeight;
    }).catch(function () {
      wait.textContent = "The help desk cannot be reached just now. Please email " + EMAIL + ".";
    });
  }
  function open(on) {
    box.hidden = !on;
    openBtn.setAttribute("aria-expanded", on);
    if (on) { form.elements.q.focus(); if (!chips.children.length) starters(); }
  }
  openBtn.onclick = function () { open(box.hidden); };
  box.querySelector(".help-x").onclick = function () { open(false); openBtn.focus(); };
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !box.hidden) open(false); });
  box.querySelectorAll(".help-roles button").forEach(function (b) {
    b.onclick = function () {
      role = b.getAttribute("data-role");
      box.querySelectorAll(".help-roles button").forEach(function (o) { o.classList.toggle("on", o === b); });
      starters();
    };
  });
  form.onsubmit = function (e) {
    e.preventDefault();
    var t = form.elements.q.value.trim();
    if (!t) return;
    form.elements.q.value = "";
    ask(t);
  };
})();
