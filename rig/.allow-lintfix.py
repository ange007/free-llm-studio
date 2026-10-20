# -*- coding: utf-8 -*-
"""Let the wrapper run `lint:fix`, because two tasks cannot be done without it.

`efi-04` and `vbb-05` are both "the linter is red on formatting", and both acceptance lines end at
`---EXIT:0---` from `npm ... lint`. The mechanical part of that is `eslint --fix`, which each package already
declares as `lint:fix` - and the wrapper's whitelist did not carry it, so the work could not be done in the
place where it is proven.

What it is allowed to do: `eslint --ext … src --fix` writes only inside the package's own `src`, and the diff
is read afterwards like any other change. That is the same trust already given to `build`, which writes
`dist`, and to `test`, which writes coverage - and it stays a named script, not an argument, so the wrapper
still decides what runs.
"""
import io

TOOL = "/usr/local/bin/sk-run"
text = io.open(TOOL, encoding="utf-8").read()

OLD = """      # The components declare these; a suite that cannot be named cannot be run.
      build:lib|build:types|test:vue2|test:coverage) : ;;"""
NEW = """      # The components declare these; a suite that cannot be named cannot be run.
      build:lib|build:types|test:vue2|test:coverage) : ;;
      # `lint:fix` is `eslint --ext … src --fix`: it writes inside the package's own `src` and nowhere else.
      # Two tasks (efi-04, vbb-05) are formatting sweeps whose acceptance is `lint -> ---EXIT:0---`, and the
      # mechanical half of that is exactly this script; without it the work cannot happen where it is proven.
      lint:fix) : ;;"""

if "lint:fix) : ;;" in text:
    print("  already allowed")
else:
    assert OLD in text, "the npm whitelist is not where this patch expects it"
    io.open(TOOL + ".bak-lintfix", "w", encoding="utf-8").write(text)
    io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text.replace(OLD, NEW, 1))
    print("  lint:fix is allowed")

import subprocess                                                  # noqa: E402 - after the edit on purpose
check = subprocess.run(["bash", "-n", TOOL], capture_output=True, text=True)
print("  syntax: %s" % ("ok" if check.returncode == 0 else check.stderr[:200]))
