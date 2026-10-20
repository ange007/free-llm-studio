# -*- coding: utf-8 -*-
"""A denied model without its provider is half a fact. Say whose model it is.

`gemma-4-31b-it` is a NIM route **and** an OpenRouter one; `nemotron-3-ultra-550b-a55b` is both as well. So a
deny entry that names only the model leaves the reader to guess which door was closed - and the answer
changes what to do about it.

The catalogue knows, so:

* a small endpoint hands the page `{basket: [model ids]}` - ids only, because that is all the lookup needs
  and the file is 250 models long;
* the policy block resolves each denied model to its basket and shows it next to the name;
* a model in more than one basket shows both, which is itself worth seeing: it means the deny closed one
  door and the other may still be open.
"""
import ast
import io

SERVER = "/usr/local/bin/review-server"
DASH = "/tmp/dash-page.html"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused

# ---------------------------------------------------------------- the endpoint
text = lf(io.open(SERVER, encoding="utf-8").read())
BLOCK = lf('''
def dash_catalogue():
    """Model ids per basket, and nothing else: enough to say whose model a name is."""
    def produce():
        try:
            data = json.load(io.open(os.path.join(MIRROR, "model-catalog.json"), encoding="utf-8"))
        except Exception as error:                                 # noqa: BLE001
            return {"error": str(error)[:120], "models": {}}
        out = {}
        for basket, items in (data.get("models") or {}).items():
            if not isinstance(items, list):
                continue
            out[basket] = [{"id": str(item.get("id"))} for item in items
                           if isinstance(item, dict) and item.get("id")]
        return {"models": out}
    return cached("dash_catalogue", 600, produce)

''')
if "def dash_catalogue(" not in text:
    anchor = lf("\ndef note_action(")
    assert anchor in text, "the anchor moved"
    text = text.replace(anchor, BLOCK + anchor, 1)
    print("  dash_catalogue() added")

OLD = lf('''                         "providers": dash_providers,''')
NEW = lf('''                         "providers": dash_providers, "catalogue": dash_catalogue,''')
if '"catalogue": dash_catalogue' not in text:
    assert OLD in text, "the producers table is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  GET /api/dash/catalogue added")

ast.parse(text)
io.open(SERVER, "w", encoding="utf-8", newline="\n").write(text)

# ---------------------------------------------------------------- the page
page = lf(io.open(DASH, encoding="utf-8").read())
HELPER = lf('''
// Whose model is this? The same id exists behind several providers here, so a deny entry that names only
// the model leaves the reader to guess which door was closed.
let CATALOGUE_INDEX = null;
async function loadCatalogue(){
  if(CATALOGUE_INDEX !== null) return CATALOGUE_INDEX;
  CATALOGUE_INDEX = {};
  try {
    const data = await get("/api/dash/catalogue");
    Object.keys(data.models || {}).forEach(basket => {
      (data.models[basket] || []).forEach(item => {
        const key = String(item.id || "").split("/").pop().split(":")[0].toLowerCase();
        if(!key) return;
        (CATALOGUE_INDEX[key] = CATALOGUE_INDEX[key] || []).push(basket);
      });
    });
  } catch(error){ /* the block is still useful without it */ }
  return CATALOGUE_INDEX;
}

function providersOf(modelId){
  const index = CATALOGUE_INDEX || {};
  const key = String(modelId || "").split("/").pop().split(":")[0].toLowerCase();
  // A deny key is often a fragment (`gemma`, `-contributor`), so fall back to a substring match.
  if(index[key]) return index[key];
  const hit = Object.keys(index).find(name => name.includes(key) || key.includes(name));
  return hit ? index[hit] : [];
}

''')
if "async function loadCatalogue(" not in page:
    anchor = lf("async function drawPolicy(){")
    assert anchor in page, "drawPolicy is not in the page"
    page = page.replace(anchor, HELPER + anchor, 1)
    page = page.replace(anchor + "\n", anchor + "\n  await loadCatalogue();\n", 1)
    print("  the page loads the catalogue index before drawing the policy")

# and the deny row shows it
OLD = lf('''"<td><code>" + esc(name) + "</code></td>"''')
if OLD in page:
    NEW = lf('''"<td><code>" + esc(name) + "</code>" +
              (providersOf(name).length
                ? " <span class=sub>" + esc(providersOf(name).join(", ")) + "</span>" : "") + "</td>"''')
    page = page.replace(OLD, NEW, 1)
    print("  a denied model shows its provider")
else:
    print("  [..] the deny row markup differs - looking for the deny table")
    import re
    hits = [line.strip()[:100] for line in page.splitlines() if "colDeny" in line or "deny" in line.lower()][:6]
    for line in hits:
        print("      %s" % line)

io.open(DASH, "w", encoding="utf-8", newline="\n").write(page)
print("  dash page written (%d bytes)" % len(page))
