# Screen-by-screen captures of D on the phone (what a thumb actually scrolls through), plus row-height probes.
import json, os
from playwright.sync_api import sync_playwright
from PIL import Image
ROOT = "/tmp/mock2/docs/research/panel-redesign-2026-10-04"; OUT = "/tmp/mock2/out2"; os.makedirs(OUT, exist_ok=True)
def save(pg, name):
    f = os.path.join(OUT, name + ".png"); pg.screenshot(path=f)
    Image.open(f).convert("RGB").quantize(colors=256).save(f, optimize=True)
res = {}
with sync_playwright() as pw:
    br = pw.chromium.launch()
    for (w, h, sz, scheme) in ((390, 844, "p390", "dark"), (360, 780, "p360", "dark"), (390, 844, "p390", "light")):
        c = br.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, color_scheme=scheme, is_mobile=True, has_touch=True)
        pg = c.new_page()
        for p in ("now", "inbox", "projects", "task"):
            if scheme == "light" and p not in ("inbox", "task"): continue
            pg.goto("file://" + os.path.join(ROOT, "variant-d/%s.html" % p)); pg.wait_for_timeout(200)
            if p == "task": pg.evaluate("document.getElementById('review').open=true")
            H = pg.evaluate("document.documentElement.scrollHeight"); i = 0; y = 0
            while y < H and i < 9:
                pg.evaluate("scrollTo(0,%d)" % y); pg.wait_for_timeout(80)
                save(pg, "d_%s_%s_%s_s%d" % (p, sz, scheme, i)); i += 1; y += h - 60
        c.close()
    # row heights: A's desk table vs D's list, desk and phone
    for v, p in (("a", "projects"), ("d", "projects"), ("b", "inbox"), ("d", "inbox")):
        for (w, h, d, sz) in ((1440, 900, 1, "desk"), (390, 844, 2, "p390")):
            c = br.new_context(viewport={"width": w, "height": h}, device_scale_factor=d, is_mobile=d > 1, has_touch=d > 1)
            pg = c.new_page(); pg.goto("file://" + os.path.join(ROOT, "variant-%s/%s.html" % (v, p))); pg.wait_for_timeout(200)
            res["%s/%s|%s" % (v, p, sz)] = pg.evaluate("""(()=>{const q=s=>[...document.querySelectorAll(s)].map(e=>e.getBoundingClientRect()).filter(r=>r.height>0).map(r=>Math.round(r.height));
              const med=a=>a.length?a.slice().sort((x,y)=>x-y)[a.length>>1]:null;
              const links=[...document.querySelectorAll('.row .id a, .trow .tid, .mini .tt a, .mini .b')].map(e=>e.getBoundingClientRect()).filter(r=>r.height>0);
              return {row:q('.row'), trow:q('.trow'), mini:q('.mini'), med_row:med(q('.row')), med_trow:med(q('.trow')), med_mini:med(q('.mini')),
                 link_h:[...new Set(links.map(r=>Math.round(r.height)))], rows_in_first_screen:[...document.querySelectorAll('.row,.trow,.mini')].filter(e=>{const r=e.getBoundingClientRect();return r.height>0&&r.bottom<=innerHeight}).length,
                 pageH:document.documentElement.scrollHeight}})()""")
            if v == "a" and sz == "desk":
                pg.screenshot(path=os.path.join(OUT, "a_projects_desk_rows.png"), clip={"x": 0, "y": 0, "width": 1440, "height": 900})
            c.close()
    br.close()
json.dump(res, open(os.path.join(OUT, "rows.json"), "w"), ensure_ascii=False, indent=1)
for k, v in res.items():
    print(k, "med_row", v["med_row"], "med_trow", v["med_trow"], "med_mini", v["med_mini"], "link_h", v["link_h"], "rows_in_1st", v["rows_in_first_screen"], "H", v["pageH"])
