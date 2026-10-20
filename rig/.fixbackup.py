"""Two edits to `litellm-backup` on the hypervisor.

1. It rewrites `devtools-stacks/litellm/README.md` on every run from a heredoc, so today's English README came
   back Ukrainian the moment the backup ran. The heredoc is the source of truth for that file; it has to be the
   translated text.
2. It sweeps every tool from /usr/local/bin but no systemd units, so `model-repair.timer` — the thing that now
   decides when a dead tier gets fixed — existed in exactly one place. The units are copied beside the tools.
"""
import io
import sys

PATH = sys.argv[1]
text = io.open(PATH, encoding="utf-8").read()

OLD_README = """# litellm

Конфігурація маршрутизації моделей і інструменти каталогу з LXC 104 (192.168.1.162).
Копіює `litellm-backup` з гіпервізора: у 104 немає ні MEGA, ні ключа до 109.

- `config.yaml` — model_list і ланцюжки фолбеків; відновлювати в `/etc/litellm/`, далі `systemctl restart litellm`
- `providers.yaml` — які сервіси дозволені, місткість на добу, вимоги рівнів
- `model-catalog`, `model-plan` — каталог моделей і генератор рівнів, у `/usr/local/bin/`
- `quality-index.json` — індекси з artificialanalysis.ai (читаються руками, API немає)
- `bench.json` — наші власні заміри 0-4 і латентність, пише `oh-model-bench`

Ключів провайдерів тут немає: `/etc/litellm/.env` бекапиться окремо, разом з іншими секретами."""

NEW_README = """# litellm

The model-routing configuration and the catalogue tools from LXC 104 (192.168.1.162).
Copied here by `litellm-backup` from the hypervisor: 104 has neither MEGA nor a key to 109.

- `config.yaml` — the model_list and the fallback chains; restore into `/etc/litellm/`, then `systemctl restart litellm`
- `providers.yaml` — which services are allowed, the daily capacity, the tiers' requirements
- `model-catalog`, `model-plan` — the model catalogue and the tier generator, in `/usr/local/bin/`
- `model-repair` — every two hours: if a tier stops answering with tool calls, re-plan it and, if that fails,
  pin a temporary substitute with an expiry date (units in `../systemd/`)
- `quality-index.json` — the indices from artificialanalysis.ai (read by hand, there is no API)
- `bench.json` — our own 0-4 measurements and the latencies, written by `oh-model-bench`

No provider keys are here: `/etc/litellm/.env` is backed up separately, together with the other secrets."""

assert OLD_README in text, "the README heredoc is not the one this patch knows"
text = text.replace(OLD_README, NEW_README)

OLD_SWEEP = 'for t in $TOOLS; do FILES="$FILES /usr/local/bin/$t"; done'
NEW_SWEEP = OLD_SWEEP + """

# The timers and services of these tools decide *when* anything happens, so a copy of the tool without its
# unit is half a backup. `model-repair.timer` is the case that made this obvious.
UNITS=$(pct exec "$SRC_CT" -- sh -c 'ls /etc/systemd/system' 2>/dev/null \\
        | grep -E "^(model|litellm|ollama|openrouter|opencode|rig)-?.*\\.(timer|service)$")
for u in $UNITS; do FILES="$FILES /etc/systemd/system/$u"; done"""

assert OLD_SWEEP in text, "the tool sweep is not the one this patch knows"
text = text.replace(OLD_SWEEP, NEW_SWEEP)

# The units go beside the tools rather than into the litellm directory: that is where the repo already keeps them.
OLD_COPY = """  base=$(basename "$f")
  if pct pull "$SRC_CT" "$f" "$TMP/$base" >/dev/null 2>&1; then
    if pct push "$DST_CT" "$TMP/$base" "$DEST/$base" >/dev/null 2>&1; then"""
NEW_COPY = """  base=$(basename "$f")
  case "$f" in
    /etc/systemd/system/*) target="$UNIT_DEST" ;;
    *) target="$DEST" ;;
  esac
  if pct pull "$SRC_CT" "$f" "$TMP/$base" >/dev/null 2>&1; then
    if pct push "$DST_CT" "$TMP/$base" "$target/$base" >/dev/null 2>&1; then"""

assert OLD_COPY in text, "the copy loop is not the one this patch knows"
text = text.replace(OLD_COPY, NEW_COPY)

OLD_DEST = 'DEST=${PROJECTS_ROOT:-/mnt/mega}/free-llm/devtools-stacks/litellm'
NEW_DEST = (OLD_DEST + '\nUNIT_DEST=${PROJECTS_ROOT:-/mnt/mega}/free-llm/devtools-stacks/systemd')
assert OLD_DEST in text, "the destination line is not the one this patch knows"
text = text.replace(OLD_DEST, NEW_DEST)

OLD_MKDIR = 'pct exec "$DST_CT" -- mkdir -p "$DEST"'
NEW_MKDIR = 'pct exec "$DST_CT" -- mkdir -p "$DEST" "$UNIT_DEST"'
assert OLD_MKDIR in text, "the mkdir line is not the one this patch knows"
text = text.replace(OLD_MKDIR, NEW_MKDIR)

io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("patched: README in English, units swept into devtools-stacks/systemd")
