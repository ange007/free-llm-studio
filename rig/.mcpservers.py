#!/usr/bin/env python3
"""Close the last gap of proof 2 in `rig-repo-05-core-and-canvas.md`: nothing configures the canvas's
MCP servers, so a fresh rig's own panel cannot open a room.

    POST /api/conversations -> 422
    {"detail":{"message":"MCP server ref(s) not present in the user's MCP config: 'serverkit'",
               "dangling_mcp_server_refs":["serverkit"]}}

Two files, and `canvas-mcp-servers` itself is new and written directly rather than patched:

  bootstrap.sh                   /etc/rig.conf gains SK_MCP_URL and WEBSEARCH_MCP_URL — the two MCP
                                 addresses that differ between rigs, beside LITELLM_URL which has the
                                 same container-routability trap for the same reason
  host-scripts/oh-apply-config   step 3b calls `canvas-mcp-servers`, ordered after step 3 and before
                                 4e: `canvas-agent-profiles` writes `mcp_server_refs` naming these
                                 servers, and the canvas checks that reference when the panel creates
                                 a conversation with the `default` profile

Each edit is anchored on the exact text it replaces, and each declares a guard string that exists only
*after* it has been applied — the trap `.llmprofiles.py` fell into was an insertion whose anchor
survived it, so a second `oh-provision` run inserted step 5b twice. Both edits here are replacements
and so self-guarding as well, but the guard is declared regardless: being self-guarding by accident of
the anchor's shape is not a property to rely on.

    python3 .mcpservers.py            check the anchors, change nothing
    python3 .mcpservers.py --apply    write, .bak-mcpservers beside every file changed
"""
import ast
import os
import subprocess
import sys

SLUG = "mcpservers"
ROOT = os.environ.get("RIG_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HS = os.path.join(ROOT, "devtools-stacks", "host-scripts")

APPLY = "--apply" in sys.argv[1:]


# ---------------------------------------------------------------- bootstrap.sh

# 1. the two stanzas, inserted ahead of DEFAULT_LANG so the file keeps its own order: the facts about
#    this rig's addresses together, the preference last.
BOOTSTRAP_STANZA_OLD = '''    DEFAULT_LANG)
        echo "# The language of an answer when the request itself gives no signal (empty = only mirror the"
'''

BOOTSTRAP_STANZA_NEW = '''    SK_MCP_URL)
        echo "# The serverkit MCP endpoint — the tool set an agent reaches the application host through. It is"
        echo "# this host's own \\`serverkit-mcp\\` stack (compose publishes 8933), but the address has to be the"
        echo "# routable one rather than a service name: \\`agent-canvas\\` sits on \\`proxy_default\\` and"
        echo "# \\`serverkit-mcp\\` on its own network, so \\`getent hosts serverkit-mcp\\` inside the canvas answers"
        echo "# nothing. Same trap as LITELLM_URL, same reason — the URL is dialled from inside a container."
        echo "#"
        echo "# The name is not new: \\`oh-telegram/compose.yaml\\`, \\`bridge.py\\` and \\`oh-verify-infra\\` already read"
        echo "# SK_MCP_URL and each falls back to a literal address of one particular rig. This is where that"
        echo "# answer belongs, and \\`canvas-mcp-servers\\` registers it with the canvas from here."
        echo "SK_MCP_URL=$RIG_SK_MCP_URL" ;;
    WEBSEARCH_MCP_URL)
        echo "# The private web-search MCP (the \\`websearch-mcp\\` stack in front of searxng, compose publishes"
        echo "# 8937). Routable address for the same reason as SK_MCP_URL: it sits on \\`searxng_default\\`, which"
        echo "# the canvas is not on. \\`context7\\` and \\`conversation\\` are deliberately not here — one is a public"
        echo "# endpoint identical on every rig, the other a docker service name fixed by our own compose file."
        echo "WEBSEARCH_MCP_URL=$RIG_WEBSEARCH_MCP_URL" ;;
    DEFAULT_LANG)
        echo "# The language of an answer when the request itself gives no signal (empty = only mirror the"
'''

# 2. the derivation, beside LITELLM_URL's and with the same reasoning about loopback.
BOOTSTRAP_DERIVE_OLD = '''RIG_LITELLM_URL="${LITELLM_URL:-http://$(hostname -I 2>/dev/null | awk '{print $1}'):4000}"
'''

BOOTSTRAP_DERIVE_NEW = '''RIG_LITELLM_URL="${LITELLM_URL:-http://$(hostname -I 2>/dev/null | awk '{print $1}'):4000}"
# The MCP stacks run on this host by construction — `oh-provision` brings them up here — so their
# addresses are this host's, on the ports our own compose files publish. Derived rather than asked for,
# and overridable by exporting either name before this run.
RIG_HOST_ADDR="$(hostname -I 2>/dev/null | awk '{print $1}')"
RIG_SK_MCP_URL="${SK_MCP_URL:-http://$RIG_HOST_ADDR:8933/mcp}"
RIG_WEBSEARCH_MCP_URL="${WEBSEARCH_MCP_URL:-http://$RIG_HOST_ADDR:8937/mcp}"
'''

# 3. the list the loop walks.
BOOTSTRAP_LOOP_OLD = 'for v in PROJECTS_ROOT KIT_DIR LITELLM_URL CANVAS_LANES DEFAULT_LANG; do\n'
BOOTSTRAP_LOOP_NEW = ('for v in PROJECTS_ROOT KIT_DIR LITELLM_URL CANVAS_LANES SK_MCP_URL '
                      'WEBSEARCH_MCP_URL DEFAULT_LANG; do\n')


# ---------------------------------------------------------------- oh-apply-config

APPLY_CONFIG_OLD = '''/usr/local/bin/canvas-llm-profiles \\
  || err "canvas-llm-profiles did not finish — until it does, no conversation can be created"

echo "-- 4. the condenser and the built-in critic --"
'''

APPLY_CONFIG_NEW = '''/usr/local/bin/canvas-llm-profiles \\
  || err "canvas-llm-profiles did not finish — until it does, no conversation can be created"

echo
echo "-- 3b. the canvas's MCP servers: the tool sets the agent profiles name --"
# There was no MCP step here at all, and `agent_settings.mcp_config` is `{}` on a fresh host. The four
# servers the live rig runs on were configured by hand in August — no repository, no mirror, no
# installer — which is the same shape the LLM profiles were in, found the same way: a fresh rig
# dispatching from its own panel was refused with
#   422 {"dangling_mcp_server_refs":["serverkit"]}
# because `canvas-agent-profiles` writes `mcp_server_refs: ["serverkit"]` into `default`, and `default`
# is the profile the panel dispatches with. A room opens with `lite`, which names none, and that is the
# only reason the earlier proof got as far as it did.
#
# Before 4e, for the same reason step 3 is: the referent has to exist before the reference is written.
/usr/local/bin/canvas-mcp-servers \\
  || err "canvas-mcp-servers did not finish — a conversation on the \`default\` profile will be refused"

echo "-- 4. the condenser and the built-in critic --"
'''


# (path, edits, guard). The guard is text that exists only after this file has been patched.
EDITS = [
    (os.path.join(ROOT, "bootstrap.sh"),
     [(BOOTSTRAP_STANZA_OLD, BOOTSTRAP_STANZA_NEW),
      (BOOTSTRAP_DERIVE_OLD, BOOTSTRAP_DERIVE_NEW),
      (BOOTSTRAP_LOOP_OLD, BOOTSTRAP_LOOP_NEW)],
     "RIG_SK_MCP_URL"),
    (os.path.join(HS, "oh-apply-config"), [(APPLY_CONFIG_OLD, APPLY_CONFIG_NEW)],
     "canvas-mcp-servers"),
]


def check_syntax(path, text):
    """Refuse to install something that cannot parse. Python through ast, shell through `bash -n`.

    Which is which comes from the shebang, not the name: every host script here is extensionless."""
    if path.endswith(".py") or text.startswith("#!") and "python" in text.splitlines()[0]:
        ast.parse(text)
        return "ast.parse ok"
    proc = subprocess.run(["bash", "-n", "-"], input=text.encode(),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if proc.returncode:
        raise SyntaxError("bash -n: " + proc.stdout.decode()[:400])
    return "bash -n ok"


def write(path, text):
    tmp = path + ".tmp-" + SLUG
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def main():
    rc = 0
    for path, pairs, guard in EDITS:
        name = os.path.relpath(path, ROOT)
        with open(path, encoding="utf-8", newline="") as fh:
            before = fh.read()
        if guard in before:
            print("  %s: already patched (%r present) — skipped" % (name, guard))
            continue
        text = before
        for old, new in pairs:
            found = text.count(old)
            if found != 1:
                print("  [!!] %s: anchor appears %d times, expected 1:\n        %s"
                      % (name, found, old.splitlines()[0][:100]))
                rc = 1
                text = None
                break
            at = text.index(old)
            line = text[:at].count("\n") + 1
            print("  %s: line %d, %d -> %d lines"
                  % (name, line, old.count("\n"), new.count("\n")))
            text = text.replace(old, new, 1)
        if text is None or text == before:
            continue
        try:
            print("       %s" % check_syntax(path, text))
        except (SyntaxError, OSError) as error:
            print("  [!!] %s: %s" % (name, str(error)[:300]))
            rc = 1
            continue
        if not APPLY:
            print("       [ ? ] would write (%d -> %d bytes)" % (len(before), len(text)))
            continue
        bak = path + ".bak-" + SLUG
        if not os.path.exists(bak):
            write(bak, before)
        write(path, text)
        print("       [ -> ] written, %s kept" % os.path.basename(bak))
    return rc


if __name__ == "__main__":
    sys.exit(main())
