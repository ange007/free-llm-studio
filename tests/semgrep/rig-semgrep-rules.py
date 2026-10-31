# semgrep --test fixture for devtools-stacks/app-host-scripts/rig-semgrep-rules.yaml (Python rules)
import os
import pickle
import subprocess

import yaml


def handlers(code, blob, text, name):
    # ruleid: rig-py-eval-exec
    eval(code)
    # ruleid: rig-py-eval-exec
    exec(code)
    # ok: rig-py-eval-exec
    eval("1 + 1")

    # ruleid: rig-py-pickle-load
    pickle.loads(blob)

    # ruleid: rig-py-yaml-unsafe-load
    yaml.load(text)
    # ruleid: rig-py-yaml-unsafe-load
    yaml.load(text, Loader=yaml.Loader)
    # ok: rig-py-yaml-unsafe-load
    yaml.load(text, Loader=yaml.SafeLoader)
    # ok: rig-py-yaml-unsafe-load
    yaml.safe_load(text)

    # ruleid: rig-py-shell-with-variable
    subprocess.run("ls " + name, shell=True)
    # ruleid: rig-py-shell-with-variable
    os.system("rm " + name)
    # ok: rig-py-shell-with-variable
    subprocess.run(["ls", name])
    # ok: rig-py-shell-with-variable
    os.system("true")
