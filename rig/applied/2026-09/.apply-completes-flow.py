# -*- coding: utf-8 -*-
"""Make `apply` finish the job, instead of leaving three commands for somebody to remember.

Adding a provider from the panel wrote the key and the limits and stopped there - which meant the provider
existed and served nothing, because a basket has to be discovered and the policy has to learn whether the
thing costs money. Three steps a person had to know about, on a host they were not supposed to need.

Now `apply` does the rest, in the order that cannot go wrong:

1. the key and the limits (as before);
2. **register it** - `free_providers` or `paid: false` according to the registry. This is the money step and
   it happens before anything can route there: a paid provider absent from `paid` is spent as if free;
3. **discover** its models into a basket, so there is something to route to;
4. **propose** a plan and report what would change - and stop. The routing decision stays a person's:
   `model-plan --apply --write` is one command away, and the result file says so.

Nothing here enables a paid provider. It arrives switched off, in writing.
"""
import ast
import io

TOOL = "/usr/local/bin/provider-apply"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(TOOL, encoding="utf-8").read())

HELPER = lf('''
def register(provider, item):
    """Teach the policy whether this provider costs money, before anything can route to it."""
    basket = item.get("allowance") or provider
    try:
        import yaml
        text = io.open(POLICY, encoding="utf-8").read()
        policy = yaml.safe_load(text) or {}
    except Exception as error:                                    # noqa: BLE001
        return "the policy could not be read: %s" % str(error)[:80]

    if item.get("free"):
        if basket in (policy.get("free_providers") or []):
            return None
        block = re.search(r"^free_providers:\\n((?:  - .*\\n|\\n)*)", text, re.M)
        entry = "  - %s\\n" % basket
        text = (text.replace(block.group(0), block.group(0).rstrip("\\n") + "\\n" + entry, 1)
                if block else text.rstrip("\\n") + "\\n\\nfree_providers:\\n" + entry)
        note = "free_providers += %s" % basket
    else:
        if basket in (policy.get("paid") or {}):
            return None
        block = re.search(r"^paid:\\n((?:  .*\\n|\\n)*)", text, re.M)
        # Off. Known to cost money and not enabled by adding it - that decision is separate and deliberate.
        entry = "  %s: false\\n" % basket
        text = (text.replace(block.group(0), block.group(0).rstrip("\\n") + "\\n" + entry, 1)
                if block else text.rstrip("\\n") + "\\n\\npaid:\\n" + entry)
        note = "paid += %s (off)" % basket

    io.open(POLICY + ".bak-register", "w", encoding="utf-8").write(
        io.open(POLICY, encoding="utf-8").read())
    io.open(POLICY, "w", encoding="utf-8", newline="\\n").write(text)
    return note


def discover(provider):
    """Ask the provider what it serves and write the basket. Returns a line for the result file."""
    result = subprocess.run(["bash", "-lc",
                             "set -a; . /etc/litellm/.env; set +a; provider-discover %s --write"
                             % provider.replace("'", "")],
                            capture_output=True, text=True, timeout=600)
    lines = [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]
    return lines[0] if lines else ((result.stderr or "").strip()[:100] or "discovery said nothing")

''')
if "def register(" not in text:
    text = text.replace(lf("\ndef handle("), HELPER + lf("\ndef handle("), 1)
    print("  register() and discover() added")

OLD = lf('''        catalogue, _ = catalogue_refresh()
        out["catalogue"] = catalogue
        out["did"].append("catalogue refreshed; run `model-plan --apply --write` to route to it")''')
NEW = lf('''        note = register(provider, item)
        if note:
            out["did"].append(note)
        out["did"].append("discovery: " + discover(provider))
        plan, _ = plan_check()
        out["plan"] = plan
        out["did"].append("a plan was proposed; `model-plan --apply --write` on the gateway installs it")''')
if "discovery: " not in text:
    assert OLD in text, "the apply branch is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  apply registers, discovers and proposes")

ast.parse(text)
io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
print("  provider-apply parses")
