"""A file COPY'd into a docker image is a snapshot: the host copy can match the repo while the running container keeps the last build's
(serverkit-mcp, 2026-10-11/12: server.py updated and matching, `/app/server.py` from 10-04, the gate ran the wrong script for a day).

  * `baked-files` classifies a compose service's files: baked (COPY, not covered by a mount), shadowed (COPY but a bind mount covers the
    path, so a restart is enough), bound - including `dockerfile_inline` and multi-stage `COPY --from=<stage>`;
  * rig-ops `deploy_parity` compares a `container = ...` row with `docker exec md5sum` and says `differ_in_container`, not `differ`;
  * every file the repo's own stacks bake has such a row, so a new stack that bakes a file cannot be left out of the map.
"""
import os
import subprocess

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "baked-files")
HOSTS = os.path.join(conftest.REPO_ROOT, "rig", "mcp", "hosts.toml")


@pytest.fixture
def bf():
    return conftest._load_module_from_path(SCRIPT, "baked_files", {})


def _ctx(tmp_path, *files):
    for f in files:
        p = tmp_path / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x = 1\n")
    return str(tmp_path)


def _classify(bf, tmp_path, service, dockerfile=None):
    return bf.classify_service("svc", service, str(tmp_path), lambda path: dockerfile)


def test_a_copied_file_is_baked_and_a_workdir_relative_dot_dest_lands_in_the_workdir(bf, tmp_path):
    _ctx(tmp_path, "server.py", "write_code.py")
    df = "FROM python:3.12-slim\nWORKDIR /app\nRUN pip install mcp\nCOPY server.py write_code.py ./\nCMD [\"python\", \"server.py\"]\n"
    got = _classify(bf, tmp_path, {"build": "."}, df)
    assert [(b["file"], b["container_path"]) for b in got["baked"]] == [("server.py", "/app/server.py"), ("write_code.py", "/app/write_code.py")]
    assert got["shadowed"] == []


def test_a_file_a_bind_mount_covers_is_shadowed_not_baked(bf, tmp_path):
    _ctx(tmp_path, "bridge.py")
    df = "FROM python:3.12\nWORKDIR /app\nCOPY bridge.py .\n"
    service = {"build": {"context": "."}, "volumes": ["./bridge.py:/app/bridge.py:ro", "./data:/data"]}
    got = _classify(bf, tmp_path, service, df)
    assert got["baked"] == []
    assert [s["container_path"] for s in got["shadowed"]] == ["/app/bridge.py"]
    assert got["shadowed"][0]["covered_by"]["target"] == "/app/bridge.py"
    assert {b["target"] for b in got["binds"]} == {"/app/bridge.py", "/data"}


def test_a_parent_directory_mount_also_covers_a_baked_file_but_a_named_volume_elsewhere_does_not(bf, tmp_path):
    _ctx(tmp_path, "app/main.py")
    df = "FROM alpine\nCOPY app /srv/app\n"
    covered = _classify(bf, tmp_path, {"build": ".", "volumes": [{"type": "bind", "source": "/x", "target": "/srv"}]}, df)
    assert covered["baked"] == [] and [s["container_path"] for s in covered["shadowed"]] == ["/srv/app/main.py"]
    open_ = _classify(bf, tmp_path, {"build": ".", "volumes": ["cache:/var/cache"]}, df)
    assert [b["container_path"] for b in open_["baked"]] == ["/srv/app/main.py"]


def test_dockerfile_inline_is_read_from_the_compose_service(bf, tmp_path):
    _ctx(tmp_path, "tool.py")
    inline = "FROM alpine\nCOPY tool.py /usr/local/bin/tool\n"
    got = _classify(bf, tmp_path, {"build": {"context": ".", "dockerfile_inline": inline}}, None)
    assert [(b["file"], b["container_path"]) for b in got["baked"]] == [("tool.py", "/usr/local/bin/tool")]
    assert "error" not in got


def test_a_multi_stage_copy_from_a_stage_carries_the_context_file_into_the_final_image(bf, tmp_path):
    _ctx(tmp_path, "src/gen.py", "conf/app.ini", "unused.py")
    df = (
        "FROM python:3.12 AS build\nWORKDIR /build\nCOPY src/gen.py /build/out/gen.py\nCOPY conf/app.ini /build/app.ini\nRUN echo hi\n"
        "FROM alpine\nCOPY --from=build /build/out /opt/out\nCOPY --from=build /build/app.ini /etc/app.ini\n"
        "COPY --from=composer:2 /usr/bin/composer /usr/local/bin/composer\n"
    )
    got = _classify(bf, tmp_path, {"build": "."}, df)
    rows = {b["container_path"]: (b["file"], b.get("via_stage")) for b in got["baked"]}
    assert rows == {"/opt/out/gen.py": ("src/gen.py", "build"), "/etc/app.ini": ("conf/app.ini", "build")}, rows
    assert "unused.py" not in [b["file"] for b in got["baked"]], "a context file nothing copies is not baked"


def test_a_file_only_an_earlier_stage_holds_is_not_baked_and_target_picks_the_stage(bf, tmp_path):
    _ctx(tmp_path, "a.py", "b.py")
    df = "FROM alpine AS one\nCOPY a.py /a.py\nFROM alpine AS two\nCOPY b.py /b.py\n"
    assert [b["container_path"] for b in _classify(bf, tmp_path, {"build": "."}, df)["baked"]] == ["/b.py"]
    assert [b["container_path"] for b in _classify(bf, tmp_path, {"build": {"context": ".", "target": "one"}}, df)["baked"]] == ["/a.py"]


def test_a_directory_a_glob_a_json_form_and_a_continued_line_are_expanded(bf, tmp_path):
    _ctx(tmp_path, "pkg/a.py", "pkg/sub/b.py", "x1.cfg", "x2.cfg")
    df = 'FROM alpine\nCOPY pkg /srv/pkg\nCOPY *.cfg /etc/cfg/\nCOPY ["pkg/a.py", "/tmp/json.py"]\nCOPY --chown=1:1 \\\n   x1.cfg \\\n   /etc/one.cfg\n'
    got = {b["container_path"] for b in _classify(bf, tmp_path, {"build": "."}, df)["baked"]}
    assert got == {"/srv/pkg/a.py", "/srv/pkg/sub/b.py", "/etc/cfg/x1.cfg", "/etc/cfg/x2.cfg", "/tmp/json.py", "/etc/one.cfg"}


def test_a_service_with_only_an_image_bakes_nothing_and_a_missing_dockerfile_is_an_error_not_silence(bf, tmp_path):
    only_image = _classify(bf, tmp_path, {"image": "nginx", "volumes": ["/a:/b"]})
    assert only_image["built"] is False and only_image["baked"] == [] and only_image["binds"][0]["target"] == "/b"
    assert _classify(bf, tmp_path, {"build": "."}, None)["error"]


def test_a_remote_url_and_a_heredoc_copy_name_no_context_file(bf, tmp_path):
    _ctx(tmp_path, "real.py")
    df = "FROM alpine\nADD https://example.com/x.tgz /opt/\nCOPY <<EOF /etc/inline\nhello\nEOF\nCOPY real.py /real.py\n"
    assert [b["container_path"] for b in _classify(bf, tmp_path, {"build": "."}, df)["baked"]] == ["/real.py"]


# ---- the repo's own stacks ----------------------------------------------------------------------------

def _repo_baked(bf):
    yaml = pytest.importorskip("yaml")
    root = os.path.join(conftest.REPO_ROOT, "devtools-stacks")
    found = {}
    for name in sorted(os.listdir(root)):
        for fn in ("compose.yaml", "docker-compose.yml"):
            path = os.path.join(root, name, fn)
            if not os.path.isfile(path):
                continue
            with open(path, encoding="utf-8") as fh:
                doc = yaml.safe_load(fh)
            read = lambda p: open(p, encoding="utf-8").read() if os.path.isfile(p) else None
            for svc in bf.classify_compose(doc, os.path.dirname(path), read):
                for b in svc["baked"]:
                    found[(name + "/" + svc["service"], b["container_path"])] = "devtools-stacks/%s/%s" % (name, b["file"])
    return found


def test_the_repos_stacks_bake_what_the_map_says_and_oh_telegrams_bridge_is_covered_by_a_bind(bf):
    found = _repo_baked(bf)
    # the stacks with a `build:` that actually reach /opt/stacks on 109 (the app stacks on 105 bind-mount their sources, no COPY)
    assert ("serverkit-mcp/serverkit-mcp", "/app/server.py") in found
    assert ("snippet-mcp/snippet-mcp", "/app/write_code.py") in found
    assert not [k for k in found if k[0].startswith("studio-bridge/")], "bridge.py is bind-mounted over its COPY: restart is enough"


def test_every_file_the_repo_bakes_has_a_container_row_in_the_parity_map(bf):
    tomllib = pytest.importorskip("tomllib")
    with open(HOSTS, "rb") as fh:
        rows = tomllib.load(fh)["deploy_parity"]
    have = {(r["container"], r["container_path"], r["repo_path"]) for r in rows if r.get("container")}
    missing = [(k, v) for k, v in _repo_baked(bf).items() if (k[0], k[1], v) not in have]
    assert not missing, "baked files with no `container =` row in rig/mcp/hosts.toml: %r" % (missing,)
    for r in rows:
        if r.get("container"):
            assert "/" in r["container"] and r.get("container_path", "").startswith("/") and "live_path" not in r, r


# ---- deploy_parity's container rows ---------------------------------------------------------------------

@pytest.fixture
def ops_helpers():
    import shlex
    from typing import Optional
    path = os.path.join(conftest.REPO_ROOT, "rig", "mcp", "rig_ops.py")
    return conftest.load_symbols_from_script(
        path, ["_container_md5_script", "_container_state"], {"shlex": shlex, "Optional": Optional})


def test_a_container_row_reports_differ_in_container_apart_from_a_host_difference(ops_helpers):
    state = ops_helpers["_container_state"]
    assert state("aaa", "aaa  /app/server.py\n") == ("match", "aaa")
    assert state("aaa", "bbb  /app/server.py\n") == ("differ_in_container", "bbb")
    assert state("aaa", "MISSING\n") == ("missing_in_container", None)
    assert state("aaa", "") == ("missing_in_container", None)
    assert state("aaa", "NOT_RUNNING\n") == ("not_running", None)


def test_the_container_script_finds_the_container_by_compose_labels_and_runs_md5sum_inside_it(ops_helpers):
    script = ops_helpers["_container_md5_script"]("serverkit-mcp/serverkit-mcp", "/app/server.py")
    assert "label=com.docker.compose.project=serverkit-mcp" in script
    assert "label=com.docker.compose.service=serverkit-mcp" in script
    assert 'docker exec "$cid" md5sum /app/server.py' in script
    assert "NOT_RUNNING" in script and "MISSING" in script
    hostile = ops_helpers["_container_md5_script"]("p/s", "/a b;rm -rf x")
    assert "'/a b;rm -rf x'" in hostile


def test_deploy_parity_branches_on_the_container_key():
    src = open(os.path.join(conftest.REPO_ROOT, "rig", "mcp", "rig_ops.py"), encoding="utf-8").read()
    assert 'entry.get("container")' in src and "_container_state(repo_md5" in src


# ---- sync wiring ----------------------------------------------------------------------------------------

def test_sync_rebuilds_with_up_build_never_restart_and_fails_loudly_when_the_container_still_differs(bf, tmp_path, monkeypatch):
    calls = []
    states = iter([
        [{"stack": "s", "service": "web", "state": "differ_in_container", "container_path": "/app/x"}],
        [{"stack": "s", "service": "web", "state": "differ_in_container", "container_path": "/app/x"}],
    ])
    monkeypatch.setattr(bf, "check_stack", lambda d: next(states))
    monkeypatch.setattr(bf, "_run", lambda cmd, cwd=None, timeout=60: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", ""))
    stack = tmp_path / "s"
    stack.mkdir()
    rows, failures = bf.sync_stack(str(stack), log=lambda m: None)
    assert calls == [["docker", "compose", "up", "-d", "--build", "web"]]
    assert len(failures) == 1 and failures[0]["state"] == "differ_in_container"


def test_sync_does_nothing_when_every_baked_file_matches(bf, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(bf, "check_stack", lambda d: [{"stack": "s", "service": "web", "state": "match"}])
    monkeypatch.setattr(bf, "_run", lambda *a, **k: calls.append(a))
    rows, failures = bf.sync_stack(str(tmp_path), log=lambda m: None)
    assert calls == [] and failures == []


def test_stack_update_runs_the_baked_sync_after_up_and_reports_a_failure():
    text = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "stack-update.sh"), encoding="utf-8").read()
    up = text.index("docker compose up -d )")
    sync = text.index('"$BAKED" sync')
    assert up < sync and "BAKED FILE STILL DIFFERS" in text
