#!/usr/bin/env python3
"""Decide a deployment's headers by the endpoint that serves it, not by the label it is filed under.

Measurement that justifies this (LXC 104, 2026-09-13):

  * `journalctl -u litellm --since "3 days ago" | grep -c "missing x-opencode-session"` -> **51**, every
    one of them `original_model_group=ox-alpha`, and `ox-alpha` has no fallback group, so all 51 reached
    the caller as `400 BadRequestError`.
  * of the 22 deployments in `/etc/litellm/config.yaml` whose `api_base` is on `opencode.ai`, 21 carry
    `extra_headers: {x-opencode-session: ...}` and exactly one - `ox-alpha` - carries none.
  * `ox-alpha` is in no catalogue: `model-catalog.json` has zero entries matching it. It is a
    hand-written `model_list` entry, and `model-plan`'s `ours()` (the predicate that decides what a
    replan rewrites) matches only a plan alias or `<alias>-fbN`, so `ox-alpha` is preserved verbatim on
    every replan and `as_entry()` - the only caller of `EXTRA_HEADERS` - never runs for it.
  * `providers.yaml:275` `stealth/ox-alpha: the free window ended 2026-08-24` sits inside the `deny:`
    block (`deny:` opens at line 164, the next top-level key `chain_depth:` is at 362). It is a deny
    rule, not a provider label; there is no `stealth` label to correct, and `PREFIX` has no `stealth`
    key, so nothing could have been generated under one.

So the repair is neither a relabel nor a special case. `EXTRA_HEADERS.get(item["provider"])` asks a
question only a *generated* deployment can answer. The address in `api_base` is the thing that actually
decides which headers the request needs, and every deployment has one however it got into the config.

Three edits to `/usr/local/bin/model-plan`:

  1. `EXTRA_HEADERS` (keyed on the provider label) becomes `serving_headers(api_base)` (keyed on the
     endpoint host). One implementation, because two would diverge.
  2. `as_entry()` calls it with the base it just set.
  3. `deployments_missing_serving_headers(cfg)` runs in the write path beside
     `deployments_without_a_key(cfg)` - whose docstring already states the principle this needs: "the
     only one that sees every route into `cfg`: a chain the planner built, an entry kept from the live
     config, and a head pinned in `providers.yaml`". `ox-alpha` is the second of those three.

Then the live `/etc/litellm/config.yaml` is healed once with the function just installed, and the proxy
is reloaded through `litellm-reload`, so the fix is in production now rather than at the next replan.

Idempotent: re-running prints what is already applied and writes nothing. Prints no key and no session
value - names, lengths and presence only.
"""
import ast
import importlib.machinery
import importlib.util
import io
import os
import shutil
import subprocess
import sys

TOOL = "/usr/local/bin/model-plan"
CONFIG = "/etc/litellm/config.yaml"
SLUG = "a-header-decided-by-the-endpoint"

OLD_IMPORTS = """import shutil
import subprocess
import sys
"""

NEW_IMPORTS = """import shutil
import subprocess
import sys
import urllib.parse
"""

OLD_HEADERS = '''# Headers a deployment must carry. `x-opencode-session` groups our calls on the provider side;
# the value is an opaque id shared by every caller on this box.
def _opencode_session():
    try:
        return open("/etc/litellm/opencode-session", encoding="utf-8").read().strip()
    except OSError:
        return "rig"


EXTRA_HEADERS = {"opencode-go": {"x-opencode-session": _opencode_session()}}
'''

NEW_HEADERS = '''# Headers a deployment must carry. `x-opencode-session` groups our calls on the provider side;
# the value is an opaque id shared by every caller on this box.
def _opencode_session():
    try:
        return open("/etc/litellm/opencode-session", encoding="utf-8").read().strip()
    except OSError:
        return "rig"


# Keyed on the host that will serve the request, not on the provider label. A label only exists for a
# deployment this file generates, and `EXTRA_HEADERS.get(item["provider"])` could therefore only ever
# reach those: `ox-alpha` is a hand-written `model_list` entry that `ours()` does not match, so it is
# kept verbatim on every replan, is in no catalogue, and has no label to look up. It spent three days
# calling `https://opencode.ai/zen/go/v1` with no session header - 51 `missing x-opencode-session`
# failures in `journalctl -u litellm`, 2026-09-10..13, against 21 generated OpenCode deployments that
# all carried it. What serves the request is what decides which headers it needs.
SERVING_HEADERS = {"opencode.ai": lambda: {"x-opencode-session": _opencode_session()}}


def serving_headers(api_base):
    """The headers the endpoint at `api_base` requires, or {} when it requires none."""
    host = (urllib.parse.urlsplit(str(api_base or "")).hostname or "").lower()
    for domain, build in SERVING_HEADERS.items():
        if host == domain or host.endswith("." + domain):
            return build()
    return {}


def deployments_missing_serving_headers(cfg, speak=print):
    """Give every deployment the headers its endpoint requires, whatever route it took into `cfg`.

    The companion of `deployments_without_a_key`, and there for the same reason: a chain the planner
    built, an entry kept from the live config and a head pinned in `providers.yaml` all arrive here, and
    only a pass over the finished `model_list` sees all three. `as_entry` can only serve the first, which
    is how one deployment on a shared endpoint went three days answering nothing but 400.

    A header already carrying a non-empty value is left alone: this fills gaps, it does not overrule.
    """
    fixed = []
    for entry in cfg.get("model_list") or []:
        params = entry.get("litellm_params") or {}
        wanted = serving_headers(params.get("api_base"))
        if not wanted:
            continue
        carried = params.get("extra_headers")
        carried = dict(carried) if isinstance(carried, dict) else {}
        missing = sorted(name for name in wanted if not str(carried.get(name) or "").strip())
        if not missing:
            continue
        carried.update(wanted)
        params["extra_headers"] = carried
        entry["litellm_params"] = params
        fixed.append("%s (%s)" % (str(entry.get("model_name")), ", ".join(missing)))
    if fixed:
        speak("   %d deployment(s) given the header their endpoint requires: %s"
              % (len(fixed), ", ".join(sorted(fixed)[:6]) + (" ..." if len(fixed) > 6 else "")))
    return fixed
'''

OLD_ENTRY = '''        # The provider complained that some of our calls arrive with no session header.
        provider_headers = EXTRA_HEADERS.get(item["provider"])
        if provider_headers:
            params["extra_headers"] = dict(provider_headers)
'''

NEW_ENTRY = '''        # The provider complained that some of our calls arrive with no session header. Asked of the
        # address rather than of the label, so a generated entry and a hand-written one are treated the
        # same; `deployments_missing_serving_headers` is what covers the ones that never come through here.
        headers = serving_headers(base)
        if headers:
            params["extra_headers"] = headers
'''

OLD_WRITE = '''    keyless = deployments_without_a_key(cfg)
'''

NEW_WRITE = '''    # Before the key gate, and for the same reason it exists: this is the last point that sees every
    # deployment the proxy will be handed, whichever route it took in.
    deployments_missing_serving_headers(cfg)

    keyless = deployments_without_a_key(cfg)
'''

EDITS = [("the `urllib.parse` import", OLD_IMPORTS, NEW_IMPORTS),
         ("`serving_headers` in place of `EXTRA_HEADERS`", OLD_HEADERS, NEW_HEADERS),
         ("`as_entry` asking the address", OLD_ENTRY, NEW_ENTRY),
         ("the write-path pass", OLD_WRITE, NEW_WRITE)]


def install(path, text, slug):
    """Back up beside the file, then put `text` at `path` in one filesystem step."""
    backup = "%s.bak-%s" % (path, slug)
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
        print("   backup: %s (%d b)" % (backup, os.path.getsize(backup)))
    else:
        print("   backup already there: %s (%d b)" % (backup, os.path.getsize(backup)))
    mode = os.stat(path).st_mode & 0o7777
    temporary = path + ".new-" + slug
    with io.open(temporary, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(temporary, mode)
    os.replace(temporary, path)
    folder = os.open(os.path.dirname(path), os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


def patch_tool():
    source = io.open(TOOL, encoding="utf-8").read()
    if "def serving_headers(" in source:
        print("already applied: %s already decides headers by the endpoint - nothing to do" % TOOL)
        return False
    for what, old, new in EDITS:
        found = source.count(old)
        if found != 1:
            raise SystemExit("refusing to patch: %s matched %d times in %s, expected 1"
                             % (what, found, TOOL))
        source = source.replace(old, new, 1)
        print("   edited: %s" % what)
    ast.parse(source)                      # refuse to install something Python cannot read
    print("   ast.parse: ok (%d bytes)" % len(source.encode("utf-8")))
    install(TOOL, source, SLUG)
    print("Wrote %s" % TOOL)
    return True


def load_tool():
    """Import the installed `model-plan` so the config is healed by the code that will maintain it."""
    spec = importlib.util.spec_from_loader(
        "model_plan_installed",
        importlib.machinery.SourceFileLoader("model_plan_installed", TOOL))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def heal_config(module):
    import yaml
    cfg = yaml.safe_load(io.open(CONFIG, encoding="utf-8").read()) or {}
    fixed = module.deployments_missing_serving_headers(cfg)
    if not fixed:
        print("already applied: every deployment in %s carries the headers its endpoint requires"
              % CONFIG)
        return False
    text = yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False)
    yaml.safe_load(text)                   # refuse to produce something the proxy cannot parse
    install(CONFIG, text, SLUG)
    print("Wrote %s" % CONFIG)
    return True


def main():
    if not os.path.exists(TOOL):
        raise SystemExit("no %s on this host" % TOOL)
    changed_tool = patch_tool()
    module = load_tool()

    # Say what the session id is, without saying it: presence and length only.
    session = module._opencode_session()
    print("   session id: %s, %d characters"
          % ("present" if session and session != "rig" else "MISSING (falling back to `rig`)",
             len(session)))

    changed_config = heal_config(module)
    if changed_config:
        reload_tool = "/usr/local/bin/litellm-reload"
        if os.path.exists(reload_tool):
            r = subprocess.run([reload_tool, "--why", SLUG], capture_output=True, text=True, timeout=900)
            print("Proxy reload: %s" % ("ok" if r.returncode == 0 else (r.stderr or "")[:300]))
        else:
            print("   [!] %s is not on this host - the proxy was not reloaded" % reload_tool)
    if not changed_tool and not changed_config:
        print("Nothing to do.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
