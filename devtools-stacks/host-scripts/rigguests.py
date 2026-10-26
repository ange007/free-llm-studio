"""Which guest plays which role on this rig - the one lookup every hypervisor script uses.

Order: the environment, then `/etc/rig.conf` (`RIG_GATEWAY_CT`, `RIG_DEVTOOLS_CT`, `RIG_LOCAL_MODEL_CT`, `RIG_APPHOST_VM`), then the id
this rig was written with. Standard library only: the hypervisor has no `rigconf.py`. It is installed next to the scripts that import it.

    import rigguests
    GATEWAY_CT = rigguests.guest("gateway")
    rigguests.guests("gateway", "apphost")        # "104,105"
"""
import io
import os

# role: (rig.conf key, pct/qm, hostname to look for, the id this rig was written with)
ROLES = {
    "gateway": ("RIG_GATEWAY_CT", "pct", "gateway", "104"),
    "devtools": ("RIG_DEVTOOLS_CT", "pct", "devtools", "109"),
    "local-model": ("RIG_LOCAL_MODEL_CT", "pct", "llm-local", "110"),
    "apphost": ("RIG_APPHOST_VM", "qm", "docker", "105"),
}


def conf(name, fallback=""):
    """One setting: the environment, then /etc/rig.conf, then the fallback (rigconf.py's order)."""
    if os.environ.get(name):
        return os.environ[name]
    try:
        with io.open(os.environ.get("RIG_CONF", "/etc/rig.conf"), encoding="utf-8") as fh:
            for line in fh:
                line = line.split("#", 1)[0].strip()
                if line.startswith(name + "=") or line.startswith("export " + name + "="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return fallback


def guest(role):
    """The id of the guest with this role."""
    key, _kind, _host, literal = ROLES[role]
    return conf(key, literal)


def bridge_stack():
    """The bridge's stack name (`BRIDGE_STACK`, the same setting and default as rigconf's `bridge_stack`: the hypervisor has no rigconf.py;
    tests/test_rig_rename_bridge_2026_10_26.py holds the two defaults equal)."""
    return conf("BRIDGE_STACK", "studio-bridge")


def bridge_dir(*parts):
    """`/opt/stacks/<BRIDGE_STACK>[/parts...]` as the devtools guest sees it."""
    return os.path.join("/opt/stacks", bridge_stack(), *parts)


def guests(*roles):
    """The ids of these roles, comma-joined, in the order asked."""
    return ",".join(guest(role) for role in roles)


if __name__ == "__main__":      # for a shell script: `python3 rigguests.py gateway`
    import sys
    print(guest(sys.argv[1]) if len(sys.argv) > 1 else guests(*ROLES))
