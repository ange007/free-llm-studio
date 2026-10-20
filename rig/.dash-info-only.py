# -*- coding: utf-8 -*-
"""Take the forms out of the dashboard. It reports; `/settings` changes things.

Removed from the page: the settings modal (`showSettings`), the provider form (`showProvider`), the action
column in the providers table and the `data-prov` buttons behind it. The gear becomes a link to the new
page, and the third tab appears in the top bar so the two screens are visibly siblings.

What stays on the dashboard is everything that is a **fact**: what each provider did today, how much of its
daily allowance is gone, how many calls failed. That is the part worth looking at while something is running.

The room and demo buttons stay where they are. They are not configuration - they are actions on a live thing
you are watching, and the reason to be on that page at all.
"""
import ast
import io
import re

PAGE = "/tmp/dash-page.html"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(PAGE, encoding="utf-8").read())


def cut(text, start_marker, stop_marker, what):
    """Remove a function block, from its marker to the next top-level marker."""
    if start_marker not in text:
        print("  %s was already gone" % what)
        return text
    start = text.index(start_marker)
    stop = text.index(stop_marker, start + len(start_marker))
    print("  removed %s (%d characters)" % (what, stop - start))
    return text[:start] + text[stop:]


# ---- the settings modal and the provider form
text = cut(text, "async function showSettings(){", "// One task file, shown over the table.",
           "the settings modal")
text = cut(text, "function showProvider(id, data){", "// ------------------------------------",
           "the provider form")

# ---- the helpers only the modal used
for block, stop, what in (
        ("function settingValue(item, hostValues){", "function applyAppearance(){", "settingValue()"),):
    text = cut(text, block, stop, what)

# ---- the action column and its buttons
OLD = lf('''            "<td><button class='pill btn' data-prov='" + esc(row.id) + "'>" +
              (row.seen ? t("provEdit") : t("provAdd")) + "</button></td>"];''')
NEW = lf('''            ];''')
if OLD in text:
    text = text.replace(OLD, NEW, 1)
    print("  removed the action column from the providers table")

OLD = lf('''    table([t("colProvider"), t("colStatus"), t("colCalls"), t("colFailedN"), t("colOfDay"),
           t("colDayCap"), t("colRpm"), ""], rows) +''')
NEW = lf('''    table([t("colProvider"), t("colStatus"), t("colCalls"), t("colFailedN"), t("colOfDay"),
           t("colDayCap"), t("colRpm")], rows) +''')
if OLD in text:
    text = text.replace(OLD, NEW, 1)
    print("  the header lost its empty last column")

OLD = lf('''  document.querySelectorAll('#providers [data-prov]').forEach(el => {
    el.onclick = () => showProvider(el.dataset.prov, data);
  });
''')
if OLD in text:
    text = text.replace(OLD, "", 1)
    print("  removed the provider click handlers")

# a line saying where the settings went, in both languages
OLD = lf('''    (data.can_write ? "" : "<div class=err>" + t("provNoKey") + "</div>") + results;''')
NEW = lf('''    "<div class=sub>" + t("provWhere") + "</div>" +
    (data.can_write ? "" : "<div class=err>" + t("provNoKey") + "</div>") + results;''')
if OLD in text:
    text = text.replace(OLD, NEW, 1)

# ---- the gear becomes a link, and the third tab joins the top bar
OLD = lf('''  <button id=gear onclick=showSettings() title="налаштування">⚙</button>''')
NEW = lf('''  <a href="/settings" id=tab-settings>налаштування</a>''')
if OLD in text:
    text = text.replace(OLD, NEW, 1)
    print("  the gear is a link to /settings")

OLD = lf('''  <a href="/dash" class=on id=tab-dash>стенд</a>
  <span class=gap></span>''')
NEW = lf('''  <a href="/dash" class=on id=tab-dash>стенд</a>
  <a href="/settings" id=tab-settings-left>налаштування</a>
  <span class=gap></span>''')
if "tab-settings-left" not in text:
    assert OLD in text, "the top bar is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  the third tab is in the top bar")

# the old right-hand link is redundant now
text = text.replace(lf('''  <a href="/settings" id=tab-settings>налаштування</a>\n'''), "", 1)

# ---- wording
text = text.replace('    providers: "Провайдери", providersSub: "звідки беруться безкоштовні токени",',
                    '    providers: "Провайдери", providersSub: "звідки беруться безкоштовні токени",\n'
                    '    provWhere: "ключі й ліміти — на сторінці налаштувань",\n'
                    '    settingsTab: "налаштування",', 1)
text = text.replace('    providers: "Providers", providersSub: "where the free tokens come from",',
                    '    providers: "Providers", providersSub: "where the free tokens come from",\n'
                    '    provWhere: "keys and limits live on the settings page",\n'
                    '    settingsTab: "settings",', 1)

# the language switch must relabel the new tab too
OLD = lf('''  $("tab-dash").textContent = t("dash");''')
NEW = lf('''  $("tab-dash").textContent = t("dash");
  const settingsTab = $("tab-settings-left");
  if(settingsTab) settingsTab.textContent = t("settingsTab");''')
if "tab-settings-left" not in text.split("function applyLang")[1][:800]:
    if OLD in text:
        text = text.replace(OLD, NEW, 1)
        print("  the language switch relabels the settings tab")

# nothing may still call what was removed
for gone in ("showSettings(", "showProvider(", "settingValue("):
    if gone in text:
        raise SystemExit("  [!!] something still calls %s" % gone)

io.open(PAGE, "w", encoding="utf-8", newline="\n").write(text)
print("  the dashboard is information only (%d bytes)" % len(text))
