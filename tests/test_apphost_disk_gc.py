"""2026-10-23: VM 105's root disk filled twice in one day. These pin the two things that keep it from happening again.

 - ONE image table (rig-images.conf, read and built by rigimages.py): one node image for unit, build, typecheck AND the browser, one php image
   for PHP suites and the demo stacks. A literal image in a script is a bug (the ratchet below), because two Playwright images of 2.3 and 2.5 GB,
   node:22, five php images and seven node ones sat beside each other, each named by a different script.
 - rig-apphost-gc's deep run: when space is short or weekly it removes what the table does not name - orphan previews, unused images, the
   dependency volume of a deleted package - and nothing else; the owner's images and every stack's images are untouched.
"""
import os
import re
import sys

import conftest
import pytest

REPO = conftest.REPO_ROOT
APP_HOST = REPO + "/devtools-stacks/app-host-scripts"
GC = APP_HOST + "/rig-apphost-gc"
sys.path.insert(0, APP_HOST)
sys.path.insert(0, REPO + "/devtools-stacks/host-scripts")
import rigconf  # noqa: E402
import rigimages  # noqa: E402

NOW = 1_800_000_000.0
DAY = 86400


def _gc():
    return conftest._load_module_from_path(GC, "rig_apphost_gc_disk", {})


@pytest.fixture(autouse=True)
def _table(monkeypatch, tmp_path):
    """The checkout's own table and Dockerfile directories; no host path is read."""
    monkeypatch.setenv("RIG_IMAGES_CONF", APP_HOST + "/rig-images.conf")
    monkeypatch.setenv("SK_IMAGES", APP_HOST + "/images")
    monkeypatch.setenv("SK_IMAGE_LOCKDIR", str(tmp_path))
    monkeypatch.setattr(rigconf, "CONF", str(tmp_path / "no-rig.conf"))


# --- the image table ---------------------------------------------------------------------------------------------------

def test_the_table_names_one_node_and_one_php_image_and_the_allowlist():
    tab = rigimages.table()
    assert rigimages.toolchain_of("node", tab) == "node22" and rigimages.toolchain_of("php", tab) == "php83"
    assert rigimages.base("node22", tab) == "node:22-slim" and rigimages.base("php83", tab) == "php:8.3-cli"
    for bad in ("", "node18", "php83; id", "../x", "NODE22", "node22 "):
        assert rigimages.base(bad, tab) == "", bad
    assert rigimages.toolchain_of("ubuntu", tab) == "" and rigimages.tag("ubuntu", tab) == ""


def test_a_built_toolchain_runs_on_the_hash_of_its_dockerfile_and_a_plain_one_on_its_base():
    import hashlib
    with open(APP_HOST + "/images/node22/Dockerfile", "rb") as handle:
        digest = hashlib.md5(handle.read()).hexdigest()[:12]
    assert rigimages.tag("node") == rigimages.tag("node22") == "rig-node22:" + digest
    assert rigimages.tag("node24") == "node:24-slim"                       # no Dockerfile: the base, exactly as before


def test_the_dockerfiles_are_built_from_the_images_the_table_names():
    tab = rigimages.table()
    for tool in ("node22", "php83"):
        text = open("%s/images/%s/Dockerfile" % (APP_HOST, tool), encoding="utf-8").read()
        assert re.search(r"^FROM %s@sha256:" % re.escape(tab["TOOLCHAIN_" + tool]), text, re.M), tool
    assert "COPY --from=%s " % tab["IMAGE_COMPOSER"] in open(APP_HOST + "/images/php83/Dockerfile", encoding="utf-8").read()
    # node22-e2e lingers as a dead file until rig-ship removes deleted files (rig-ship-2026-10-24-a-deleted-file-is-removed-from-its-hosts): the table never names it
    assert "node22-e2e" not in open(APP_HOST + "/rig-images.conf", encoding="utf-8").read()


def test_the_one_php_image_draws_text_and_keeps_the_stable_name_the_demo_stacks_name():
    text = open(APP_HOST + "/images/php83/Dockerfile", encoding="utf-8").read()
    assert "docker-php-ext-configure gd --with-freetype --with-jpeg" in text and "libfreetype6-dev" in text
    assert rigimages.aliases("php") == ["rig-php-demo:8.3"] and rigimages.aliases("node") == []


def test_ref_is_the_build_when_the_host_has_it_else_the_base(monkeypatch):
    monkeypatch.setattr(rigimages, "has_image", lambda ref: False)
    assert rigimages.ref("node") == "node:22-slim" and rigimages.ref("php") == "php:8.3-cli"
    monkeypatch.setattr(rigimages, "has_image", lambda ref: True)
    assert rigimages.ref("node") == rigimages.tag("node")


class _Docker:
    """Records the docker calls of rigimages.ensure; `have` is what the host holds, `fail` makes the build fail."""

    def __init__(self, monkeypatch, have=(), fail=False):
        self.calls, self.have, self.fail = [], set(have), fail
        monkeypatch.setattr(rigimages.subprocess, "run", self.run)

    def run(self, cmd, **kwargs):
        self.calls.append(cmd)
        done = type("Done", (), {"returncode": 0, "stdout": "", "stderr": ""})()
        if cmd[:3] == ["docker", "image", "inspect"]:
            done.returncode = 0 if cmd[3] in self.have else 1
        elif cmd[:2] == ["docker", "build"]:
            done.returncode, done.stderr = (1, "boom\nno space left on device") if self.fail else (0, "")
            if not self.fail:
                self.have.add(cmd[cmd.index("-t") + 1])
        return done


def test_ensure_builds_a_missing_toolchain_once_and_moves_the_stable_name_onto_it(monkeypatch):
    docker = _Docker(monkeypatch)
    ref = rigimages.ensure("php", stable=True)
    assert ref == "rig-php-demo:8.3"
    built = [c for c in docker.calls if c[:2] == ["docker", "build"]]
    assert len(built) == 1 and built[0][built[0].index("-t") + 1] == rigimages.tag("php83")
    assert ["docker", "tag", rigimages.tag("php83"), "rig-php-demo:8.3"] in docker.calls
    docker.calls.clear()
    assert rigimages.ensure("php") == rigimages.tag("php83")               # the second call builds nothing
    assert not [c for c in docker.calls if c[:2] == ["docker", "build"]]


def test_ensure_of_a_plain_toolchain_builds_and_tags_nothing(monkeypatch):
    docker = _Docker(monkeypatch)
    assert rigimages.ensure("node24") == "node:24-slim"
    assert docker.calls == []


def test_a_build_that_fails_says_why_and_never_names_an_image_that_is_not_there(monkeypatch):
    _Docker(monkeypatch, fail=True)
    with pytest.raises(RuntimeError, match="no space left on device"):
        rigimages.ensure("node")


def test_the_cli_answers_for_bash(monkeypatch, capsys):
    assert rigimages.main(["base", "node22"]) == 0 and capsys.readouterr().out == "node:22-slim\n"
    assert rigimages.main(["base", "x;id"]) == 0 and capsys.readouterr().out == "\n"
    assert rigimages.main(["tag"]) == 2
    assert rigimages.main(["keep"]) == 0 and "composer:2" in capsys.readouterr().out
    _Docker(monkeypatch, fail=True)
    assert rigimages.main(["ensure", "node"]) == 1


def test_the_keep_set_names_the_roles_their_bases_the_stable_names_and_the_owners_images():
    exact, globs = rigimages.keep()
    assert {rigimages.tag("node"), rigimages.tag("php"), "node:22-slim", "php:8.3-cli", "rig-php-demo:8.3", "composer:2"} <= exact
    assert "node:20-slim" not in exact and "mcr.microsoft.com/playwright:v1.63.0-jammy" not in exact
    for owner in ("lampac*", "louislam/dockge*", "rustdesk/*", "ghcr.io/rekklesna/*", "jhd3197/serverkit*", "traefik*", "postgres*", "axllent/mailpit*", "nginx*",
                  "kontrl-*", "vicus-*", "server-mcp-*"):
        assert owner in globs, owner


# The ratchet: no script names an image; the table does.
LITERAL = re.compile(r"""["'](?:node:\d[^"']*|php:\d[^"']*|rig-php-demo:[^"']*|rig-node22[^"']*|mcr\.microsoft\.com/playwright[^"']*|composer:\d[^"']*)["']""")
NOT_SCRIPTS = ("rig-images.conf", "rigimages.py", "images", "__pycache__")


def test_no_script_of_the_app_host_names_an_image_the_table_owns():
    found = []
    for name in sorted(os.listdir(APP_HOST)):
        path = os.path.join(APP_HOST, name)
        if name in NOT_SCRIPTS or name.endswith((".service", ".timer", ".conf", ".example", ".cjs")) or not os.path.isfile(path):
            continue
        for number, line in enumerate(open(path, encoding="utf-8").read().splitlines(), 1):
            if not line.lstrip().startswith("#") and LITERAL.search(line):
                found.append("%s:%d %s" % (name, number, line.strip()[:100]))
    assert not found, "a literal image in a script - name it in rig-images.conf and ask rigimages.py:\n" + "\n".join(found)


# --- when a deep run is due ---------------------------------------------------------------------------------------------------

def _conf(monkeypatch, tmp_path, text=""):
    (tmp_path / "rig.conf").write_text(text)
    monkeypatch.setattr(rigconf, "CONF", str(tmp_path / "rig.conf"))


def test_a_deep_run_is_due_when_space_is_short_or_the_last_one_is_a_week_old(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path)
    mod = _gc()
    state = str(tmp_path / "state")
    assert "under 15 GB" in mod.deep_reason(9.5, NOW, state)                   # short, whatever the last run says
    assert "none" in mod.deep_reason(40, NOW, state)                            # never ran
    mod.record_deep(NOW - 2 * DAY, state)
    assert mod.deep_reason(40, NOW, state) == ""                                # ran two days ago, space is fine
    mod.record_deep(NOW - 8 * DAY, state)
    assert "7 days" in mod.deep_reason(40, NOW, state)


def test_the_thresholds_are_settings_and_a_nonsense_one_is_the_default(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path, "DISK_GC_MIN_FREE_GB=30\nDISK_GC_DEEP_DAYS=0\n")
    mod = _gc()
    state = str(tmp_path / "state")
    mod.record_deep(NOW - DAY, state)
    assert "under 30 GB" in mod.deep_reason(25, NOW, state)
    assert mod.deep_reason(40, NOW, state) == ""                                # 0 days is not "always": the default 7 stays


# --- the plans ---------------------------------------------------------------------------------------------------------------

def test_the_preview_name_rule_is_the_one_rigcore_makes_names_with():
    import rigcore.previewgc as previewgc
    mod = _gc()
    for stack in ("pie-js-pv-9be65e1d", previewgc.stack_name("components/pie-js", "9be65e1d-aaaa"), previewgc.stack_name("poster-gen", "0123abcd-1")):
        assert mod.PREVIEW.match(stack) and previewgc.short_of(stack), stack
    for other in ("pie-js-demo", "kontrl", "pie-js-pv-9be65e1", "pie-js-pv-9be65e1dd", "-pv-9be65e1d", "pie-js-pv-9BE65E1D"):
        assert not mod.PREVIEW.match(other) and not previewgc.short_of(other), other


def test_only_a_preview_without_a_stack_directory_is_an_orphan():
    mod = _gc()
    box = [{"id": "c1", "name": "pie-js-pv-aaaaaaaa-web-1", "project": "pie-js-pv-aaaaaaaa", "image": "i1", "state": "running"},
           {"id": "c2", "name": "pie-js-pv-bbbbbbbb-web-1", "project": "pie-js-pv-bbbbbbbb", "image": "i2", "state": "exited"},
           {"id": "c3", "name": "pie-js-demo-web-1", "project": "pie-js-demo", "image": "i3", "state": "running"},
           {"id": "c4", "name": "kontrl-app-1", "project": "kontrl", "image": "i4", "state": "running"},
           {"id": "c5", "name": "dockge", "project": "", "image": "i5", "state": "running"}]
    nets = [("n1", "pie-js-pv-aaaaaaaa"), ("n2", "pie-js-pv-bbbbbbbb"), ("n3", "kontrl")]
    gone, gone_nets = mod.plan_orphan_previews(box, nets, {"pie-js-pv-bbbbbbbb", "pie-js-demo", "kontrl"})
    assert [c["id"] for c in gone] == ["c1"] and gone_nets == [("n1", "pie-js-pv-aaaaaaaa")]


def _row(tag, id_="x", age_days=30, size=1e9, project=""):
    return {"id": id_ or tag, "tags": [tag] if isinstance(tag, str) else list(tag), "tagged": NOW - age_days * DAY, "size": size, "project": project}


def _plan(rows, box=(), stacks=(), refs=(), age_days=2):
    mod = _gc()
    exact, globs = rigimages.keep()
    return [tag for tag, _ in mod.plan_images(rows, list(box), exact, globs, set(stacks), set(refs), NOW, age_days * DAY)]


def test_unused_images_the_table_does_not_name_go_and_nothing_else():
    rows = [_row("mcr.microsoft.com/playwright:v1.63.0-jammy", "a"), _row("mcr.microsoft.com/playwright:v1.63.0-noble", "b"),
            _row("node:22", "c"), _row("node:20-slim", "d"), _row("rig-node22-e2e:1381d55d5e89", "e"), _row("rig-php83:5212451381ce", "f"),
            _row(rigimages.tag("node"), "g"), _row(rigimages.tag("php"), "h"), _row("rig-php-demo:8.3", "i"), _row("composer:2", "j"),
            _row("node:22-slim", "k"), _row("php:8.3-cli", "l")]
    assert _plan(rows) == ["mcr.microsoft.com/playwright:v1.63.0-jammy", "mcr.microsoft.com/playwright:v1.63.0-noble", "node:22", "node:20-slim",
                           "rig-node22-e2e:1381d55d5e89", "rig-php83:5212451381ce"]


def test_an_image_a_container_uses_is_never_a_candidate_whatever_it_is_called():
    rows = [_row("node:22", "c"), _row("php-foundation-dev:latest", "z")]
    assert _plan(rows, box=[{"id": "x", "image": "c", "project": "", "name": "admiring_kare", "state": "running"}]) == ["php-foundation-dev:latest"]


def test_the_owners_images_and_the_stacks_images_are_never_candidates():
    owners = ["ghcr.io/lampac-nextgen/lampac:latest", "ghcr.io/rekklesna/proxmoxmcp-plus:latest", "jhd3197/serverkit:latest", "louislam/dockge:1",
              "rustdesk/rustdesk-server:latest", "traefik:v3.1", "postgres:16-alpine", "axllent/mailpit:latest", "nginx:alpine", "kontrl-app:latest",
              "vicus-queue:latest", "server-mcp-server-mcp:latest", "alpine:3.19", "curlimages/curl:latest"]
    assert _plan([_row(tag, "o%d" % n) for n, tag in enumerate(owners)]) == []
    # a stack nobody listed: its directory exists, or its compose file names the image
    rows = [_row("pie-js-pv-aaaaaaaa-web:latest", "p", project="pie-js-pv-aaaaaaaa"), _row("somenew/thing:2", "q"), _row("other/tool:latest", "r"),
            _row("other/tool:3", "s")]
    assert _plan(rows, stacks={"pie-js-pv-aaaaaaaa"}, refs={"somenew/thing:2", "other/tool"}) == ["other/tool:3"]
    # the same preview image with no stack directory: gone, even when it was built a minute ago - nothing will ever start it
    assert _plan([_row("pie-js-pv-aaaaaaaa-web:latest", "p", project="pie-js-pv-aaaaaaaa", age_days=0.001)]) == ["pie-js-pv-aaaaaaaa-web:latest"]


def test_a_recently_tagged_image_waits_and_one_tag_of_two_is_untagged_alone():
    assert _plan([_row("php-foundation-dev:latest", "z", age_days=0.4)]) == []
    assert _plan([_row("php-foundation-dev:latest", "z", age_days=3)]) == ["php-foundation-dev:latest"]
    assert _plan([_row(["node:22-slim", "stray/node:1"], "z")]) == ["stray/node:1"]


def test_a_dangling_image_has_no_tag_and_is_left_to_the_prune():
    assert _plan([dict(_row("x"), tags=[])]) == []


def test_only_the_dependency_volume_of_a_deleted_package_goes(tmp_path):
    mod = _gc()
    for path in ("components/pie-js", "libs/@foundation", "libs/php-foundation"):
        (tmp_path / path).mkdir(parents=True)
    unused = ["nodedeps_pie-js", "nodedeps__at_foundation", "nodedeps_jQuery.myData", "nodedeps__at_gone", "kontrl_db_data", "sk_pw_browsers",
              "vicus_playwright_browsers", "8e5b849eef195c0c9655dc7ad7b9050e06c40c3a34ddf91ab1b1022975e93dcb", "postgresql_postgresql-data", "nodedeps_"]
    assert mod.plan_volumes(unused, str(tmp_path)) == ["nodedeps_jQuery.myData", "nodedeps__at_gone"]
    assert mod.volume_package("nodedeps__at_foundation") == "@foundation" and mod.volume_package("kontrl_db_data") == ""


def test_the_images_a_stack_file_names_are_read(tmp_path):
    mod = _gc()
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "docker-compose.yml").write_text("services:\n  db:\n    image: postgres:16-alpine\n  web:\n    image: 'nginx:alpine'  # x\n    build: .\n")
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "compose.yaml").write_text("services:\n  app:\n    image: rig-php-demo:8.3\n")
    assert mod.stack_refs(str(tmp_path)) == {"postgres:16-alpine", "nginx:alpine", "rig-php-demo:8.3"}
    assert mod.stack_dirs(str(tmp_path)) == {"a", "b"}


# --- the deep run: what it asks docker to do ------------------------------------------------------------------------------------

class _World:
    """A docker host in memory: the inventory the deep run reads and the commands it runs."""

    def __init__(self, mod, monkeypatch, stacks=("pie-js-pv-bbbbbbbb", "kontrl"), refs=()):
        self.ran = []
        box = [{"id": "c1", "name": "pie-js-pv-aaaaaaaa-web-1", "project": "pie-js-pv-aaaaaaaa", "image": "ia", "state": "running"},
               {"id": "c2", "name": "kontrl-app-1", "project": "kontrl", "image": "ik", "state": "running"}]
        rows = [_row("pie-js-pv-aaaaaaaa-web:latest", "ia", project="pie-js-pv-aaaaaaaa", age_days=1), _row("kontrl-app:latest", "ik"),
                _row("mcr.microsoft.com/playwright:v1.63.0-noble", "ip"), _row("node:22-slim", "in"), _row("lampac:latest", "il")]
        self.box = box
        monkeypatch.setattr(mod, "stack_dirs", lambda root=None: set(stacks))
        monkeypatch.setattr(mod, "stack_refs", lambda root=None: set(refs))
        monkeypatch.setattr(mod, "containers", lambda: [c for c in self.box if ["docker", "rm", "-f", c["id"]] not in self.ran])
        monkeypatch.setattr(mod, "networks", lambda: [("n1", "pie-js-pv-aaaaaaaa"), ("n2", "kontrl")])
        monkeypatch.setattr(mod, "images", lambda: rows)
        monkeypatch.setattr(mod, "docker", lambda *args: "nodedeps_gone\nkontrl_db_data\n" if args[:2] == ("volume", "ls") else "")
        monkeypatch.setattr(mod, "run", lambda cmd: self.ran.append(cmd) or 0)
        monkeypatch.setattr(mod, "projects_root", lambda: "/nowhere")


def test_the_deep_run_removes_the_orphan_preview_then_the_image_it_held_then_the_unused_ones_and_the_dead_volume(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path)
    mod = _gc()
    world = _World(mod, monkeypatch)
    assert mod.deep(now=NOW) is False
    assert world.ran == [["docker", "rm", "-f", "c1"], ["docker", "network", "rm", "n1"],
                         ["docker", "rmi", "pie-js-pv-aaaaaaaa-web:latest"], ["docker", "rmi", "mcr.microsoft.com/playwright:v1.63.0-noble"],
                         ["docker", "volume", "rm", "nodedeps_gone"]]
    assert not [c for c in world.ran if "kontrl-app:latest" in c or "lampac:latest" in c or "node:22-slim" in c or "kontrl_db_data" in c]


def test_a_dry_run_says_what_would_go_and_runs_nothing(tmp_path, monkeypatch, capsys):
    _conf(monkeypatch, tmp_path)
    mod = _gc()
    world = _World(mod, monkeypatch)
    assert mod.deep(dry_run=True, now=NOW) is False
    out = capsys.readouterr().out
    assert world.ran == [] and "would remove container pie-js-pv-aaaaaaaa-web-1" in out and "would remove image mcr.microsoft.com/playwright:v1.63.0-noble" in out
    assert "would remove image pie-js-pv-aaaaaaaa-web:latest" in out and "would remove volume nodedeps_gone" in out


def test_when_docker_cannot_list_nothing_is_removed(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path)
    mod = _gc()
    world = _World(mod, monkeypatch)
    monkeypatch.setattr(mod, "containers", lambda: None)
    assert mod.deep(now=NOW) is True and world.ran == []
    monkeypatch.setattr(mod, "containers", lambda: [])
    monkeypatch.setattr(mod, "networks", lambda: [])
    monkeypatch.setattr(mod, "images", lambda: None)
    assert mod.deep(now=NOW) is True and world.ran == []


def test_a_failed_removal_is_reported_and_the_rest_still_run(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path)
    mod = _gc()
    world = _World(mod, monkeypatch)
    monkeypatch.setattr(mod, "run", lambda cmd: world.ran.append(cmd) or (1 if cmd[:2] == ["docker", "rmi"] else 0))
    assert mod.deep(now=NOW) is True
    assert ["docker", "volume", "rm", "nodedeps_gone"] in world.ran


# --- main ---------------------------------------------------------------------------------------------------------------------

def _main(mod, monkeypatch, tmp_path, free, deep_why="", notices=None):   # which() is true for every tool: docker and fstrim
    calls = []
    monkeypatch.setattr(mod, "gc_slots", lambda dry_run=False: [])
    monkeypatch.setattr(mod.shutil, "which", lambda name: "/usr/bin/docker")
    monkeypatch.setattr(mod, "free_gb", lambda path="/": free.pop(0) if len(free) > 1 else free[0])
    monkeypatch.setattr(mod, "deep_reason", lambda value, now=None, path=None: deep_why)
    monkeypatch.setattr(mod, "deep", lambda dry_run=False, now=None: calls.append(("deep", dry_run)) or False)
    monkeypatch.setattr(mod, "run", lambda cmd: calls.append(tuple(cmd[:3])) or 0)
    monkeypatch.setattr(mod, "record_deep", lambda *a, **k: calls.append("recorded"))
    monkeypatch.setattr(mod, "notify_low", lambda value, floor, ran: (notices if notices is not None else []).append((round(value, 1), floor, ran)) or 0)
    return calls


def test_the_hourly_run_is_the_old_bound_and_a_due_deep_run_follows_it(tmp_path, monkeypatch, capsys):
    _conf(monkeypatch, tmp_path)
    mod = _gc()
    calls = _main(mod, monkeypatch, tmp_path, [30.0])
    assert mod.main([]) == 0 and ("docker", "builder", "prune") in calls and not [c for c in calls if c == ("deep", False)]
    calls = _main(mod, monkeypatch, tmp_path, [12.0, 12.0, 27.0], deep_why="12.0 GB free is under 15 GB")
    assert mod.main([]) == 0
    assert calls.index(("docker", "image", "prune")) < calls.index(("deep", False)) < calls.index("recorded")
    assert "free 12.0 GB before, 27.0 GB after" in capsys.readouterr().out


def test_deep_asks_for_the_deep_steps_whatever_the_free_space_says(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path)
    mod = _gc()
    calls = _main(mod, monkeypatch, tmp_path, [80.0])
    assert mod.main(["--deep"]) == 0 and ("deep", False) in calls


def test_a_critical_notice_only_when_little_is_free_after_the_run_and_never_in_a_dry_run(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path)
    mod = _gc()
    notices = []
    _main(mod, monkeypatch, tmp_path, [4.0, 4.0, 4.5], deep_why="4.0 GB free is under 15 GB", notices=notices)
    assert mod.main([]) == 0 and notices == [(4.5, 5, True)]
    notices.clear()
    _main(mod, monkeypatch, tmp_path, [4.0, 4.0, 6.5], deep_why="x", notices=notices)
    assert mod.main([]) == 0 and notices == []
    _main(mod, monkeypatch, tmp_path, [4.0, 4.0, 4.5], deep_why="x", notices=notices)
    assert mod.main(["--dry-run"]) == 0 and notices == []


def test_a_dry_run_runs_no_prune_writes_no_state_and_still_looks(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path)
    mod = _gc()
    calls = _main(mod, monkeypatch, tmp_path, [10.0], deep_why="10.0 GB free is under 15 GB")
    assert mod.main(["--dry-run"]) == 0
    assert ("deep", True) in calls and "recorded" not in calls and not [c for c in calls if c[:2] == ("docker", "builder")]


def test_the_notice_is_one_critical_rig_notify_with_a_stable_incident_key(monkeypatch):
    mod = _gc()
    seen = []
    monkeypatch.setattr(mod.subprocess, "run", lambda cmd, **kw: seen.append(cmd) or type("R", (), {"returncode": 0})())
    assert mod.notify_low(3.2, 5, True) == 0
    cmd = seen[0]
    assert cmd[2:] == ["--severity", "critical", "--category", "infra", "--source", "rig-apphost-gc", "--kind", "apphost-disk-low", cmd[-1]]
    assert "3.2 GB free" in cmd[-1] and "under 5 GB" in cmd[-1]


def test_the_units_and_the_ship_know_the_new_files():
    ship = open(REPO + "/rig/rig-ship", encoding="utf-8").read()
    assert "rig-images.conf rigimages.py" in ship and '("app-host-scripts", "105", "rig-images.conf"): "/usr/local/lib"' in ship
    assert "rig-apphost-gc.timer" in ship and "OnCalendar=hourly" in open(APP_HOST + "/rig-apphost-gc.timer", encoding="utf-8").read()


def test_a_run_that_freed_space_hands_it_back_to_the_thin_pool_at_once(tmp_path, monkeypatch):
    """2026-10-23: the guest had freed ~12 GB the pool still held (73 -> 78%) until a manual fstrim; the daily rig-guest-trim is the schedule, this follows a big removal."""
    _conf(monkeypatch, tmp_path)
    mod = _gc()
    calls = _main(mod, monkeypatch, tmp_path, [30.0])
    assert mod.main([]) == 0 and ("fstrim", "-v", "/") not in calls                       # nothing freed, nothing deep
    calls = _main(mod, monkeypatch, tmp_path, [30.0, 30.0, 33.0])
    assert mod.main([]) == 0 and ("fstrim", "-v", "/") in calls                           # the hourly prune freed 3 GB
    calls = _main(mod, monkeypatch, tmp_path, [30.0, 30.0, 30.2], deep_why="weekly")
    assert mod.main([]) == 0 and calls.index(("deep", False)) < calls.index(("fstrim", "-v", "/"))
    calls = _main(mod, monkeypatch, tmp_path, [10.0, 10.0, 30.0], deep_why="short")
    assert mod.main(["--dry-run"]) == 0 and ("fstrim", "-v", "/") not in calls
