"""Toolchain packs, step s9: a candidate pack made from a template is checked in a sandbox on the app host (packsandbox.py) and removed after.

No docker and no network here: the docker calls are recorded, the pins handed in, validation replaced where it would build. What is pinned:
`start` checks the form against the template and refuses a name or a (family, version) the host already runs, one job at a time; the job
sees ONLY its candidate (RIG_TOOLCHAINS, RIG_PACKS_STATE point into its scratch folder, no disk GC, no notice) and gives the environment
back; the cleanup removes the candidate's images and cache volumes, the base it pulled unless an installed pack keeps it, and the scratch
folder - and nothing at all of the docker side when a pack of that name is installed by then; a built-in pack's `[fixture]` runs in its
image as a one-suite declarative view; the sk-run verb and serverkit's route take only that shape of call.
"""
import json
import os
import re
import subprocess
import sys

import conftest
import pytest

APP_HOST = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts")
PACKS = os.path.join(APP_HOST, "toolchains")
sys.path.insert(0, APP_HOST)
import packrun  # noqa: E402
import packsandbox  # noqa: E402
import packtemplate  # noqa: E402 - the bare module rigpacks put on the path (the app host's spelling)
from rigpacks import packspec  # noqa: E402

DIGEST = "sha256:" + "c" * 64


def fake_fetch(want):
    return DIGEST if "image" in want else "d" * 40


class Docker:
    """Records docker calls; `images` and `volumes` are what `docker images` / `docker volume ls` list."""

    def __init__(self, images=(), volumes=()):
        self.calls, self.images, self.volumes = [], list(images), list(volumes)

    def __call__(self, *args, timeout=600):
        self.calls.append(args)
        out = "\n".join(self.images) if args[0] == "images" else "\n".join(self.volumes) if args[:2] == ("volume", "ls") else ""
        return subprocess.CompletedProcess(args, 0, out, "")


@pytest.fixture(autouse=True)
def _host(monkeypatch, tmp_path):
    monkeypatch.setenv("RIG_TOOLCHAINS", PACKS)
    monkeypatch.delenv("RIG_PACKS_STATE", raising=False)
    monkeypatch.setattr(packsandbox, "ROOT", str(tmp_path / "sandbox"))
    monkeypatch.setattr(packrun, "STATE", str(tmp_path / "state"))


def token(template, **values):
    return packtemplate.encode_form(template, values)


def test_start_checks_the_form_and_the_name_then_starts_one_job(tmp_path):
    spawned = []
    rc, answer = packsandbox.start("node26", token("node", version="26", apt=["python3"]), spawn=spawned.append)
    assert rc == 0 and answer["ok"] and spawned == ["node26"]
    record = packsandbox.read("node26")
    assert record["state"] == "queued" and record["values"] == {"version": "26", "apt": ["python3"]} and record["template"] == "node"
    rc, answer = packsandbox.start("go128", token("go", version="1.28.0"), spawn=spawned.append)   # go127 is a pack since s8
    assert rc == 2 and "one at a time" in answer["error"] and spawned == ["node26"]


@pytest.mark.parametrize("name, form, said", [
    ("node26", token("nope", version="26"), "no template"),
    ("node26", token("node", version="26;id"), "does not match"),
    ("node26", token("node", version="26", dockerfile="FROM x"), "is not a field"),
    ("node27", token("node", version="26"), "make the pack node26"),
    ("node22", token("node", version="22"), "already installed"),
    ("flutter344", token("flutter", version="3.44.6"), "already installed"),
    ("node26", "not base64!", "base64url"),
    ("Node26", token("node", version="26"), "bad pack name"),
])
def test_start_refuses_what_is_not_the_templates_or_is_already_here(name, form, said):
    rc, answer = packsandbox.start(name, form, spawn=lambda n: pytest.fail("no job for a refused form"))
    assert rc == 2 and said in answer["error"]


def test_a_version_the_allowlist_has_under_another_name_is_refused(tmp_path, monkeypatch):
    packs = tmp_path / "packs"
    os.makedirs(packs)
    os.symlink(os.path.join(PACKS, "_templates"), packs / "_templates")
    folder = packs / "mynode"                       # node 26, installed under a name the template would not make
    folder.mkdir()
    (folder / "pack.toml").write_text('schema = 1\n[pack]\nname = "mynode"\nversion = "26"\nfamily = "node"\nrunner = "builtin:node"\n'
                                      'budget_mb = 300\nsuites = ["unit"]\n[detect]\nfiles = ["package.json"]\n[image]\nbase = "node:26-slim"\n')
    monkeypatch.setenv("RIG_TOOLCHAINS", str(packs))
    rc, answer = packsandbox.start("node26", token("node", version="26"), spawn=lambda n: None)
    assert rc == 2 and "already allowed here as mynode" in answer["error"]


def test_the_job_sees_only_its_candidate_and_cleans_up_after(tmp_path):
    packsandbox.start("node26", token("node", version="26"), spawn=lambda n: None)
    seen, docker = {}, Docker(images=["rig-node26:abc123def456"], volumes=["rigcache_node26_pub"])

    def validate(name, notify_fail, gc):
        seen.update(name=name, notify=notify_fail, gc=gc, packs=packspec.packs_dir(), listed=sorted(os.listdir(packspec.packs_dir())),
                    state=os.environ.get("RIG_PACKS_STATE"), lint=packspec.lint(packspec.pack_named(name)))
        folder = os.path.join(os.environ["RIG_PACKS_STATE"], "validated")
        os.makedirs(folder)
        with open(os.path.join(folder, name + ".json"), "w") as handle:
            json.dump({"ok": True, "size_mb": 301, "runs": [{"uid": 0, "suite": "unit", "exit": 0, "ok": True, "why": ""}], "tag": "rig-node26:x", "md5": "m"}, handle)
        return True, ""
    assert packsandbox.run("node26", validate=validate, docker=docker, fetcher=fake_fetch) == 0
    scratch = os.path.join(packsandbox.ROOT, "node26")
    assert seen["packs"] == os.path.join(scratch, "packs") and seen["listed"] == ["node26"]          # nothing installed is in reach
    assert seen["state"] == os.path.join(scratch, "state") and seen["notify"] is False and seen["gc"] is False and seen["lint"] == []
    assert os.environ["RIG_TOOLCHAINS"] == PACKS and "RIG_PACKS_STATE" not in os.environ            # given back
    record = packsandbox.read("node26")
    assert record["state"] == "done" and record["ok"] and record["size_mb"] == 301 and "pack.toml" in record["files"]
    assert record["pins"] == {"BASE": DIGEST} and "FROM node:26-slim@" + DIGEST in record["files"]["Dockerfile"]
    assert not os.path.exists(scratch)
    removed = [c for c in docker.calls if c[0] in ("rmi", "volume") and c[:2] != ("volume", "ls")]
    assert ("rmi", "-f", "rig-node26:abc123def456") in removed and ("volume", "rm", "rigcache_node26_pub") in removed
    assert ("rmi", "node:26-slim@" + DIGEST) in removed                                              # the base it pulled, no -f
    assert all("rig-node22" not in " ".join(c) and "rigcache_node22" not in " ".join(c) for c in docker.calls)
    rc, status = packsandbox.status("node26")
    assert rc == 0 and status["state"] == "done" and any("== done: ok" in line for line in status["log"])


def test_a_failed_job_is_a_result_and_still_cleans_up(tmp_path):
    packsandbox.start("go128", token("go", version="1.28.0"), spawn=lambda n: None)
    docker = Docker()
    assert packsandbox.run("go128", validate=lambda n, notify_fail, gc: (False, "the image is 999 MB, over its budget"), docker=docker,
                           fetcher=fake_fetch) == 1
    record = packsandbox.read("go128")
    assert record["state"] == "done" and record["ok"] is False and "over its budget" in record["why"]
    assert not os.path.exists(os.path.join(packsandbox.ROOT, "go128"))
    record = packsandbox.read("go128")
    assert packsandbox.start("rust190", token("rust", version="1.90"), spawn=lambda n: None)[0] == 0      # a finished job holds nothing


def test_a_pin_that_cannot_be_resolved_fails_the_job_before_anything_is_built(tmp_path):
    packsandbox.start("python313", token("python", version="3.13"), spawn=lambda n: None)
    assert packsandbox.run("python313", validate=lambda *a, **k: pytest.fail("nothing is built without its pins"), docker=Docker(),
                           fetcher=lambda want: (_ for _ in ()).throw(OSError("registry down"))) == 1
    assert "registry down" in packsandbox.read("python313")["why"]


def test_the_cleanup_leaves_the_docker_side_of_an_installed_pack_alone(tmp_path):
    docker = Docker(images=["rig-flutter344:x"], volumes=["rigcache_flutter344_pub"])
    assert packsandbox.cleanup("flutter344", ["debian:bookworm-slim@" + DIGEST], PACKS, docker) == []
    assert docker.calls == []
    docker = Docker()
    packsandbox.cleanup("flutter345", ["debian:bookworm-slim@" + DIGEST], PACKS, docker)
    assert ("rmi", "debian:bookworm-slim@" + DIGEST) not in docker.calls          # flutter344 keeps debian:bookworm-slim


def test_a_job_that_never_ended_is_said_so(tmp_path):
    packsandbox.write({"name": "node26", "state": "running", "at": 1, "values": {}, "template": "node"})
    rc, status = packsandbox.status("node26")
    assert status["state"] == "done" and status["ok"] is False and "without a result" in status["why"]


def test_the_listing_names_templates_installed_packs_and_candidates(tmp_path):
    packsandbox.start("node26", token("node", version="26"), spawn=lambda n: None)
    got = packsandbox.listing()
    assert sorted(got["templates"]) == ["flutter", "go", "node", "php", "python", "rust"] and got["templates"]["node"]["problems"] == []
    assert got["installed"]["flutter344"]["validated"] is False and got["installed"]["flutter344"]["why"] == "never validated"
    assert got["candidates"]["node26"]["state"] == "queued" and "files" not in got["candidates"]["node26"]
    assert "node 22" in got["allowlist"]


def test_main_answers_one_json_document(capsys):
    assert packsandbox.main(["status", "nothere"]) == 1
    assert json.loads(capsys.readouterr().out) == {"name": "nothere", "state": "none"}
    assert packsandbox.main(["start", "x"]) == 2


# ---- packrun: a built-in pack's fixture, and a quiet validation -------------------------------------------------------------------

def rendered_node(tmp_path):
    tpl = packtemplate.templates(PACKS)["node"]
    values, _ = packtemplate.check_values(tpl, {"version": "26"})
    pins, _ = packtemplate.resolve_pins(tpl, values, fetcher=fake_fetch)
    packs = tmp_path / "packs"
    packtemplate.write_pack(packtemplate.render_pack(tpl, values, pins), str(packs / "node26"))
    return str(packs)


def test_a_built_in_packs_fixture_runs_as_a_one_suite_view(tmp_path, monkeypatch):
    monkeypatch.setenv("RIG_TOOLCHAINS", rendered_node(tmp_path))
    pack = packspec.pack_named("node26")
    view = packrun.fixture_view(pack)
    assert view["runner"] == "" and list(view["suite"]) == ["unit"] and view["suite"]["unit"]["cmd"] == "node --test"
    assert view["run"]["network"] == "none" and view["run"]["limits"]["memory"] == 2048 and view["fixture"]["red_suite"] == "unit"
    argv = packrun.docker_argv(view, "unit", "/x/fixture", "fixture", "rig-node26:1", (10001, 10001), "node --test", "c1")
    assert argv[argv.index("--network") + 1] == "none" and "--cap-drop" in argv and argv[-3:] == ["sh", "-c", "node --test"]
    assert "-v" in argv and "/x/fixture:/src/fixture:ro" in argv


def test_a_built_in_pack_with_a_fixture_is_validated_as_a_declarative_one(tmp_path, monkeypatch):
    monkeypatch.setenv("RIG_TOOLCHAINS", rendered_node(tmp_path))
    told, gc = [], []
    monkeypatch.setattr(packrun, "notify", lambda text, name: told.append(text))
    monkeypatch.setattr(packrun.subprocess, "run", lambda *a, **k: gc.append(a) or subprocess.CompletedProcess(a, 0, "", ""))
    monkeypatch.setattr(packrun.rigpacks, "ensure", lambda name, log=None, **k: "rig-node26:1")
    monkeypatch.setattr(packrun, "_image_mb", lambda image: 280)
    monkeypatch.setattr(packrun, "space_ok", lambda pack: (True, 40.0))
    runs = []
    monkeypatch.setattr(packrun, "fixture_runs", lambda pack, work: runs.append(pack) or [(0, "unit", 0, True, ""), (10001, "unit (fixture-red)", 1, True, "")])
    assert packrun.validate("node26") == (True, "")
    assert runs[0]["suite"]["unit"]["cmd"] == "node --test"
    monkeypatch.setattr(packrun, "space_ok", lambda pack: (False, 9.0))
    ok, why = packrun.validate("node26", notify_fail=False, gc=False)
    assert not ok and "GB free" in why and told == [] and gc == []                     # the sandbox: no notice, never the disk GC


def test_lint_holds_a_built_in_packs_fixture_to_its_shape(tmp_path, monkeypatch):
    monkeypatch.setenv("RIG_TOOLCHAINS", rendered_node(tmp_path))
    pack = packspec.pack_named("node26")
    assert packspec.lint(pack) == []
    assert any("names the command" in p for p in packspec.lint(dict(pack, fixture={"cmd": "node --test"})))
    flutter = packspec.read_pack(os.path.join(PACKS, "flutter344"))
    assert any("a built-in pack's" in p for p in packspec.lint(dict(flutter, fixture=dict(flutter["fixture"], cmd="x"))))


# ---- the doors: sk-run's verb and serverkit's route ------------------------------------------------------------------------------

def test_the_sk_run_verb_takes_only_its_shape():
    with open(os.path.join(APP_HOST, "sk-run"), encoding="utf-8") as handle:
        skrun = handle.read()
    with open(os.path.join(APP_HOST, "sk-run-host.sh"), encoding="utf-8") as handle:
        host = handle.read()
    assert '[ "$verb" = "pack-check" ]' in skrun and "pack-check) verb_pack_check ;;" in skrun
    body = host[host.index("verb_pack_check() {"):]
    for refusal in ("pack-check list | start <pack> <form> | status <pack> | clean <pack>", "bad pack name", "the form is not a base64url token",
                    "pack-check takes no --in or --for"):
        assert refusal in body
    assert '"$RIG_PACKS_PY" sandbox "$app" "$arg" "$arg2"' in body


def test_serverkit_routes_the_panels_form_and_never_offers_it_as_a_tool():
    with open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "serverkit-mcp", "server.py"), encoding="utf-8") as handle:
        server = handle.read()
    route = server[server.index('@mcp.custom_route("/pack-check"'):]
    route = route[:route.index("@mcp.custom_route", 10)]
    assert "@mcp.tool" not in route and '_remote, "pack-check", action, name, "", 180, token' in route
    assert re.search(r'elif len\(out\) > 12000 and verb != "pack-check"', server)
