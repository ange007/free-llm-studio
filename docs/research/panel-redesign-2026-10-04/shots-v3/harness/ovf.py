import os
from playwright.sync_api import sync_playwright
ROOT = "/tmp/mock2/docs/research/panel-redesign-2026-10-04"
with sync_playwright() as pw:
    br = pw.chromium.launch()
    for w, h in ((390, 844), (360, 780)):
        for scheme in ("dark",):
            c = br.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, is_mobile=True, has_touch=True, color_scheme=scheme); pg = c.new_page()
            for v in "abcd":
                for p in ("now", "inbox", "projects", "task"):
                    pg.goto("file://" + os.path.join(ROOT, "variant-%s/%s.html" % (v, p))); pg.wait_for_timeout(150)
                    a = pg.evaluate("[document.documentElement.scrollWidth, innerWidth, Math.round(visualViewport.width), visualViewport.scale]")
                    pg.evaluate("(()=>{const r=document.getElementById('review'); if(r) r.open=true})()"); pg.wait_for_timeout(100)
                    b = pg.evaluate("document.documentElement.scrollWidth")
                    if max(a[0], b) > w: print(w, v, p, "scrollW", a[0], "reviewOpen", b, "innerW", a[1], "vv", a[2], a[3])
            c.close()
    br.close()
print("done")
