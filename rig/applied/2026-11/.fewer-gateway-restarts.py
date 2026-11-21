#!/usr/bin/env python3
"""rig/.fewer-gateway-restarts.py - cut the gateway's restarts to what routing changes require.

Measured 2026-09-23 on LXC 104 over the journal of 2026-09-16..23 (354 starts of litellm.service, 166 ended by
SIGKILL at TimeoutStopSec, 9140 s of downtime): 143 restarts came from `model-daily-cap`, 118 of them after a
pass whose only change was re-parking a model already parked (`gemini/gemini-3.6-flash` vs the entry key
`gemini-3.6-flash`); 34 came from `model-guard` moving its `lane` alias between lanes that were answering;
the reload hash covered providers.yaml, which the proxy never reads, and per-deployment rpm/tpm shares that
model-plan re-derives on every write.

  /usr/local/bin/litellm-reload  - digest of what the proxy reads (parsed config.yaml, .env, callback
                                   modules); rpm/tpm-only drift waits <= 6 h; every decision journalled
                                   under `litellm-reload-why` with the calling unit
  /usr/local/bin/model-daily-cap - `already_parked()`: a model already parked is not parked again
  /usr/local/bin/model-guard     - the `lane` alias moves only off a lane that got worse

Idempotent: every hunk is an exact anchor; a file whose hunks are all in place is left alone; a miss exits 1
before anything is written. Backup `.bak-fewer-gateway-restarts` beside each changed file (first run only),
temp file + os.replace, mode preserved, parse check before install, md5 asserted after.
"""
import ast
import hashlib
import io
import os
import sys

SLUG = "fewer-gateway-restarts"
TARGETS = [('/usr/local/bin/litellm-reload',
  '6eddd1be83ba7a9feaa427c8204845a7',
  'f214e77a5545f5650c55ed989b896d3f',
  [('CONFIG = "/etc/litellm/config.yaml"\n'
    'POLICY = "/etc/litellm/providers.yaml"\n'
    'STATE = "/var/lib/litellm-reload/state.json"\n'
    'LOCK = "/run/litellm-reload.lock"\n',
    'CONFIG = "/etc/litellm/config.yaml"\n'
    'POLICY = "/etc/litellm/providers.yaml"\n'
    'ENV = "/etc/litellm/.env"\n'
    'STATE = "/var/lib/litellm-reload/state.json"\n'
    'LOCK = "/run/litellm-reload.lock"\n'),
   ('\n'
    '\n'
    'def digest():\n'
    '    """The hash of what the proxy would read. Two files, in a fixed order, contents only."""\n'
    '    sha = hashlib.sha256()\n'
    '    for path in (CONFIG, POLICY):\n',
    '\n'
    '\n'
    'def legacy_digest():\n'
    '    """The hash this tool used until 2026-09-23: the bytes of config.yaml and providers.yaml.\n'
    '\n'
    '    Kept only so the first run of the new digest can tell "nothing changed since the last restart" '
    'from\n'
    '    "something did" - see `adopt()`.\n'
    '    """\n'
    '    sha = hashlib.sha256()\n'
    '    for path in (CONFIG, POLICY):\n'),
   ('            sha.update(b"missing")\n'
    '        sha.update(b"\\0")\n'
    '    return sha.hexdigest()\n'
    '\n'
    '\n'
    'def load():\n',
    '            sha.update(b"missing")\n'
    '        sha.update(b"\\0")\n'
    '    return sha.hexdigest()\n'
    '\n'
    '\n'
    '# Which digest `state["hash"]` holds. 1 (absent) is `legacy_digest()`, 2 is `digest()`.\n'
    'DIGEST_VERSION = 2\n'
    '# How long a change to nothing but per-deployment `rpm`/`tpm` may wait for a restart that happens '
    'anyway.\n'
    'SOFT_MAX = int(os.environ.get("RELOAD_SOFT_MAX_SECONDS", "21600"))\n'
    'MODULE_REF = re.compile(r\'"([A-Za-z_]\\w*)\\.[A-Za-z_]\\w*"\')\n'
    'IMPORT = re.compile(r"^\\s*(?:from|import)\\s+([A-Za-z_]\\w*)", re.M)\n'
    '\n'
    '\n'
    'def digest():\n'
    '    """(hard, soft): hashes of what the running proxy is built from - measured, not assumed.\n'
    '\n'
    '    Measured 2026-09-23 over the seven days to that date: 354 starts of `litellm.service`. The old '
    'hash\n'
    '    covered the bytes of `config.yaml` and `providers.yaml`, and that was wrong both ways:\n'
    '\n'
    "      * `providers.yaml` is the rig's policy. The proxy never opens it - its only inputs are\n"
    '        `--config config.yaml`, `EnvironmentFile=/etc/litellm/.env` and the callback modules on\n'
    '        `PYTHONPATH=/etc/litellm`. Of the 185 `model-daily-cap` passes that rebuilt the config, 163 '
    'had\n'
    '        done nothing but rewrite a deny entry already in the policy, and 118 of those ended in a '
    'restart.\n'
    '      * `.env` and the callback modules are read by the proxy and were not hashed at all, so a changed\n'
    '        key or `rpm_gate.py` needed `--force`.\n'
    '\n'
    '    So: `config.yaml` parsed (a comment, quoting or key order is not a change), `.env`, and every '
    'module\n'
    '    under /etc/litellm the config names as `module.attr`, with the local modules those import.\n'
    '\n'
    '    `soft` is split off `hard`: the per-deployment `rpm`/`tpm` numbers. `model-plan` re-derives them '
    'from the\n'
    "    day's traffic shares on every run (`provider_rate_shares`), so they drift on every write - 13 of "
    '258\n'
    '    config changes in the same week were that and nothing else. A drift alone waits up to `SOFT_MAX` '
    'for a\n'
    '    restart that happens anyway, rather than causing one.\n'
    '    """\n'
    '    hard, rates, raw = hashlib.sha256(), [], b"missing"\n'
    '    try:\n'
    '        raw = io.open(CONFIG, "rb").read()\n'
    '        cfg = yaml.safe_load(raw)\n'
    '    except Exception:                                             # noqa: BLE001 - then the bytes '
    'decide\n'
    '        cfg = None\n'
    '    if isinstance(cfg, dict):\n'
    '        for row in cfg.get("model_list") or []:\n'
    '            params = row.get("litellm_params") if isinstance(row, dict) else None\n'
    '            rates.append({k: params.pop(k) for k in ("rpm", "tpm") if k in params}\n'
    '                         if isinstance(params, dict) else {})\n'
    '        body = json.dumps(cfg, sort_keys=True, default=str).encode("utf-8")\n'
    '    else:\n'
    '        body = raw\n'
    '    hard.update(b"config\\0" + body + b"\\0")\n'
    '    try:\n'
    '        hard.update(b"env\\0" + io.open(ENV, "rb").read() + b"\\0")\n'
    '    except OSError:\n'
    '        hard.update(b"env\\0missing\\0")\n'
    '    todo = sorted(set(MODULE_REF.findall(body.decode("utf-8", "replace"))))\n'
    '    seen = set()\n'
    '    while todo:\n'
    '        name = todo.pop(0)\n'
    '        path = os.path.join(os.path.dirname(CONFIG), name + ".py")\n'
    '        if name in seen or not os.path.isfile(path):\n'
    '            continue\n'
    '        seen.add(name)\n'
    '        source = io.open(path, "rb").read()\n'
    '        hard.update(b"module\\0" + name.encode() + b"\\0" + source + b"\\0")\n'
    '        todo += sorted(set(IMPORT.findall(source.decode("utf-8", "replace"))) - seen)\n'
    '    soft = hashlib.sha256(json.dumps(rates, sort_keys=True, default=str).encode("utf-8")).hexdigest()\n'
    '    return hard.hexdigest(), soft\n'
    '\n'
    '\n'
    'def adopt(state, hard, soft):\n'
    '    """Switch a state written with `legacy_digest()` to `digest()` - without a restart only if nothing '
    'changed.\n'
    '\n'
    '    Without this, installing the new digest would itself look like a change and restart the proxy '
    'once.\n'
    '    """\n'
    '    if state.get("digest_version") == DIGEST_VERSION or not state.get("hash"):\n'
    '        return state\n'
    '    if legacy_digest() == state.get("hash"):\n'
    '        state.update({"hash": hard, "soft_hash": soft, "digest_version": DIGEST_VERSION, "soft_since": '
    '0})\n'
    '        save(state)\n'
    '    return state\n'
    '\n'
    '\n'
    'def caller():\n'
    '    """Who asked: the systemd unit (or login session) this process runs in, and its parents\' names.\n'
    '\n'
    '    Written to the journal with every decision. Measured 2026-09-23: 43 of 354 restarts in a week '
    'could\n'
    "    not be attributed from the journal, because a caller that captures this tool's output (all of them "
    'but\n'
    '    the transient callback) leaves no line saying it asked - 34 of them turned out to be `model-guard`\n'
    '    moving its `lane` alias, found only by reading what else ran in the same second.\n'
    '    """\n'
    '    unit = ""\n'
    '    try:\n'
    '        for line in io.open("/proc/self/cgroup", encoding="utf-8"):\n'
    '            unit = line.strip().rsplit("/", 1)[-1] or unit\n'
    '    except OSError:\n'
    '        pass\n'
    '    names, pid = [], os.getppid()\n'
    '    for _ in range(4):\n'
    '        try:\n'
    '            names.append(io.open("/proc/%d/comm" % pid, encoding="utf-8").read().strip())\n'
    '            pid = int(io.open("/proc/%d/stat" % pid, encoding="utf-8").read().rsplit(")", '
    '1)[1].split()[1])\n'
    '        except (OSError, ValueError, IndexError):\n'
    '            break\n'
    '        if pid <= 1:\n'
    '            break\n'
    '    return "%s via %s" % (unit or "?", ">".join(names) or "?")\n'
    '\n'
    '\n'
    'def say(text, why=""):\n'
    '    """Print the decision for the caller, and put it in the journal with who asked."""\n'
    '    print(text)\n'
    '    try:\n'
    '        subprocess.run(["logger", "-t", "litellm-reload-why", "%s | caller=%s | why=%s"\n'
    '                        % (text[:300], caller(), (why or "-")[:200])], check=False, timeout=10)\n'
    '    except Exception:                                             # noqa: BLE001 - the decision stands '
    'anyway\n'
    '        pass\n'
    '\n'
    '\n'
    'def load():\n'),
   ('    args = parser.parse_args()\n'
    '\n'
    '    state, current = load(), digest()\n'
    '    if args.status:\n'
    '        last = state.get("restarted_at") or 0\n'
    '        print("applied hash : %s" % (state.get("hash") or "none")[:16])\n'
    '        print("current hash : %s%s" % (current[:16], "" if current == state.get("hash") else "   '
    '(changed)"))\n'
    '        print("last restart : %s" % (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(last))\n'
    '                                     if last else "unknown"))\n',
    '    args = parser.parse_args()\n'
    '\n'
    '    state = load()\n'
    '    current, soft = digest()\n'
    '    if args.status:\n'
    '        last = state.get("restarted_at") or 0\n'
    '        print("applied hash : %s" % (state.get("hash") or "none")[:16])\n'
    '        print("current hash : %s%s" % (current[:16], "" if current == state.get("hash") else "   '
    '(changed)"))\n'
    '        print("rate shares  : %s" % ("as applied" if soft == state.get("soft_hash") else\n'
    '                                     "drifted, held since %s" % time.strftime(\n'
    '                                         "%H:%M:%S", time.localtime(state.get("soft_since") or '
    'time.time()))))\n'
    '        print("last restart : %s" % (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(last))\n'
    '                                     if last else "unknown"))\n'),
   ('    lock = hold()\n'
    '    if lock is None:\n'
    '        print("another reload is in the door right now - this change will be picked up by it")\n'
    '        # The other caller hashes the files after we wrote them, so nothing is lost by returning here.\n'
    '        return 0\n'
    '\n'
    '    unchanged = current == state.get("hash")\n'
    '    if unchanged and not args.force:\n'
    '        print("the effective configuration is unchanged - no restart (%s)" % (args.why or "no reason '
    'given"))\n'
    '        # Nothing to apply means nothing is pending either; otherwise the next real change would carry '
    'a\n'
    "        # stranger's reason into the chat.\n"
    '        if state.get("pending"):\n'
    '            state["pending"], state["pending_since"] = [], 0\n'
    '            save(state)\n'
    '        return 0\n'
    '\n'
    '    since = time.time() - float(state.get("restarted_at") or 0)\n',
    '    lock = hold()\n'
    '    if lock is None:\n'
    '        say("another reload is in the door right now - this change will be picked up by it", args.why)\n'
    '        # The other caller hashes the files after we wrote them, so nothing is lost by returning here.\n'
    '        return 0\n'
    '\n'
    '    state = adopt(state, current, soft)\n'
    '    unchanged = current == state.get("hash")\n'
    '    held_for = time.time() - float(state.get("soft_since") or time.time())\n'
    '    if unchanged and not args.force and (soft == state.get("soft_hash") or held_for < SOFT_MAX):\n'
    '        if soft == state.get("soft_hash"):\n'
    '            say("the effective configuration is unchanged - no restart (%s)" % (args.why or "no reason '
    'given"),\n'
    '                args.why)\n'
    '            state["soft_since"] = 0\n'
    '        else:\n'
    '            state["soft_since"] = state.get("soft_since") or time.time()\n'
    '            say("only per-deployment rpm/tpm shares moved - no restart; they ride the next one, or go '
    'in "\n'
    '                "alone after %ds (held %ds) (%s)" % (SOFT_MAX, held_for, args.why or "no reason '
    'given"),\n'
    '                args.why)\n'
    '        # Nothing to apply means nothing is pending either; otherwise the next real change would carry '
    'a\n'
    "        # stranger's reason into the chat.\n"
    '        state["pending"], state["pending_since"] = [], 0\n'
    '        save(state)\n'
    '        return 0\n'
    '    if unchanged and not args.force:\n'
    '        args.why = ("%s; " % args.why if args.why else "") + "rpm/tpm shares held %ds" % held_for\n'
    '\n'
    '    since = time.time() - float(state.get("restarted_at") or 0)\n'),
   ('        wait = int(MIN_GAP - since) + 5\n'
    '        if schedule(wait, reasons, force=args.force):\n'
    '            print("coalesced: a restart is already due in %ds and will carry this change (%s)"\n'
    '                  % (wait, args.why or "no reason given"))\n'
    '            return 0\n'
    '        print("could not schedule a coalesced restart - restarting now instead")\n'
    '\n'
    '    # A room mid-step loses its call to this restart and does not necessarily come back: measured\n',
    '        wait = int(MIN_GAP - since) + 5\n'
    '        if schedule(wait, reasons, force=args.force):\n'
    '            say("coalesced: a restart is already due in %ds and will carry this change (%s)"\n'
    '                % (wait, args.why or "no reason given"), args.why)\n'
    '            return 0\n'
    '        say("could not schedule a coalesced restart - restarting now instead", args.why)\n'
    '\n'
    '    # A room mid-step loses its call to this restart and does not necessarily come back: measured\n'),
   ('    broken = lanes_missing_from_router()\n'
    '    if broken:\n'
    '        print("not deferring: the running proxy serves no %s - restarting now to apply the repair"\n'
    '              % ", ".join(broken))\n'
    '    in_flight, defer_max = requests_in_flight(), defer_max_seconds()\n'
    '    if not broken and in_flight > 0 and (not state.get("deferred_since") or waited < defer_max):\n',
    '    broken = lanes_missing_from_router()\n'
    '    if broken:\n'
    '        say("not deferring: the running proxy serves no %s - restarting now to apply the repair"\n'
    '            % ", ".join(broken), args.why)\n'
    '    in_flight, defer_max = requests_in_flight(), defer_max_seconds()\n'
    '    if not broken and in_flight > 0 and (not state.get("deferred_since") or waited < defer_max):\n'),
   ('        save(state)\n'
    '        if schedule(DEFER_SECONDS, reasons, force=args.force):\n'
    '            print("%d request(s) in flight - deferring the restart %ds, at most %ds (%s)"\n'
    '                  % (in_flight, DEFER_SECONDS, defer_max, args.why or "no reason given"))\n'
    '            return 0\n'
    '        print("%d request(s) in flight but the deferral could not be scheduled - restarting now '
    'instead"\n'
    '              % in_flight)\n'
    '    elif state.get("deferred_since") and waited >= defer_max:\n'
    '        print("the restart has waited %ds - as long as the %ds drain that now carries whatever is "\n'
    '              "still running, so waiting further protects nothing. Applying it." % (waited, '
    'defer_max))\n'
    '\n'
    '    result = subprocess.run(["systemctl", "restart", "litellm"], capture_output=True, text=True)\n'
    '    if result.returncode:\n'
    '        notify("litellm-reload could not restart the proxy: %s" % (result.stderr or "")[:200])\n'
    '        print("the restart failed: %s" % (result.stderr or "").strip()[:200])\n'
    '        return 1\n'
    '    if not ready(READY_WAIT):\n'
    '        notify("the proxy restarted but did not become ready within %ds (%s)"\n'
    '               % (READY_WAIT, "; ".join(reasons)[:200]))\n'
    '        print("the proxy restarted but is not answering /health/readiness after %ds" % READY_WAIT)\n'
    '        return 1\n'
    '\n'
    '    state.update({"hash": current, "restarted_at": time.time(), "pending": [], "pending_since": 0,\n'
    '                  "deferred_since": 0, "last_reasons": reasons[-8:]})\n'
    '    save(state)\n'
    '    print("restarted and ready%s" % ((" - " + "; ".join(reasons)[:160]) if reasons else ""))\n'
    '\n'
    '    drift = subprocess.run(["/usr/local/bin/policy-drift"], capture_output=True, text=True, '
    'check=False)\n',
    '        save(state)\n'
    '        if schedule(DEFER_SECONDS, reasons, force=args.force):\n'
    '            say("%d request(s) in flight - deferring the restart %ds, at most %ds (%s)"\n'
    '                % (in_flight, DEFER_SECONDS, defer_max, args.why or "no reason given"), args.why)\n'
    '            return 0\n'
    '        say("%d request(s) in flight but the deferral could not be scheduled - restarting now instead"\n'
    '            % in_flight, args.why)\n'
    '    elif state.get("deferred_since") and waited >= defer_max:\n'
    '        say("the restart has waited %ds - as long as the %ds drain that now carries whatever is "\n'
    '            "still running, so waiting further protects nothing. Applying it." % (waited, defer_max), '
    'args.why)\n'
    '\n'
    '    result = subprocess.run(["systemctl", "restart", "litellm"], capture_output=True, text=True)\n'
    '    if result.returncode:\n'
    '        notify("litellm-reload could not restart the proxy: %s" % (result.stderr or "")[:200])\n'
    '        say("the restart failed: %s" % (result.stderr or "").strip()[:200], args.why)\n'
    '        return 1\n'
    '    if not ready(READY_WAIT):\n'
    '        notify("the proxy restarted but did not become ready within %ds (%s)"\n'
    '               % (READY_WAIT, "; ".join(reasons)[:200]))\n'
    '        say("the proxy restarted but is not answering /health/readiness after %ds" % READY_WAIT, '
    'args.why)\n'
    '        return 1\n'
    '\n'
    '    state.update({"hash": current, "soft_hash": soft, "soft_since": 0, "digest_version": '
    'DIGEST_VERSION,\n'
    '                  "restarted_at": time.time(), "pending": [], "pending_since": 0,\n'
    '                  "deferred_since": 0, "last_reasons": reasons[-8:]})\n'
    '    save(state)\n'
    '    say("restarted and ready%s" % ((" - " + "; ".join(reasons)[:160]) if reasons else ""), args.why)\n'
    '\n'
    '    drift = subprocess.run(["/usr/local/bin/policy-drift"], capture_output=True, text=True, '
    'check=False)\n')]),
 ('/usr/local/bin/model-daily-cap',
  '83d856c3196f4364019e160f983df326',
  'f69dca359e4a884ea5352150f2b9c476',
  [('    return model\n'
    '\n'
    '\n'
    'def ensure_block_deny(policy_text):\n'
    '    """Turn a fresh install\'s flow-style `deny: {}` into the block-style `deny:` `add_block` splices '
    'after.\n'
    '\n',
    '    return model\n'
    '\n'
    '\n'
    'def already_parked(model, blocked):\n'
    '    """Is this model already parked - under whatever name `add_block` would have written it?\n'
    '\n'
    '    `add_block` keys the entry by `catalogue_id_for(model)`, while the callers asked `model in '
    'blocked`\n'
    '    with the name they happened to hold: `LiteLLM_SpendLogs` says `gemini/gemini-3.6-flash`, the entry\n'
    '    says `gemini-3.6-flash`. The check never matched, so every pass parked the same model again with a\n'
    '    fresh `spent N of M`, rewrote the policy and re-planned the config. Measured 2026-09-23 over seven\n'
    '    days: 185 passes rebuilt the config, 163 of them had done nothing but that, and 118 of those '
    'restarted\n'
    '    the gateway every room depends on.\n'
    '    """\n'
    '    bare = str(model).split("/")[-1]\n'
    '    return (model in blocked or bare in {str(name).split("/")[-1] for name in blocked}\n'
    '            or catalogue_id_for(model) in blocked)\n'
    '\n'
    '\n'
    'def ensure_block_deny(policy_text):\n'
    '    """Turn a fresh install\'s flow-style `deny: {}` into the block-style `deny:` `add_block` splices '
    'after.\n'
    '\n'),
   ('            continue\n'
    '        model = route.split("/")[-1]\n'
    '        if not model or model in blocked:\n'
    '            continue\n'
    '        if dry_run:\n',
    '            continue\n'
    '        model = route.split("/")[-1]\n'
    '        if not model or already_parked(model, blocked):\n'
    '            continue\n'
    '        if dry_run:\n'),
   ('            continue\n'
    '        model = route.split("/")[-1]\n'
    '        if model in blocked or route in seen_routes:\n'
    '            continue\n'
    '        seen_routes.add(route)\n',
    '            continue\n'
    '        model = route.split("/")[-1]\n'
    '        if already_parked(model, blocked) or route in seen_routes:\n'
    '            continue\n'
    '        seen_routes.add(route)\n'),
   ('        for model in models_of(provider):\n'
    '            key = model.split("/")[-1]\n'
    '            if key in blocked_already:\n'
    '                continue\n'
    '            policy_text = add_block(policy_text, key, used, cap, today)\n',
    '        for model in models_of(provider):\n'
    '            key = model.split("/")[-1]\n'
    '            if already_parked(key, blocked_already):\n'
    '                continue\n'
    '            policy_text = add_block(policy_text, key, used, cap, today)\n'),
   ('    blocked_now = set(current_blocks(policy_text))\n'
    '    for model, used in sorted(counts.items(), key=lambda kv: -kv[1]):\n'
    '        if model in blocked_now or model.startswith("--"):\n'
    '            continue\n'
    '        pattern, cap = allowance(model, policy_text)\n',
    '    blocked_now = set(current_blocks(policy_text))\n'
    '    for model, used in sorted(counts.items(), key=lambda kv: -kv[1]):\n'
    '        if model.startswith("--") or already_parked(model, blocked_now):\n'
    '            continue\n'
    '        pattern, cap = allowance(model, policy_text)\n')]),
 ('/usr/local/bin/model-guard',
  'f2458c79f835db682f39d28d16c3654b',
  'dc76eb2be0683de7d3d8cb1a846098ca',
  [('    table = router.setdefault("model_group_alias", {})\n'
    '    if table.get("lane") == lane:\n'
    '        return False\n'
    '    table["lane"] = lane\n',
    '    table = router.setdefault("model_group_alias", {})\n'
    '    if table.get("lane") == lane:\n'
    '        return False\n'
    '    # Move it only when the lane it points at has got worse, not when another one merely ranks higher '
    'this\n'
    '    # pass. Measured 2026-09-23 over seven days: 49 moves, each a restart of the gateway; 28 away from '
    'a lane\n'
    '    # the same pass had not measured badly at all (the rotation probes one lane per pass and '
    '`best_lane`\n'
    '    # ranks by the model that happened to answer), 7 between two lanes both `ok`. Only 13 left a lane '
    'that\n'
    '    # was `slow` or `dead`. `recommended_lane` in the state still follows `best_lane` every pass.\n'
    '    current, rank = table.get("lane"), {"ok": 2, "slow": 1}\n'
    '    held = rank.get((rows.get(current) or {}).get("verdict"), 0) if current in LANES else 0\n'
    '    if held and held >= rank.get((rows.get(lane) or {}).get("verdict"), 0) \\\n'
    '            and not lane_is_unfit(rows, current):\n'
    '        return False\n'
    '    table["lane"] = lane\n')])]


def main():
    rc = 0
    for path, md5_before, md5_after, hunks in TARGETS:
        text = io.open(path, encoding="utf-8").read()
        now = hashlib.md5(text.encode("utf-8")).hexdigest()
        if now == md5_after:
            print("%s: already patched (%s)" % (path, now))
            continue
        out = text
        for n, (old, new) in enumerate(hunks):
            if out.count(old) == 1:
                out = out.replace(old, new)
            elif out.count(new) == 1:
                print("%s: hunk %d already in place" % (path, n))
            else:
                print("%s: hunk %d: anchor not found exactly once - nothing written" % (path, n))
                return 1
        ast.parse(out)
        if hashlib.md5(out.encode("utf-8")).hexdigest() != md5_after:
            print("%s: result differs from the reviewed file (was %s, expected original %s) - nothing written"
                  % (path, now, md5_before))
            return 1
        mode = os.stat(path).st_mode & 0o7777
        backup = path + ".bak-" + SLUG
        if not os.path.exists(backup):
            with io.open(backup, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
        tmp = path + ".tmp-" + SLUG
        with io.open(tmp, "w", encoding="utf-8", newline="") as fh:
            fh.write(out)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
        after = io.open(path, encoding="utf-8").read()
        assert hashlib.md5(after.encode("utf-8")).hexdigest() == md5_after
        assert os.stat(path).st_mode & 0o7777 == mode
        ast.parse(after)
        print("%s: patched, %s -> %s, mode %o, backup %s" % (path, now, md5_after, mode, backup))
    return rc


if __name__ == "__main__":
    sys.exit(main())
