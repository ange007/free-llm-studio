#!/bin/bash
# publish-audit.sh — what is still in the way of publishing this directory.
#
# It only looks and reports; it changes nothing. `make-public.sh` is what builds the public copy.
set -u
cd "$(cd "$(dirname "$0")/.." && pwd)" || exit 1

echo "== 1. Is this a repository at all"
git rev-parse --git-dir 2>/dev/null || echo "   NO — git init has not been run yet"

echo
echo "== 2. Licence / contributing / templates"
for f in LICENSE CONTRIBUTING.md CODE_OF_CONDUCT.md SECURITY.md .gitignore quickstart/.env.example; do
    [ -e "$f" ] && echo "   yes     $f" || echo "   MISSING $f"
done

echo
echo "== 3. Secrets that must not be published"
echo "   keys.md: $( [ -e keys.md ] && wc -l < keys.md || echo 0 ) lines"
find . -name ".env" -not -path "./attic/*" | head -10 | sed 's/^/   .env: /'
find . -name "state.json" -path "*oh-telegram*" | sed 's/^/   bridge state: /'

echo
echo "== 4. Things shaped like live keys (the shapes, not the values)"
grep -rlE 'sk-[A-Za-z0-9]{20,}|AIza[A-Za-z0-9_-]{30,}|ghp_[A-Za-z0-9]{30,}|xoxb-' \
    --exclude-dir=attic --exclude-dir=.git . 2>/dev/null | head -12 | sed 's/^/   /'

echo
echo "== 5. Ties to this rig (they get in the way of somebody else's deployment)"
printf '   IP 192.168.x in files: %s\n' "$(grep -rlE '192\.168\.[0-9]+\.[0-9]+' --exclude-dir=attic --exclude-dir=.git . 2>/dev/null | wc -l)"
printf '   path /mnt/mega:        %s\n' "$(grep -rl '/mnt/mega' --exclude-dir=attic --exclude-dir=.git . 2>/dev/null | wc -l)"
printf '   /opt/data/cloud/mega:  %s\n' "$(grep -rl '/opt/data/cloud/mega' --exclude-dir=attic --exclude-dir=.git . 2>/dev/null | wc -l)"
printf '   our project names:     %s\n' "$(grep -rlE '\b(kontrl|vicus)\b' --exclude-dir=attic --exclude-dir=.git . 2>/dev/null | wc -l)"

echo
echo "== 6. Compose files in the mirror"
find devtools-stacks -name "compose.yaml" -o -name "docker-compose.yml" | sed 's/^/   /'

echo
echo "== 7. The size of what would travel"
du -sh . 2>/dev/null | sed 's/^/   total: /'
du -sh attic devtools-stacks 2>/dev/null | sed 's/^/   /'
