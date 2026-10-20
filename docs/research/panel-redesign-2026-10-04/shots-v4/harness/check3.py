# Third pass: the second reviewer's measurement (shots-v3/harness/shot.py MEASURE), with overflow taken against the SET
# width (390 / 360), as the reviewer's ovf.py does - not against innerWidth, which phone emulation stretches.
# Each page is also measured with the Review section open and every <details> open, and shot.
# Run on LXC 109: FONTCONFIG_FILE=... PLAYWRIGHT_BROWSERS_PATH=/root/.cache/ms-playwright \
#   /root/.local/bin/uv run --with playwright --with pillow python check3.py SITE OUT
import json, os, re, sys
from playwright.sync_api import sync_playwright
from PIL import Image

SITE, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
src = open(os.path.join(SITE, "shots-v3/harness/shot.py"), encoding="utf-8").read()
MEASURE = re.search(r'MEASURE = r"""(.*?)"""', src, re.S).group(1)
SIZES = {"desk": (1440, 900, 1), "p390": (390, 844, 2), "p360": (360, 780, 2)}
PAGES = ("now", "inbox", "projects", "task")
OPEN_ALL = "() => { document.querySelectorAll('details').forEach(d => d.open = true); const r=document.getElementById('review'); if(r){ r.classList.remove('closed'); } }"

def shot(pg, name, full):
    f = os.path.join(OUT, name + ".png"); pg.screenshot(path=f, full_page=full)
    im = Image.open(f).convert("RGB")
    if full and im.width > 800: im = im.resize((im.width // 2, im.height // 2), Image.LANCZOS)
    if im.height > 7000: im = im.crop((0, 0, im.width, 7000))
    im.quantize(colors=256).save(f, optimize=True)

res = {}
with sync_playwright() as pw:
    br = pw.chromium.launch()
    for scheme in ("light", "dark"):
        for sz, (w, h, d) in SIZES.items():
            mob = d > 1
            c = br.new_context(viewport={"width": w, "height": h}, device_scale_factor=d, is_mobile=mob, has_touch=mob, color_scheme=scheme)
            pg = c.new_page()
            for v in "abcd":
                for p in PAGES:
                    pg.goto("file://" + os.path.join(SITE, "variant-%s/%s.html" % (v, p))); pg.wait_for_timeout(250)
                    m = pg.evaluate(MEASURE)
                    sw = [pg.evaluate("document.documentElement.scrollWidth")]
                    key = "%s/%s" % (v, p)
                    pg.evaluate(OPEN_ALL); pg.wait_for_timeout(120)
                    m2 = pg.evaluate(MEASURE); sw.append(pg.evaluate("document.documentElement.scrollWidth"))
                    # shots last: a full-page capture resizes the emulated viewport and must not disturb a measurement
                    if (sz == "desk" and scheme == "light") or (sz == "p390" and scheme == "dark") or (sz == "p360" and scheme == "light" and v == "d"):
                        pg.goto("file://" + os.path.join(SITE, "variant-%s/%s.html" % (v, p))); pg.wait_for_timeout(250)
                        shot(pg, "%s_%s_%s_%s" % (v, p, sz, scheme), full=(sz != "desk"))
                    low = list(dict.fromkeys(m["low"] + m2["low"])); small = list(dict.fromkeys(m["small"] + m2["small"]))
                    taps = m2["taps"] if mob else {"lt44": 0, "list": []}
                    rows = [x for x in (m["rows"]["trow"] or m["rows"]["row"]) if x > 0]
                    res["%s|%s|%s" % (key, sz, scheme)] = {"scrollW": max(sw), "setW": w, "over": max(sw) - w, "low": low, "small": small,
                        "lt44": taps["lt44"], "taps": taps["list"][:12], "rows_median": sorted(rows)[len(rows)//2] if rows else None, "rows_max": max(rows) if rows else None}
            c.close()
    # interactions, as real taps on the phone
    inter = {}
    c = br.new_context(viewport={"width": 360, "height": 780}, device_scale_factor=2, is_mobile=True, has_touch=True, color_scheme="dark")
    pg = c.new_page(); u = lambda p: "file://" + os.path.join(SITE, p)
    pg.goto(u("variant-d/task.html")); pg.wait_for_timeout(250)
    pg.locator(".rv-toggle").tap(); pg.wait_for_timeout(150)
    pg.locator("a[href='#L-toc-101']").first.tap(); pg.wait_for_timeout(300)
    inter["finding_101_hit"] = pg.evaluate("() => { const r=document.getElementById('L-toc-101'); const b=r.getBoundingClientRect(); return r.classList.contains('hit') && b.top>=0 && b.bottom<=innerHeight; }")
    shot(pg, "d_task_p360_dark_tap_finding_101", False)
    pg.locator(".rv-decide textarea").scroll_into_view_if_needed()
    inter["note_width"] = pg.evaluate("() => Math.round(document.querySelector('.rv-decide textarea').getBoundingClientRect().width)")
    inter["code_chars_per_line"] = pg.evaluate("() => { const b=document.querySelector('.code'); const c=document.createElement('span'); c.textContent='x'.repeat(100); c.style.cssText='font:inherit;visibility:hidden;position:absolute;white-space:pre'; b.appendChild(c); const w=c.getBoundingClientRect().width/100; c.remove(); const n=document.querySelector('.code .n').getBoundingClientRect(); return Math.floor((b.clientWidth - n.width - 14)/w); }")
    inter["ln_nowrap"] = pg.evaluate("() => [...document.querySelectorAll('.code .n')].every(e => e.getBoundingClientRect().height < 24)")
    pg.locator(".rv-wrap").tap(); pg.wait_for_timeout(150); shot(pg, "d_task_p360_dark_wrap_on", False)
    pg.evaluate("() => { window.__posted = 0; const o = window.__mt = document.getElementById('mock-toast'); }")
    pg.locator(".rv-decide .rv-btn.go").tap(force=True); pg.wait_for_timeout(200)
    inter["disabled_merge_posted"] = pg.evaluate("() => { const t=document.getElementById('mock-toast'); return !!(t && /merge/.test(t.textContent) && t.className==='show'); }")
    shot(pg, "d_task_p360_dark_decide", False)
    pg.goto(u("variant-d/inbox.html")); pg.wait_for_timeout(250)
    pg.locator(".b.opt").nth(1).tap(); pg.wait_for_timeout(1200)
    inter["after_answer"] = pg.evaluate("() => ({note: !!document.querySelector('.answered-note'), badge: [...document.querySelectorAll('[data-badge=inbox]')].map(b=>b.textContent)})")
    shot(pg, "d_inbox_p360_dark_after_answer", False)
    pg.locator(".capfold>summary").first.tap(); pg.wait_for_timeout(200)
    inter["capfold_open_items"] = pg.evaluate("() => document.querySelector('.capfold').open ? document.querySelectorAll('.capfold article').length : 0")
    pg.goto(u("variant-d/projects.html")); pg.wait_for_timeout(250)
    pg.locator(".trfold>summary").first.tap(); pg.wait_for_timeout(150)
    pg.locator(".m7>summary").first.tap(); pg.wait_for_timeout(150)
    inter["m7_rows"] = pg.evaluate("() => document.querySelector('details.m7').querySelectorAll('.trow').length")
    inter["fold_rows"] = pg.evaluate("() => document.querySelector('.trfold').querySelectorAll('.trow:not(summary)').length")
    shot(pg, "d_projects_p360_dark_folds_open", True)
    inter["tabbar_fixed"] = pg.evaluate("() => { const t=document.querySelector('.tabbar'); window.scrollTo(0, 3000); const r=t.getBoundingClientRect(); return getComputedStyle(t).position==='fixed' && Math.round(r.bottom)===innerHeight; }")
    c.close()
    c = br.new_context(viewport={"width": 1440, "height": 900}, color_scheme="light"); pg = c.new_page()
    pg.goto(u("variant-d/projects.html")); pg.wait_for_timeout(250)
    inter["desk_default_dense"] = pg.evaluate("() => document.getElementById('pmain').classList.contains('dense')")
    rows = pg.evaluate("() => [...document.querySelectorAll('.trow')].filter(e=>e.getBoundingClientRect().height).map(e=>Math.round(e.getBoundingClientRect().height))")
    inter["desk_dense_row_median"] = sorted(rows)[len(rows)//2]
    shot(pg, "d_projects_desk_light_dense", False)
    pg.locator("[data-view=list]").click(); pg.wait_for_timeout(150); shot(pg, "d_projects_desk_light_list", False)
    pg.goto(u("variant-d/task.html")); pg.wait_for_timeout(250)
    inter["desk_review_open"] = pg.evaluate("() => !document.getElementById('review').classList.contains('closed')")
    pg.locator("#review").scroll_into_view_if_needed(); shot(pg, "d_task_desk_light_review", False)
    c.close()
    res["_interactions"] = inter
    br.close()
json.dump(res, open(os.path.join(OUT, "check3.json"), "w"), ensure_ascii=False, indent=1)
print("interactions:", json.dumps(res.pop("_interactions"), ensure_ascii=False))
for k, r in res.items():
    probs = []
    if r["over"] > 0: probs.append("overflow %d>%d" % (r["scrollW"], r["setW"]))
    if r["low"]: probs.append("contrast %d: %s" % (len(r["low"]), r["low"][0]))
    if r["small"]: probs.append("small: %s" % r["small"][0])
    if r["lt44"]: probs.append("taps<44: %d e.g. %s" % (r["lt44"], "; ".join(r["taps"][:3])))
    print(("FAIL " if probs else "pass ") + k, " | ".join(probs), "| rows med/max", r["rows_median"], r["rows_max"])
