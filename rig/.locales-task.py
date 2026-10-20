# -*- coding: utf-8 -*-
"""File the one lever `vicus-perf-52` deliberately left alone: the translations are in the boot bundle.

Written as a @foundation task rather than a vicus one, because the loader is shared and the change is a
boot-sequence change for both apps: kontrl renders its meta tags with `i18n.t(...)` while the app is being
created, so messages cannot simply become available a tick later without deciding what happens in between.
"""
import io
import os

PATH = ("/opt/data/cloud/mega/Domains/libs/@foundation/docs/TASKS/"
        "foundation-i18n-15-locales-in-the-boot-bundle.md")
os.makedirs(os.path.dirname(PATH), exist_ok=True)

TEXT = """---
id: foundation-i18n-15-locales-in-the-boot-bundle
project: libs/@foundation
source: measurement
severity: minor
evidence:
  - "measured 2026-09-07: base-state/i18n/utils.ts loads every locale eagerly - import.meta.glob('@/libs/i18n/locales/*.json', { eager: true, as: 'raw' }) - so all of them are in the boot bundle"
  - "vicus ships two: en.json 45,642 B + uk.json 59,846 B = 105 KB of JSON on first load, of which one locale is never read by a given visitor"
  - "kontrl ships three (en, ru, uk), so the waste there is larger"
  - "the entry-file budget of vicus was met without touching this (app chunk 215 KB against a 256 KB budget), so this is headroom, not a fire"
acceptance: "a visitor downloads the messages of one locale, not all of them, measured as the size of the chunk(s) a page loads for i18n; both apps' full e2e green (vicus baseline 61 passed / 18 skipped, kontrl its own), and switching language at runtime still works with the second locale arriving on demand"
generated_by: measurement
---

# Every visitor downloads every translation

## What happens today

`base-state/i18n/index.ts` builds the `VueI18n` instance at module scope, from `loadLocaleMessages()`, which
globs the locale JSON **eagerly**. So the messages of every locale are part of the chunk that boots the app,
and a Ukrainian visitor pays for the English file as well - 105 KB of JSON in vicus, more in kontrl.

## Why it was left out of `vicus-perf-52`

Because it is not only a bundling question. Two things make messages needed *synchronously*:

* `kontrl/resources/js/src/app.js` renders `metaInfo()` with `i18n.t('seo.description')` and friends while the
  root component is being created - before the first paint;
* the fallback locale must be complete, and the fallback exists precisely for keys the negotiated locale is
  missing, so it cannot simply be dropped.

That makes this a boot-sequence change for two applications, and `perf-52` had a green budget without it.

## The shape that looks right

1. `loadLocaleMessages()` gains a lazy sibling: `localeLoaders()` returning the glob **without** `eager`, and
   `loadLocale(locale)` which registers one locale through `i18n.setLocaleMessage`.
2. The i18n module exports `messagesReady` - a promise that resolves once the negotiated locale is in - and
   the apps await it before mounting. vicus already mounts inside `router.onReady(...)`; kontrl needs the
   same in its `createApp` (both client and SSR entry).
3. The fallback locale is loaded straight after the negotiated one, not awaited: a missing key rendering as
   its own path for one tick is acceptable, an empty first paint is not.
4. Language switching awaits `loadLocale(next)` before setting `i18n.locale`, so the UI never flashes keys.

## What to measure, and where

* the size of what a page loads for i18n, before and after, per app;
* `sk-run e2e vicus` and kontrl's own suite, in full - this touches boot, and boot breakage is silent;
* one runtime language switch in the browser, with the network showing the second locale arriving then.

## Boundaries

* No change to the message files themselves and no re-keying.
* SSR: `detect-node` is already imported in the loader, so whatever is decided has to hold on the server path
  as well - vicus's server rendering is its own open task (`vicus-web-50`), and this must not pre-empt it.
"""

io.open(PATH, "w", encoding="utf-8", newline="\n").write(TEXT)
print("wrote %s (%d chars)" % (PATH.rsplit("/", 1)[-1], len(TEXT)))
