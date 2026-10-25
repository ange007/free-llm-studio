"""The pure helpers of sk-run-tools.sh, sourced into bash on their own (no docker, no stack, no forced command).

What a toolchain name may be, where a project's own declaration is read from, how a dependency volume is named and how
a lock is compared: each decides what a container is allowed to run, so each is pinned here on its own as well as
through the whole script (test_sk_run_gate.py).
"""
import hashlib
import os
import subprocess
import sys

import pytest

import skrun_src

pytestmark = pytest.mark.skipif(sys.platform.startswith("win"), reason="runs the sk-run helpers under bash on Linux")

TOOLS = os.path.join(skrun_src.APP_HOST, "sk-run-tools.sh")


def sh(tmp_path, body):
    script = ('set -u\nPROJECTS=%s/projects\ndeny() { echo "DENIED: $1" >&2; exit 2; }\n. %s\n%s\n'
              % (tmp_path, TOOLS, body))
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
    return r.returncode, r.stdout, r.stderr


def put(path, text=""):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w", encoding="utf-8") as fh:
        fh.write(text)


def test_a_scoped_package_gets_a_volume_name_docker_accepts(tmp_path):
    assert sh(tmp_path, "dep_volume @foundation; dep_volume pie-js")[1] == "nodedeps__at_foundation\nnodedeps_pie-js\n"


@pytest.mark.parametrize("name,image", [("node22", "node:22-slim"), ("php82", "php:8.2-cli"), ("php83", "php:8.3-cli"), ("php84", "php:8.4-cli"),
                                         ("node20", ""), ("node24", ""),          # dropped with the node move (owner 2026-10-25, s6)
                                         ("node18", ""), ("php83; id", ""), ("", ""), ("ubuntu", "")])
def test_only_the_allowlisted_toolchains_name_an_image(tmp_path, name, image):
    assert sh(tmp_path, "tool_image '%s'" % name)[1] == image + "\n"


def test_a_lock_is_compared_by_its_hash_and_a_missing_one_is_nothing(tmp_path):
    put(tmp_path / "a.lock", "locked\n")
    out = sh(tmp_path, 'lock_sha %s/a.lock; echo "[$(lock_sha %s/none.lock)]"' % (tmp_path, tmp_path))[1].split("\n")
    assert out[0] == hashlib.sha256(b"locked\n").hexdigest() and out[1] == "[]"


def test_a_projects_declaration_is_read_from_freellm_first_then_from_rig(tmp_path):
    proj = tmp_path / "projects" / "p"
    put(proj / ".rig" / "toolchain", "php82\n")
    assert sh(tmp_path, "rig_decl_file %s toolchain" % proj)[1] == "%s/.rig/toolchain\n" % proj
    put(proj / ".freellm" / "toolchain", "node24\n")
    assert sh(tmp_path, "rig_decl_file %s toolchain" % proj)[1] == "%s/.freellm/toolchain\n" % proj
    assert sh(tmp_path, "rig_decl_file %s deploy" % proj)[1] == ""


def test_a_deploy_field_is_parsed_not_sourced(tmp_path):
    proj = tmp_path / "projects" / "p"
    put(proj / ".freellm" / "deploy",
        "# a comment\nkind:  php   # trailing\nserve: public\nserve: ignored\nname:demo-p\n$(touch %s/pwned)\n" % tmp_path)
    one = lambda field: sh(tmp_path, "rig_deploy_field %s %s" % (proj, field))[1]    # noqa: E731
    assert (one("kind"), one("serve"), one("name"), one("missing")) == ("php", "public", "demo-p", "")
    assert not (tmp_path / "pwned").exists()


def test_the_toolchain_is_declared_or_implied_and_a_bad_declaration_is_refused(tmp_path):
    base, room = tmp_path / "projects" / "lib", tmp_path / "room" / "lib"
    put(room / "package.json", "{}")
    assert sh(tmp_path, "tool_of %s %s" % (room, base))[1] == "node22\n"
    os.remove(str(room / "package.json"))
    put(room / "composer.json", "{}")
    assert sh(tmp_path, "tool_of %s %s" % (room, base))[1] == "php83\n"
    # the declaration is the base's, never the room's: a room cannot choose the container its own gate runs in
    put(room / ".freellm" / "toolchain", "node24\n")
    assert sh(tmp_path, "tool_of %s %s" % (room, base))[1] == "php83\n"
    put(base / ".freellm" / "toolchain", "node20\n")
    assert sh(tmp_path, "tool_of %s %s" % (room, base))[1] == "node20\n"
    # a declarative pack, or one for a sub-folder, is not the node/php runner's: the first root line of a built-in pack is
    put(base / ".freellm" / "toolchain", "flutter344\nnode22@frontend\nphp83\n")
    assert sh(tmp_path, "tool_of %s %s" % (room, base))[1] == "php83\n"
    put(base / ".freellm" / "toolchain", "flutter344\n")
    assert sh(tmp_path, "tool_of %s %s" % (room, base))[1] == "\n"
    put(base / ".freellm" / "toolchain", "node 20; id\n")
    rc, _, err = sh(tmp_path, "tool_of %s %s" % (room, base))
    assert rc == 2 and "bad toolchain name" in err
    os.remove(str(room / "composer.json"))
    os.remove(str(base / ".freellm" / "toolchain"))
    assert sh(tmp_path, "tool_of %s %s" % (room, base))[1] == "\n"


def test_the_project_that_declares_a_stack_is_found_by_its_own_name_a_declared_name_or_the_demo_suffix(tmp_path):
    projects = tmp_path / "projects"
    put(projects / "own" / "compose.demo.yaml", "services: {}\n")
    put(projects / "components" / "pie-js" / "compose.demo.yaml", "services: {}\n")
    put(projects / "libs" / "kit" / ".freellm" / "deploy", "name: kit-site\nkind: static\n")
    dp = lambda stack: sh(tmp_path, "declaring_project %s" % stack)[1]    # noqa: E731
    assert dp("own") == "%s/own\n" % projects
    assert dp("kit-site") == "%s/libs/kit\n" % projects
    assert dp("pie-js-demo") == "%s/components/pie-js\n" % projects
    assert dp("nothing") == ""
