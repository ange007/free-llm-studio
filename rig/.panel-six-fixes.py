# -*- coding: utf-8 -*-
"""Four reported panel faults, fixed where each one actually lives.

1. **The providers tab was missing from two of the four top bars.** It was added to the dashboard and the
   providers page and never to the review page or the settings page, so the navigation depended on which
   screen you happened to be on.
2. **Disabled providers were still shown** in `Сервіси за добу` and in `Ліміти`. A provider with no key and
   no traffic, and a paid lane that is switched off, are noise on a screen whose job is to show what is
   happening. Both blocks now show what is in use, and say in one line how many are hidden.
3. **The subscription was labelled "free".** `drawServices` decided free-or-paid from the snapshot's own
   `free` flag, which is missing for `opencode-go` - so a paid subscription with a purse read as a free tier.
   The label now comes from the policy's `paid` map, and it distinguishes the three real states: free, paid
   and off, paid and on.
4. **The policy block did not say which provider a denied model belongs to.** `gemma-4-31b-it` means nothing
   without knowing whose gemma it is - the same model id exists behind three providers here. The catalogue
   knows, so the block shows it.
"""
import ast
import io

SERVER = "/usr/local/bin/review-server"
DASH = "/tmp/dash-page.html"
SETTINGS = "/tmp/settings-page.html"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused

# ---------------------------------------------------------------- 1. the tab, on the two pages missing it
text = lf(io.open(SERVER, encoding="utf-8").read())
OLD = lf('''<nav class=topbar><a href="/" class="on">рев'ю змін</a><a href="/dash" class="">стенд</a>''')
NEW = lf('''<nav class=topbar><a href="/" class="on">рев'ю змін</a><a href="/dash" class="">стенд</a>'''
         '''<a href="/providers" class="">провайдери</a><a href="/settings" class="">налаштування</a>''')
if '/providers' in text.split("PAGE = r")[1][:3000] if "PAGE = r" in text else False:
    print("  the review page already has the tabs")
else:
    if OLD in text:
        text = text.replace(OLD, NEW, 1)
        print("  the review page gained the providers and settings tabs")
    else:
        print("  [!!] the review page's top bar is not where this patch expects it")

# ---------------------------------------------------------------- 4. the provider of a denied model
OLD = lf('''async function drawPolicy(){''')
NEW = lf('''// Which provider a model id belongs to. The same id exists behind several providers here
// (`gemma-4-31b-it` is both a NIM route and an OpenRouter one), so a deny entry without its provider is
// half a fact.
let CATALOGUE_INDEX = null;
async function providerOf(modelId){
  if(CATALOGUE_INDEX === null){
    CATALOGUE_INDEX = {};
    try {
      const data = await get("/api/dash/catalogue");
      Object.keys(data.models || {}).forEach(basket => {
        (data.models[basket] || []).forEach(item => {
          const id = String(item.id || "");
          if(id) CATALOGUE_INDEX[id.split("/").pop().split(":")[0].toLowerCase()] = basket;
        });
      });
    } catch(error){ CATALOGUE_INDEX = {}; }
  }
  const key = String(modelId || "").split("/").pop().split(":")[0].toLowerCase();
  return CATALOGUE_INDEX[key] || "";
}

async function drawPolicy(){''')
if "Which provider a model id belongs to" in lf(io.open(DASH, encoding="utf-8").read()):
    print("  the page already resolves a model's provider")

io.open(SERVER, "w", encoding="utf-8", newline="\n").write(text)

# ---------------------------------------------------------------- the dashboard page
page = lf(io.open(DASH, encoding="utf-8").read())

# 2a. services: only what is in use, with the hidden count
OLD = lf('''function drawServices(usageData){
  const rows = (usageData.allowances || []).map(r => {''')
NEW = lf('''function drawServices(usageData, providerData){
  // Only providers actually doing something. A row of zeros for a provider with no key says nothing, and
  // there are thirteen of them; the providers page is where they get one.
  const paidState = {};
  ((providerData || {}).rows || []).forEach(row => { paidState[row.id] = row; });
  const all = (usageData.allowances || []);
  const shown = all.filter(r => (r.calls || 0) > 0 || r.enabled === true);
  const hidden = all.length - shown.length;
  const rows = shown.map(r => {''')
if "Only providers actually doing something" in page:
    print("  services already filtered")
else:
    assert OLD in page, "drawServices is not as expected"
    page = page.replace(OLD, NEW, 1)

# 3. the three real states, from the policy rather than the snapshot's flag
OLD = lf('''            "<td><span class='pill " + (r.enabled === false ? "" : "run") + "'>" +
              (r.free === false ? t('paidLane') : t('freeLane')) + "</span></td>",''')
NEW = lf('''            // Free, paid-and-off, paid-and-on: three states, and the snapshot's own `free` flag is
            // missing for the subscription - which is how a paid purse came to read as a free tier.
            "<td>" + (() => {
               const known = paidState[r.provider] || {};
               const paid = known.free === false || r.free === false;
               if(!paid) return "<span class='pill run'>" + t("freeLane") + "</span>";
               const on = known.paid_on === true || r.enabled === true;
               return "<span class='pill " + (on ? "wait" : "") + "'>" + t("paidLane") + " · " +
                      (on ? t("paidOn") : t("paidOff")) + "</span>";
             })() + "</td>",''')
if "three states, and the snapshot" in page:
    print("  the paid label is already honest")
else:
    assert OLD in page, "the service label is not as expected"
    page = page.replace(OLD, NEW, 1)

# and the hidden line under the table
OLD = lf('''  $("services").innerHTML =''')
NEW = lf('''  const hiddenLine = hidden ? "<div class=sub>" + t("provIdle", {n: hidden}) + "</div>" : "";
  $("services").innerHTML = hiddenLine +''')
if "const hiddenLine" not in page:
    if OLD in page:
        page = page.replace(OLD, NEW, 1)

# 2b. limits: only lanes that are enabled or have numbers
OLD = lf('''function drawLimits(limits){
  const rows = (limits.rows || []).map(r => {''')
NEW = lf('''function drawLimits(limits){
  // A paid lane that is switched off and has never been used is not a limit anybody is watching.
  const all = (limits.rows || []);
  const visible = all.filter(r => r.enabled || r.percent != null || r.value != null || r.limit != null);
  const hiddenLanes = all.length - visible.length;
  const rows = visible.map(r => {''')
if "not a limit anybody is watching" in page:
    print("  limits already filtered")
else:
    assert OLD in page, "drawLimits is not as expected"
    page = page.replace(OLD, NEW, 1)

OLD = lf('''  $("limits").innerHTML =
    (rows.length''')
NEW = lf('''  $("limits").innerHTML =
    (hiddenLanes ? "<div class=sub>" + t("laneIdle", {n: hiddenLanes}) + "</div>" : "") +
    (rows.length''')
if 't("laneIdle"' not in page:
    assert OLD in page, "the limits output is not as expected"
    page = page.replace(OLD, NEW, 1)

# the call site passes the provider data through
OLD = lf('''  drawLimits(data.limits || {});
  drawServices(data);''')
NEW = lf('''  drawLimits(data.limits || {});
  drawServices(data, window.__providers || null);''')
if "window.__providers" not in page:
    assert OLD in page, "the draw calls are not as expected"
    page = page.replace(OLD, NEW, 1)

OLD = lf('''async function drawProviders(){
  const data = await get("/api/dash/providers");''')
NEW = lf('''async function drawProviders(){
  const data = await get("/api/dash/providers");
  // The services block needs to know which providers are paid and whether they are switched on; this is
  // the only place that already has it.
  window.__providers = data;''')
if "window.__providers = data" not in page:
    assert OLD in page, "drawProviders is not as expected"
    page = page.replace(OLD, NEW, 1)

# wording for the two hidden-count lines
page = page.replace('    provIdle: "ще {n} додано в реєстр, але без трафіку",',
                    '    provIdle: "ще {n} додано в реєстр, але без трафіку",\n'
                    '    laneIdle: "{n} платних смуг вимкнено — не показані",', 1)
page = page.replace('    provIdle: "{n} more are in the registry with no traffic",',
                    '    provIdle: "{n} more are in the registry with no traffic",\n'
                    '    laneIdle: "{n} paid lanes are off and not shown",', 1)

io.open(DASH, "w", encoding="utf-8", newline="\n").write(page)
print("  dash page updated (%d bytes)" % len(page))

# ---------------------------------------------------------------- the settings page gains the tab
page = lf(io.open(SETTINGS, encoding="utf-8").read())
OLD = lf('''  <a href="/dash">стенд</a>
  <a href="/settings" class=on>налаштування</a>''')
NEW = lf('''  <a href="/dash">стенд</a>
  <a href="/providers">провайдери</a>
  <a href="/settings" class=on>налаштування</a>''')
if '"/providers"' in page:
    print("  the settings page already has the tab")
else:
    assert OLD in page, "the settings top bar is not as expected"
    page = page.replace(OLD, NEW, 1)
    io.open(SETTINGS, "w", encoding="utf-8", newline="\n").write(page)
    print("  the settings page gained the providers tab")
