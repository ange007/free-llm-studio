#!/usr/bin/env python3
"""Saving a `where: browser` setting must also leave the host holding it as the default.

Measured after `.settings-one-schema.py` went in: `saveSection()` wrote a `browser` setting into
localStorage and stopped there - only `host` keys were sent to /api/dash/settings. So of the five
appearance settings, the operator could change the *default a new browser inherits* for two of them
(`lang`, `filter`) and not for the other three (`theme`, `density`, `refresh`): setting the theme
changed this browser and left `/var/lib/review-server/settings.json` saying whatever it said before.

That is not what rig-panel-07 asks for. Its own words: "Stored per browser under the key the
language switch already uses, with a server-side default in `settings.json` so a new browser starts
where the operator left it rather than at the factory setting." Two places, one save.

So a `browser` setting now goes both ways: into this browser, which is what the operator sees at
once, and into settings.json as the default, which is what the next browser starts from. That is
also why `settings_write` never refused `browser` keys - it was written for this and nothing sent
them.
"""
import ast
import io
import os
import shutil
import sys

TARGET = os.environ.get("REVIEW_SERVER", "/usr/local/bin/review-server")
SLUG = "browser-setting-is-also-the-default"

OLD = '''    if(item.where === "browser"){
      localStorage.setItem(LOCAL_PREFIX + item.key, String(now));
      here += 1;
      return;
    }
'''

NEW = '''    if(item.where === "browser"){
      // Both places, one save. localStorage is what this browser reads on the next paint; the host
      // copy is the default a browser with nothing stored inherits, and without this second write
      // the operator could only ever change their own browser.
      localStorage.setItem(LOCAL_PREFIX + item.key, String(now));
      here += 1;
      if(String(now) !== String(served(item))) host[item.key] = now;
      return;
    }
'''


def main():
    body = io.open(TARGET, encoding="utf-8").read()
    if "Both places, one save." in body:
        print("already patched: a browser setting is written to the host as well")
        return 0
    assert body.count(OLD) == 1, "found %d copies of the block to replace, not 1" % body.count(OLD)
    out = body.replace(OLD, NEW)
    ast.parse(out)

    backup = TARGET + ".bak-" + SLUG
    if not os.path.exists(backup):
        shutil.copy2(TARGET, backup)
    temporary = TARGET + ".tmp-" + SLUG
    with io.open(temporary, "w", encoding="utf-8", newline="") as handle:
        handle.write(out)
        handle.flush()
        os.fsync(handle.fileno())
    shutil.copymode(TARGET, temporary)
    os.replace(temporary, TARGET)
    print("patched %s: %d lines, backup at %s" % (TARGET, out.count("\n"), backup))
    return 0


if __name__ == "__main__":
    sys.exit(main())
