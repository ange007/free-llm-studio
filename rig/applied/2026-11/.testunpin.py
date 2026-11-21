"""Check the two halves of the pin recovery without touching the live policy.

The file surgery is tested on a copy: a marked pin must go, a hand-written one must stay. The decision half
(probe the replaced model, decide to lift) is exercised separately with `model-repair --dry-run` and a seeded
state file.
"""
import importlib.util
import io
import shutil
import sys

spec = importlib.util.spec_from_loader("repair", None)
repair = importlib.util.module_from_spec(spec)
exec(compile(io.open("/usr/local/bin/model-repair", encoding="utf-8").read(), "model-repair", "exec"),
     repair.__dict__)

SAMPLE = """tiers:
  code:
    want: quality

pin_head:
  # Pin written by model-repair on 2026-09-06: the tier answered neither before nor after a re-plan,
  # while `cloud-fast` passed the same tool-call probe. It is lifted as soon as the model it replaced
  # answers again — `until` is only the ceiling.
  review:
    model: cloud-fast
    until: '2026-09-07'
  # A hand-written pin, with a reason and no marker.
  reasoning:
    model: codestral
    until: '2026-09-13'

free_providers:
  - mistral
"""

path = "/tmp/pin-test.yaml"
io.open(path, "w", encoding="utf-8", newline="\n").write(SAMPLE)
repair.POLICY = path

print("removing ours (review):", repair.unpin("review"))
print("removing a hand-written one (reasoning):", repair.unpin("reasoning"))

after = io.open(path, encoding="utf-8").read()
print("--- what is left")
print(after)

import yaml
pins = yaml.safe_load(after)["pin_head"]
assert "review" not in pins, "our pin survived"
assert pins.get("reasoning", {}).get("model") == "codestral", "the hand-written pin was damaged"
assert "cloud-fast" not in after, "the removed pin left its comments behind"
assert "A hand-written pin" in after, "the surviving pin lost its explanation"
print("both halves behave: ours is gone with its comments, the hand-written one is intact")
