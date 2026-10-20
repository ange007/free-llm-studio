# -*- coding: utf-8 -*-
"""Repair the note whose backticked words were eaten in transit, and say what the note is for.

The text went through a double-quoted shell string, where a backtick means "run this" - so
`led by the pinned minimax` and `reasoning` were executed as commands and replaced by nothing. That is the
third time this shell has quietly edited a patch, and the rule stands: transfer the file, do not inline it.
"""
import io

POLICY = "/etc/litellm/providers.yaml"
text = io.open(POLICY, encoding="utf-8").read()

BROKEN = """  #  for all four), and that is exactly what broke the lanes: through NIM
  # that model answers 429 to nearly every call, so code/review/reasoning measured dead for three
  # hours and the three rooms on  froze mid-run at 21:25. A pin is only as good as the
"""
FIXED = """  # `led by the pinned minimax` for all four), and that is exactly what broke the lanes: through NIM
  # that model answers 429 to nearly every call, so code/review/reasoning measured dead for three
  # hours and the three rooms on `reasoning` froze mid-run at 21:25. A pin is only as good as the
"""
if BROKEN not in text:
    print("  the note is not in the broken shape - leaving it alone")
else:
    io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text.replace(BROKEN, FIXED, 1))
    print("  the note reads properly again")

import yaml                                                        # noqa: E402 - after the edit on purpose
data = yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
print("  the policy parses; pins=%s deny=%d unfit=%s"
      % (data.get("pin_head"), len(data.get("deny") or {}), list((data.get("agent_unfit") or {}))))
