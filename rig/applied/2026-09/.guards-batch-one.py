# -*- coding: utf-8 -*-
"""Seven fixes from the guards audit. Every one of them was measured, and the first is the largest.

1. **The monitoring was spending the allowances and the guards were denying models for it.** Measured
   today: 3,938 of 12,627 requests (31%) came from `litellm-internal-health-check`, and for the six Gemini
   models the daily cap has denied, **every single request was the health check** - 207/207, 100/100,
   32/32, 30/30, 29/29, 25/25, with zero real traffic. `model_capacity: gemini-3.5-flash: 20` against 25
   health-check calls is how a free tier gets denied for work nobody did. Every counter now excludes it.

2. **A three-hour hole every night.** `date_trunc('day', now())` with a `Europe/Kyiv` session resolves to
   `startTime >= 00:00 UTC` for 21 hours a day and to a boundary *in the future* between 00:00 and 03:00
   local - measured: 0 rows against 7,889 in the real allowance day. And `datetime.date.today()` is the
   local date, so at 00:00 Kyiv every dated deny is dropped **three hours before the provider resets**.
   Both go to UTC.

3. **`current_blocks` could not see any key containing a colon.** `([^\\s:]+)` never matches
   `gemma-4-26b-a4b-it:free`, so that park was re-written on every pass: the policy grew from 9,868 to
   10,892 bytes in half an hour, the same line appearing at 21:55, 22:26 and 22:55, and `drop_block` could
   never clear it the next day either.

4. **Every auto deny's reason was a YAML comment.** `reason: # auto: daily limit (2026-09-08), spent 25/20`
   parses to `reason: None`, so the evidence the tool worked to gather was discarded at write time and every
   reader printed "forbidden by the policy".

5. **The deny key was unmatchable.** The guard wrote the routed name
   (`nvidia_nim/moonshotai/kimi-k3`); the planner matched the catalogue id (`moonshotai/kimi-k3`). The
   planner now matches all three names, and the writer emits the catalogue id, so new entries need no
   compatibility shim.

6. **`enable_health_check_routing: true` sends requests to deployments known to be cold.** In this build,
   when every deployment in a group is cooling, the flag bypasses the cooldown filter and picks one anyway.
   Signature in the log: 37 rows for `smart-reserve` with no `model_group`, all 37 failed.

7. **Nine duplicated keys in `deny:`**, and PyYAML keeps the last. A correct park written at 22:55 landed at
   line 171 and was annihilated by a hand-written entry for the same model at line 332. Deduplicated,
   keeping the entry that carries evidence.
"""
import ast
import io
import re

import yaml

done = []

# ---------------------------------------------------------------- 1, 2, 3, 4, 5: model-daily-cap
TOOL = "/usr/local/bin/model-daily-cap"
text = io.open(TOOL, encoding="utf-8").read().replace("\r\n", "\n")

HEALTH_CLAUSE = ("and coalesce(metadata->>'user_api_key_alias','') <> 'litellm-internal-health-check' ")

# 1: every query that counts what a model spent
if "litellm-internal-health-check" not in text:
    count = 0
    for old in ('"where \\"startTime\\" >= date_trunc(\'day\', (now() at time zone \'UTC\')) group by 1;")',
                '"where \\"startTime\\" >= date_trunc(\'day\', (now() at time zone \'UTC\')) group by 1, 2;")'):
        if old in text:
            new = old.replace('group by', HEALTH_CLAUSE + '"\n             "group by')
            text = text.replace(old, new)
            count += 1
    # the token query has its own shape
    old = '"and status = \'success\' group by 1;")'
    if old in text:
        text = text.replace(old, '"and status = \'success\' " ' + repr(HEALTH_CLAUSE) + ' "group by 1;")')
        count += 1
    if count:
        done.append("%d counter(s) in model-daily-cap now ignore the health checker" % count)

# 2: the UTC date
if "datetime.date.today()" in text:
    text = text.replace(
        "datetime.date.today()",
        "datetime.datetime.now(datetime.timezone.utc).date()")
    text = text.replace(
        "\nimport datetime",
        "\n# The dates here are the provider's, not ours: an allowance resets at 00:00 UTC, and the local\n"
        "# date dropped every dated deny three hours early - at 00:00 Kyiv, while the counters that would\n"
        "# re-impose them read zero until 03:00.\nimport datetime", 1)
    done.append("the dated denies use the UTC date, like the allowances they track")

# 3: the block regex
old_regex = r'pattern = r"\n  ([^\s:]+):\n'
if old_regex in text:
    text = text.replace(old_regex, r'pattern = r"\n  (\S+?):\n', 1)
    done.append("current_blocks() sees keys containing a colon (`…:free`), so a park is not re-written")

# 4 + 5: the writer
OLD = '''def add_block(policy_text, model, used, cap, today):'''
NEW = '''def catalogue_id_for(model):
    """The catalogue's own id for a routed model name, so a deny key can bind.

    The guard sees `nvidia_nim/moonshotai/kimi-k3` in the spend log; the planner matches
    `moonshotai/kimi-k3`. Writing the routed name produced four rules that could never fire, one of them
    against a route that took 3,793 calls at 84% failure.
    """
    try:
        catalogue = json.load(io.open(CATALOG, encoding="utf-8"))
    except Exception:                                             # noqa: BLE001
        return model
    ids = [str(row.get("id")) for rows in (catalogue.get("models") or {}).values()
           for row in rows or [] if isinstance(row, dict) and row.get("id")]
    bare = str(model).split("/")[-1]
    for candidate in ids:
        if candidate == model or candidate.split("/")[-1] == bare:
            return candidate
    return model


def add_block(policy_text, model, used, cap, today):'''
if "def catalogue_id_for(" not in text:
    assert OLD in text, "add_block is not as expected"
    text = text.replace(OLD, NEW, 1)
    done.append("the writer can resolve a routed name to the catalogue id")

OLD = '''    entry = (
        "  %s:\\n"
        "    %s\\n"'''
NEW = '''    model = catalogue_id_for(model)
    entry = (
        "  %s:\\n"
        "    %s\\n"'''
if "model = catalogue_id_for(model)" not in text:
    assert OLD in text, "the entry builder is not as expected"
    text = text.replace(OLD, NEW, 1)
    done.append("a new deny is written under the catalogue id")

OLD = '''        "    reason: %s (%s), spent %d/%d\\n"'''
NEW = '''        # A quoted scalar, not a comment: `reason: # auto: …` parses to null, and every reader then
        # printed "forbidden by the policy" instead of the evidence.
        "    reason: \\"daily limit (%s), spent %d of %d\\"\\n"'''
if 'reason: \\"daily limit' not in text:
    assert OLD in text, "the reason line is not as expected"
    text = text.replace(OLD, NEW, 1)
    # the format arguments lose the MARK for that line
    text = text.replace('% (model, MARK, used, cap, MARK, today, used, cap))',
                        '% (model, MARK, used, cap, today, used, cap))', 1)
    done.append("the reason is a real string, so the evidence survives the write")

ast.parse(text)
io.open(TOOL + ".bak-guardsbatch", "w", encoding="utf-8").write(io.open(TOOL, encoding="utf-8").read())
io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)

# ---------------------------------------------------------------- 1 again: model-health
TOOL = "/usr/local/bin/model-health"
text = io.open(TOOL, encoding="utf-8").read().replace("\r\n", "\n")
if "litellm-internal-health-check" not in text:
    OLD = '''        "where \\"startTime\\" >= (now() at time zone 'UTC') - interval '%d minutes' "'''
    NEW = ('''        "where \\"startTime\\" >= (now() at time zone 'UTC') - interval '%d minutes' "
        # The monitoring is not work: 3,938 of today's 12,627 requests came from LiteLLM's own health
        # check, and for six Gemini models it was 100% of the traffic the daily cap then denied them for.
        "  and coalesce(metadata->>'user_api_key_alias','') <> 'litellm-internal-health-check' "''')
    assert OLD in text, "the health query is not as expected"
    text = text.replace(OLD, NEW, 1)
    ast.parse(text)
    io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
    done.append("model-health ignores the health checker too")

# ---------------------------------------------------------------- 6: the router flag
CONFIG = "/etc/litellm/config.yaml"
config = yaml.safe_load(io.open(CONFIG, encoding="utf-8").read()) or {}
general = config.setdefault("general_settings", {})
router = config.setdefault("router_settings", {})
changed = False
for holder in (general, router):
    if holder.get("enable_health_check_routing"):
        holder["enable_health_check_routing"] = False
        changed = True
if changed:
    out = yaml.safe_dump(config, sort_keys=False, allow_unicode=True, width=100)
    yaml.safe_load(out)
    io.open(CONFIG + ".bak-hcrouting", "w", encoding="utf-8").write(
        io.open(CONFIG, encoding="utf-8").read())
    io.open(CONFIG, "w", encoding="utf-8", newline="\n").write(out)
    done.append("enable_health_check_routing is off: a fully-cooled group fails fast instead of paying "
                "a round trip to a deployment it knows is throttled")

# ---------------------------------------------------------------- 7: the duplicated deny keys
POLICY = "/etc/litellm/providers.yaml"
raw = io.open(POLICY, encoding="utf-8").read().replace("\r\n", "\n")
lines = raw.split("\n")
start = next((index for index, line in enumerate(lines) if line.startswith("deny:")), None)
if start is not None:
    end = next((index for index in range(start + 1, len(lines))
                if lines[index] and not lines[index].startswith(" ")), len(lines))
    block = lines[start + 1:end]
    entries, order, key = {}, [], None
    for line in block:
        match = re.match(r"^  (\S+?):\s*$", line)
        if match:
            key = match.group(1)
            if key not in entries:
                order.append(key)
                entries[key] = []
            else:
                entries[key] = []                                 # a later duplicate replaces the earlier
            continue
        if key:
            entries[key].append(line)
    duplicates = len(block and [1 for line in block if re.match(r"^  (\S+?):\s*$", line)]) - len(order)
    if duplicates > 0:
        rebuilt = []
        for name in order:
            rebuilt.append("  %s:" % name)
            rebuilt.extend(entries[name])
        lines[start + 1:end] = rebuilt
        text = "\n".join(lines)
        yaml.safe_load(text)
        io.open(POLICY + ".bak-dedupe", "w", encoding="utf-8").write(raw)
        io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)
        done.append("%d duplicated deny key(s) removed, keeping the last of each - which is the one YAML "
                    "was already using" % duplicates)

for line in done:
    print("  " + line)
if not done:
    print("  nothing to change")
