# -*- coding: utf-8 -*-
"""The panel links to canvas and code; it never linked to the gateway whose usage it spends the whole page
measuring. Owner's own observation, 2026-09-14: "мені здається не вистачає в панелі лінку на litellm."

Confirmed the gap and the fix's shape: LiteLLM 1.99.0 on this gateway already serves an admin UI
(`GET /ui/` -> 200, measured live) - nothing to stand up, only a link nobody wrote. `LITELLM` is already
the constant `review-server` reads for every gateway call (`rigconf.get("LITELLM_URL", ...)`), so the
server side is one line. The client follows the exact channel `rig-panel-70` built for the same kind of
fact ("told to panel.js once at first paint through the channel that already exists rather than through a
second one") - `panel_defaults()` -> `PANEL_DEFAULTS` -> the `OUT` array in panel.js, which already
filters `navCanvas` out when rooms are off; `navLitellm` follows the same shape, filtered out only if the
gateway address could not be read at all (an empty string, not a guess).

Two files change: `devtools-stacks/host-scripts/review-server` (adds `gateway_ui` to `panel_defaults()`)
and `devtools-stacks/review-panel/panel.js` (the file actually deployed - confirmed by md5 against
`/usr/local/share/review-panel/panel.js` on LXC 109, byte-identical; `rig/panel.js` is a stale, diverged
copy and is deliberately left alone here).

Run anywhere the two files are. Idempotent: running it twice changes nothing the second time.
"""
import ast
import io
import os
import shutil
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.environ.get("REVIEW_SERVER",
                        os.path.join(HERE, "devtools-stacks", "host-scripts", "review-server"))
PANEL_JS = os.environ.get("PANEL_JS",
                          os.path.join(HERE, "devtools-stacks", "review-panel", "panel.js"))


def patch_file(path, old, new, note):
    text = io.open(path, encoding="utf-8").read()
    if new in text:
        print("  already patched, nothing to do: %s" % os.path.basename(path))
        return
    if old not in text:
        raise SystemExit("%s: anchor not found - %s" % (path, note))
    text = text.replace(old, new, 1)

    if path.endswith(".py") or os.path.basename(path) == "review-server":
        ast.parse(text)                                            # never install something that will not run

    backup = path + ".bak-litellmlink"
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    mode = os.stat(path).st_mode & 0o777
    fresh = path + ".new"
    with io.open(fresh, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(fresh, mode)
    os.replace(fresh, path)
    print("  installed: %s (backup %s)" % (path, backup))


# ---------------------------------------------------------------- 1. the server tells the page the address
patch_file(
    SERVER,
    '    out["rooms"] = rooms_present()\n    return out',
    '    out["rooms"] = rooms_present()\n'
    '    # 2026-09-14: the panel measures the gateway on every page and never linked to it. Empty rather\n'
    '    # than a guess if LITELLM somehow reads empty - the client treats that as "nothing to link to",\n'
    '    # not as a broken link.\n'
    '    out["gateway_ui"] = (LITELLM.rstrip("/") + "/ui/") if LITELLM else ""\n'
    '    return out',
    "panel_defaults()'s return is not where this patch expects it")

# ---------------------------------------------------------------- 2. the client draws the link
patch_file(
    PANEL_JS,
    'const OUT = [["http://canvas.local/canvas/", "navCanvas"], ["http://code.local", "navCode"]]\n'
    '  .filter(item => ROOMS_ON || item[1] !== "navCanvas");',
    'const OUT = [["http://canvas.local/canvas/", "navCanvas"], ["http://code.local", "navCode"],\n'
    '             [PANEL_DEFAULTS.gateway_ui || "", "navLitellm"]]\n'
    '  .filter(item => ROOMS_ON || item[1] !== "navCanvas")\n'
    '  .filter(item => item[0]);',
    "the OUT array is not where this patch expects it")

# navLitellm needs a label in both dictionaries, or `t("navLitellm")` prints the key itself.
patch_file(
    PANEL_JS,
    '    navSettings: "налаштування", navCanvas: "канва", navCode: "код",',
    '    navSettings: "налаштування", navCanvas: "канва", navCode: "код", navLitellm: "шлюз",',
    "the Ukrainian nav labels are not where this patch expects them")
patch_file(
    PANEL_JS,
    '    navSettings: "settings", navCanvas: "canvas", navCode: "code",',
    '    navSettings: "settings", navCanvas: "canvas", navCode: "code", navLitellm: "gateway",',
    "the English nav labels are not where this patch expects them")

print("done")
