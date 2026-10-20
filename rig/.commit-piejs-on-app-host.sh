#!/bin/sh
# Correcting a mistake made tonight: pie-js has git. It always did.
#
# The mistake: every subagent brief tonight said "there is no git repository in this package and creating
# one is the owner's call" - a sentence inherited from `pie-js-02`'s own boundary list without ever being
# re-checked. It was true of the WSL working tree the agents were editing. It was false of the project.
#
# The app host's own copy - the one MEGA syncs to on VM 105 - has had git since the rewrite started:
# branch `future`, a `mirror` remote at /srv/git/pie-js.git (the same private-mirror pattern as
# vicus/kontrl/php-foundation), and an `origin` remote at the owner's own GitHub. A canvas room already
# dispatched against this project once tonight (`pie-js-02-refactor-to-modern-library`, room `48074102`) -
# which could only have happened because `repo_can_branch()` found a repository to branch from.
#
# This script commits tonight's work - everything MEGA has already replicated from the WSL tree - into
# that existing history, and pushes to `mirror` only. It never touches `origin`: that remote is the
# owner's public-facing repo, verify:size is currently red, and pushing there is a bigger decision than
# rescuing tonight's work from a WSL crash.
set -e
D=/opt/data/cloud/mega/Domains/components/pie-js
cd "$D"

echo "=== before"
git status --short | wc -l
git log --oneline -1 future

git add -A
echo "=== staged"
git status --short | cut -c1-2 | sort | uniq -c

git -c user.name="ange007" -c user.email="v.borisenko@expoplatform.com" commit -q -F - <<'MSG'
2026-09-10: drawing, layers, three new plugins, panels wired in, fullscreen, a typecheck gate

Committing because tonight's work had no protection until now - a WSL crash during this same session (a
mobile e2e fixture allocated a ~55-megapixel canvas and killed the VM) made that concrete. Every one of
this commit's changes was already re-verified against the crashed tree by hand; nothing here was recovered
from a guess.

Green: `npm test` 391 passing (was 205 at the start of the night); `npm run typecheck` (new) checking 37
test files across 11 packages, proven to actually refuse a broken import; `npm run test:e2e` desktop and
wrappers projects passing.

Red, on purpose, left for the next pass: `verify:size` fails on `@pie-js/element` (+10.8 KB over budget,
mostly the ESM bundle's own comments, which the CJS output already strips) and on `@pie-js/plugin-draw`
(+64-77%). Neither was fixed here because the honest fix changes every package's recorded budget and that
is not a decision to make mid-rescue.

What landed: `@pie-js/plugin-draw` (freehand/line/curve/polyline/eraser, a second spatial contract - a
path, alongside the rectangle), the layers panel (the command log's own reorder/hide/remove, with a
`CommandLog.rewrite` fix so a no-op reorder spends no history step), `@pie-js/plugin-text`,
`@pie-js/plugin-stickers`, `@pie-js/plugin-frames` (three new packages, each headless and unit-tested), a
`PiePreparer` hook in `@pie-js/core` so an export awaits fonts and stickers instead of silently using the
wrong face or a stretched raster, all three plugins' panels wired into the element from their own
`schema` (no per-plugin branch in the element), a `Tool.guides()` contract for frame overlays, a real
fullscreen API (`canFullscreenPieEditor`, `enterFullscreen`/`exitFullscreen`/`toggleFullscreen`,
`fullscreenchange`-driven so external exits are reported honestly), and the example pages reorganised
around one production-ready `examples/app.html`.

Left open, and each has a task file under docs/TASKS/: the layer/object model decision (pie-js-14, the
owner's call - a live object tier vs. staying a flat history list), five plugin command builders that
still don't forward a record's id (pie-js-08 fixed it for built-ins only), a preview/render hook for
pickers and panel-row thumbnails (in progress, not merged into the element), the interaction gaps the
owner found driving the editor directly - no neutral tool, no click-to-select after placing an object
(pie-js-15) - and the element file itself, now large enough to want splitting by collaborator rather than
by line count (pie-js-16).

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
MSG

echo "=== after"
git log --oneline -3 future
git status --short | wc -l

echo "=== pushing to the private mirror only - never origin"
git push mirror future

echo "=== the mirror now"
git ls-remote mirror future
