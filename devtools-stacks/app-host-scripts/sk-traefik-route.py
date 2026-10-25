#!/usr/bin/env python3
"""Add or remove a `<name>.$DEV_DOMAIN` route in Traefik's dynamic config.

This Traefik runs the *file* provider only — no docker provider — so container labels are decorative
and a new dev server is unreachable until it appears here. The file is watched, so the change applies
without restarting anything.

DEV_DOMAIN (the suffix a route is reachable at with a hosts line) and DEMO_DOMAIN (the suffix its mDNS
name is published under) are per-installation values, not this rig's own answer (rig-split-69) - the same
shape rig-host-29 already gave PROJECTS_ROOT. Read environment, then /etc/rig.conf, then the literal this
rig used before either was configurable, so an installation that has not added the two lines yet builds
the same routes it always did.

Usage: sk-traefik-route.py add <name> [<port> [<service>]] | secure <name> <port> <service> <cidr> | remove <name>

`secure` is a rig service's route: https only, one network only (the projects' WebDAV, `rig-projects access`).

A compose demo (`compose.demo.yaml`) names the service its route goes to and that service's port; every
other stack is `app` on 80, which stays the default.
"""
import fcntl
import os
import shutil
import sys

sys.path.insert(0, "/usr/local/lib")
import rigconf                     # /etc/rig.conf: what differs between rigs
import yaml

CONF = "/opt/stacks/traefik/dynamic.yml"
DEV_DOMAIN = rigconf.get("DEV_DOMAIN", "now")
# A single label under `.local`, because that is the only kind nss-mdns's mdns4_minimal and the Windows
# resolver ask mDNS for: a two-label zone under it was published and resolved nowhere (measured
# 2026-09-22). The same default as sk-run's; /etc/rig.conf overrides both.
DEMO_DOMAIN = rigconf.get("DEMO_DOMAIN", "local")


def load():
    with open(CONF, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def lock():
    """Held for the whole run, so two callers (the new-app and the sweep that runs every minute) take turns:
    each one reads the file the other has finished writing, not the one it is in the middle of."""
    handle = open(CONF + ".lock", "a")
    fcntl.flock(handle, fcntl.LOCK_EX)
    return handle


def save(data):
    """The text is built first and goes in with one write. In place, not a rename: Traefik mounts this one file
    (`./dynamic.yml:/etc/traefik/dynamic.yml`), and a replaced file would leave it watching the old inode.
    Written over the old bytes and then cut to length, so the file is never empty."""
    text = yaml.safe_dump(data, sort_keys=False, default_flow_style=False, allow_unicode=True)
    shutil.copy2(CONF, CONF + ".bak-skroute")
    with open(CONF, "r+", encoding="utf-8") as handle:
        handle.write(text)
        handle.truncate()
        handle.flush()
        os.fsync(handle.fileno())


def secure(name, port, service, network):
    """`<name>.$DEMO_DOMAIN` on the TLS entry point only (the homelab certificate), open to one network only (an ipAllowList middleware):
    a rig service that takes a password (the projects' WebDAV, rig-projects access) never gets a plain-http route or a route from outside."""
    held = lock()                          # noqa: F841 - released when the process exits
    data = load()
    http = data.setdefault("http", {})
    key = name.replace("-", "_")
    http.setdefault("middlewares", {})["%s-lan" % name] = {"ipAllowList": {"sourceRange": [network]}}
    http.setdefault("routers", {})["%s_lan_tls" % key] = {"rule": "Host(`%s.%s`)" % (name, DEMO_DOMAIN), "entryPoints": ["websecure"],
                                                         "service": name, "middlewares": ["%s-lan" % name], "tls": {}}
    http.setdefault("services", {})[name] = {"loadBalancer": {"servers": [{"url": "http://%s-%s-1:%s" % (name, service, port)}]}}
    save(data)
    print("route added: https://%s.%s -> %s-%s-1:%s, from %s only" % (name, DEMO_DOMAIN, name, service, port, network))
    return 0


def main():
    if len(sys.argv) == 6 and sys.argv[1] == "secure":
        name, port, service, network = sys.argv[2:6]
        if (not name.replace("-", "").isalnum() or not port.isdigit() or not service.replace("-", "").replace("_", "").isalnum()
                or not all(part.isdigit() for part in network.replace("/", ".").split(".")) or network.count(".") != 3 or "/" not in network):
            print("bad name, port, service or network")
            return 2
        return secure(name, port, service, network)
    if len(sys.argv) < 3 or sys.argv[1] not in ("add", "remove") or len(sys.argv) > (5 if sys.argv[1] == "add" else 3):
        print("usage: sk-traefik-route.py add <name> [<port> [<service>]] | secure <name> <port> <service> <cidr> | remove <name>")
        return 2
    action, name = sys.argv[1], sys.argv[2]
    if not name.replace("-", "").isalnum():
        print("bad name")
        return 2
    port = sys.argv[3] if len(sys.argv) > 3 else "80"
    service = sys.argv[4] if len(sys.argv) > 4 else "app"
    if not port.isdigit() or not 1 <= int(port) <= 65535 or not service.replace("-", "").replace("_", "").isalnum():
        print("bad port or service")
        return 2

    held = lock()                          # noqa: F841 - released when the process exits
    data = load()
    http = data.setdefault("http", {})
    routers = http.setdefault("routers", {})
    services = http.setdefault("services", {})
    router = "%s_now" % name.replace("-", "_")

    # A demo is reachable under two names: `<slug>.$DEMO_DOMAIN`, which mDNS publishes so any machine on
    # the network resolves it, and `<name>.$DEV_DOMAIN`, which only works where somebody added a hosts
    # line. The first is the one a person is given.
    local_name = "%s.%s" % (name[:-5] if name.endswith("-demo") else name, DEMO_DOMAIN)
    dev_name = "%s.%s" % (name, DEV_DOMAIN)
    if action == "add":
        # A single-label mDNS name can already belong to something else (this host's own name is routed to
        # dockge), and two routers with one Host would decide by rule length which of them serves it.
        # sk-run says so with SK_ROUTE_NO_LOCAL when it will not publish the name; a name another router
        # already holds is left out here as well, whoever asked.
        held = [r for r, body in routers.items()
                if r != router and ("`%s`" % local_name) in str((body or {}).get("rule", ""))]
        if os.environ.get("SK_ROUTE_NO_LOCAL") or held:
            rule = "Host(`%s`)" % dev_name
            print("%s left out of the route%s" % (local_name, " (held by %s)" % ", ".join(held) if held else ""))
        else:
            rule = "Host(`%s`) || Host(`%s`)" % (local_name, dev_name)
        routers[router] = {
            "rule": rule,
            "entryPoints": ["web"],
            "service": name,
        }
        # compose names the container <project>-<service>-1, and the project is the stack directory
        services[name] = {"loadBalancer": {"servers": [{"url": "http://%s-%s-1:%s" % (name, service, port)}]}}
        save(data)
        print("route added: %s -> %s-%s-1:%s" % (rule.replace("`", ""), name, service, port))
        return 0

    routers.pop(router, None)
    routers.pop("%s_lan_tls" % name.replace("-", "_"), None)          # a `secure` route and its allow-list go with it
    http.get("middlewares", {}).pop("%s-lan" % name, None)
    services.pop(name, None)
    save(data)
    print("route removed: %s and %s" % (local_name, dev_name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
