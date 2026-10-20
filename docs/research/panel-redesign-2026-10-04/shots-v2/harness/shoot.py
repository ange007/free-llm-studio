# Render every mock page in headless Chromium on LXC 109 and measure: horizontal overflow, text contrast (WCAG),
# smallest font size. Run: PLAYWRIGHT_BROWSERS_PATH=/root/.cache/ms-playwright /root/.local/bin/uv run --with playwright --with pillow shoot.py ROOT OUT
import json, os, sys
from playwright.sync_api import sync_playwright
from PIL import Image

ROOT, OUT = sys.argv[1], sys.argv[2]
SHOTS = os.environ.get("SHOTS", "1") == "1"
os.makedirs(OUT, exist_ok=True)
pages = ["index.html"] + ["variant-%s/%s.html" % (v, p) for v in "abcd" for p in ("now", "inbox", "projects", "task")]
sizes = {"desk": (1440, 900, 1), "phone": (390, 844, 2), "p360": (360, 780, 2)}

CHECK = r"""
() => {
  const W = innerWidth, out = {overflow: 0, wide: [], low: [], small: []};
  out.overflow = document.documentElement.scrollWidth - W;
  const parse = c => { const m = c.match(/rgba?\(([^)]+)\)/); if(!m) return null; const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(Number); return [p[0],p[1],p[2], p.length>3?p[3]:1]; };
  const lum = c => { const f = v => { v/=255; return v<=0.03928? v/12.92 : Math.pow((v+0.055)/1.055,2.4); }; return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2]); };
  const ratio = (a,b) => { const x=lum(a), y=lum(b); return (Math.max(x,y)+0.05)/(Math.min(x,y)+0.05); };
  const bgOf = el => { let layers=[]; for(let e=el; e; e=e.parentElement){ const s=getComputedStyle(e); const c=parse(s.backgroundColor); if(c && c[3]>0){ layers.push(c); if(c[3]>=1) break; } }
    let base=[255,255,255]; if(layers.length && layers[layers.length-1][3]>=1) base=layers.pop().slice(0,3);
    for(let i=layers.length-1;i>=0;i--){ const l=layers[i]; base=[0,1,2].map(k=>l[k]*l[3]+base[k]*(1-l[3])); } return base; };
  const opac = el => { let a=1; for(let e=el; e; e=e.parentElement){ a*=parseFloat(getComputedStyle(e).opacity||1); } return a; };
  const seen = new Set();
  for (const el of document.querySelectorAll("body *")) {
    if (["SCRIPT","STYLE","IFRAME","svg"].includes(el.tagName)) continue;
    const r = el.getBoundingClientRect(); if (!r.width || !r.height) continue;
    const s = getComputedStyle(el); if (s.visibility==="hidden" || s.display==="none") continue;
    if (r.right > W + 1 && s.position!=="fixed") { let clip=false; for(let p=el.parentElement;p;p=p.parentElement){ const ps=getComputedStyle(p); if(/(hidden|auto|scroll|clip)/.test(ps.overflowX)){ if(p.getBoundingClientRect().right<=W+1){clip=true;break;} } } if(!clip) out.wide.push((el.tagName+"."+(el.className||"")).slice(0,60)+" right="+Math.round(r.right)); }
    const own = [...el.childNodes].some(n => n.nodeType===3 && n.textContent.trim());
    if (!own) continue;
    if (el.closest(".sr, .icon-only > span, #mock-toast, .tip")) continue;
    const fs = parseFloat(s.fontSize), bold = parseInt(s.fontWeight)>=700;
    const fg = parse(s.color); if(!fg) continue; const bg = bgOf(el); const a = opac(el)*fg[3];
    const fgE = [0,1,2].map(k=>fg[k]*a+bg[k]*(1-a));
    const cr = ratio(fgE,bg), need = (fs>=24 || (bold && fs>=18.66)) ? 3 : 4.5;
    const txt = [...el.childNodes].filter(n=>n.nodeType===3).map(n=>n.textContent.trim()).join(" ").slice(0,40);
    if (cr < need) { const k=txt+"|"+cr.toFixed(2); if(!seen.has(k)){ seen.add(k); out.low.push(cr.toFixed(2)+" "+fs+"px «"+txt+"» "+el.tagName+"."+(el.className||"")); } }
    if (fs < 11) out.small.push(fs+"px «"+txt+"»");
  }
  out.wide = out.wide.slice(0,8); out.small = [...new Set(out.small)].slice(0,8);
  return out;
}
"""

report = {}
with sync_playwright() as pw:
    br = pw.chromium.launch()
    for scheme in ("light", "dark"):
        for sname, (w, h, dsf) in sizes.items():
            ctx = br.new_context(viewport={"width": w, "height": h}, device_scale_factor=dsf, color_scheme=scheme,
                                 is_mobile=dsf > 1, has_touch=dsf > 1)
            pg = ctx.new_page()
            for p in pages:
                pg.goto("file://" + os.path.join(ROOT, p)); pg.wait_for_timeout(250)
                res = pg.evaluate(CHECK)
                if p.endswith("task.html"):   # open the review section too, it starts folded on a phone
                    pg.evaluate("() => { const r=document.getElementById('review'); if(r) r.setAttribute('open',''); }")
                    res2 = pg.evaluate(CHECK); res["overflow_review_open"] = res2["overflow"]; res["wide"] += res2["wide"]; res["low"] += [x for x in res2["low"] if x not in res["low"]]
                    if sname != "desk": pg.evaluate("() => { const r=document.getElementById('review'); if(r) r.removeAttribute('open'); }")
                key = "%s|%s|%s" % (p, sname, scheme); report[key] = res
                name = p.replace("/", "_").replace(".html", "") + "_%s_%s" % (sname, scheme)
                if SHOTS and not (sname == "p360" and scheme == "light"):
                    f = os.path.join(OUT, name + ".png"); pg.screenshot(path=f, full_page=(sname != "desk"))
                    im = Image.open(f);
                    if im.height > 6000: im = im.crop((0, 0, im.width, 6000))
                    im.convert("RGB").quantize(colors=256).save(f, optimize=True)
                    if p.endswith("task.html") and sname == "phone" and scheme == "dark":
                        pg.evaluate("() => { const r=document.getElementById('review'); if(r){ r.setAttribute('open',''); r.scrollIntoView(); } }")
                        f2 = os.path.join(OUT, name + "_review_open.png"); pg.screenshot(path=f2)
                        Image.open(f2).convert("RGB").quantize(colors=256).save(f2, optimize=True)
            ctx.close()
    # the theme button: system -> light -> dark on one page
    ctx = br.new_context(viewport={"width": 1440, "height": 900}, color_scheme="light"); pg = ctx.new_page()
    pg.goto("file://" + os.path.join(ROOT, "variant-d/projects.html")); pg.click("[data-theme-toggle]"); pg.click("[data-theme-toggle]")
    report["toggle"] = pg.evaluate("() => document.documentElement.getAttribute('data-theme')")
    if SHOTS: pg.screenshot(path=os.path.join(OUT, "variant-d_projects_desk_toggledark.png"))
    br.close()

json.dump(report, open(os.path.join(OUT, "check.json"), "w"), ensure_ascii=False, indent=1)
bad = 0
for k, r in report.items():
    if k == "toggle": continue
    probs = []
    if r["overflow"] > 1 or r.get("overflow_review_open", 0) > 1: probs.append("overflow %s/%s" % (r["overflow"], r.get("overflow_review_open")))
    if r["wide"]: probs.append("wide: " + "; ".join(r["wide"][:3]))
    if r["low"]: probs.append("contrast %d: " % len(r["low"]) + " || ".join(r["low"][:4]))
    if r["small"]: probs.append("small: " + "; ".join(r["small"][:3]))
    if probs: bad += 1; print(k, " | ".join(probs))
print("toggle ->", report["toggle"]); print("pages with problems:", bad, "of", len(report) - 1)
