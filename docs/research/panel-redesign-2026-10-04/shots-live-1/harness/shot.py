# Live review 1 of the redesigned panel: Зараз (/) and Потребує мене (/inbox), on LXC 109, real data.
# Every write (non-GET /api/*) is ABORTED by a route, so no answer or decision can reach the rig even by accident.
import json, os, re, sys, time
from playwright.sync_api import sync_playwright
from PIL import Image

BASE = "http://localhost:8099"
OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/live1/out"
os.makedirs(OUT, exist_ok=True)
MEASURE = re.search(r'MEASURE = r"""(.*?)"""', open("/tmp/live1/v3shot.py", encoding="utf-8").read(), re.S).group(1)
SIZES = {"desk": (1440, 900, 1), "p390": (390, 844, 2), "p360": (360, 780, 2)}
PAGES = {"now": "/?plain=1", "inbox": "/inbox?plain=1"}
OPEN_ALL = "() => { document.querySelectorAll('details').forEach(d => d.open = true); }"
# secrets: key fragments, long mixed-case tokens, telegram chat ids. Replaced in text nodes and attributes before any shot.
MASK = r"""
() => { let n = 0;
  const res = [/sk-[A-Za-z0-9._\-]{2,}/g, /-100\d{6,}/g, /\b(?=[A-Za-z0-9_\-]*[A-Z])(?=[A-Za-z0-9_\-]*[a-z])(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{28,}\b/g, /\bbot\d{6,}:[A-Za-z0-9_\-]+/g];
  const fix = s => { for (const r of res) s = s.replace(r, () => { n++; return "•••"; }); return s; };
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let t; (t = w.nextNode()); ) { const v = fix(t.nodeValue); if (v !== t.nodeValue) t.nodeValue = v; }
  document.querySelectorAll('input,textarea').forEach(e => { if (e.value) e.value = fix(e.value); });
  const m = document.querySelector('meta[name=panel-token]'); if (m) m.remove();
  return n; }
"""
posted = []

def guard(route, req):
    if req.method != "GET":
        posted.append(req.method + " " + req.url.replace(BASE, ""))
        return route.abort()
    return route.continue_()

def shot(pg, name, full=False):
    pg.evaluate(MASK)
    f = os.path.join(OUT, name + ".png"); pg.screenshot(path=f, full_page=full)
    im = Image.open(f).convert("RGB")
    if full and im.width > 800: im = im.resize((im.width // 2, im.height // 2), Image.LANCZOS)
    if im.height > 7000: im = im.crop((0, 0, im.width, 7000))
    im.quantize(colors=256).save(f, optimize=True)

def ctx(br, sz, scheme, pin=True):
    w, h, d = SIZES[sz]; mob = d > 1
    c = br.new_context(viewport={"width": w, "height": h}, device_scale_factor=d, is_mobile=mob, has_touch=mob, color_scheme=scheme)
    if pin: c.add_init_script("try{localStorage.setItem('dash.theme','system')}catch(e){}")
    c.route("**/api/**", guard)
    return c

def tap(pg, sel, R, key):
    loc = pg.locator(sel).first
    try:
        loc.tap(timeout=4000); return True
    except Exception as e:
        R[key + "_tap_error"] = pg.evaluate("""(s) => { const e = document.querySelector(s); const b = e.getBoundingClientRect(); const x = b.left + b.width/2, y = b.top + b.height/2;
            const top = document.elementFromPoint(x, y); const t = document.getElementById('tabbar');
            return {at: [Math.round(x), Math.round(y)], top: top ? top.tagName + '.' + top.className + ' «' + (top.innerText||'').slice(0,30) + '»' : null,
                    bar: t ? {pos: getComputedStyle(t).position, z: getComputedStyle(t).zIndex, top: Math.round(t.getBoundingClientRect().top)} : null}; }""", sel)
        return False

def settle(pg):
    pg.wait_for_load_state("networkidle"); pg.wait_for_timeout(1200)

res = {"measure": {}, "inter": {}}
with sync_playwright() as pw:
    br = pw.chromium.launch()
    # 0. a fresh browser, system light: which theme does the panel pick?
    c = ctx(br, "p390", "light", pin=False); pg = c.new_page(); pg.goto(BASE + PAGES["now"]); settle(pg)
    res["inter"]["fresh_light_system_theme"] = pg.evaluate("document.documentElement.dataset.theme + ' pref=' + document.documentElement.dataset.themePref")
    shot(pg, "now_p390_fresh-browser_system-light"); c.close()
    # 1. the matrix, measured as loaded and with every fold open
    for scheme in ("light", "dark"):
        for sz, (w, h, d) in SIZES.items():
            c = ctx(br, sz, scheme); pg = c.new_page()
            for p, path in PAGES.items():
                pg.goto(BASE + path); settle(pg)
                m = pg.evaluate(MEASURE); sw = [pg.evaluate("document.documentElement.scrollWidth")]
                pg.evaluate(OPEN_ALL); pg.wait_for_timeout(200)
                m2 = pg.evaluate(MEASURE); sw.append(pg.evaluate("document.documentElement.scrollWidth"))
                wide = pg.evaluate("""() => [...document.querySelectorAll('body *')].filter(e => { const r = e.getBoundingClientRect(); return r.width && r.right > %d + 1; })
                    .slice(0, 6).map(e => e.tagName + '.' + String(e.className).slice(0, 24) + ' r=' + Math.round(e.getBoundingClientRect().right) + ' «' + (e.textContent||'').trim().slice(0, 30) + '»')""" % w)
                res["measure"]["%s|%s|%s" % (p, sz, scheme)] = {"over": max(sw) - w, "wide": wide, "low": list(dict.fromkeys(m["low"] + m2["low"]))[:12],
                    "small": list(dict.fromkeys(m["small"] + m2["small"]))[:8], "lt44": m2["taps"]["lt44"] if d > 1 else 0,
                    "taps": m2["taps"]["list"][:14] if d > 1 else [], "pageH": m["pageH"]}
                pg.goto(BASE + path); settle(pg)
                shot(pg, "%s_%s_%s" % (p, sz, scheme))
                if sz != "desk" or True: shot(pg, "%s_%s_%s_full" % (p, sz, scheme), full=True)
            c.close()
    # 2. phone, dark, one hand: the inbox question with undo, the filters, the fold, the bar's «ще»
    for sz in ("p390", "p360"):
        R = {}
        c = ctx(br, sz, "dark"); pg = c.new_page(); pg.goto(BASE + PAGES["inbox"]); settle(pg)
        R["badges_before"] = pg.evaluate("[...document.querySelectorAll('[data-badge=inbox]')].map(b => b.hidden ? '-' : b.textContent)")
        R["sub_before"] = pg.inner_text("#sub")
        opts = pg.locator(".kind-ask [data-opt]")
        R["ask_options"] = opts.count()
        R["ask_disabled"] = pg.evaluate("[...document.querySelectorAll('.kind-ask [data-opt]')].map(b => b.disabled)")
        if opts.count() and not all(R["ask_disabled"]):
            opts.first.scroll_into_view_if_needed(); R["opt_tap_ok"] = tap(pg, ".kind-ask [data-opt]", R, "opt"); pg.wait_for_timeout(1500)
            R["after_tap"] = pg.evaluate("""() => ({pressed: [...document.querySelectorAll('.kind-ask [data-opt]')].map(b => b.getAttribute('aria-pressed')),
                line: (document.querySelector('.kind-ask [data-sent]')||{}).innerText, badges: [...document.querySelectorAll('[data-badge=inbox]')].map(b => b.hidden ? '-' : b.textContent),
                undo_box: (() => { const u = document.querySelector('[data-undo]'); if (!u) return null; const r = u.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height), Math.round(r.top)]; })()})""")
            shot(pg, "inbox_%s_dark_answer_held" % sz)
            if not tap(pg, "[data-undo]", R, "undo"):
                pg.evaluate("document.querySelector('[data-undo]').click()")   # undo by any means: never let it go out
            pg.wait_for_timeout(600)
            R["after_undo"] = pg.evaluate("""() => ({pressed: [...document.querySelectorAll('.kind-ask [data-opt]')].map(b => b.getAttribute('aria-pressed')),
                disabled: [...document.querySelectorAll('.kind-ask [data-opt]')].map(b => b.disabled), line: (document.querySelector('.kind-ask [data-sent]')||{}).innerText,
                toast: (document.getElementById('toast')||{}).innerText, badges: [...document.querySelectorAll('[data-badge=inbox]')].map(b => b.hidden ? '-' : b.textContent)})""")
            shot(pg, "inbox_%s_dark_after_undo" % sz)
            pg.wait_for_timeout(11000)  # past the window: nothing may have been posted
            R["posted_after_window"] = list(posted)
        # disabled buttons and whether their reason is visible without hover
        R["disabled_buttons"] = pg.evaluate("[...document.querySelectorAll('.pcard button[disabled]')].slice(0,12).map(b => b.textContent.trim() + ' — title: ' + (b.title||'∅'))")
        R["card_kinds"] = pg.evaluate("[...document.querySelectorAll('.pcard')].map(e => e.className.replace('pcard ',''))")
        # filters
        chips = pg.locator("#filters [data-f]"); R["chips"] = [chips.nth(i).inner_text().replace("\n", " ") for i in range(chips.count())]
        if chips.count() > 1:
            tap(pg, "#filters [data-f]:nth-child(2)", R, "chip"); pg.wait_for_timeout(400); shot(pg, "inbox_%s_dark_filter_%s" % (sz, chips.nth(1).get_attribute("data-f")))
            R["after_filter_cards"] = pg.evaluate("document.querySelectorAll('.pcard').length")
            tap(pg, "#filters [data-f]:nth-child(1)", R, "chip0"); pg.wait_for_timeout(300)
        # info fold
        if pg.locator("#info:not([hidden]) > summary").count():
            pg.locator("#info > summary").scroll_into_view_if_needed(); tap(pg, "#info > summary", R, "info"); pg.wait_for_timeout(300); shot(pg, "inbox_%s_dark_info_open" % sz)
        # a destructive action: open its confirm, then cancel
        cl = pg.locator(".pcard button[data-a=close]:not([disabled])")
        if cl.count():
            cl.first.scroll_into_view_if_needed(); tap(pg, ".pcard button[data-a=close]:not([disabled])", R, "close"); pg.wait_for_timeout(400)
            R["confirm_dialog"] = pg.evaluate("(() => { const d = document.querySelector('dialog.ask'); return d ? d.innerText.replace(/\\s+/g,' ') : null; })()")
            shot(pg, "inbox_%s_dark_close_confirm" % sz)
            if pg.locator("dialog.ask button[value=no]").count(): tap(pg, "dialog.ask button[value=no]", R, "cancel") or pg.evaluate("document.querySelector('dialog.ask').close('no')"); pg.wait_for_timeout(300)
        # the bar
        R["tabbar"] = pg.evaluate("""() => { const t = document.getElementById('tabbar'); if (!t) return null; const r = t.getBoundingClientRect();
            return {pos: getComputedStyle(t).position, bottom: Math.round(r.bottom), h: Math.round(r.height), items: [...t.querySelectorAll(':scope > a, :scope > details > summary')].map(a => { const b = a.getBoundingClientRect(); return a.innerText.replace(/\\s+/g,' ') + ' ' + Math.round(b.width) + 'x' + Math.round(b.height); }),
            topnav_visible: getComputedStyle(document.getElementById('topbar')).display !== 'none'}; }""")
        tap(pg, "#tabbar details > summary", R, "more"); pg.wait_for_timeout(300)
        R["more_sheet"] = pg.evaluate("[...document.querySelectorAll('#tabbar .sheet a, #tabbar .sheet button')].map(a => { const b = a.getBoundingClientRect(); return a.innerText + ' ' + Math.round(b.width) + 'x' + Math.round(b.height) + (b.bottom > innerHeight || b.top < 0 ? ' OFFSCREEN' : ''); })")
        shot(pg, "inbox_%s_dark_more_open" % sz)
        # does the last card clear the fixed bar at the bottom of the page?
        pg.evaluate("scrollTo(0, document.documentElement.scrollHeight)"); pg.wait_for_timeout(300)
        R["last_control_under_bar"] = pg.evaluate("""() => { const t = document.getElementById('tabbar').getBoundingClientRect(); const all = [...document.querySelectorAll('main button, main a, main input')].filter(e => e.getBoundingClientRect().height);
            const l = all[all.length - 1]; if (!l) return null; const r = l.getBoundingClientRect(); return {last: l.innerText || l.placeholder, bottom: Math.round(r.bottom), bar_top: Math.round(t.top), hidden: r.bottom > t.top}; }""")
        shot(pg, "inbox_%s_dark_bottom" % sz)
        c.close()
        # Now: rooms, the «show all» toggle, «чому саме так», room link targets
        c = ctx(br, sz, "dark"); pg = c.new_page(); pg.goto(BASE + PAGES["now"]); settle(pg)
        N = {}
        N["weather"] = pg.inner_text("#weather"); N["why"] = pg.inner_text("#why"); N["health"] = pg.inner_text("#health").replace("\n", " | ")
        N["rooms_shown"] = pg.locator("#rooms .room").count(); N["rooms_head"] = pg.inner_text("#h-rooms")
        N["room_links"] = pg.evaluate("[...document.querySelectorAll('#rooms .room .ttl a')].slice(0,3).map(a => a.getAttribute('href').slice(0,20))")
        N["rings"] = pg.evaluate("[...document.querySelectorAll('#rooms .ring')].map(r => r.dataset.l + ' ' + r.style.getPropertyValue('--p'))")
        sa = pg.locator("#showall")
        if sa.count():
            N["showall_label"] = sa.inner_text(); sa.scroll_into_view_if_needed()
            if not tap(pg, "#showall", N, "showall"): pg.evaluate("document.getElementById('showall').click()")
            pg.wait_for_timeout(400)
            N["rooms_after_showall"] = pg.locator("#rooms .room").count(); N["showall_after"] = pg.locator("#showall").inner_text()
            shot(pg, "now_%s_dark_showall" % sz, full=True)
            pg.evaluate("document.getElementById('showall').click()"); pg.wait_for_timeout(300)
        wb = pg.locator("#why a.btn")
        if wb.count():
            pg.evaluate("scrollTo(0,0)"); tap(pg, "#why a.btn", N, "why"); pg.wait_for_timeout(500)
            N["why_jump_queue_top"] = pg.evaluate("Math.round(document.getElementById('queue').getBoundingClientRect().top)")
            shot(pg, "now_%s_dark_why_jump" % sz)
        shot(pg, "now_%s_dark_bar_over_content" % sz); N["more_ok"] = tap(pg, "#tabbar details > summary", N, "more"); pg.wait_for_timeout(300); shot(pg, "now_%s_dark_more_open" % sz)
        pg.evaluate("scrollTo(0,0)"); pg.wait_for_timeout(200); N["more_top_ok"] = tap(pg, "#tabbar details > summary", N, "more_top"); pg.wait_for_timeout(300); shot(pg, "now_%s_dark_more_open_top" % sz)
        for y in (0, 600, 1200, 1800, 2400, 3000):
            pg.evaluate("scrollTo(0,%d)" % y); pg.wait_for_timeout(120)
            N.setdefault("bar_hit_by_scroll", []).append(pg.evaluate("""() => { const s = document.querySelector('#tabbar > a'); const b = s.getBoundingClientRect(); const top = document.elementFromPoint(b.left + b.width/2, b.top + b.height/2);
                return scrollY + ':' + (s.contains(top) ? 'bar' : (top ? top.tagName + '.' + top.className : 'none')); }"""))
        N["plan"] = pg.inner_text("#plan")[:900]; N["queue"] = pg.inner_text("#queue")[:1400]; N["quotas"] = pg.inner_text("#quotas")[:1600]
        N["roomtexts"] = pg.evaluate("[...document.querySelectorAll('#rooms .room')].map(r => r.innerText.replace(/\\s+/g,' ').slice(0,260))")
        N["err"] = pg.evaluate("document.getElementById('err').hidden ? null : document.getElementById('err').innerText")
        res["inter"]["inbox_" + sz] = R; res["inter"]["now_" + sz] = N
        c.close()
    # 3. desk: inbox card texts, now page texts (for the data check)
    c = ctx(br, "desk", "light"); pg = c.new_page(); pg.goto(BASE + PAGES["inbox"]); settle(pg)
    res["inter"]["inbox_cards"] = pg.evaluate("[...document.querySelectorAll('.pcard')].map(e => e.innerText.replace(/\\s+/g,' ').slice(0,420))")
    c.close()
    br.close()
res["posted"] = posted
txt = json.dumps(res, ensure_ascii=False, indent=1)
txt = re.sub(r"sk-[A-Za-z0-9._\-]{2,}", "•••", txt)
open(os.path.join(OUT, "live1.json"), "w", encoding="utf-8").write(txt)
for k, r in res["measure"].items():
    print(("FAIL " if (r["over"] > 0 or r["low"] or r["small"] or r["lt44"]) else "pass ") + k, "over=%d low=%d small=%d lt44=%d H=%d" % (r["over"], len(r["low"]), len(r["small"]), r["lt44"], r["pageH"]))
print("posted:", posted)
