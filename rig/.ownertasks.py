# -*- coding: utf-8 -*-
"""File what the owner reported, with the measurements that were taken today.

Three complaints, three different things underneath: one is fixed and proven, one is a missing feature that
looks like a translation bug, one is a gap between the two applications. Each gets a file with the numbers
and the command that produced them, so the next reader starts from evidence.
"""
import io

TASKS = {
    "/opt/data/cloud/mega/Domains/libs/@foundation/docs/TASKS/foundation-assets-13-file-url-in-ssr.md": """---
id: foundation-assets-13-file-url-in-ssr
project: libs/@foundation
source: measurement
severity: major
evidence:
  - "kontrl, before the fix: `/` and `/uk` each made 5 failed requests to `file:///app/dist/server/@/assets/images/{flags/ua.png,flags/en.png,logo/logo.svg}` and printed 5 console errors 'Not allowed to load local resource' (Playwright run, 2026-09-06)"
  - "after replacing the same pattern in kontrl with static imports and rebuilding: 0 failed requests, 0 console errors on all four pages"
  - "still present in the shared layer: libs/@foundation/theme-core/layouts/components/app-navbar/search-and-bookmark-data.ts declares 6+ icons as new URL('@/assets/images/icons/*.png', import.meta.url).href"
acceptance: "no `new URL('@/assets/...', import.meta.url)` left in libs/@foundation; kontrl and vicus both build; a page that renders the navbar search data reports 0 failed requests and 0 console errors"
generated_by: measurement
---

# `new URL('@/assets/…', import.meta.url)` does not survive the server build

Two reasons, each fatal on its own:

* in the SSR bundle `import.meta.url` is a path inside the container, so the browser is handed
  `file:///app/dist/server/…` and refuses it — *Not allowed to load local resource*;
* `new URL()` takes a literal string, so Vite's `@/` alias is never resolved; the path stays as typed.

The owner saw this as "the language icon sometimes does not load". It is not intermittent: it fails on every
server-rendered page and works on client-rendered ones, which is what makes it look random.

In kontrl the same three references were replaced with static imports
(`import ukFlag from '@/assets/images/flags/ua.png'`), which Vite rewrites to the emitted asset's public URL
in both builds. Measured before and after:

```
before: / -> 5 failed requests, 5 console errors ; /uk -> the same
after : / -> 0, /uk -> 0, /en/pricing -> 0, /uk/pricing -> 0
```

What is left is the shared layer's copy of the pattern, which both applications carry.
""",
    "/opt/data/cloud/mega/Domains/kontrl/docs/TASKS/kontrl-tariff-34-benefits-not-editable.md": """---
id: kontrl-tariff-34-benefits-not-editable
project: kontrl
source: owner-report
severity: major
evidence:
  - "admin form (Api/Admin/TariffsController::getInputs): title (multi_lang), identifier, price, switches, limits, description (multi_lang) — there is no benefits field at all"
  - "the public list is generated in PHP: Api/Site/TariffsController::benefits() builds it from limit/access columns with English and Ukrainian strings written into the code, e.g. $this->t($locale, '5 workers', '5 працівників')"
  - "the public feed does localise: GET /api/tariffs?lang=en -> '5 workers', ?lang=uk -> '5 працівників' (measured 2026-09-06 through nginx)"
  - "the page builder's data source appends lang= from the current i18n locale (components/vue-block-builder/src/composables/useDataSource.ts:130)"
acceptance: "a tariff's benefit list is editable in the admin form as a multilang repeater (EFI), with the public JSON for existing tariffs unchanged for en and uk; adding a third language needs no PHP change"
generated_by: owner-report
---

# The benefits of a tariff cannot be edited, in any language

The owner's report was "there is no multilang for the benefit list when editing a tariff". The reason is one
step further back: **the list is not a field**. The admin form has no benefits input; the public list is
compiled in `Api/Site/TariffsController::benefits()` from the tariff's limit and access columns, with the
English and Ukrainian text written into the controller.

So today:

* changing a benefit means changing PHP and deploying;
* a third language means editing the same code, because the strings are pairs in `$this->t()` and not
  translation keys;
* EFI's multilang has nothing to attach to — `title` and `description` do have `multi_lang` and work.

## What the shape should be

A repeater field on the tariff (`benefits`), multilang like `title`, rendered by EFI. The generated list can
stay as the fallback for tariffs whose field is empty, so nothing changes for existing rows until somebody
edits them — that is also what makes the acceptance checkable: the public JSON must not move for `en` and
`uk` until a benefit is edited.
""",
    "/opt/data/cloud/mega/Domains/vicus/docs/TASKS/vicus-admin-54-settings-are-two-fields.md": """---
id: vicus-admin-54-settings-are-two-fields
project: vicus
source: owner-report
severity: major
evidence:
  - "vicus Api/Admin/Settings/SettingsController::getInputs declares one tab (Main) with two inputs: app title (multi_lang) and a maintenance switch — 93 lines in total"
  - "kontrl's SettingsController declares 15 add* inputs, including the main-menu builder (pages, icons, visibility)"
  - "the controller's own docblock says the menu builder 'would need its own design pass ... not a copy of kontrl-specific wiring'"
acceptance: "the vicus admin has the settings the product actually needs, each stored through the shared settings store and each with a line in the task saying what it controls; `sk-run tests vicus` stays green"
generated_by: owner-report
---

# There is almost nothing to configure in the vicus admin

Two fields — the application's title and a maintenance switch. Everything else a running product needs
(contacts, mail sender, social links, the public menu, SEO defaults, integration keys) is either hardcoded or
absent, and the store engine that would hold them is already shared with kontrl.

This is a product decision before it is a code change: the first step is naming which settings vicus needs,
not porting kontrl's list. The shared engine means each one is a declaration in `getInputs()` plus a key in
the settings enum — the cost is in deciding, not in wiring.
""",
}

for path, text in TASKS.items():
    with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print("wrote", path.rsplit("/", 1)[-1])
