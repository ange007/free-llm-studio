# -*- coding: utf-8 -*-
"""Three fixes to the dashboard, each from its first measurement.

* `/api/tasks` took **14.4 s**: it walked the whole project tree looking for `docs/TASKS`. The projects are
  at known depths (`<root>/<name>`, `<root>/libs/<name>`, `<root>/components/<name>`), so it now looks only
  there.
* `/api/policy` invented a model called `-contributor`: hand-rolled line parsing of a YAML file that has
  wrapped comments and several sections with the same shape. PyYAML is already installed on this host (the
  traefik route helper uses it), so the file is parsed as YAML.
* `/api/usage` returned `401`: the key on this host is the bridge's virtual key, and `/spend/logs` wants the
  master key, which lives on the gateway and is deliberately not copied here. So usage comes from a snapshot
  the gateway writes for itself, and the page shows the snapshot's age rather than pretending it is live.
"""
import io
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/dash-server"
text = io.open(PATH, encoding="utf-8").read()

OLD_TASKS = '''    def produce():
        found = {}
        for root, dirs, files in os.walk(PROJECTS_ROOT):
            if os.path.basename(root) != "TASKS":
                dirs[:] = [d for d in dirs if d not in ("node_modules", ".git", "vendor", "dist", "build")]
                continue
            project = os.path.relpath(os.path.dirname(os.path.dirname(root)), PROJECTS_ROOT)
            entry = found.setdefault(project, {"open": [], "done": 0})
            for name in sorted(files):
                if not name.endswith(".md"):
                    continue
                path = os.path.join(root, name)
                try:
                    head = io.open(path, encoding="utf-8", errors="replace").read(1200)
                    age = (time.time() - os.path.getmtime(path)) / 86400.0
                except OSError:
                    head, age = "", 0
                match = TASK_HEAD.search(head)
                entry["open"].append({"id": name[:-3], "severity": match.group(1) if match else "?",
                                      "age": round(age, 1)})
            done = os.path.join(root, "done")
            if os.path.isdir(done):
                entry["done"] = len([1 for name in os.listdir(done) if name.endswith(".md")])
            dirs[:] = []
        return found
    return cached("tasks", 120, produce)'''

NEW_TASKS = '''    def candidates():
        """Where a project can be, without walking a tree that holds node_modules.

        Walking `/mnt/mega` cost 14.4 s per call. The projects sit at two known depths: directly under the
        root, and under `libs/` or `components/`.
        """
        out = []
        try:
            names = sorted(os.listdir(PROJECTS_ROOT))
        except OSError:
            return out
        for name in names:
            if name.startswith("."):
                continue
            out.append(name)
            if name in ("libs", "components"):
                try:
                    out += ["%s/%s" % (name, child) for child in sorted(os.listdir(
                        os.path.join(PROJECTS_ROOT, name))) if not child.startswith(".")]
                except OSError:
                    continue
        return out

    def produce():
        found = {}
        for project in candidates():
            root = os.path.join(PROJECTS_ROOT, project, "docs", "TASKS")
            if not os.path.isdir(root):
                continue
            entry = found.setdefault(project, {"open": [], "done": 0})
            try:
                names = sorted(os.listdir(root))
            except OSError:
                continue
            for name in names:
                if not name.endswith(".md"):
                    continue
                path = os.path.join(root, name)
                try:
                    head = io.open(path, encoding="utf-8", errors="replace").read(1200)
                    age = (time.time() - os.path.getmtime(path)) / 86400.0
                except OSError:
                    head, age = "", 0
                match = TASK_HEAD.search(head)
                entry["open"].append({"id": name[:-3], "severity": match.group(1) if match else "?",
                                      "age": round(age, 1)})
            done = os.path.join(root, "done")
            if os.path.isdir(done):
                entry["done"] = len([1 for name in os.listdir(done) if name.endswith(".md")])
        return found
    return cached("tasks", 120, produce)'''

OLD_POLICY_BODY = text[text.index('    def produce():\n        path = os.path.join(MIRROR, "providers.yaml")'):
                       text.index('PAGE = r"""')]

NEW_POLICY_BODY = '''    def produce():
        path = os.path.join(MIRROR, "providers.yaml")
        out = {"deny": [], "pins": [], "paid": {}, "age_hours": None, "error": ""}
        try:
            data = yaml.safe_load(io.open(path, encoding="utf-8", errors="replace").read()) or {}
            out["age_hours"] = round((time.time() - os.path.getmtime(path)) / 3600.0, 1)
        except Exception as error:                                # noqa: BLE001
            out["error"] = str(error)[:120]
            return out
        for model, rule in (data.get("deny") or {}).items():
            if isinstance(rule, dict):
                out["deny"].append({"model": model, "reason": str(rule.get("reason") or "")[:110],
                                    "tiers": list(rule.get("tiers") or [])})
            else:
                out["deny"].append({"model": model, "reason": str(rule)[:110], "tiers": []})
        for tier, rule in (data.get("pin_head") or {}).items():
            if isinstance(rule, dict):
                out["pins"].append({"tier": tier, "model": str(rule.get("model") or ""),
                                    "until": str(rule.get("until") or "")})
        out["paid"] = {name: bool(value) for name, value in (data.get("paid") or {}).items()
                       if isinstance(value, bool)}
        out["deny"].sort(key=lambda row: row["model"])
        return out
    return cached("policy", 300, produce)


def usage_snapshot():
    """Per-model usage, from the snapshot the gateway writes for itself.

    Not read live: `/spend/logs` needs the gateway's master key, and that key stays on the gateway. The
    snapshot is written there by `model-usage-json` and copied into the mirror, so this reports its age.
    """
    def produce():
        path = os.path.join(MIRROR, "usage.json")
        try:
            data = json.load(io.open(path, encoding="utf-8"))
            data["age_minutes"] = round((time.time() - os.path.getmtime(path)) / 60.0, 1)
            data.setdefault("error", "")
            return data
        except Exception as error:                                # noqa: BLE001
            return {"error": "the snapshot is not there yet (%s)" % str(error)[:80],
                    "models": [], "totals": {}, "age_minutes": None}
    return cached("usage_snapshot", 60, produce)


'''

for old, new, what in ((OLD_TASKS, NEW_TASKS, "the task walk"),
                       (OLD_POLICY_BODY, NEW_POLICY_BODY, "the policy parser")):
    if old not in text:
        raise SystemExit("  [!!] %s is not what this patch expects" % what)
    text = text.replace(old, new, 1)

text = text.replace("import urllib.error\nimport urllib.request",
                    "import urllib.error\nimport urllib.request\n\nimport yaml", 1)
text = text.replace('        if path == "/api/usage":\n            return self._json(usage())',
                    '        if path == "/api/usage":\n            return self._json(usage_snapshot())', 1)

io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("  patched %s (%d lines)" % (PATH, len(text.splitlines())))
