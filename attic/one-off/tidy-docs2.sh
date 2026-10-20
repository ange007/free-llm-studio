set -u
cd /opt/data/cloud/mega/Domains/free-llm

# Плани — у `plans/`, де вже лежать два. У корені лишається те, що читають щодня.
for f in PLAN-parallel-agents.md PLAN-review-page.md PLAN-worktrees.md; do
    [ -e "$f" ] && mv -f "$f" plans/
done

# `rig/` тримає плани самого стенда — їм там саме місце, але не в одній купі зі скриптами.
mkdir -p plans/rig
for f in rig/PLAN-MASTER.md rig/PLAN-billing-tariff-complete.md; do
    [ -e "$f" ] && mv -f "$f" plans/rig/
done

printf 'у корені .md: %s\n' "$(ls -1 *.md 2>/dev/null | wc -l)"
ls -1 *.md
echo "--- plans/"
ls -1 plans/
