# Second visual review of the panel redesign: render, interact, measure. Runs on LXC 109 only.
import json, os, sys
from playwright.sync_api import sync_playwright
from PIL import Image

ROOT = "/tmp/mock2/docs/research/panel-redesign-2026-10-04"
OUT = "/tmp/mock2/out"
os.makedirs(OUT, exist_ok=True)
SIZES = {"desk": (1440, 900, 1), "p390": (390, 844, 2), "p360": (360, 780, 2)}
PAGES = ("now", "inbox", "projects", "task")

MEASURE = r"""
() => {
  const W = innerWidth, H = innerHeight;
  const parse = c => { const m = c.match(/rgba?\(([^)]+)\)/); if(!m) return null; const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(Number); return [p[0],p[1],p[2], p.length>3?p[3]:1]; };
  const lum = c => { const f = v => { v/=255; return v<=0.03928? v/12.92 : Math.pow((v+0.055)/1.055,2.4); }; return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2]); };
  const ratio = (a,b) => { const x=lum(a), y=lum(b); return (Math.max(x,y)+0.05)/(Math.min(x,y)+0.05); };
  const bgOf = el => { let layers=[]; for(let e=el; e; e=e.parentElement){ const s=getComputedStyle(e); const c=parse(s.backgroundColor); if(c && c[3]>0){ layers.push(c); if(c[3]>=1) break; } }
    let base=[255,255,255]; const hb = parse(getComputedStyle(document.documentElement).backgroundColor); if(hb && hb[3]>=1) base = hb.slice(0,3);
    if(layers.length && layers[layers.length-1][3]>=1) base=layers.pop().slice(0,3);
    for(let i=layers.length-1;i>=0;i--){ const l=layers[i]; base=[0,1,2].map(k=>l[k]*l[3]+base[k]*(1-l[3])); } return base; };
  const vis = el => { const r = el.getBoundingClientRect(); if(!r.width||!r.height) return false; const s=getComputedStyle(el); if(s.visibility==="hidden"||s.display==="none") return false; return true; };
  const out = {overflow: document.documentElement.scrollWidth - W, pageH: document.documentElement.scrollHeight, low: [], small: [], taps: {total:0, lt44:0, lt32:0, lt24:0, list:[]}};
  const seen = new Set();
  for (const el of document.querySelectorAll("body *")) {
    if (["SCRIPT","STYLE"].includes(el.tagName) || !vis(el)) continue;
    const s = getComputedStyle(el);
    const own = [...el.childNodes].some(n => n.nodeType===3 && n.textContent.trim());
    if (own && !el.closest("#mock-toast")) {
      const fs = parseFloat(s.fontSize), bold = parseInt(s.fontWeight)>=700;
      const fg = parse(s.color); if(fg){ const bg = bgOf(el); let a=fg[3]; for(let e=el;e;e=e.parentElement) a*=parseFloat(getComputedStyle(e).opacity||1);
        const fgE=[0,1,2].map(k=>fg[k]*a+bg[k]*(1-a)); const cr=ratio(fgE,bg), need=(fs>=24||(bold&&fs>=18.66))?3:4.5;
        const txt=[...el.childNodes].filter(n=>n.nodeType===3).map(n=>n.textContent.trim()).join(" ").slice(0,40);
        if(cr<need){ const k=txt+"|"+cr.toFixed(2); if(!seen.has(k)){ seen.add(k); out.low.push(cr.toFixed(2)+" "+fs+"px «"+txt+"» "+el.tagName+"."+String(el.className).slice(0,30)); } }
        if(fs<11) out.small.push(fs+"px «"+txt+"»"); }
    }
  }
  const ia = document.querySelectorAll("a[href], button, summary, input, textarea, select, .capped, [data-theme-toggle]");
  for (const el of ia) {
    if (!vis(el)) continue;
    const r = el.getBoundingClientRect(); out.taps.total++;
    const m = Math.min(r.width, r.height);
    if (m < 44) { out.taps.lt44++; if (m < 32) out.taps.lt32++; if (m < 24) out.taps.lt24++;
      out.taps.list.push(Math.round(r.width)+"x"+Math.round(r.height)+" "+el.tagName+"."+String(el.className).slice(0,20)+" «"+(el.textContent||el.placeholder||"").trim().replace(/\s+/g," ").slice(0,28)+"»"); }
  }
  out.small = [...new Set(out.small)].slice(0,10);
  // row heights
  const rh = sel => [...document.querySelectorAll(sel)].filter(vis).map(e=>Math.round(e.getBoundingClientRect().height));
  out.rows = {trow: rh(".trow"), row: rh(".row"), mini: rh(".mini"), tr: rh("tbody tr")};
  const hdr = document.querySelector("header"); if (hdr) out.headerH = Math.round(hdr.getBoundingClientRect().height);
  return out;
}
"""

def save(pg, name, full=False, maxh=7000):
    f = os.path.join(OUT, name + ".png")
    pg.screenshot(path=f, full_page=full)
    im = Image.open(f).convert("RGB")
    if full and im.width > 800:   # keep full pages reasonable: halve phone captures
        im = im.resize((im.width // 2, im.height // 2), Image.LANCZOS)
    if im.height > maxh: im = im.crop((0, 0, im.width, maxh))
    im.quantize(colors=256).save(f, optimize=True)
    return name

report = {"measure": {}, "interact": {}}
def url(p): return "file://" + os.path.join(ROOT, p)

with sync_playwright() as pw:
    br = pw.chromium.launch()
    def ctx_for(sz, scheme):
        w, h, d = SIZES[sz]
        return br.new_context(viewport={"width": w, "height": h}, device_scale_factor=d, color_scheme=scheme,
                              is_mobile=d > 1, has_touch=d > 1)
    # 1. plain renders + measurement: D everything, A/B/C phone dark + desk light (+ measure all)
    for scheme in ("light", "dark"):
        for sz in SIZES:
            c = ctx_for(sz, scheme); pg = c.new_page()
            for v in "abcd":
                for p in PAGES:
                    pg.goto(url("variant-%s/%s.html" % (v, p))); pg.wait_for_timeout(200)
                    key = "%s/%s|%s|%s" % (v, p, sz, scheme)
                    report["measure"][key] = pg.evaluate(MEASURE)
                    n = "%s_%s_%s_%s" % (v, p, sz, scheme)
                    if v == "d":
                        save(pg, n)
                        if sz != "desk" or scheme == "light": save(pg, n + "_full", full=True)
                    elif (sz == "p390" and scheme == "dark") or (sz == "desk" and scheme == "light"):
                        save(pg, n)
                        if sz == "p390": save(pg, n + "_full", full=True)
            c.close()

    R = report["interact"]
    # 2. task page, phone dark: open Review by tapping, jump to the finding, try the dead link and the disabled merge
    for sz in ("p390", "p360"):
        c = ctx_for(sz, "dark"); pg = c.new_page(); pg.goto(url("variant-d/task.html")); pg.wait_for_timeout(200)
        r = {"open_before": pg.evaluate("document.getElementById('review').open")}
        s = pg.locator("#review > summary"); s.scroll_into_view_if_needed(); s.tap(); pg.wait_for_timeout(300)
        r["open_after"] = pg.evaluate("document.getElementById('review').open")
        r["summary_box"] = pg.evaluate("(()=>{const b=document.querySelector('#review>summary').getBoundingClientRect();return [Math.round(b.width),Math.round(b.height)]})()")
        r["overflow_open"] = pg.evaluate("document.documentElement.scrollWidth - innerWidth")
        r["measure_open"] = pg.evaluate(MEASURE)
        pg.evaluate("document.getElementById('review').scrollIntoView()"); pg.wait_for_timeout(150)
        save(pg, "d_task_%s_dark_review_open" % sz)
        save(pg, "d_task_%s_dark_review_open_full" % sz, full=True, maxh=9000)
        a = pg.locator("a[href='#L-toc-188']").first; a.scroll_into_view_if_needed(); a.tap(); pg.wait_for_timeout(400)
        r["jump188"] = pg.evaluate("(()=>{const t=document.getElementById('L-toc-188');const b=t.getBoundingClientRect();return {hash:location.hash,top:Math.round(b.top),inview:b.top>=0&&b.bottom<=innerHeight,target:t.matches(':target')}})()")
        save(pg, "d_task_%s_dark_jump_to_finding" % sz)
        y0 = pg.evaluate("scrollY")
        a = pg.locator("a[href='#L-toc-101']").first; a.scroll_into_view_if_needed(); y1 = pg.evaluate("scrollY"); a.tap(); pg.wait_for_timeout(400)
        r["jump101"] = {"exists": pg.evaluate("!!document.getElementById('L-toc-101')"), "scroll_moved": pg.evaluate("scrollY") != y1, "hash": pg.evaluate("location.hash")}
        m = pg.locator(".rv-btn.go"); m.scroll_into_view_if_needed(); m.tap(force=True); pg.wait_for_timeout(300)
        r["disabled_merge_toast"] = pg.evaluate("(()=>{const t=document.getElementById('mock-toast');return t&&t.className==='show'?t.textContent:null})()")
        save(pg, "d_task_%s_dark_tap_disabled_merge" % sz)
        r["rv_buttons"] = pg.evaluate("[...document.querySelectorAll('.rv-btn')].map(b=>{const r=b.getBoundingClientRect();return Math.round(r.width)+'x'+Math.round(r.height)+' '+b.textContent.trim().slice(0,20)})")
        R["task_" + sz] = r; c.close()
    # desk: review open by default; click a finding link
    c = ctx_for("desk", "light"); pg = c.new_page(); pg.goto(url("variant-d/task.html")); pg.wait_for_timeout(200)
    pg.locator("a[href='#L-toc-188']").first.click(); pg.wait_for_timeout(400)
    R["task_desk_jump"] = pg.evaluate("(()=>{const b=document.getElementById('L-toc-188').getBoundingClientRect();return {top:Math.round(b.top),inview:b.top>=0&&b.bottom<=innerHeight}})()")
    save(pg, "d_task_desk_light_jump_to_finding")
    pg.evaluate("scrollTo(0, document.querySelector('.rv-decide').getBoundingClientRect().top + scrollY - 300)"); save(pg, "d_task_desk_light_decide")
    c.close()

    # 3. inbox, phone dark: tap an answer, tap "дозволити", tap the "ще 4" fold
    for sz in ("p390", "p360"):
        c = ctx_for(sz, "dark"); pg = c.new_page(); pg.goto(url("variant-d/inbox.html")); pg.wait_for_timeout(200)
        r = {}
        o = pg.locator("button.opt").nth(1); o.tap(); pg.wait_for_timeout(350)
        r["opt_toast"] = pg.evaluate("(()=>{const t=document.getElementById('mock-toast');return t?t.textContent:null})()")
        r["opt_card_changed"] = pg.evaluate("document.querySelector('article.card').className")
        save(pg, "d_inbox_%s_dark_tap_answer" % sz)
        g = pg.locator("button.b.go").first; g.scroll_into_view_if_needed(); g.tap(); pg.wait_for_timeout(350)
        save(pg, "d_inbox_%s_dark_tap_allow" % sz)
        r["go_btn_box"] = pg.evaluate("(()=>{const b=document.querySelector('button.b.go').getBoundingClientRect();return [Math.round(b.width),Math.round(b.height)]})()")
        h0 = pg.evaluate("document.body.innerHTML.length")
        cp = pg.locator(".capped").first; cp.scroll_into_view_if_needed(); cp.tap(); pg.wait_for_timeout(300)
        r["capped_tap_changes_dom"] = pg.evaluate("document.body.innerHTML.length") != h0
        rw = pg.locator(".rigwork > summary"); rw.scroll_into_view_if_needed(); rw.tap(); pg.wait_for_timeout(300)
        save(pg, "d_inbox_%s_dark_rigwork_open" % sz)
        r["mini_rows"] = pg.evaluate("[...document.querySelectorAll('.card .mini')].slice(0,4).map(m=>{const r=m.getBoundingClientRect();const b=m.querySelector('.b');const bb=b?b.getBoundingClientRect():null;return Math.round(r.height)+' btn '+(bb?Math.round(bb.width)+'x'+Math.round(bb.height):'-')+' tt-clipped='+(m.querySelector('.tt').scrollWidth>m.querySelector('.tt').clientWidth)})")
        R["inbox_" + sz] = r; c.close()

    # 4. projects: compact table toggle (desk), merged-7d expand (phone), the "ще N" folds
    for scheme in ("light", "dark"):
        c = ctx_for("desk", scheme); pg = c.new_page(); pg.goto(url("variant-d/projects.html")); pg.wait_for_timeout(200)
        h0 = pg.evaluate("document.querySelector('main').innerHTML")
        pg.locator(".seg2 button", has_text="компактна").click(); pg.wait_for_timeout(300)
        R["compact_" + scheme] = {"dom_changed": pg.evaluate("document.querySelector('main').innerHTML") != h0,
                                  "pressed": pg.evaluate("[...document.querySelectorAll('.seg2 button')].map(b=>b.getAttribute('aria-pressed'))")}
        save(pg, "d_projects_desk_%s_after_compact_click" % scheme)
        c.close()
    for sz, scheme in (("p390", "dark"), ("p360", "dark"), ("desk", "light")):
        c = ctx_for(sz, scheme); pg = c.new_page(); pg.goto(url("variant-d/projects.html")); pg.wait_for_timeout(200)
        r = {"compact_visible": pg.evaluate("getComputedStyle(document.querySelector('.seg2')).display")}
        s = pg.locator(".m7 > summary").first; s.scroll_into_view_if_needed()
        r["m7_label"] = s.inner_text(); r["m7_box"] = pg.evaluate("(()=>{const b=document.querySelector('.m7>summary').getBoundingClientRect();return [Math.round(b.width),Math.round(b.height)]})()")
        if sz == "desk": s.click()
        else: s.tap()
        pg.wait_for_timeout(300)
        r["m7_open"] = pg.evaluate("document.querySelector('.m7').open")
        r["m7_rows_shown"] = pg.evaluate("document.querySelector('.m7').querySelectorAll('.trow').length")
        pg.evaluate("document.querySelector('.m7').scrollIntoView({block:'center'})"); pg.wait_for_timeout(100)
        save(pg, "d_projects_%s_%s_merged7_open" % (sz, scheme))
        # the "ще 9 … показати всі ▸" row: is there anything to tap?
        r["more_rows_interactive"] = pg.evaluate("[...document.querySelectorAll('.trow')].filter(t=>/ще \\d|чекають по ланцюгу/.test(t.textContent)).map(t=>({txt:t.textContent.trim().replace(/\\s+/g,' ').slice(0,40), links:t.querySelectorAll('a,button,summary').length}))")
        # collapse a project card by tapping its title
        pc = pg.locator(".proj-card > summary").first; pc.scroll_into_view_if_needed()
        r["projcard_summary_h"] = pg.evaluate("Math.round(document.querySelector('.proj-card>summary').getBoundingClientRect().height)")
        R["projects_%s_%s" % (sz, scheme)] = r; c.close()

    # 5. phone nav: does it wrap / scroll, how much of the first screen does the header take, is it sticky
    for sz in ("p390", "p360"):
        c = ctx_for(sz, "dark"); pg = c.new_page(); pg.goto(url("variant-d/now.html")); pg.wait_for_timeout(200)
        r = pg.evaluate("""(()=>{const n=document.querySelector('.nav');const links=[...n.querySelectorAll('a')].map(a=>{const b=a.getBoundingClientRect();return a.textContent.trim().replace(/\\s+/g,' ')+' '+Math.round(b.width)+'x'+Math.round(b.height)+' @'+Math.round(b.left)+','+Math.round(b.top)+(b.right>innerWidth?' OFF':'')});
          const h=document.querySelector('header').getBoundingClientRect();return {nav_scroll:n.scrollWidth-n.clientWidth, links, header_h:Math.round(h.height), header_share:Math.round(100*h.height/innerHeight),
          sticky:getComputedStyle(document.querySelector('header')).position}})()""")
        pg.evaluate("document.querySelector('.nav').scrollLeft=300"); pg.wait_for_timeout(100)
        r["nav_scrollLeft_after"] = pg.evaluate("document.querySelector('.nav').scrollLeft")
        save(pg, "d_now_%s_dark_top" % sz)
        pg.mouse.wheel(0, 2500) if sz == "desk" else pg.evaluate("scrollTo(0,2500)"); pg.wait_for_timeout(150)
        r["nav_visible_after_scroll"] = pg.evaluate("document.querySelector('.nav').getBoundingClientRect().bottom>0")
        save(pg, "d_now_%s_dark_scrolled" % sz)
        pg.evaluate("scrollTo(0,0)")
        w = pg.locator(".whycard .b"); w.tap(); pg.wait_for_timeout(400)
        r["why_jump_queue_top"] = pg.evaluate("Math.round(document.getElementById('queue').getBoundingClientRect().top)")
        save(pg, "d_now_%s_dark_why_jump" % sz)
        h0 = pg.evaluate("document.querySelector('main').innerHTML")
        t = pg.locator("button.chip-f", has_text="службові"); t.scroll_into_view_if_needed(); t.tap(); pg.wait_for_timeout(200)
        r["service_toggle_changes"] = pg.evaluate("document.querySelector('main').innerHTML") != h0
        th = pg.locator("[data-theme-toggle]"); pg.evaluate("scrollTo(0,0)"); th.tap(); pg.wait_for_timeout(150)
        r["theme_after_1tap"] = pg.evaluate("document.documentElement.getAttribute('data-theme')")
        save(pg, "d_now_%s_theme_tap1" % sz)
        R["nav_" + sz] = r; c.close()
    br.close()

json.dump(report, open(os.path.join(OUT, "report.json"), "w"), ensure_ascii=False, indent=1)
# summary
for k, m in report["measure"].items():
    t = m["taps"]
    print("%-24s ovf=%-4s H=%-5s low=%-3d small=%-2d taps %d <44:%d <32:%d <24:%d hdr=%s" % (k, m["overflow"], m["pageH"], len(m["low"]), len(m["small"]), t["total"], t["lt44"], t["lt32"], t["lt24"], m.get("headerH")))
print(json.dumps(report["interact"], ensure_ascii=False, indent=1))
