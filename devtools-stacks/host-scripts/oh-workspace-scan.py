#!/usr/bin/env python3
"""Describe the projects in the workspace, from the files themselves.

Runs inside the container that owns /workspace. Prints the block that goes into `01-workspace.md`, so the
skill stops being a hand-written list of one rig's projects: a colleague with entirely different code gets an
accurate table without editing anything.

Detection is deliberately shallow — what a framework's own marker files say, nothing inferred. A project we
cannot identify is still listed, because "unknown stack" is more useful than silence.
"""
import json
import os
import re
import sys

ROOT = os.environ.get("WORKSPACE_ROOT", "/workspace")
# directories that hold projects rather than being one
CONTAINERS = ("libs", "components", "packages", "apps")
SKIP = {"project", ".git", "node_modules", "vendor", ".idea", ".vscode"}


def read(path, limit=200000):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read(limit)
    except Exception:
        return ""


def describe(path):
    """A short, factual stack line for one directory."""
    bits = []
    composer = read(os.path.join(path, "composer.json"))
    if composer:
        try:
            req = (json.loads(composer) or {}).get("require") or {}
        except Exception:
            req = {}
        laravel = req.get("laravel/framework") or ""
        php = req.get("php") or ""
        if laravel:
            bits.append("Laravel " + re.sub(r"[^0-9.]", "", laravel).split(".")[0])
        elif os.path.exists(os.path.join(path, "artisan")):
            bits.append("Laravel")
        elif not laravel:
            bits.append("PHP package")
        if php:
            # a constraint is often several ranges — «^5.6|^7.0» must not become «5.67»
            m = re.search(r"\d+\.\d+", php)
            if m:
                bits.append("PHP " + m.group(0))
        for extra, label in (("laravel/passport", "Passport"), ("laravel/pennant", "Pennant"),
                             ("livewire/livewire", "Livewire"), ("filament/filament", "Filament")):
            if extra in req:
                bits.append(label)
    pkg = read(os.path.join(path, "package.json"))
    if pkg:
        try:
            d = json.loads(pkg) or {}
        except Exception:
            d = {}
        deps = dict(d.get("dependencies") or {}, **(d.get("devDependencies") or {}))
        for dep, label in (("vue", "Vue"), ("react", "React"), ("svelte", "Svelte"),
                           ("next", "Next"), ("nuxt", "Nuxt")):
            if dep in deps:
                bits.append("%s %s" % (label, re.sub(r"[^0-9.]", "", deps[dep]).split(".")[0]))
                break
        for dep, label in (("vite", "Vite"), ("webpack", "Webpack"), ("typescript", "TypeScript"),
                           ("@playwright/test", "Playwright")):
            if dep in deps:
                bits.append(label)
        if not bits and d.get("name"):
            bits.append("npm package " + str(d.get("name"))[:30])
    if not bits:
        for marker, label in (("pyproject.toml", "Python"), ("go.mod", "Go"), ("Cargo.toml", "Rust"),
                              ("Gemfile", "Ruby"), ("pom.xml", "Java")):
            if os.path.exists(os.path.join(path, marker)):
                bits.append(label)
                break
    return ", ".join(bits) or "stack not determined"


def entries():
    out = []
    try:
        names = sorted(os.listdir(ROOT))
    except Exception as e:
        print("cannot read %s: %s" % (ROOT, e), file=sys.stderr)
        return out
    for name in names:
        if name in SKIP or name.startswith("."):
            continue
        path = os.path.join(ROOT, name)
        if not os.path.isdir(path):
            continue
        if name in CONTAINERS:
            for sub in sorted(os.listdir(path)):
                if sub in SKIP or sub.startswith("."):
                    continue
                p = os.path.join(path, sub)
                if os.path.isdir(p):
                    out.append(("%s/%s/%s" % (ROOT, name, sub), describe(p)))
        else:
            out.append((path, describe(path)))
    return out


rows = entries()
width = max([len(p) for p, _ in rows] + [30]) + 2
for path, what in rows:
    print("    %-*s %s" % (width, path, what))
if not rows:
    print("    (nothing found in %s)" % ROOT)
