// Shared mock behaviour. Minimal on purpose: the pages are static HTML; this only makes the controls answer.
//  - theme: follows the system until the owner picks one; the first tap pins the theme the screen already shows
//    (so a dark room never flashes light), the second flips it, the third returns to the system.
//  - [data-api] buttons name the API they would call (a toast), except answers, which show the after-answer state.
//  - answers (ask / confirm): sent -> undo for 10 s -> the card leaves, the badge drops, Telegram is edited.
//  - the Review section: a toggle button (not a <summary>, so the decision buttons beside it are not nested inside
//    a clickable header), open on a desk, closed on a phone; a finding link opens it and lands on its line.
(function(){
  var KEY = "mock.theme", root = document.documentElement;
  var sysDark = window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches;
  function apply(v){
    if(v === "light" || v === "dark") root.setAttribute("data-theme", v); else root.removeAttribute("data-theme");
    var label = v === "light" ? "світла" : v === "dark" ? "темна" : "як у системі";
    document.querySelectorAll("[data-theme-toggle]").forEach(function(b){
      b.setAttribute("aria-label", "тема: " + label); b.title = "тема: " + label;
      var s = b.querySelector("[data-theme-label]"); if(s) s.textContent = label;
    });
  }
  var saved = null; try { saved = localStorage.getItem(KEY); } catch(e){}
  apply(saved);

  function toast(msg){
    var t = document.getElementById("mock-toast");
    if(!t){ t = document.createElement("div"); t.id = "mock-toast"; t.setAttribute("role","status"); document.body.appendChild(t); }
    t.textContent = msg; t.className = "show"; clearTimeout(t._h); t._h = setTimeout(function(){ t.className = ""; }, 2600);
  }
  function badges(delta){
    document.querySelectorAll("[data-badge=inbox]").forEach(function(b){
      var n = parseInt(b.textContent, 10); if(!isNaN(n)) b.textContent = String(n + delta);
    });
  }
  function answer(btn){
    var card = btn.closest("article, .card, .item") || btn.parentElement;
    if(!card || card.classList.contains("answered")) return;
    var label = btn.getAttribute("data-answer");
    if(!label){ var cl = btn.cloneNode(true); cl.querySelectorAll(".k, .def, em, small").forEach(function(x){ x.remove(); }); label = cl.textContent; }
    label = label.replace(/\s+/g, " ").trim();
    card.querySelectorAll("[data-api]").forEach(function(b){ b.setAttribute("aria-pressed", b === btn ? "true" : "false"); });
    var left = 10, note = document.createElement("div");
    note.className = "answered-note"; note.setAttribute("role", "status");
    function draw(){ note.innerHTML = "<b>Надіслано:</b> «" + label + "». <button type='button' class='undo'>скасувати (" + left + " с)</button>"
      + "<span class='tg'>Telegram: повідомлення відредаговано — «відповіли в панелі», кнопки прибрано.</span>"; }
    draw(); card.classList.add("answered"); card.appendChild(note); badges(-1);
    var timer = setInterval(function(){
      left -= 1;
      if(left <= 0){ clearInterval(timer); card.classList.add("gone"); setTimeout(function(){ card.style.display = "none"; }, 400); return; }
      draw();
    }, 1000);
    note.addEventListener("click", function(ev){
      if(!ev.target.classList.contains("undo")) return;
      clearInterval(timer); note.remove(); card.classList.remove("answered");
      card.querySelectorAll("[aria-pressed]").forEach(function(b){ b.removeAttribute("aria-pressed"); });
      badges(+1); toast("скасовано: відповідь не надіслана, Telegram не змінено");
    });
  }

  // Every mock page says so at the top: the buttons here answer «макет: ...» and change nothing, the live panel is elsewhere.
  var LIVE = "http://192.168.1.232:8099/";
  function banner(){
    if(document.getElementById("mock-banner")) return;
    var b = document.createElement("div");
    b.id = "mock-banner"; b.setAttribute("role", "note");
    b.style.cssText = "background:#ffb23e;color:#1b1100;padding:10px 14px;font:600 14px/1.4 system-ui,sans-serif;text-align:center;min-height:44px;box-sizing:border-box";
    b.innerHTML = "макет, не панель: кнопки тут нічого не роблять. Жива панель: <a href='" + LIVE + "' style='color:#1b1100'>" + LIVE + "</a>";
    document.body.insertBefore(b, document.body.firstChild);
  }

  document.addEventListener("DOMContentLoaded", function(){
    apply(saved);
    banner();
    document.querySelectorAll("[data-theme-toggle]").forEach(function(b){
      b.addEventListener("click", function(){
        var now = root.getAttribute("data-theme"), shown = now || (sysDark ? "dark" : "light");
        var next = now === null ? shown : (now === (sysDark ? "dark" : "light") ? (sysDark ? "light" : "dark") : null);
        try { next ? localStorage.setItem(KEY, next) : localStorage.removeItem(KEY); } catch(e){}
        saved = next; apply(next);
      });
    });
    document.querySelectorAll("[data-api]").forEach(function(b){
      b.addEventListener("click", function(ev){
        ev.preventDefault();
        if(b.disabled || b.getAttribute("aria-disabled") === "true") return;   // a disabled action never posts
        var api = b.getAttribute("data-api") || "";
        if(/\/api\/ask|\/api\/confirm/.test(api)) { answer(b); return; }
        toast("макет: " + api);
      });
    });
    // "ще N" folds are <details>; this only keeps their count line in sync with the state for screen readers
    document.querySelectorAll("details.fold").forEach(function(d){
      d.addEventListener("toggle", function(){ var s = d.querySelector("summary"); if(s) s.setAttribute("aria-expanded", d.open); });
    });
    // folds that are open on a desk and closed on a phone
    if(matchMedia("(max-width:760px)").matches) document.querySelectorAll("details[data-phone-closed]").forEach(function(d){ d.open = false; });
    // the Review section
    var rv = document.getElementById("review");
    if(rv){
      var tg = rv.querySelector(".rv-toggle"), phone = matchMedia("(max-width:760px)").matches;
      function set(open){ rv.classList.toggle("closed", !open); if(tg) tg.setAttribute("aria-expanded", open); }
      set(!phone);
      if(tg) tg.addEventListener("click", function(){ set(rv.classList.contains("closed")); });
      document.querySelectorAll("a[href^='#L-']").forEach(function(a){
        a.addEventListener("click", function(ev){
          ev.preventDefault(); set(true);
          var id = a.getAttribute("href").slice(1), row = document.getElementById(id);
          if(!row) return;
          var file = row.closest("[data-file]");
          document.querySelectorAll(".rv-files a[data-for]").forEach(function(f){ f.setAttribute("aria-current", f.getAttribute("data-for") === (file && file.getAttribute("data-file")) ? "true" : "false"); });
          document.querySelectorAll(".rv-code tr.hit").forEach(function(r){ r.classList.remove("hit"); });
          row.classList.add("hit"); row.scrollIntoView({block: "center"});
          history.replaceState(null, "", "#" + id);
        });
      });
      var wrap = rv.querySelector(".rv-wrap");
      if(wrap) wrap.addEventListener("click", function(){
        var on = wrap.getAttribute("aria-pressed") !== "true";
        wrap.setAttribute("aria-pressed", on); rv.classList.toggle("wrap-lines", on);
      });
    }
  });
})();
