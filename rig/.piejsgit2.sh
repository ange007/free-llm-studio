#!/bin/bash
# Give pie-js a real repository, with the pre-refactor state as its first commit.
#
# The canvas agent ran `git init` at 06:13 (branch master, zero commits, no remotes) and has since begun
# phase 0: it replaced package.json with a monorepo root, added tsconfig/vitest config and packages/core, and
# removed gulpfile.js and package-lock.json. That empty init is replaced here — nothing is lost, it had no
# commits — and the history is arranged the way it should have been from the start:
#
#   main    the editor as it stood before the refactor. package.json comes back from MEGA's own file
#           versions (the 2020 one, recovered by handle); gulpfile.js and package-lock.json were already
#           gone from the tree and MEGA keeps no version of a deleted node, so the commit says so.
#   future  where the refactor lives. The agent's work in progress is committed here, so its run continues
#           from a clean tree and we get a readable diff instead of a pile of untracked files.
#
# Remotes follow the convention of the other projects on this host: `mirror` is the bare repository that
# actually receives pushes, `origin` names the GitHub URL package.json already claims and is left unpushed —
# nothing here holds credentials for it.
set -eu

PROJECT=/opt/data/cloud/mega/Domains/components/pie-js
MIRROR=/srv/git/pie-js.git
GITHUB=https://github.com/ange007/pie-js.git
NEW="packages tsconfig.json vitest.config.ts"

cd "$PROJECT"

[ -f /tmp/pie2020/package.json ] || { echo "  [!!] the recovered 2020 package.json is missing"; exit 1; }
if [ -d .git ] && [ -n "$(git rev-parse --verify HEAD 2>/dev/null || true)" ]; then
  echo "  [!!] this repository already has commits — stopping rather than rewriting somebody's history"
  exit 1
fi

rm -rf .git
grep -q '^.openhands' .gitignore 2>/dev/null || printf '.openhands\n' >> .gitignore

git init -q -b main
git config user.name rig
git config user.email rig@local

# The baseline: everything except what phase 0 has already added, with the original package.json.
cp package.json /tmp/pie2020/package.json.monorepo
cp /tmp/pie2020/package.json package.json
git add -A
for path in $NEW; do
  [ -e "$path" ] && git rm -r -q --cached "$path"
done

git commit -q -F - <<'MSG'
The editor as it stood before the refactor

A baseline, not a release: 1459 lines of jQuery-era JavaScript over a vendored Fabric.js, two tab files that
are empty (filters, shapes), no tests, and a gulp + node-sass build that no longer installs on a current
node. Committed unchanged so the refactor has something to be measured against.

Two files could not be included: gulpfile.js and package-lock.json were already deleted by the phase-0 run in
progress when this repository was created, and MEGA keeps no version of a deleted node. package.json here is
the 2020 original, recovered from MEGA's file versions by handle.

Build output, node_modules and the agent scaffolding stay out (.gitignore). The vendored libraries under
src/libs are in: until they are replaced they are part of the source.
MSG

git branch future
git checkout -q future

# The refactor's first commit: what the agent has produced so far.
cp /tmp/pie2020/package.json.monorepo package.json
git add -A
git commit -q -F - <<'MSG'
Phase 0 in progress: the monorepo skeleton, from the canvas run

The work as the dispatched run left it at the moment the repository was created: package.json becomes the
workspace root (@pie-js/root), packages/core appears, TypeScript and vitest are configured, and gulp and
node-sass are gone. Committed as-is, mid-phase, so the run continues from a clean tree and the next steps
read as a diff rather than as a pile of untracked files.

Phase 0 is not finished: the acceptance is `sk-run install pie-js` and `sk-run npm pie-js build` both green.
MSG

[ -d "$MIRROR" ] || { git init -q --bare "$MIRROR"; echo "  created $MIRROR"; }
git remote add mirror "$MIRROR"
git remote add origin "$GITHUB"
git push -q mirror main future

echo "=== branches"
git branch -vv
echo "=== remotes"
git remote -v
echo "=== history"
git log --oneline --all
echo "=== out of the repository, as intended"
for path in node_modules build package-lock.json .openhands; do
  if git ls-files --error-unmatch "$path" >/dev/null 2>&1; then echo "  [!!] $path IS tracked"; else echo "  ok: $path is out"; fi
done
echo "=== the mirror has both branches"
git --git-dir="$MIRROR" branch | tr '\n' ' '
echo
