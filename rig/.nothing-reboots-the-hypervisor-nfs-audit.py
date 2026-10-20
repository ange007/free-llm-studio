#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Find every mount of the application host's export that is still `hard`, wherever it hides.

WRITTEN BLIND, 2026-09-13. The hypervisor (192.168.1.152) was unreachable for the whole of the session
that produced this file (`ssh -o ConnectTimeout=8` -> `Connection timed out during banner exchange`), so
nothing below has been run against the real rig. It is read-only by construction - it runs `cat`,
`findmnt`, `pct list`, `pct config` and `pct exec ... cat /proc/mounts`, and writes nothing - but the
parsing has only been exercised against the synthetic fixtures in `--fixture` mode. Run it with
`--fixture` first if you want to see the shapes it recognises, then for real.

**Why it exists.** On 2026-08-26 a dead VM 105 deadlocked the hypervisor through an NFS export served by
105 itself, mounted `hard`. The fix recorded that day was one line of `/etc/fstab`:
`soft,timeo=150,retrans=3,noatime,nofail,_netdev,x-systemd.mount-timeout=30`. On 2026-09-13 the same
class of outage happened again. A one-line fix in one file is only a fix if that file is the only place
the export gets mounted, and there are three known ways it is not:

1. **`/etc/pve/storage.cfg`.** If the same export is also declared as a Proxmox NFS storage, `pvesm`
   mounts it itself at `/mnt/pve/<id>` with the options from that entry's `options` field - not with
   fstab's. An entry with no `options` line gets the kernel default, which is `hard`. Worse than a
   plain second mount: `pvestatd` stats every configured storage on a short cycle, so a hard mount there
   puts `pvestatd` in D state, and `pvedaemon`/`pveproxy` follow it - which is exactly the "`qm` stops
   answering" symptom of 26.08.
2. **A second mount inside a container.** An unprivileged LXC cannot mount NFS at all, so LXC 109's
   `/mnt/mega` should be a bind of the hypervisor's own mount (same superblock, same options, fixed by
   fixing the host). Should be. A privileged container can mount it itself, with its own options, and
   nothing on the host would show that in `findmnt`.
3. **An fstab line that is no longer the live one.** `/etc/fstab` is what the machine mounts at boot;
   `/proc/mounts` is what is mounted now. A hand-remount, an unmount-and-remount by a script, or a
   storage entry taking the same path all make the two disagree. This reads `/proc/mounts` first and
   treats fstab as a statement of intent, not of fact.

Exit status: 0 - every mount of the app host found is `soft`; 1 - at least one `hard` mount, or a
storage entry whose options do not say `soft`; 2 - could not measure (the report says which part).
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys

APP_HOST_DEFAULT = "192.168.1.247"
# The VM that serves the export is not audited for mounts of itself.
SERVER_VMID = "105"


# ----------------------------------------------------------------- pure parsing
# Everything below takes text and returns data, so the whole audit can be exercised from fixtures on a
# machine that has never seen the rig.

def parse_proc_mounts(text):
    """`/proc/mounts` -> the NFS lines, with the options the kernel is actually using.

    An NFS line always carries `hard` or `soft` explicitly in its option list, which is the one place
    that cannot be out of date: it is the mount, not a description of it.
    """
    out = []
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        source, target, fstype, opts = parts[0], parts[1], parts[2], parts[3]
        if fstype not in ("nfs", "nfs4"):
            continue
        option_list = opts.split(",")
        if "soft" in option_list:
            mode = "soft"
        elif "hard" in option_list:
            mode = "hard"
        else:
            # Neither word present means an old kernel that only prints the non-default one; the NFS
            # default is hard, so silence is hard.
            mode = "hard (implied: neither word in the option list)"
        host = source.split(":", 1)[0] if ":" in source else ""
        out.append({
            "source": source, "target": target, "fstype": fstype,
            "host": host, "mode": mode, "options": opts,
        })
    return out


def parse_fstab(text):
    """`/etc/fstab` -> the NFS lines. Intent, not fact - kept to show where the 26.08 fix landed."""
    out = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 4 or parts[2] not in ("nfs", "nfs4"):
            continue
        option_list = parts[3].split(",")
        out.append({
            "source": parts[0], "target": parts[1], "fstype": parts[2],
            "host": parts[0].split(":", 1)[0] if ":" in parts[0] else "",
            "mode": "soft" if "soft" in option_list else "hard",
            "options": parts[3], "line": line,
        })
    return out


STORAGE_HEAD = re.compile(r"^(\w+):\s*(\S+)\s*$")


def parse_storage_cfg(text):
    """`/etc/pve/storage.cfg` -> one dict per section, only the NFS ones.

    The format is a head line (`nfs: mega`) followed by indented `key value` lines. `options` is the
    field that becomes the mount options of `/mnt/pve/<id>`; when it is absent, `pvesm` mounts with the
    kernel defaults and the mount is hard no matter what `/etc/fstab` says about the same export.
    """
    out = []
    current = None
    for raw in (text or "").splitlines():
        head = STORAGE_HEAD.match(raw)
        if head:
            kind, name = head.group(1), head.group(2)
            current = {"type": kind, "id": name} if kind == "nfs" else None
            if current is not None:
                out.append(current)
            continue
        if current is None or not raw.strip() or raw.strip().startswith("#"):
            continue
        if not raw[:1].isspace():
            current = None
            continue
        bits = raw.strip().split(None, 1)
        current[bits[0]] = bits[1] if len(bits) > 1 else ""
    for entry in out:
        opts = entry.get("options", "")
        option_list = [o for o in opts.split(",") if o]
        entry["mount_options"] = opts
        entry["mode"] = "soft" if "soft" in option_list else "hard"
        entry.setdefault("path", "/mnt/pve/%s" % entry["id"])
    return out


def parse_pct_list(text):
    """`pct list` -> [(vmid, status, name)]. The header line is skipped by requiring a numeric id."""
    out = []
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].isdigit():
            out.append((parts[0], parts[1], parts[2] if len(parts) > 2 else ""))
    return out


def parse_pct_config(text):
    """`pct config <id>` -> {'unprivileged': bool, 'mounts': [raw mp lines]}."""
    mounts = []
    unprivileged = False
    for line in (text or "").splitlines():
        if line.startswith("unprivileged:"):
            unprivileged = line.split(":", 1)[1].strip() == "1"
        elif re.match(r"^mp\d+:", line):
            mounts.append(line.strip())
    return {"unprivileged": unprivileged, "mounts": mounts}


def classify_container(config, nfs_mounts, app_host):
    """Is a container's NFS mount its own, or the host's seen through a bind?

    An unprivileged container cannot call `mount -t nfs` - `sk-worktree` says so in its own header, and
    it is the reason the worktree root had to live inside the exported directory. So in an unprivileged
    container an nfs line in `/proc/mounts` is the hypervisor's superblock arriving through an `mp`
    bind: it carries the host's options and is fixed by fixing the host. In a privileged one it may be
    a second, independent client with its own options, and that is the case worth finding.
    """
    findings = []
    for mount in nfs_mounts:
        if app_host and mount["host"] != app_host:
            continue
        if config["unprivileged"]:
            verdict = ("bind of the hypervisor's own mount (unprivileged: it cannot mount NFS itself) - "
                       "same superblock, fixed where the host's mount is fixed")
            own = False
        else:
            verdict = ("PRIVILEGED container: this may be a second, independent NFS client with its own "
                       "options - confirm against the host's mount list before believing it is a bind")
            own = True
        findings.append({"mount": mount, "own_client": own, "verdict": verdict})
    return findings


# ----------------------------------------------------------------- collection

class Source(object):
    """Where the text comes from: a live host, or a directory of fixtures."""

    def __init__(self, fixture=None):
        self.fixture = pathlib.Path(fixture) if fixture else None
        self.errors = []

    def _fixture_read(self, name):
        path = self.fixture / name
        if not path.exists():
            return None
        return path.read_text(encoding="utf-8")

    def read_file(self, path, fixture_name):
        if self.fixture:
            return self._fixture_read(fixture_name)
        try:
            return pathlib.Path(path).read_text(encoding="utf-8")
        except OSError as exc:
            self.errors.append("%s: %s" % (path, exc))
            return None

    def run(self, cmd, fixture_name, timeout=60):
        if self.fixture:
            return self._fixture_read(fixture_name)
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        except (OSError, subprocess.SubprocessError) as exc:
            self.errors.append("%s: %s" % (" ".join(cmd), str(exc)[:120]))
            return None
        if done.returncode != 0 and not (done.stdout or "").strip():
            self.errors.append("%s: exit %d %s" % (" ".join(cmd), done.returncode,
                                                   (done.stderr or "").strip()[:120]))
            return None
        return done.stdout


def audit(source, app_host, containers_only=None):
    report = {"app_host": app_host, "host": {}, "containers": {}, "storage": [], "problems": []}

    mounts_text = source.read_file("/proc/mounts", "proc-mounts.txt")
    host_mounts = parse_proc_mounts(mounts_text)
    report["host"]["mounts"] = host_mounts
    if mounts_text is None:
        report["problems"].append(("unmeasured", "could not read /proc/mounts on this machine"))

    fstab_text = source.read_file("/etc/fstab", "fstab.txt")
    report["host"]["fstab"] = parse_fstab(fstab_text)

    storage_text = source.read_file("/etc/pve/storage.cfg", "storage.cfg")
    if storage_text is None:
        report["storage_read"] = False
    else:
        report["storage_read"] = True
        report["storage"] = parse_storage_cfg(storage_text)

    for mount in host_mounts:
        if app_host and mount["host"] != app_host:
            continue
        if not mount["mode"].startswith("soft"):
            report["problems"].append((
                "hard mount on the hypervisor",
                "%s on %s is %s - this is the 26.08 deadlock, live" % (
                    mount["source"], mount["target"], mount["mode"])))

    for entry in report["storage"]:
        if app_host and entry.get("server") != app_host:
            continue
        detail = "storage `%s` (%s:%s at %s) options=%r" % (
            entry["id"], entry.get("server", "?"), entry.get("export", "?"),
            entry.get("path"), entry.get("mount_options", ""))
        if entry["mode"] != "soft":
            report["problems"].append((
                "pvesm mounts the same export and does not say soft",
                detail + " - pvesm's own mount options win over /etc/fstab for this path, and pvestatd "
                         "stats it on a short cycle"))
        else:
            report["problems"].append((
                "note: a Proxmox storage entry exists for the app host",
                detail + " - soft, but pvestatd still polls it; an unreachable 105 will make storage "
                         "status slow and noisy even when nothing deadlocks"))

    listing = source.run(["pct", "list"], "pct-list.txt")
    if listing is None:
        report["problems"].append(("unmeasured", "`pct list` did not answer - containers not audited"))
        return report

    for vmid, status, name in parse_pct_list(listing):
        if containers_only and vmid not in containers_only:
            continue
        if vmid == SERVER_VMID:
            continue
        if status != "running":
            report["containers"][vmid] = {"name": name, "status": status, "skipped": True}
            continue
        cfg_text = source.run(["pct", "config", vmid], "ct-%s-config.txt" % vmid)
        mounts_text = source.run(["pct", "exec", vmid, "--", "cat", "/proc/mounts"],
                                 "ct-%s-mounts.txt" % vmid)
        if cfg_text is None or mounts_text is None:
            report["containers"][vmid] = {"name": name, "status": status, "unmeasured": True}
            report["problems"].append(("unmeasured", "container %s (%s) did not answer" % (vmid, name)))
            continue
        cfg = parse_pct_config(cfg_text)
        ct_mounts = parse_proc_mounts(mounts_text)
        findings = classify_container(cfg, ct_mounts, app_host)
        report["containers"][vmid] = {
            "name": name, "status": status, "config": cfg,
            "mounts": ct_mounts, "findings": findings,
        }
        for finding in findings:
            mount = finding["mount"]
            if finding["own_client"]:
                report["problems"].append((
                    "a privileged container mounts the export itself",
                    "%s (%s): %s on %s is %s - its own options, not the host's" % (
                        vmid, name, mount["source"], mount["target"], mount["mode"])))
            elif not mount["mode"].startswith("soft"):
                report["problems"].append((
                    "hard mount visible inside a container",
                    "%s (%s): %s on %s is %s" % (vmid, name, mount["source"],
                                                 mount["target"], mount["mode"])))
    return report


# ----------------------------------------------------------------- output

def render(report):
    app_host = report["app_host"]
    print("NFS mounts of %s, as the kernel has them right now" % (app_host or "any host"))
    print("")

    print("hypervisor /proc/mounts:")
    rows = [m for m in report["host"]["mounts"] if not app_host or m["host"] == app_host]
    if not rows:
        print("    (no NFS mount of %s on this machine)" % app_host)
    for mount in rows:
        flag = "ok  " if mount["mode"].startswith("soft") else "HARD"
        print("    [%s] %-46s %s" % (flag, mount["source"] + " -> " + mount["target"], mount["mode"]))
        print("           %s" % mount["options"])

    print("")
    print("/etc/fstab (intent):")
    rows = [m for m in report["host"]["fstab"] if not app_host or m["host"] == app_host]
    if not rows:
        print("    (no NFS line for %s)" % app_host)
    for mount in rows:
        print("    [%s] %s" % ("ok  " if mount["mode"] == "soft" else "HARD", mount["line"]))

    print("")
    print("/etc/pve/storage.cfg:")
    if not report.get("storage_read"):
        print("    (not readable here - this machine is not the hypervisor, or /etc/pve is not mounted)")
    elif not report["storage"]:
        print("    (no nfs: storage entries at all - the mount is fstab's alone)")
    for entry in report["storage"]:
        print("    [%s] nfs: %-12s server=%s export=%s path=%s options=%s" % (
            "ok  " if entry["mode"] == "soft" else "HARD", entry["id"], entry.get("server", "?"),
            entry.get("export", "?"), entry.get("path"), entry.get("mount_options") or "(none)"))

    print("")
    print("containers:")
    for vmid in sorted(report["containers"]):
        info = report["containers"][vmid]
        if info.get("skipped"):
            print("    %s %-14s %s - not running, not audited" % (vmid, info["name"], info["status"]))
            continue
        if info.get("unmeasured"):
            print("    %s %-14s UNMEASURED" % (vmid, info["name"]))
            continue
        kind = "unprivileged" if info["config"]["unprivileged"] else "PRIVILEGED"
        print("    %s %-14s %s, %d mp entr(ies)" % (vmid, info["name"], kind,
                                                    len(info["config"]["mounts"])))
        for mp in info["config"]["mounts"]:
            print("        %s" % mp)
        if not info["findings"]:
            print("        no NFS mount of %s inside" % app_host)
        for finding in info["findings"]:
            mount = finding["mount"]
            print("        %s on %s is %s" % (mount["source"], mount["target"], mount["mode"]))
            print("          -> %s" % finding["verdict"])

    print("")
    problems = report["problems"]
    real = [p for p in problems if not p[0].startswith("note:") and p[0] != "unmeasured"]
    unmeasured = [p for p in problems if p[0] == "unmeasured"]
    notes = [p for p in problems if p[0].startswith("note:")]
    for title, detail in notes:
        print("  .  %s: %s" % (title[6:], detail))
    for title, detail in unmeasured:
        print("  ?  %s" % detail)
    for title, detail in real:
        print("  !! %s: %s" % (title, detail))
    if not real and unmeasured:
        print("  ?   nothing hard where this could look - but %d place(s) above could not be measured, "
              "so this is not a clean bill" % len(unmeasured))
    elif not real:
        print("  ok  no hard mount of the app host found anywhere this could look")
    return 1 if real else (2 if unmeasured else 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--app-host", default=APP_HOST_DEFAULT,
                    help="only report mounts of this server (default %s; empty string = all)"
                         % APP_HOST_DEFAULT)
    ap.add_argument("--fixture", help="read canned files from this directory instead of the machine")
    ap.add_argument("--container", action="append",
                    help="audit only these container ids (repeatable)")
    ap.add_argument("--json", action="store_true", help="the report as JSON instead of text")
    args = ap.parse_args()

    source = Source(args.fixture)
    report = audit(source, args.app_host, set(args.container) if args.container else None)
    report["read_errors"] = source.errors
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        real = [p for p in report["problems"] if not p[0].startswith("note:") and p[0] != "unmeasured"]
        return 1 if real else 0
    code = render(report)
    if source.errors:
        print("")
        print("could not read:")
        for err in source.errors:
            print("    %s" % err)
    return code


if __name__ == "__main__":
    sys.exit(main())
