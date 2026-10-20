# -*- coding: utf-8 -*-
"""`agent` was already a model group of ours, so my alias was quietly stealing its traffic. Rename it.

`router_settings.model_group_alias` is consulted **before** `model_list`, so `agent: code` did not add a name
- it overrode one. And `agent` is referenced by a dozen fallback chains in our own config
(`{'smart-reserve': [..., 'agent']}`, `{'mistral': [..., 'agent']}`, `{'critic': [..., 'agent']}`, …), which
means every one of those chains was silently landing on `code` instead of the group it names. Nothing had
broken yet, and that is the point: an alias that shadows a real group is invisible until the two disagree.

The name for "whatever the guard measured as working" is now `lane`, which is not taken. `agent` is removed
from the table, so the group behaves as it always did.
"""
import io
import subprocess

CONFIG = "/etc/litellm/config.yaml"
GUARD = "/usr/local/bin/model-guard"

import yaml                                                        # noqa: E402 - after the constants

config = yaml.safe_load(io.open(CONFIG, encoding="utf-8").read())
router = config.setdefault("router_settings", {})
table = router.setdefault("model_group_alias", {})
names = {entry["model_name"] for entry in (config.get("model_list") or [])}

was = table.pop("agent", None)
if was:
    print("  removed the shadowing alias `agent` -> %s" % was)
if "lane" in names:
    raise SystemExit("  [!!] `lane` is a real group too - pick another name")
table["lane"] = was or "code"
# Guard against repeating the mistake with any of the other names in the table.
clashes = sorted(set(table) & names)
if clashes:
    raise SystemExit("  [!!] these aliases shadow real groups: %s" % clashes)

io.open(CONFIG, "w", encoding="utf-8", newline="\n").write(
    yaml.safe_dump(config, sort_keys=False, allow_unicode=True, width=110))
print("  `lane` -> %s, and no alias shadows a real group" % table["lane"])

text = io.open(GUARD, encoding="utf-8").read().replace('table.get("agent") == lane', 'table.get("lane") == lane')
text = text.replace('table["agent"] = lane', 'text_placeholder')
text = text.replace('text_placeholder', 'table["lane"] = lane')
text = text.replace('say("  `agent` now means %s - workstations follow without being told" % lane)',
                    'say("  `lane` now means %s - workstations follow without being told" % lane)')
text = text.replace('actions.append({"kind": "alias", "agent": best})',
                    'actions.append({"kind": "alias", "lane": best})')
text = text.replace('moved = [{"kind": "alias", "agent": best}]', 'moved = [{"kind": "alias", "lane": best}]')
text = text.replace('''    `agent` -> the recommended lane. A workstation sets''', '''    `lane` -> the recommended lane. A workstation sets''')
io.open(GUARD, "w", encoding="utf-8", newline="\n").write(text)

import ast                                                          # noqa: E402
ast.parse(text)
print("  the guard writes `lane`; occurrences of the old name left: %d" % text.count('"agent"'))

subprocess.run(["systemctl", "restart", "litellm"], capture_output=True, text=True, timeout=300)
print("  proxy restarted")
