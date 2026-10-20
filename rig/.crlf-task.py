# -*- coding: utf-8 -*-
"""File the line-ending drift the review panel just made visible.

Not filed as a guess: the panel needed a label for files git calls modified with an empty diff, and the
count came out of the same measurement.
"""
import io
import os

PATH = "/opt/data/cloud/mega/Domains/kontrl/docs/TASKS/kontrl-repo-35-crlf-drift.md"
os.makedirs(os.path.dirname(PATH), exist_ok=True)

TEXT = """---
id: kontrl-repo-35-crlf-drift
project: kontrl
source: measurement
severity: minor
evidence:
  - "measured 2026-09-07: git status --porcelain --untracked-files=no reports 120 files, git diff --raw HEAD accounts for 114 - six files are 'modified' with an empty diff"
  - "git says why itself, 22 warnings on one diff call: \\"in the working copy of '<path>', CRLF will be replaced by LF the next time Git touches it\\""
  - "the six: app/Exceptions/Handler.php, app/Http/Controllers/ApplicationController.php, app/Http/Middleware/DeviceAuthenticated.php, app/Http/Middleware/TrimStrings.php, resources/views/vue.blade.php, routes/device-api.php"
  - "vicus has the same drift on a smaller scale: 3 CRLF warnings, 70 status files against 70 diff files"
  - "libs/@foundation and components/vue-edit-form-inputs: none"
acceptance: "git status --porcelain --untracked-files=no and git diff --raw HEAD agree on the file count in kontrl (no file is modified with an empty diff), .gitattributes declares the policy, and both suites stay green (kontrl 430 passed, vicus 304 passed)"
generated_by: measurement
---

# Six files are "modified" with nothing in them

## What is happening

The working copies live on a MEGA-synced tree that is written from Windows as well as from the rig. Some
files come back with CRLF line endings, git marks them modified against an index that holds LF, and the diff
after normalisation is empty. So `git status` says 120 and `git diff` says 114, and the six in between carry
no change at all.

It is noise with a cost:

* a review shows six files that cannot be reviewed - the panel now labels them "no content change", which is
  a workaround, not a fix;
* `git status` is what the rig uses to decide whether a task has uncommitted work, so an idle project can
  look busy;
* the next commit that touches such a file will rewrite every line of it, and that diff will bury whatever
  the change actually was.

## The fix, in the order it has to happen

1. `.gitattributes` at the root of the project declaring the policy: `* text=auto eol=lf` plus explicit
   `binary` for the extensions that must not be touched (images, fonts, `*.woff*`, `*.png`, `*.pdf`).
   Without this, step 3 undoes itself the next time somebody saves from Windows.
2. `git config core.autocrlf input` on this checkout (and in the rig's provisioning, so a fresh clone gets
   it), which stops the rig's own writes from reintroducing CRLF.
3. One normalising pass: `git add --renormalize .`, then check what it actually staged - the six files above
   should come out with **zero** content lines, and anything else that appears has to be explained before it
   is committed.
4. Verify: `git status --porcelain --untracked-files=no | wc -l` equals `git diff --raw HEAD | wc -l`, and
   `git diff --stat HEAD` prints no CRLF warnings.

## Boundaries

* Do not commit the renormalisation together with anything else: it is a whole-file rewrite for the files it
  touches, and mixing it with a real change makes both unreadable.
* vicus has the same drift (3 warnings) and gets the same treatment in its own pass, after kontrl proves the
  recipe.
* Do not "fix" it by adding `--untracked-files=no` anywhere else: that hides the symptom in one more place.
"""

io.open(PATH, "w", encoding="utf-8", newline="\n").write(TEXT)
print("wrote %s (%d chars)" % (PATH.rsplit("/", 1)[-1], len(TEXT)))
