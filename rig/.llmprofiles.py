#!/usr/bin/env python3
"""Close finding 11 of `rig-repo-05-core-and-canvas.md`: nothing creates the canvas's LLM profiles.

Four files, and each edit is anchored on the exact text it replaces rather than on a line number
alone, so the script refuses on a tree that has moved under it instead of writing into the wrong place:

  bootstrap.sh                              /etc/rig.conf gains LITELLM_URL and CANVAS_LANES, and is
                                            topped up rather than only created (KIT_DIR never reached
                                            a fresh host either — finding 2)
  host-scripts/oh-provision                 step 5b: a per-host OH_SECRET_KEY before the canvas first
                                            starts, so `include_secrets` is ciphertext and not a
                                            gateway key in clear text on disk
  host-scripts/oh-apply-config              step 3 stops printing a false [ok] over the gap and calls
                                            `canvas-llm-profiles`, ordered before 4e
  host-scripts/canvas-agent-profiles        tolerate a missing `default` template (404 on a fresh
                                            host — this tool's own separate crash), and take
                                            `llm_profile_ref` from the active LLM profile when there
                                            is no template to copy it from (the field is
                                            `min_length=1` and has no default, so an empty template
                                            would 422)

`canvas-llm-profiles` itself is a new file, written directly rather than patched.

    python3 .llmprofiles.py            check the anchors, change nothing
    python3 .llmprofiles.py --apply    write, .bak-llmprofiles beside every file changed
"""
import ast
import os
import subprocess
import sys

SLUG = "llmprofiles"
ROOT = os.environ.get("RIG_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HS = os.path.join(ROOT, "devtools-stacks", "host-scripts")

APPLY = "--apply" in sys.argv[1:]


# ---------------------------------------------------------------- oh-apply-config

APPLY_CONFIG_OLD = '''echo "-- 3. LLM profiles --"
echo "  [ok] in canvas the profiles are held by the bridge (switch_profile) and canvas-agent-profiles;"
echo "       there is no separate step here any more \u2014 the legacy API that did it is gone."
'''

APPLY_CONFIG_NEW = '''echo "-- 3. the canvas's LLM profiles: one per gateway lane --"
# This step used to print `[ok] there is no separate step here any more`, and it was not true: nothing
# created the profiles, and a canvas without them refuses every conversation with
# `LLM profile 'default' not found` (finding 11 of rig-repo-05-core-and-canvas.md). The eight profiles
# the live rig runs on were made by hand in August and have no other origin.
#
# It runs here, before 4e, on purpose. `canvas-agent-profiles` copies an agent profile whose
# `llm_profile_ref` names one of these, `canvas-lane-follow` moves that reference between them, and the
# agent profile canvas seeds lazily on the first `GET /api/agent-profiles` takes whichever LLM profile
# is active at that moment \u2014 so the referent has to exist first or the reference dangles from birth.
/usr/local/bin/canvas-llm-profiles \\
  || err "canvas-llm-profiles did not finish \u2014 until it does, no conversation can be created"
'''


# ---------------------------------------------------------------- oh-provision

PROVISION_ANCHOR = 'step "6. bring the stacks up"\n'

PROVISION_NEW = '''step "5b. the canvas's own cipher key, in the operator's custody"
# agent-canvas encrypts every secret it stores \u2014 the LLM profiles' gateway key, every room key \u2014 with a
# Fernet key derived from OH_SECRET_KEY (compose.yaml:27).
#
# What this step is *not* for, because it was measured rather than assumed: it is not the difference
# between ciphertext and clear text. A 1.46.0 container started with no OH_SECRET_KEY at all stored the
# key as `gAAAAAB\u2026` all the same \u2014 the image's `entrypoint.sh` generates one and persists it to
# $STATE_DIR/secret-key.txt, "so the image never runs with a known default".
#
# What it is for is custody. A key the image keeps inside its own state directory is one no operator
# can see or rotate, `stacks-backup` does not collect, and \u2014 the part that bites \u2014 a recreated state
# directory replaces with a new one, at which point every secret stored under the old key is
# unreadable. Pinning it in .env (0600) makes that failure impossible, and it must be there before the
# container first starts.
#
# So: adopt the key the canvas already uses if there is one, generate one only when there is neither.
# Never replace a key in use. That ordering is the whole correctness of this step.
CANVAS_ENV=$STACKS_DIR/agent-canvas/.env
CANVAS_SECRET_FILE=/root/.openhands-canvas/agent-canvas/secret-key.txt
if [ ! -d "$STACKS_DIR/agent-canvas" ]; then
  echo "  skipped: no $STACKS_DIR/agent-canvas (not in the mirror)"
elif [ -f "$CANVAS_ENV" ] && grep -qE '^OH_SECRET_KEY=..*' "$CANVAS_ENV"; then
  echo "  [ok] OH_SECRET_KEY is already set \u2014 left alone (a new one would orphan every stored secret)"
else
  if [ -s "$CANVAS_SECRET_FILE" ]; then
    echo "  the canvas has already generated one: adopting it, not replacing it"
  fi
  act "OH_SECRET_KEY into $CANVAS_ENV" bash -c '
    set -eu
    umask 077
    env_file=$1
    from_image=$2
    # The canvas has run here before and minted its own: that key already encrypts what is on disk, so
    # it is the only correct value to write. Generating a fresh one here would orphan all of it.
    if [ -s "$from_image" ]; then
      key=$(tr -d "\\r\\n" < "$from_image")
    else
      key=$(openssl rand -base64 32 2>/dev/null) || key=$(head -c 32 /dev/urandom | base64 | tr -d "\\n")
    fi
    [ -n "$key" ] || { echo "no source of randomness on this host"; exit 1; }
    [ -f "$env_file" ] || : > "$env_file"
    chmod 600 "$env_file"
    # An OH_SECRET_KEY line that is present but empty is what the grep above rejects, and it has to be
    # replaced rather than appended past: docker compose would take the last assignment, but two lines
    # for one secret is not a state to leave a host in.
    if grep -qE "^OH_SECRET_KEY=" "$env_file"; then
      tmp=$(mktemp) && grep -vE "^OH_SECRET_KEY=" "$env_file" > "$tmp" \\
        && cat "$tmp" > "$env_file" && rm -f "$tmp"
    fi
    printf "OH_SECRET_KEY=%s\\n" "$key" >> "$env_file"
  ' _ "$CANVAS_ENV" "$CANVAS_SECRET_FILE"
fi

'''


# ---------------------------------------------------------------- bootstrap.sh

BOOTSTRAP_OLD = '''if [ -f /etc/rig.conf ]; then
    say "already here: $(grep -c '' /etc/rig.conf) lines"
else
    root="${PROJECTS_ROOT:-$(dirname "$MIRROR_ROOT")}"
    todo "create it with PROJECTS_ROOT=$root"
    if [ "$APPLY" = 1 ]; then
        cat > /etc/rig.conf <<EOF
# What makes this rig different from another one like it. Read from both bash and python.
PROJECTS_ROOT=$root
EOF
        say "created \u2014 check it and fill in the rest per SETUP-NEW-RIG.md step 3"
    fi
fi
'''

BOOTSTRAP_NEW = '''# One place per fact, and one place that knows what the facts are. This step used to write
# PROJECTS_ROOT and nothing else, so KIT_DIR \u2014 which the live file documents and `shared-map-gen`,
# `oh-skills-lint` and `oh-hooks-apply` read \u2014 never reached a fresh host, and the gateway's address
# had no home at all: that is why `review-server.service` carries one rig's gateway as a literal into
# every host it is restored onto (findings 2 and 8 of rig-repo-05-core-and-canvas.md).
#
# A variable is added only when it is absent, and the file is appended to rather than rewritten: on a
# live rig the answers already in it are the ones to keep, and a second run is a no-op.
rig_conf_stanza() {          # rig_conf_stanza <NAME> \u2014 the prose and the line, in the file's own style
    case "$1" in
    PROJECTS_ROOT)
        echo "# The root of the project tree: the directory the projects themselves live inside. Here it is an NFS"
        echo "# mount from the application host; for somebody else it may be an ordinary directory or another mount."
        echo "PROJECTS_ROOT=$RIG_ROOT" ;;
    KIT_DIR)
        echo "# The directory with this rig's documentation and keys, inside the projects root."
        echo "KIT_DIR=free-llm" ;;
    LITELLM_URL)
        echo "# The model gateway this rig routes through \u2014 the address the core's LiteLLM answers on. Everything"
        echo "# that talks to it reads this one value: the panel, the model bench, the per-room keys and the"
        echo "# canvas's LLM profiles. Nothing can guess it, and a wrong answer here is silent rather than loud:"
        echo "# a new rig would quietly spend on somebody else's gateway. Export LITELLM_URL before running"
        echo "# bootstrap, or correct the line below \u2014 the core's install.sh prints the address at the end."
        echo "#"
        echo "# It must be an address that is routable **from inside a container**, and that is why the default"
        echo "# below is this host's own LAN address rather than 127.0.0.1 even when the gateway is local: the"
        echo "# canvas dials \\`base_url\\` from within agent-canvas, where loopback is the container itself. A"
        echo "# gateway on this very machine still needs its routable address here."
        echo "LITELLM_URL=$RIG_LITELLM_URL" ;;
    CANVAS_LANES)
        echo "# The lanes the canvas gets one LLM profile for, created by \\`canvas-llm-profiles\\`. This is"
        echo "# deliberately the core's own published list (\\`litellm/model-bootstrap\\`'s LANES) rather than a"
        echo "# second opinion about it: the gateway serves \\`litellm_proxy/<lane>\\` for each of these, so both"
        echo "# halves agree by construction. The gateway's other aliases, and the paid lanes, are routes and not"
        echo "# agents \u2014 add one here only when an agent should be able to run on it."
        echo "CANVAS_LANES=\\"reasoning code review plan fast bulk\\"" ;;
    DEFAULT_LANG)
        echo "# The language of an answer when the request itself gives no signal (empty = only mirror the"
        echo "# user's language). It does not change code, logs or quotations."
        echo "DEFAULT_LANG=uk" ;;
    esac
}

RIG_ROOT="${PROJECTS_ROOT:-$(dirname "$MIRROR_ROOT")}"
# This host's first address, not loopback — see the prose above LITELLM_URL for why that matters.
RIG_LITELLM_URL="${LITELLM_URL:-http://$(hostname -I 2>/dev/null | awk '{print $1}'):4000}"

if [ -f /etc/rig.conf ]; then
    say "already here: $(grep -c '' /etc/rig.conf) lines \u2014 only missing variables are added"
else
    todo "create /etc/rig.conf"
    if [ "$APPLY" = 1 ]; then
        {
          echo "# What makes this rig different from another one just like it. Read both from bash"
          echo "# (\\`. /etc/rig.conf\\`) and from python (\\`import rigconf\\`). An environment variable of the"
          echo "# same name overrides the value from here."
          echo "#"
          echo "# Without this file the scripts run on the values they were written with \u2014 so adding a new"
          echo "# rig comes down to these few lines rather than edits in ten places."
        } > /etc/rig.conf
    fi
fi

for v in PROJECTS_ROOT KIT_DIR LITELLM_URL CANVAS_LANES DEFAULT_LANG; do
    if [ -f /etc/rig.conf ] && grep -qE "^[[:space:]]*(export[[:space:]]+)?$v=" /etc/rig.conf; then
        continue
    fi
    todo "/etc/rig.conf: $(rig_conf_stanza "$v" | tail -1)"
    if [ "$APPLY" = 1 ]; then
        { echo; rig_conf_stanza "$v"; } >> /etc/rig.conf
    fi
done
'''

BOOTSTRAP_NOTE_OLD = 'say "does not create DNS/traefik routes, and does not clone the projects into /workspace."\n'
BOOTSTRAP_NOTE_NEW = ('say "does not create DNS/traefik routes, and does not clone the projects into /workspace."\n'
                      'say "it cannot know your gateway\'s address either: export LITELLM_URL=http://host:4000"\n'
                      'say "before this run, or correct LITELLM_URL in /etc/rig.conf afterwards."\n')


# ---------------------------------------------------------------- canvas-agent-profiles

AGENT_REQ_OLD = '''def req(url, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method,
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            raw = resp.read().decode()
        return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        print("    HTTP %s %s" % (e.code, e.read().decode()[:250]))
        raise
'''

AGENT_REQ_NEW = '''def req(url, method="GET", body=None, tolerate=()):
    """`tolerate` names the status codes that are an answer rather than a failure \u2014 a fresh host has
    no agent profiles at all, and reading one that is not there is not a reason to die."""
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method,
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            raw = resp.read().decode()
        return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        if e.code in tolerate:
            return {}
        print("    HTTP %s %s" % (e.code, e.read().decode()[:250]))
        raise
'''

AGENT_TEMPLATE_OLD = '''    template = req(BASE + "/agent-profiles/default").get("profile") or {}
    rc = 0
'''

AGENT_TEMPLATE_NEW = '''    # On a fresh host there is no `default` agent profile to copy the untouched fields from and this
    # read is a 404 \u2014 which is what actually killed this tool during the rig-repo-05 install, and it
    # has nothing to do with LLM profiles. An empty template is a fine starting point, with one
    # exception: `llm_profile_ref` is `min_length=1` with no default (sdk/profiles/agent_profile.py),
    # so a body without it is refused, and a body with the wrong one is worse \u2014 it is the dangling
    # reference that makes every conversation fail. Take it from the LLM profile the canvas says is
    # active, which `canvas-llm-profiles` has just set and `canvas-lane-follow` will later move.
    template = req(BASE + "/agent-profiles/default", tolerate=(404,)).get("profile") or {}
    if not template.get("llm_profile_ref"):
        active = req(BASE + "/profiles").get("active_profile") or ""
        if not active:
            print("  [!!] no agent-profile template and no active LLM profile to point at:"
                  " run canvas-llm-profiles first (oh-apply-config step 3)")
            return 1
        template["llm_profile_ref"] = active
        print("  [->] no `default` to copy: profiles will reference the active LLM profile %r" % active)
    rc = 0
'''


# (path, edits, guard). `guard` is text that exists only *after* this file has been patched, and it is
# not optional decoration: an edit that *replaces* its anchor is self-guarding, because a second run
# cannot find the anchor any more — but `oh-provision`'s edit is an *insertion*, which keeps its anchor
# (`step "6. …"`) intact and so re-inserts step 5b on every run. That is not hypothetical; it happened,
# and this file carried step 5b twice before the guard was added.
EDITS = [
    (os.path.join(HS, "oh-apply-config"), [(APPLY_CONFIG_OLD, APPLY_CONFIG_NEW)],
     "canvas-llm-profiles"),
    (os.path.join(HS, "oh-provision"), [(PROVISION_ANCHOR, PROVISION_NEW + PROVISION_ANCHOR)],
     'step "5b. the canvas'),
    (os.path.join(ROOT, "bootstrap.sh"), [(BOOTSTRAP_OLD, BOOTSTRAP_NEW),
                                          (BOOTSTRAP_NOTE_OLD, BOOTSTRAP_NOTE_NEW)],
     "rig_conf_stanza"),
    (os.path.join(HS, "canvas-agent-profiles"), [(AGENT_REQ_OLD, AGENT_REQ_NEW),
                                                 (AGENT_TEMPLATE_OLD, AGENT_TEMPLATE_NEW)],
     "tolerate=(404,)"),
]


def check_syntax(path, text):
    """Refuse to install something that cannot parse. Python through ast, shell through `bash -n`.

    Which is which comes from the shebang, not the name: every host script here is extensionless, and
    `canvas-agent-profiles` is python while `oh-provision` next to it is bash."""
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
