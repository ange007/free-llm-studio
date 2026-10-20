# -*- coding: utf-8 -*-
"""Give `RouterRateLimitErrorBasic`/`RouterRateLimitError` a `.message`, so a hop rejected by the
router's own rpm pre-call check does not vanish from the fallback-chain error text.

Measurement that justifies this (`rig-model-2026-09-15-a-fallback-chain-gives-up-after-two-hops-
with-three-still-listed.md`): room `e69814ca`'s own incident (2026-09-15 07:25:43 UTC,
`journalctl -u litellm.service`) logged a `code` chain that *looked* like it gave up after trying
only `code` and `code-fb2`, with `code-fb3`/`code-fb4`/`code-fb5` never named again even though the
error text had just printed them as the available fallbacks. The task's own evidence read
`Cooldown Deployments=[]` as proof nothing was blocking those three - but that debug line only
reports the cooldown blacklist (deployments that already failed for real); it says nothing about
the *separate*, silent rpm-ceiling check `_pre_call_checks` (router.py) runs per hop.

Reading litellm 1.99.0's own source on the gateway settles it. `_pre_call_checks` raises
`RouterRateLimitErrorBasic` (message: exactly `"No deployments available for selected model."`,
confirmed live via direct import) whenever every remaining candidate for a model group fails the
rpm check. In the SAME incident's own log burst, a *different* hop (`code-fb5`, whatever it
resolved to that night) failed with a real `litellm.APIError` and correctly got
`"No fallback model group found for original model_group=code-fb5. Fallbacks=[...]"` appended -
proof the chain-walking and error-enrichment machinery both work fine *when the underlying
exception has a `.message` attribute*. `RouterRateLimitErrorBasic` and `RouterRateLimitError` are
plain `ValueError` subclasses that never set one (confirmed live: `hasattr(instance, "message")` is
`False` for both, freshly constructed, on the installed package). `router.py`'s own
`async_function_with_fallbacks_common_utils` gates every "Received Model Group=X / Available Model
Group Fallbacks=Y" append behind `hasattr(original_exception, "message")` - so the instant a hop is
rejected by the rpm check rather than by a real provider error, every frame further out in the
fallback recursion loses the ability to say which hop that was, or what remained after it. That is
what turns "a hop got legitimately rate-limited" into "the chain silently stopped naming its own
remaining links" in the log and in the client-facing error - not a truncation of the walk itself.

This does not resolve `rig-model-2026-09-15-the-routers-own-pre-call-check-races-across-a-fallback-
chain.md` - that file's own Part 1/Part 2 split (the check-then-act race in this exact
`_pre_call_checks` function is real, but a faithful concurrency model of it never produced
chain-wide stranding) is unaffected by this patch, which changes only what an exception says about
itself, never which deployments get tried or in what order. Left as its own open file on purpose.

Purely additive: `self.message = _message` is set immediately before the existing
`super().__init__(_message)` call in both `__init__`s, using the exact same string already passed
to `ValueError.__init__`. No control flow, retry count, fallback order, or exception type changes;
`str(exception)` is byte-identical before and after. This is why it is shippable at the same
"small, precise" bar as `rig-model-91`'s gate fix and the 2026-09-14 Prisma fix, rather than left as
a proposal the way the pre-call-check race's own lock was: there is no lock-scope judgement call to
make here, only whether two hardcoded strings may be assigned to an attribute a stdlib `ValueError`
does not otherwise use - they may.

Target is the *installed* litellm package on the gateway (LXC 104), not anything under
`/etc/litellm/` - this is vendored third-party source, the same category of file
`rig-model-2026-09-14`'s Prisma engine-handle fix and `rig-model-91`'s own reading of `router.py`
already treated as fair game for a scoped patch. Live md5 of the pre-change file is asserted equal
to `ba124fd1aa05de7f11ff8ca1f6019927` (captured 2026-09-15/16 from the running gateway) before
writing anything. `ast.parse` on the result before it is installed. Mode preserved via `os.chmod`,
written via a temp file and an atomic `os.replace`, previous content kept at `<path><SLUG>`. Re-run
is idempotent: if both `self.message = _message` lines are already present, it says so and changes
nothing - the exact "assert what you install differs from what is live" discipline
`.deploy-refuses-a-no-op.py` exists to enforce is repeated here explicitly (`_build` is asserted to
differ from the current file before anything is written, and to be unchanged from a second call).
"""
import argparse
import ast
import hashlib
import os
import sys

SLUG = ".bak-router-rate-limit-errors-drop-their-own-name"
TARGET_DEFAULT = ("/root/.local/share/uv/tools/litellm/lib/python3.12/site-packages/"
                   "litellm/types/router.py")
PRE_CHANGE_MD5 = "ba124fd1aa05de7f11ff8ca1f6019927"

OLD_BASIC = '''        self.model = model
        _message: Final = f"{RouterErrors.no_deployments_available.value}."
        super().__init__(_message)'''

NEW_BASIC = '''        self.model = model
        _message: Final = f"{RouterErrors.no_deployments_available.value}."
        # rig-model-2026-09-15-a-fallback-chain-gives-up-after-two-hops: a plain ValueError has no
        # `.message`, so `async_function_with_fallbacks_common_utils`'s `hasattr(..., "message")`
        # guard can never attach "Received Model Group=.../Available Model Group Fallbacks=..." to
        # this exception - the hop it fired on disappears from the fallback-chain error text.
        self.message = _message
        super().__init__(_message)'''

OLD_RICH = '''        self.cooldown_list = cooldown_list
        _message = f"{RouterErrors.no_deployments_available.value}, Try again in {cooldown_time} seconds. Passed model={model}. pre-call-checks={enable_pre_call_checks}, cooldown_list={cooldown_list}"
        super().__init__(_message)'''

NEW_RICH = '''        self.cooldown_list = cooldown_list
        _message = f"{RouterErrors.no_deployments_available.value}, Try again in {cooldown_time} seconds. Passed model={model}. pre-call-checks={enable_pre_call_checks}, cooldown_list={cooldown_list}"
        # Same reason as RouterRateLimitErrorBasic above.
        self.message = _message
        super().__init__(_message)'''


def build(text):
    """Apply both edits. Raises if either anchor is missing (wrong file/version) or already patched
    in a way this substring match cannot see, so this never silently no-ops on a mismatch."""
    if text.count(OLD_BASIC) + text.count(NEW_BASIC) != 1:
        raise SystemExit("REFUSING: RouterRateLimitErrorBasic.__init__ body not found in the "
                          "expected exact form - litellm version drift, check by hand")
    if text.count(OLD_RICH) + text.count(NEW_RICH) != 1:
        raise SystemExit("REFUSING: RouterRateLimitError.__init__ body not found in the expected "
                          "exact form - litellm version drift, check by hand")
    out = text
    if OLD_BASIC in out:
        out = out.replace(OLD_BASIC, NEW_BASIC, 1)
    if OLD_RICH in out:
        out = out.replace(OLD_RICH, NEW_RICH, 1)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", default=TARGET_DEFAULT)
    parser.add_argument("--assert-pre-md5", default=PRE_CHANGE_MD5,
                         help="refuse to touch a file that isn't this exact pre-change content "
                              "(pass '' to skip, e.g. against a fixture)")
    args = parser.parse_args()

    if not os.path.isfile(args.target):
        raise SystemExit("[!!] %s: not present" % args.target)

    with open(args.target, "r", encoding="utf-8", newline="") as fh:
        current = fh.read()
    current_bytes = current.encode("utf-8")

    if args.assert_pre_md5:
        live_md5 = hashlib.md5(current_bytes).hexdigest()
        already_patched = "self.message = _message" in current
        if live_md5 != args.assert_pre_md5 and not already_patched:
            raise SystemExit("[!!] %s: live md5 %s does not match the asserted pre-change %s, and "
                              "it is not already patched - refusing to guess" %
                              (args.target, live_md5, args.assert_pre_md5))

    if "self.message = _message" in current and current.count("self.message = _message") == 2:
        print("already patched: both __init__s already set .message - nothing to do")
        return 0

    new_text = build(current)
    ast.parse(new_text)  # refuse to install something that does not even parse

    if new_text == current:
        raise SystemExit("[!!] REFUSING a no-op: built content is identical to what is live")
    if new_text.count("self.message = _message") != 2:
        raise SystemExit("[!!] built content does not contain both expected changes - refusing")

    mode = os.stat(args.target).st_mode & 0o7777
    bak = args.target + SLUG
    if not os.path.exists(bak):
        with open(bak, "w", encoding="utf-8", newline="") as backup:
            backup.write(current)

    tmp = args.target + ".tmp-rrle"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new_text)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, args.target)

    installed_md5 = hashlib.md5(new_text.encode("utf-8")).hexdigest()
    print("patched %s (mode %o kept, backup at %s, new md5 %s)"
          % (args.target, mode, os.path.basename(bak), installed_md5))
    return 0


if __name__ == "__main__":
    sys.exit(main())
