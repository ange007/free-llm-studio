#!/usr/bin/env python3
"""rig-model-37 repro/proof: does a policy comment survive `provider-apply`'s ordinary writes?

Loads the real `/usr/local/bin/provider-apply` as a module, points its POLICY at a throwaway copy of the
live policy, writes a comment of exactly the shape the convention asks for, and then calls the two writes
the task names - `record_provenance()` (the routine panel path) and `policy_forget()`.

Run before the patch: both erase every comment. Run after: both keep them.
"""
import importlib.machinery
import importlib.util
import io
import os
import shutil
import subprocess
import sys

TOOL = os.environ.get("PROVIDER_APPLY", "/usr/local/bin/provider-apply")
SANDBOX = "/tmp/rig37/providers.yaml"
LIVE = "/etc/litellm/providers.yaml"

NOTE = ("# rig-model-37 probe %s: the durable record of why this number is what it is.\n"
        "# If this line is gone, the record-keeping mechanism ate it.\n")


def load(policy_path):
    spec = importlib.util.spec_from_loader(
        "provider_apply", importlib.machinery.SourceFileLoader("provider_apply", TOOL))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.POLICY = policy_path
    return mod


def comments(path):
    out = []
    for line in io.open(path, encoding="utf-8"):
        if line.strip().startswith("#"):
            out.append(line.rstrip("\n"))
    return out


def main():
    os.makedirs("/tmp/rig37", exist_ok=True)
    shutil.copy2(LIVE, SANDBOX)

    # A comment written exactly the way the convention asks: next to the value it explains.
    text = io.open(SANDBOX, encoding="utf-8").read()
    text = text.replace("min_context: 25000",
                        (NOTE % "min_context") + "min_context: 25000", 1)
    io.open(SANDBOX, "w", encoding="utf-8", newline="\n").write(text)

    before = comments(SANDBOX)
    print("sandbox  : %s" % SANDBOX)
    print("comments before: %d (probe present: %s)"
          % (len(before), any("rig-model-37 probe" in c for c in before)))

    mod = load(SANDBOX)

    said = mod.record_provenance("llm7", "rig-model-37 live proof, %s" % sys.argv[0])
    after = comments(SANDBOX)
    print("record_provenance() -> %r" % said)
    print("comments after record_provenance: %d (probe present: %s)"
          % (len(after), any("rig-model-37 probe" in c for c in after)))

    did = mod.policy_forget("no-such-basket-rig37")
    print("policy_forget(absent) -> %r" % did)

    # A basket that really is there, on the sandbox copy only.
    did = mod.policy_forget("llm7")
    after2 = comments(SANDBOX)
    print("policy_forget('llm7') -> %r" % did)
    print("comments after policy_forget: %d (probe present: %s)"
          % (len(after2), any("rig-model-37 probe" in c for c in after2)))

    ok = subprocess.run([sys.executable, "-c",
                         "import io,sys,yaml; yaml.safe_load(io.open(sys.argv[1]).read())", SANDBOX])
    print("sandbox still parses: %s" % (ok.returncode == 0))

    verdict = (len(after2) >= len(before) - 0
               and any("rig-model-37 probe" in c for c in after2))
    print("VERDICT: %s" % ("comments SURVIVE both writes" if verdict else "comments ERASED"))
    return 0 if verdict else 1


if __name__ == "__main__":
    sys.exit(main())
