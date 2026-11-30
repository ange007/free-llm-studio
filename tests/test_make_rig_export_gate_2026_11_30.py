"""make-rig refuses an export that still carries what the 2026-11-30 build found (2026-11-30).

`rig/make-rig.sh` is the owner-designated public path, and its refusal is the point: a build that "mostly"
redacted is worse than no build. The 2026-11-30 build on the candidate `b6b7e1b7` refused for two *measured*
reasons, and the refusal was right.

* **empty files** - a toolchain *fixture* ships its package marker as a zero-byte `__init__.py` on purpose;
  the fixture under test does not need to import itself. A six-file block of those made the build refuse its
  own export. Every other zero-byte file is still a truncated source, and still refused.

* **private DNS names** - the proxy's router rules name the second zone of this network's own DNS
  (`devtools.home.local`); the anonymiser has no rule for a `*.home.local` name, and
  `publish-audit --side core` catches it. The build's default step is where such a name becomes a public
  placeholder again.
"""
# slot-test: runs rig/make-rig.sh against a throwaway export source
import json
import os
import shutil
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_BASE = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
SCRIPT = os.path.join(ROOT, "rig", "make-rig.sh")


def _repo(tmp_path):
    """A minimal private repository the build may copy from, with the gate's own tools beside it."""
    repo = tmp_path / "src"
    (repo / "rig").mkdir(parents=True)
    for name in ("make-rig.sh", "publish-audit.py", "key-shapes.pcre"):
        shutil.copy(os.path.join(ROOT, "rig", name), str(repo / "rig" / name))
    (repo / "devtools-stacks/proxy").mkdir(parents=True, exist_ok=True)
    with open(str(repo / "devtools-stacks/proxy/dynamic.yml"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write("http:\n  routers:\n    devtools_local:\n"
                     "      rule: Host(`devtools.local`) || Host(`devtools.home.local`)\n"
                     "      entryPoints:\n      - web\n      service: homarr\n")
    (repo / "devtools-stacks/app-host-scripts/toolchains/python313/fixture/tests").mkdir(parents=True, exist_ok=True)
    (repo / "devtools-stacks/app-host-scripts/toolchains/python313/fixture/tests/__init__.py").write_bytes(b"")
    return repo


MANIFEST = {
    "version": 1,
    "half": "integration",
    "include": [
        {"path": "devtools-stacks/proxy", "why": "the proxy's dynamic router file"},
        {"path": "devtools-stacks/app-host-scripts/toolchains", "why": "the toolchain fixtures"},
    ],
    "exclude_paths": [],
    "skills": [],
    "host_scripts": [],
    "units": [],
    "litellm_tools": [],
    "litellm_left_behind": [],
    "defaults": [],
    "readme": None,
    "exclude_notes": [],
    "unresolved": {"claimed_by_both": [], "claimed_by_neither": []},
}


def _fixture_manifest(tmp_path, defaults=None):
    path = tmp_path / "src" / "docs" / "rig" / "manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.loads(json.dumps(MANIFEST))
    payload["defaults"] = defaults or []
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)
    return path


def _build(tmp_path, out_name="out"):
    src = str(tmp_path / "src")
    out = tmp_path / out_name
    done = subprocess.run(["bash", src + "/rig/make-rig.sh", "--out", str(out)],
                           capture_output=True, text=True, env=dict(os.environ, **ENV_BASE))
    return done, out


def test_a_fixture_toolchain_package_marker_may_be_empty_and_the_build_is_ready(tmp_path):
    """A zero-byte fixture `__init__.py` is the package marker, not a truncated source."""
    repo = _repo(tmp_path)
    # This test isolates the empty-file cause: the router file carries no private name of its own.
    with open(str(repo / "devtools-stacks/proxy/dynamic.yml"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write("http:\n  routers:\n    devtools_local:\n"
                     "      rule: Host(`devtools.local`) || Host(`devtools.example.local`)\n"
                     "      entryPoints:\n      - web\n      service: homarr\n")
    _fixture_manifest(tmp_path)
    done, out = _build(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    marker = out / "devtools-stacks/app-host-scripts/toolchains/python313/fixture/tests/__init__.py"
    assert marker.is_file() and marker.stat().st_size == 0


def test_a_private_dns_zone_becomes_a_public_default(tmp_path):
    """The proxy router's second zone is per-installation: the build must apply the public default."""
    repo = _repo(tmp_path)
    default = {
        "path": "devtools-stacks/proxy/dynamic.yml",
        "match": "Host\\(`([a-z0-9\\-]+)\\.home\\.local`\\)",
        "replace": "Host(`\\g<1>.example.local)",
        "why": "the second zone is the reader's own, not this rig's (rig-host-29)",
    }
    _fixture_manifest(tmp_path, defaults=[default])
    done, out = _build(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    rule = (out / "devtools-stacks/proxy/dynamic.yml").read_text(encoding="utf-8")
    assert "devtools.home.local" not in rule
    assert "devtools.example.local" in rule


def test_a_private_dns_zone_refuses_the_build_without_the_default(tmp_path):
    """Without the public default, the private zone is a private reference, and the build refuses."""
    repo = _repo(tmp_path)
    # No default: the private second zone travels as-is.
    _fixture_manifest(tmp_path, defaults=[])
    done, out = _build(tmp_path)
    assert done.returncode == 1
    assert "mdns name" in done.stdout
    assert "devtools.home.local" in (out / "devtools-stacks/proxy/dynamic.yml").read_text(encoding="utf-8")


def test_a_truncated_file_outside_the_fixture_markers_is_still_refused(tmp_path):
    """The empty-file refusal keeps its teeth outside the fixture packages it knows about."""
    repo = _repo(tmp_path)
    (repo / "devtools-stacks/proxy/model-bootstrap").write_bytes(b"")
    _fixture_manifest(tmp_path)
    done, out = _build(tmp_path)
    assert done.returncode == 1
    assert "EMPTY FILE (truncated source)" in done.stdout
    assert (out / "devtools-stacks/proxy/model-bootstrap").read_bytes() == b""


def test_the_skill_row_replaces_the_private_dev_domains(tmp_path):
    """The pihole row's two app names are this rig's dev domains, not a reader's."""
    repo = _repo(tmp_path)
    # This test isolates the skill row: the router file carries no private name of its own.
    with open(str(repo / "devtools-stacks/proxy/dynamic.yml"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write("http:\n  routers:\n    devtools_local:\n"
                     "      rule: Host(`devtools.local`) || Host(`devtools.example.local`)\n"
                     "      entryPoints:\n      - web\n      service: homarr\n")
    (repo / "devtools-stacks/openhands-canvas/skills/self-infrastructure").mkdir(parents=True, exist_ok=True)
    (repo / "devtools-stacks/openhands-canvas/skills/self-infrastructure/SKILL.md").write_text(
        "| DNS - `*.local`, `*.home.local`, `kontrl.now`, `vicus.now` | LXC `pihole` |\n",
        encoding="utf-8",
    )
    default = {
        "path": "devtools-stacks/openhands-canvas/skills/self-infrastructure/SKILL.md",
        "match": "`kontrl\\.now`, `vicus\\.now`",
        "replace": "`*.now`",
        "why": "the two app names were this rig's dev domains; a reader's rig has its own",
    }
    # include the skill file
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["include"] = MANIFEST["include"] + [
        {"path": "devtools-stacks/openhands-canvas/skills/self-infrastructure", "why": "the self-infrastructure skill"},
    ]
    path = tmp_path / "src" / "docs" / "rig" / "manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest["defaults"] = [default]
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle)
    done, out = _build(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    row = (out / "devtools-stacks/openhands-canvas/skills/self-infrastructure/SKILL.md").read_text(encoding="utf-8")
    assert "kontrl.now" not in row and "vicus.now" not in row
    assert "`*.now`" in row
