# -*- coding: utf-8 -*-
"""Three corrections the clean-host run earned, in the order it hit them.

1. **The spend log is not free.** `DATABASE_URL` makes LiteLLM load Prisma, which `litellm[proxy]` does not
   bring - so the gateway died on `ModuleNotFoundError: No module named 'prisma'` with a perfectly good
   config. The database now costs an explicit `--with-db` (and installs prisma with it); without it the
   gateway starts in minutes and the four watchdogs that read the spend log say what they are missing.
2. **`model-plan` cannot plan on a clean host, and should not have to.** Every tier reported "0 models pass
   the conditions" - on a fresh catalogue there are no ratings, no measured latency and no tool-call rates
   to sort by - and then it crashed on the config it expected to already exist. The installer now falls back
   to `model-bootstrap`, which writes a config from what the providers *claim*, and says so.
3. **The heads reason out loud.** The first answer through the bootstrap config was a model's whole thinking
   process as the message content. `strip_thinking.py` already fixes that and travels in the core, so the
   bootstrap config wires it as a callback.
"""
import ast
import io

INSTALL = "/mnt/mega/free-llm/install.sh"
BOOTSTRAP = "/mnt/mega/free-llm/devtools-stacks/litellm/model-bootstrap"

# ---------------------------------------------------------------- install.sh
text = io.open(INSTALL, encoding="utf-8").read()

OLD = """UNATTENDED=0
WITH_DB=1"""
NEW = """UNATTENDED=0
# Off by default: `DATABASE_URL` makes LiteLLM load Prisma, which is a separate install and a migration on
# boot. A first run should produce a working gateway in minutes; the spend log - and the watchdogs that read
# it - is a deliberate second step.
WITH_DB=0"""
if "Off by default: `DATABASE_URL`" not in text:
    assert OLD in text, "the flags block is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  the database is opt-in")

OLD = """        --no-db) WITH_DB=0 ;;"""
NEW = """        --no-db) WITH_DB=0 ;;
        --with-db) WITH_DB=1 ;;"""
if "--with-db) WITH_DB=1" not in text:
    assert OLD in text, "the argument loop is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  --with-db added")

OLD = """PKGS="python3 python3-pip python3-venv python3-yaml curl jq openssl"
[ "$WITH_DB" = "1" ] && PKGS="$PKGS postgresql\""""
NEW = """PKGS="python3 python3-pip python3-venv python3-yaml curl jq openssl"
[ "$WITH_DB" = "1" ] && PKGS="$PKGS postgresql\""""
# (unchanged, but the litellm install has to bring prisma when the DB is wanted)
OLD2 = """    uv tool install "litellm[proxy]" >/dev/null 2>&1 || die "litellm could not be installed\""""
NEW2 = """    if [ "$WITH_DB" = "1" ]; then
        # Prisma is what LiteLLM uses for the spend log, and it is not part of `[proxy]`: without it the
        # proxy refuses to start as soon as DATABASE_URL is set.
        uv tool install "litellm[proxy]" --with prisma >/dev/null 2>&1 || die "litellm could not be installed"
    else
        uv tool install "litellm[proxy]" >/dev/null 2>&1 || die "litellm could not be installed"
    fi"""
if "Prisma is what LiteLLM uses" not in text:
    assert OLD2 in text, "the litellm install line is not as expected"
    text = text.replace(OLD2, NEW2, 1)
    print("  prisma travels with the database option")

OLD = """step "the routes"
if [ -x "$PREFIX/bin/model-plan" ]; then
    "$PREFIX/bin/model-plan" --apply --write 2>&1 | grep -iE "Wrote|restart|led by" | tail -4 | sed 's/^/   /'
else
    note "model-plan is not in the tree; write $ETC/config.yaml by hand"
fi"""
NEW = """step "the routes"
if [ -x "$PREFIX/bin/model-plan" ] && [ -f "$ETC/config.yaml" ]; then
    "$PREFIX/bin/model-plan" --apply --write 2>&1 | grep -iE "Wrote|restart|led by" | tail -4 | sed 's/^/   /'
fi
if [ ! -f "$ETC/config.yaml" ]; then
    # Nothing has been measured yet, so there is nothing for the planner to sort by: every tier reports
    # "0 models pass the conditions". `model-bootstrap` writes a config from what the providers claim, and
    # `model-guard` replaces those claims with measurements within the hour.
    note "nothing measured yet - writing a starter config from what the providers claim"
    "$PREFIX/bin/model-bootstrap" 2>&1 | tail -9 | sed 's/^/   /'
fi
[ -f "$ETC/config.yaml" ] || die "no config was produced. $PREFIX/bin/model-bootstrap --show says why"'"""
if "nothing measured yet" not in text:
    assert OLD in text, "the routes step is not as expected"
    text = text.replace(OLD, NEW.rstrip("'"), 1)
    print("  the installer falls back to model-bootstrap")

io.open(INSTALL, "w", encoding="utf-8", newline="\n").write(text)

# ---------------------------------------------------------------- model-bootstrap: the thinking hook
text = io.open(BOOTSTRAP, encoding="utf-8").read()
OLD = """        "general_settings": {"master_key": "os.environ/LITELLM_MASTER_KEY"},
    }"""
NEW = """        "general_settings": {"master_key": "os.environ/LITELLM_MASTER_KEY"},
    }

    # The free heads reason out loud: the first answer through a bootstrap config was a model's entire
    # thinking process as the message content. `strip_thinking.py` travels with the core and fixes exactly
    # that, so it is wired here when it is present.
    hook = "/etc/litellm/strip_thinking.py"
    if os.path.exists(hook):
        config["litellm_settings"] = {"callbacks": ["strip_thinking.handler"]}
        say("  strip_thinking is wired: the heads reason out loud and it takes that out of the answer")
    else:
        say("  strip_thinking.py is not in /etc/litellm - answers may contain the model's thinking")"""
if "reason out loud" not in text:
    assert OLD in text, "the config block is not as expected"
    text = text.replace(OLD, NEW, 1)
    ast.parse(text)
    io.open(BOOTSTRAP, "w", encoding="utf-8", newline="\n").write(text)
    print("  model-bootstrap wires strip_thinking when it is there")
