"""Guard: a decision the rig makes in more than one place is made in one - the room create body, the spend header, the lane to
model string, the configuration read.

docs/TASKS/proposed/rig-core-2026-10-07-every-flow-has-one-builder.md, step 0. Two builders made a conversation-create request
(the bridge's and the panel's), two built the spend header, three turned a lane name into a model string, and about six scripts
read /etc/rig.conf with a parser of their own beside an env-only core. They disagreed, and the disagreement was live (a panel
room that lost its worker profile whenever a standing instruction was set; an heir that spent on the shared key).

STRICT since step 8 (2026-11-10; it was a ratchet over `tests/flow-builders-ratchet.json` from step 0): a category may occur only in the
files `OWNERS` names for it, each with the reason it is the owner or cannot reach the owner (a container or sandbox that carries no rigcore,
a core file, a hypervisor tool kept self-contained). Any other file with an occurrence fails, and so does an owner entry whose file no
longer has one (the allow-list never outlives its reason). Comments and docstrings do not count: a sentence about the header is no builder.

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
import ast
import io
import os
import re
import tokenize

import conftest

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

NO_RIGCORE_SANDBOX = "runs in the agent sandbox image (/usr/local/lib/rig), which carries no rigcore"
NO_RIGCORE_CANVAS = "runs inside the OpenHands container from the read-only rig-tools mount, which carries no rigcore"
CONTAINER_ENV = "a stack container: rig-stack-env writes its environment from /etc/rig.conf; it has no rigconf inside"
HV_SELF_CONTAINED = ("a hypervisor tool kept self-contained on purpose (backup, self-update, the guest-id table): it must run when the shared "
                     "libraries in /usr/local/lib are missing or broken, since it is what restores them")
APP_ROOT_OVERRIDE = ("a one-off environment override of the APP host's projects root; rigconf's PROJECTS_ROOT is the devtools host's view, so "
                     "rigconf.get would read the wrong root (the default is rigconf.app_host_projects_root)")
CORE = "a core file (the pinned copy at core/, read-only here): the core takes its settings from its environment and hooks.env by design"
OWNERS = {
    "create": {
        "devtools-stacks/rig-core/rigcore/dispatch.py": "the owner: the one create body (create_room) and the one switch_llm request",
        "devtools-stacks/rig-core/rigcore/canvas.py": "the canvas transport: the sandbox GET/POST helpers under /api/conversations/<id>, no create body",
        "devtools-stacks/host-scripts/rig-update": "the post-install smoke test makes one throwaway conversation and deletes it (the hypervisor, no rigcore)",
    },
    "spend_header": {
        "devtools-stacks/rig-core/rigcore/common/spendmeta.py": "the owner: SPEND_HEADER and spend_metadata, the one builder",
        "devtools-stacks/canvas-workspace/ai_command.py": NO_RIGCORE_SANDBOX,
        "devtools-stacks/canvas-workspace/rig-tools/canvas_ui_tool.py": NO_RIGCORE_CANVAS,
        "devtools-stacks/snippet-mcp/write_code.py": "the snippet-mcp container, which carries no rigcore",
    },
    "lane_model": {
        "devtools-stacks/canvas-workspace/rig-tools/canvas_ui_tool.py": NO_RIGCORE_CANVAS,
    },
    "env_conf_key": {
        "core/litellm/model-prune": CORE,
        "devtools-stacks/app-host-scripts/proj-test": APP_ROOT_OVERRIDE,
        "devtools-stacks/host-scripts/rig-tree-skeletons": APP_ROOT_OVERRIDE,
        "devtools-stacks/canvas-workspace/ai_command.py": NO_RIGCORE_SANDBOX,
        "devtools-stacks/conversation-mcp/server.py": CONTAINER_ENV,
        "devtools-stacks/snippet-mcp/server.py": CONTAINER_ENV,
        "devtools-stacks/host-scripts/oh-workspace-scan.py": "runs inside the canvas container that owns /workspace, which has no rigconf",
    },
    "rig_conf_open": {
        "devtools-stacks/host-scripts/rig-backup": HV_SELF_CONTAINED,
        "devtools-stacks/host-scripts/rig-hv-pull": HV_SELF_CONTAINED,
        "devtools-stacks/host-scripts/rigguests.py": HV_SELF_CONTAINED,
        "devtools-stacks/app-host-scripts/projects-root-watch": ("the app host's projects watch: it reads a whole set of its keys at once from a "
                                                                 "file it may be pointed elsewhere (PWATCH_CONF) for its own tests and dry runs"),
    },
}


def code_only(text):
    """The source with its comments and docstrings blanked (same line count): only code counts. Not Python, or not parsable: as it is."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return text
    lines = text.splitlines(True)
    drop = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            drop.update(range(node.lineno, (node.end_lineno or node.lineno) + 1))
    cuts = {}
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT:
                cuts[tok.start[0]] = tok.start[1]
    except (tokenize.TokenError, IndentationError):
        pass
    out = []
    for number, line in enumerate(lines, 1):
        if number in drop:
            out.append("\n")
        elif number in cuts:
            out.append(line[:cuts[number]] + "\n")
        else:
            out.append(line)
    return "".join(out)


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
                text = code_only(handle.read())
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


def test_a_decision_is_made_in_its_one_place():
    found = scan()
    stray, stale = [], []
    for category, rows in found.items():
        owners = OWNERS.get(category) or {}
        stray += ["%s %s: %d" % (category, rel, n) for rel, n in sorted(rows.items()) if rel not in owners]
    for category, owners in OWNERS.items():
        stale += ["%s %s" % (category, rel) for rel in owners if rel not in (found.get(category) or {})]
    assert not stray, ("a second builder of a decision the rig already makes in one place - a conversation-create body belongs to "
                       "rigcore.dispatch.create_room, a spend header to rigcore.common.spendmeta.spend_metadata, a lane's model string to "
                       "rigcore.common.ladder.lane_model, and a setting to rigcore.common.config.get / rigconf:\n  " + "\n  ".join(stray))
    assert not stale, "an owner entry whose file no longer has the occurrence - drop it from OWNERS:\n  " + "\n  ".join(stale)


def test_comments_and_docstrings_are_not_builders():
    text = 'def f():\n    """a `x-litellm-spend-logs-metadata` note"""\n    return 1  # "/conversations"\n'
    assert not HEADER_RE.search(code_only(text)) and not CREATE_RE.search(code_only(text))
    assert HEADER_RE.search(code_only('H = {"x-litellm-spend-logs-metadata": 1}\n'))
