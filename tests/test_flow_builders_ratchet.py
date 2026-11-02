"""Guard: a decision the rig makes in more than one place is made in one - the room create body, the spend header, the lane to
model string, the configuration read.

docs/TASKS/proposed/rig-core-2026-10-07-every-flow-has-one-builder.md, step 0. Two builders made a conversation-create request
(the bridge's and the panel's), two built the spend header, three turned a lane name into a model string, and about six scripts
read /etc/rig.conf with a parser of their own beside an env-only core. They disagreed, and the disagreement was live (a panel
room that lost its worker profile whenever a standing instruction was set; an heir that spent on the shared key).

A RATCHET, like `test_persisted_writes_ratchet`: `tests/flow-builders-ratchet.json` holds, per category and file, how many
occurrences are left. The test fails when a count rises, when a file with a count appears that is not in the baseline, and when
a count FALLS without the baseline being lowered, so the number only goes down. Regenerate after fixing a file:
`FLOW_BUILDERS_RATCHET_WRITE=1 pytest tests/test_flow_builders_ratchet.py`.

Categories (each counted as text, per file, over the python files of `devtools-stacks/**`; one-off `rig/*.py` patch scripts and
tests are out):
  create       the literal `"/conversations"` / `"/api/conversations"` (the create route) and `/switch_llm` (the LLM body)
  spend_header the literal `x-litellm-spend-logs-metadata`
  lane_model   a lane name glued to `litellm_proxy/` (`"litellm_proxy/" + x`, `litellm_proxy/%s`) or swapped into a model string
               with `re.sub(r"[^/]+$", ...)`
  env_conf_key `os.environ.get("K")` / `os.environ["K"]` / `os.getenv("K")` for a key `rig.conf.example` names, outside
               `rigcore/common/config.py` and `rigconf.py`, the two readers
  rig_conf_open the quoted literal `"/etc/rig.conf"` in python outside `rigconf.py` (a private parser of the file)
"""
# slot-test: reads every source file
import json
import os
import re

import conftest

BASELINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "flow-builders-ratchet.json")
ROOT = "devtools-stacks"
SKIP_DIRS = {"__pycache__", "node_modules", ".git", ".venv"}
EXAMPLE = os.path.join(ROOT, "host-scripts", "rig.conf.example")
CONF_READERS = {
    "devtools-stacks/rig-core/rigcore/common/config.py",       # the resolver: environment, then /etc/rig.conf, then a default
    "devtools-stacks/host-scripts/rigconf.py",                 # the one reader of the file on a host
}
CREATE_RE = re.compile(r"""["'](?:/api)?/conversations["']|/switch_llm""")
HEADER_RE = re.compile(r"x-litellm-spend-logs-metadata")
LANE_MODEL_RE = re.compile(r"""["']litellm_proxy/["']\s*\+|litellm_proxy/%s|re\.sub\(\s*r["']\[\^/\]\+\$["']""")
RIG_CONF_RE = re.compile(r"""["']/etc/rig\.conf["']""")
KEY_LINE = re.compile(r"^#?\s*([A-Z][A-Z0-9_]{2,})=")


def _is_python(path):
    if path.endswith(".py"):
        return True
    if os.path.splitext(path)[1]:
        return False
    try:
        with open(path, "rb") as handle:
            first = handle.readline(200)
    except OSError:
        return False
    return first.startswith(b"#!") and b"python" in first


def _files():
    # the rig's own code, and the gateway of the pinned core (core/litellm, core/lib: what sat in devtools-stacks/litellm before the pin)
    for base in (os.path.join(conftest.REPO_ROOT, ROOT), conftest.GATEWAY_DIR, conftest.GATEWAY_LIB):
        for folder, dirs, names in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for name in sorted(names):
                path = os.path.join(folder, name)
                if ".bak" not in name and _is_python(path):
                    yield os.path.relpath(path, conftest.REPO_ROOT).replace(os.sep, "/"), path


def conf_keys():
    """The names `rig.conf.example` carries, commented examples included."""
    with open(os.path.join(conftest.REPO_ROOT, EXAMPLE), encoding="utf-8") as handle:
        return sorted({m.group(1) for m in (KEY_LINE.match(line) for line in handle) if m})


def scan():
    """`{category: {file: occurrences}}` over the repository."""
    keys = conf_keys()
    env_re = re.compile(r"""(?:os\.environ(?:\.get\(|\[)|os\.getenv\()\s*["'](%s)["']""" % "|".join(map(re.escape, keys)))
    found = {"create": {}, "spend_header": {}, "lane_model": {}, "env_conf_key": {}, "rig_conf_open": {}}
    for rel, path in _files():
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        counts = {"create": len(CREATE_RE.findall(text)), "spend_header": len(HEADER_RE.findall(text)),
                  "lane_model": len(LANE_MODEL_RE.findall(text))}
        if rel not in CONF_READERS:
            counts["env_conf_key"] = len(env_re.findall(text))
            counts["rig_conf_open"] = len(RIG_CONF_RE.findall(text))
        for category, n in counts.items():
            if n:
                found[category][rel] = n
    return found


def test_a_decision_is_not_made_in_a_second_place():
    found = scan()
    if os.environ.get("FLOW_BUILDERS_RATCHET_WRITE"):
        with open(BASELINE, "w", encoding="utf-8") as handle:
            json.dump({"total": sum(sum(v.values()) for v in found.values()), "files": found}, handle, indent=0, sort_keys=True)
            handle.write("\n")
    with open(BASELINE, encoding="utf-8") as handle:
        baseline = json.load(handle)["files"]
    rose, fell = [], []
    for category, rows in found.items():
        was = baseline.get(category) or {}
        rose += ["%s %s: %d, baseline %d" % (category, rel, n, was.get(rel, 0)) for rel, n in rows.items() if n > was.get(rel, 0)]
    for category, was in baseline.items():
        rows = found.get(category) or {}
        fell += ["%s %s: %d, baseline %d" % (category, rel, rows.get(rel, 0), n) for rel, n in was.items() if rows.get(rel, 0) < n]
    assert not rose, ("a second builder of a decision the rig already makes in one place - a conversation-create body belongs to "
                      "rigcore.dispatch.create_room, a spend header to rigcore.gateway.spend_metadata, a lane's model string to "
                      "rigcore.common.ladder.lane_model, and a setting to rigcore.common.config.get / rigconf:\n  " + "\n  ".join(rose))
    assert not fell, ("fewer occurrences than the baseline - lower tests/flow-builders-ratchet.json "
                      "(FLOW_BUILDERS_RATCHET_WRITE=1):\n  " + "\n  ".join(fell))
