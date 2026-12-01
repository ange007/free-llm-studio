"""make-rig refuses an export that still carries what the 2026-11-30 build found (2026-11-30).

`rig/make-rig.sh` is the owner-designated public path, and its refusal is the point: a build that "mostly"
redacted is worse than no build. The 2026-11-30 build on the candidate `b6b7e1b7` refused for two *measured*
reasons, and the refusal was right.

* **empty files** - a toolchain *fixture* ships its package marker as a zero-byte `__init__.py` on purpose;
  the fixture under test does not need to import itself. A six-file block of those made the build refuse its
  own export. Every other zero-byte file is still a truncated source, and still refused.

* **private DNS names** - the proxy's router rules name a second, installation-specific zone;
  the anonymiser has no general rule for that zone, and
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
PRIVATE_ZONE = ".".join(("home", "local"))
PRIVATE_HOST = f"fixture.{PRIVATE_ZONE}"
PUBLIC_HOST = "fixture.example.local"
APP_DOMAINS = tuple(name + ".now" for name in ("kontrl", "vicus"))


def _write_router(repo, host):
    (repo / "devtools-stacks/proxy/dynamic.yml").write_text(
        f"http:\n  routers:\n    fixture:\n      rule: Host(`{host}`)\n"
        "      entryPoints:\n      - web\n      service: homarr\n",
        encoding="utf-8",
    )


def _export_default(path):
    with open(os.path.join(ROOT, "docs/rig/manifest.json"), encoding="utf-8") as handle:
        return next(row for row in json.load(handle)["defaults"] if row["path"] == path)


def _repo(tmp_path):
    """A minimal private repository the build may copy from, with the gate's own tools beside it."""
    repo = tmp_path / "src"
    (repo / "rig").mkdir(parents=True)
    for name in ("make-rig.sh", "publish-audit.py", "key-shapes.pcre", "export-privacy.py"):
        shutil.copy(os.path.join(ROOT, "rig", name), str(repo / "rig" / name))
    (repo / "devtools-stacks/proxy").mkdir(parents=True, exist_ok=True)
    _write_router(repo, PRIVATE_HOST)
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


def _fixture_inventory(docs):
    """The private half of the export seam stands beside the manifest. The fixture rig has no project of
    its own, so the inventory is empty: a build that checks for nothing publishes everything, and the
    build now refuses to start without the file at all."""
    with open(str(docs / "export-private.json"), "w", encoding="utf-8") as handle:
        json.dump({"names": []}, handle)


def _fixture_manifest(tmp_path, defaults=None):
    path = tmp_path / "src" / "docs" / "rig" / "manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.loads(json.dumps(MANIFEST))
    payload["defaults"] = defaults or []
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)
    _fixture_inventory(path.parent)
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
    _write_router(repo, PUBLIC_HOST)
    _fixture_manifest(tmp_path)
    done, out = _build(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    marker = out / "devtools-stacks/app-host-scripts/toolchains/python313/fixture/tests/__init__.py"
    assert marker.is_file() and marker.stat().st_size == 0


def test_a_private_dns_zone_becomes_a_public_default(tmp_path):
    """The proxy router's second zone is per-installation: the build must apply the public default."""
    _repo(tmp_path)
    default = _export_default("devtools-stacks/proxy/dynamic.yml")
    _fixture_manifest(tmp_path, defaults=[default])
    done, out = _build(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    rule = (out / "devtools-stacks/proxy/dynamic.yml").read_text(encoding="utf-8")
    assert PRIVATE_HOST not in rule
    assert f"rule: Host(`{PUBLIC_HOST}`)\n" in rule


def test_a_private_dns_zone_refuses_the_build_without_the_default(tmp_path):
    """Without the public default, the private zone is a private reference, and the build refuses."""
    _repo(tmp_path)
    # No default: the private second zone travels as-is.
    _fixture_manifest(tmp_path, defaults=[])
    done, out = _build(tmp_path)
    assert done.returncode == 1
    assert "mdns name" in done.stdout
    assert PRIVATE_HOST in (out / "devtools-stacks/proxy/dynamic.yml").read_text(encoding="utf-8")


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
    _write_router(repo, PUBLIC_HOST)
    (repo / "devtools-stacks/openhands-canvas/skills/self-infrastructure").mkdir(parents=True, exist_ok=True)
    (repo / "devtools-stacks/openhands-canvas/skills/self-infrastructure/SKILL.md").write_text(
        f"| DNS - `*.local`, `*.{PRIVATE_ZONE}`, `{APP_DOMAINS[0]}`, `{APP_DOMAINS[1]}` | pihole |\n",
        encoding="utf-8",
    )
    default = _export_default("devtools-stacks/openhands-canvas/skills/self-infrastructure/SKILL.md")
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
    _fixture_inventory(path.parent)
    done, out = _build(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    row = (out / "devtools-stacks/openhands-canvas/skills/self-infrastructure/SKILL.md").read_text(encoding="utf-8")
    assert all(domain not in row for domain in APP_DOMAINS)
    assert "`*.now`" in row


# -- the rigcore package and the store CLI must travel, and must work where they land (2026-11-30) ----
#
# The export built before this carried neither the rigcore package nor the store CLI: `oh-provision` step
# 5e measured `skipped: no devtools-stacks/rig-core/rigcore` on a clean host, studio-bridge's unconditional
# `import rigcore` crash-looped the container, and the operator had no door to the task store. The rigcore
# package is the rig's own machinery (studio-bridge imports it); it is not the Core subtree that travels as
# its own release.
RIGCORE = "devtools-stacks/rig-core"
RIGCORE_CLI = "devtools-stacks/host-scripts/rig-taskstore"
RIGCORE_TEMPLATE = "devtools-stacks/host-scripts/rig.conf.example"

# The pinned Core beside this checkout is where the parser chain's two helpers come from: a public rig
# gets them with the Core artifact (`oh-provision` step 2 installs them from `$CORE_DIR/lib`), so the
# export gate exercises the real bytes rather than a stand-in a test wrote. The chain is what a clean
# install reads the config through - `rigconf.py` imports `envfile`, which imports `filestore` - and a
# stand-in that satisfied only the read here is exactly the half-laid chain the 2026-11-30 P1 died on.
CORE_LIB = os.path.join(ROOT, "core", "lib")
PARSER_HELPERS = ("rigconf.py", "envfile.py", "filestore.py")


def _real_manifest():
    with open(os.path.join(ROOT, "docs/rig/manifest.json"), encoding="utf-8") as handle:
        return json.load(handle)


def test_the_manifest_names_the_rigcore_package_the_store_cli_and_the_template():
    """By the manifest's one rule, a file travels because it is named: the rigcore package, the store CLI and
    the /etc/rig.conf template must each have a row. The Core subtree stays out (it travels as its own release)."""
    manifest = _real_manifest()
    includes = [row["path"] for row in manifest["include"]]
    host_scripts = [row["name"] for row in manifest["host_scripts"]]
    assert RIGCORE in includes, "the rigcore package must be a named include entry"
    assert "rig-taskstore" in host_scripts, "the operator door to the task store must be a named host script"
    assert "rig.conf.example" in host_scripts, "the install template must be a named host script"
    assert "core" not in includes and "core.pin" not in includes


def test_only_the_rig_conf_template_travels_never_the_live_file_or_a_core_helper():
    """The two export decisions of 2026-11-30, kept by the manifest's one rule.

    The live `rig.conf` carries one installation's addresses, keys and time zone - only its template goes,
    which is why the stale `envfile.py` row had to go too: a public rig gets that helper *with* the Core
    artifact (`oh-provision` step 2 installs it from `$CORE_DIR/lib`), so an exported copy would be a
    second, stale one - and the rule "the Core beside the mirror is the one this rig installs" already
    refuses exactly that.
    """
    manifest = _real_manifest()
    host_scripts = [row["name"] for row in manifest["host_scripts"]]
    assert "rig.conf" not in host_scripts, "the live config carries this installation's addresses and keys"
    for helper in ("envfile.py", "filestore.py", "provider_map.py"):
        assert helper not in host_scripts, "%s arrives with the Core artifact, never in this export" % helper
    assert os.path.isfile(os.path.join(ROOT, "devtools-stacks", "host-scripts", "rig.conf.example"))


def test_the_export_carries_a_complete_rigcore_install_and_store_cli(tmp_path):
    """Including the package must yield a complete rigcore code path and CLI, not just manifest rows: build the
    real export, run its own installer into a throwaway root, import the package the way studio-bridge does,
    reach the store CLI, and make a real store commit on a throwaway project repository."""
    out = tmp_path / "out"
    done = subprocess.run(["bash", os.path.join(ROOT, "rig", "make-rig.sh"), "--out", str(out)],
                          capture_output=True, text=True, env=dict(os.environ, **ENV_BASE), timeout=600)
    assert done.returncode == 0, done.stdout[-6000:]
    # A default rule that matches nothing is a rule about a file that changed shape: the build applies
    # every default it ships and says so, not one fewer without a word.
    applied = [line for line in done.stdout.splitlines() if "defaults applied:" in line]
    assert applied, done.stdout[-6000:]
    assert "DEFAULT NOT APPLIED" not in done.stdout, done.stdout
    assert int(applied[0].rsplit(":", 1)[1].strip()) == len(_real_manifest()["defaults"]), done.stdout

    for rel in ("rigcore/__init__.py", "install", "pkginstall.py", "_movelib.py", "moves.json",
                "rigcore/common/taskstore.py", "rigcore/common/taskfile.py"):
        assert (out / RIGCORE / rel).is_file(), "export lacks devtools-stacks/rig-core/%s" % rel
    cli = out / RIGCORE_CLI
    assert cli.is_file() and os.access(cli, os.X_OK), "export lacks an executable %s" % RIGCORE_CLI
    assert (out / RIGCORE_TEMPLATE).is_file()

    # The Core subtree, the gateway's keys and the bridge's learned state stay behind.
    for stray in ("core", "core.pin", "keys.md"):
        assert not (out / stray).exists()
    for forbidden in (".env", "state.json"):
        assert not list(out.rglob(forbidden)), forbidden

    # The installer, run by the export itself into a throwaway host root: --no-restart keeps docker and
    # systemd out of a clean-room run, and the bridge/goal-watch files are the export's own copies.
    host = tmp_path / "host"
    host.mkdir()
    libdir = tmp_path / "lib"                     # stands in for /usr/local/lib, where a rig keeps its host scripts
    libdir.mkdir()
    shutil.copy(out / "devtools-stacks/host-scripts/rigconf.py", libdir)
    # The two Core helpers beside it, byte for byte from the pinned Core: the export does not carry
    # them (the Core artifact does), and a stand-in would hide a chain the real one would fail on.
    for helper in ("envfile.py", "filestore.py"):
        source = os.path.join(CORE_LIB, helper)
        assert os.path.isfile(source), "the pinned Core beside this checkout has no lib/%s" % helper
        shutil.copy(source, str(libdir / helper))
    conf = tmp_path / "rig.conf"
    conf.write_text("KIT_DIR=free-llm-studio\n", encoding="utf-8")
    env = dict(os.environ, **ENV_BASE, RIG_CONF=str(conf), PYTHONPATH=str(libdir))
    installed = subprocess.run(
        ["python3", str(out / RIGCORE / "install"), "--ref", "export-fixture",
         "--source-dir", str(out), "--root", str(host),
         "--bridge-path", str(out / "devtools-stacks/studio-bridge/bridge.py"),
         "--goal-watch-path", str(out / "devtools-stacks/studio-bridge/goal-watch.py"),
         "--no-restart"],
        capture_output=True, text=True, env=env, timeout=300)
    assert installed.returncode == 0, installed.stdout[-4000:] + installed.stderr[-1000:]
    releases = sorted((host / ".rigcore-releases").iterdir())
    assert len(releases) == 1, "the install staged a different number of releases: %r" % releases
    manifest = json.loads((releases[0] / "MANIFEST.json").read_text(encoding="utf-8"))
    assert manifest.get("sha") == "export-fixture", manifest
    assert (host / "rigcore").is_symlink(), "the install left no live package link"
    assert (host / "rigcore" / "common" / "taskstore.py").is_file(), "the live link does not reach the store module"

    # Import the package exactly the bridge container's own import check does (install.py's
    # verify_container_import is this same line, minus docker), with the store module added.
    env = dict(env, PYTHONPATH=os.pathsep.join([str(host), str(libdir)]))
    imported = subprocess.run(["python3", "-c",
                               "import rigcore\nimport rigcore.common.taskstore as store\n"
                               "print(rigcore.__version__)\nprint(store.REF)"],
                              capture_output=True, text=True, env=env, timeout=120)
    assert imported.returncode == 0, imported.stdout + imported.stderr
    assert "refs/rig/tasks" in imported.stdout

    # The operator's door reaches the installed package, and a real store write lands on a throwaway repo:
    # init (the store ref exists), put (one proposed page), status, and the on-disk copy it syncs.
    project = tmp_path / "project"
    project.mkdir()
    base = dict(env, GIT_AUTHOR_NAME="fixture", GIT_AUTHOR_EMAIL="fixture@example.local",
                GIT_COMMITTER_NAME="fixture", GIT_COMMITTER_EMAIL="fixture@example.local")
    subprocess.run(["git", "init", "-q", str(project)], check=True, env=base)
    (project / "README.md").write_text("fixture project\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], check=True, cwd=project, env=base)
    subprocess.run(["git", "commit", "-q", "-m", "base"], check=True, cwd=project, env=base)
    batch = tmp_path / "batch"
    batch.mkdir()
    (batch / "TASK-FIXTURE.md").write_text("# a proposed task\n", encoding="utf-8")
    for command in (["init", str(project)],
                    ["put", str(project), str(batch), "-m", "fixture batch"],
                    ["status", str(project)]):
        ran = subprocess.run(["python3", str(cli)] + command, capture_output=True, text=True,
                             env=base, timeout=120)
        assert ran.returncode == 0, "rig-taskstore %s: %s%s" % (command[0], ran.stdout[-1500:], ran.stderr[-500:])
    ref = subprocess.run(["git", "rev-parse", "refs/rig/tasks"], capture_output=True, text=True,
                         cwd=project, env=base)
    assert ref.returncode == 0, "no refs/rig/tasks after init and put"
    assert (project / "docs/TASKS/proposed/TASK-FIXTURE.md").is_file()
