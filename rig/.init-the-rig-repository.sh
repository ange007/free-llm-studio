#!/bin/sh
# Initialise the rig repository, and refuse to do it if anything a scanner calls a secret is staged.
#
# The order matters and is the whole point: `rig/publish-audit.py` runs against **what git is about to
# record**, not against the working tree, because a `.gitignore` is only a claim until the index agrees with
# it. A history cannot be un-leaked, so the audit is a gate rather than a report.
set -e
cd /home/ange007/Domains/free-llm

if [ -d .git ]; then
    echo "already a repository; showing what it knows"
    git log --oneline -3 2>/dev/null || echo "  (no commits yet)"
    exit 0
fi

git init -q -b main
git add -A

echo "=== what git would record"
git ls-files | wc -l
echo "=== and what it would leave out, of the things that matter"
for pattern in ".env" "id_sk" "keys.md" ".bak-"; do
    printf "  %-10s staged: %s\n" "$pattern" "$(git ls-files | grep -c -- "$pattern" || true)"
done

echo "=== the audit, over the staged files only"
git ls-files -z > /tmp/staged.list
python3 - <<'PY'
import io, os, shutil, subprocess, tempfile
names = [n for n in io.open("/tmp/staged.list", encoding="utf-8").read().split("\0") if n]
staging = tempfile.mkdtemp(prefix="audit-staged-")
for name in names:
    target = os.path.join(staging, name)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    try:
        shutil.copy2(name, target)
    except OSError:
        pass
got = subprocess.run(["python3", "rig/publish-audit.py", staging, "--side", "rig", "--limit", "3"],
                     capture_output=True, text=True)
print(got.stdout.strip())
shutil.rmtree(staging, ignore_errors=True)
raise SystemExit(0 if "SAFE to publish" in got.stdout else 1)
PY
