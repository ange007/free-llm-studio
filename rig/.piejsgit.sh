#!/bin/bash
# Give pie-js the repository it never had: a baseline commit of what exists, then the branch the refactor
# happens on.
#
# Two remotes, the same convention the other projects here use: `mirror` is the bare repository on this host
# (/srv/git/<name>.git — that is what actually receives pushes), `origin` names GitHub, which package.json
# already points at, and is left unpushed because nothing here holds credentials for it.
#
# The baseline commit sits on `main` so the pre-refactor state stays readable, and `future` starts from it —
# the plan's phases land there.
set -eu

PROJECT=/opt/data/cloud/mega/Domains/components/pie-js
MIRROR=/srv/git/pie-js.git
GITHUB=https://github.com/ange007/pie-js.git

cd "$PROJECT"

if [ -d .git ]; then
  echo "  already a repository — nothing to initialise"
  exit 0
fi

# The agent scaffolding is not the project's history.
grep -q '^.openhands' .gitignore 2>/dev/null || printf '.openhands\n' >> .gitignore

git init -q -b main
git config user.name rig
git config user.email rig@local
git add -A
git -c core.excludesfile=/dev/null commit -q -m "$(cat <<'MSG'
The editor as it stood in 2020, before the refactor

A baseline, not a release: 1459 lines of jQuery-era JavaScript over a vendored Fabric.js, gulp and node-sass
for a build that no longer installs on a current node, two empty tab files (filters, shapes) and no tests.
Committed unchanged so the refactor that follows has something to be measured against.

The build output and node_modules stay out (.gitignore); the vendored libraries under src/libs are in,
because until they are replaced they are part of the source.
MSG
)"

git branch future
git checkout -q future

# The bare repository that receives pushes.
if [ ! -d "$MIRROR" ]; then
  git init -q --bare "$MIRROR"
  echo "  created $MIRROR"
fi

git remote add mirror "$MIRROR"
git remote add origin "$GITHUB"

git push -q mirror main future
git push -q mirror --tags 2>/dev/null || true

echo "=== branches"
git branch -vv
echo "=== remotes"
git remote -v
echo "=== what is tracked at the top level"
git ls-files | awk -F/ '{print $1}' | sort -u | tr '\n' ' '
echo
echo "=== not tracked, as intended"
for d in node_modules build package-lock.json .openhands; do
  git ls-files --error-unmatch "$d" >/dev/null 2>&1 && echo "  [!!] $d IS tracked" || echo "  ok: $d is out"
done
echo "=== the mirror has it"
git --git-dir="$MIRROR" branch -a | tr '\n' ' '
echo
git --git-dir="$MIRROR" log --oneline -1 future
