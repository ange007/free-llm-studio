# -*- coding: utf-8 -*-
"""Teach the daily watchdog to count tokens, not only requests - because some providers meter tokens.

`model-daily-cap` counts requests per model since midnight and parks a model that is over its
`model_capacity`. That covers Gemini's twenty-a-day and Groq's thousand. It does not cover LLM7, which gives
**a million tokens** a day (docs.llm7.io/limits) and starts answering `402 Insufficient balance` once they
are gone - twelve to twenty-five agent steps, so it can be spent between two passes of this timer without a
single request count looking unusual.

So the tool gains a second dimension, read from `provider_token_cap` in the policy:

* tokens today per **provider** (prompt + completion, from the same spend log), because that is how the
  allowance is metered - not per model;
* over the cap, every model of that provider is parked with the reason and the date, exactly like a request
  cap, and comes back by itself when the day rolls over;
* `--share` applies here too, so stopping at 90% is possible before the provider starts refusing.
"""
import ast
import io

TOOL = "/usr/local/bin/model-daily-cap"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(TOOL, encoding="utf-8").read())

HELPER = lf('''
def tokens_today():
    """Tokens (prompt + completion) per provider since local midnight.

    Per provider, not per model: a token allowance is metered on the account. The `model` column carries the
    route (`openrouter/x/y:free`, `nvidia_nim/...`), so the prefix is the provider - and for the ones with
    no prefix the served name is used as its own bucket.
    """
    url = env_value("DATABASE_URL")
    match = re.match(r".*://([^:]+):([^@]+)@([^:/]+):?(\\d*)/(\\S+)", url or "")
    if not match:
        return {}
    user, password, host, port, database = match.groups()
    query = ("select model, coalesce(sum(prompt_tokens),0) + coalesce(sum(completion_tokens),0) "
             "from \\"LiteLLM_SpendLogs\\" where \\"startTime\\" >= date_trunc('day', now()) "
             "and status = 'success' group by 1;")
    result = subprocess.run(["psql", "-h", host, "-p", port or "5432", "-U", user, "-d", database,
                             "-tAc", query], capture_output=True, text=True,
                            env={"PGPASSWORD": password, "PATH": "/usr/bin:/bin"})
    per_provider = {}
    for line in result.stdout.splitlines():
        if "|" not in line:
            continue
        name, number = line.rsplit("|", 1)
        try:
            used = int(number)
        except ValueError:
            continue
        route = name.strip()
        # `nvidia_nim/nvidia/x` -> nim is not the prefix; map the known ones and fall back to the first part.
        head = route.split("/")[0] if "/" in route else route
        bucket = {"nvidia_nim": "nim", "openrouter": "openrouter-free", "gemini": "google",
                  "ollama_chat": "ollama"}.get(head, head)
        per_provider[bucket] = per_provider.get(bucket, 0) + used
    return per_provider


def token_caps(policy_text):
    """`provider_token_cap` from the policy: provider -> tokens a day."""
    out = {}
    inside = False
    for line in policy_text.splitlines():
        if line.startswith("provider_token_cap:"):
            inside = True
            continue
        if inside:
            if line.startswith((" ", "\\t")):
                bare = line.strip()
                if not bare or bare.startswith("#"):
                    continue
                name, _, value = bare.partition(":")
                digits = "".join(ch for ch in value if ch.isdigit())
                if digits:
                    out[name.strip()] = int(digits)
            else:
                break
    return out


def models_of(provider):
    """Every catalogue id belonging to a provider, so a spent token allowance parks all of them."""
    try:
        catalog = json.load(io.open(CATALOG, encoding="utf-8"))
    except Exception:                                             # noqa: BLE001
        return []
    items = (catalog.get("models") or {}).get(provider) or []
    return [str(item.get("id")) for item in items if isinstance(item, dict) and item.get("id")]

''')
if "def tokens_today(" not in text:
    text = text.replace(lf("\ndef main():"), HELPER + lf("\ndef main():"), 1)
    print("  tokens_today(), token_caps() and models_of() added")

OLD = lf('''    blocked_now = set(current_blocks(policy_text))''')
NEW = lf('''    # The token dimension: a provider metered in tokens can be spent between two passes without its
    # request count looking unusual. LLM7 gives a million a day - twelve to twenty-five agent steps.
    used_tokens = tokens_today()
    for provider, cap in sorted(token_caps(policy_text).items()):
        used = used_tokens.get(provider, 0)
        if not cap:
            continue
        share = used / float(cap)
        print("   tokens today %-16s %s of %s (%.0f%%)" % (provider, used, cap, share * 100))
        if used < cap * args.share:
            continue
        blocked_already = set(current_blocks(policy_text))
        parked = 0
        for model in models_of(provider):
            key = model.split("/")[-1]
            if key in blocked_already:
                continue
            policy_text = add_block(policy_text, key, used, cap, today)
            parked += 1
        if parked:
            changed.append("%s is out of tokens for today (%s of %s): %d models parked"
                           % (provider, used, cap, parked))
            print("   %s: the day's token allowance is spent - %d models parked until it resets"
                  % (provider, parked))

    blocked_now = set(current_blocks(policy_text))''')
if "The token dimension" not in text:
    assert OLD in text, "the blocked_now line is not as expected"
    text = text.replace(OLD, NEW, 1)
    print("  the main pass enforces the token allowance")

ast.parse(text)
io.open(TOOL + ".bak-tokens", "w", encoding="utf-8").write(lf(io.open(TOOL, encoding="utf-8").read()))
io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
print("  model-daily-cap parses")
