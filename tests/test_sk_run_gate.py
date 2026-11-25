"""sk-run, whole: what the forced command refuses, and what a few verbs run, with every path moved into a scratch tree.

sk-run is the forced command of the ServerKit ssh key. This file runs the real script (and the sk-run-*.sh helpers
beside it) under bash with `/opt/stacks`, the projects root, /var/lock, /usr/local/{bin,lib} and /etc/systemd/system
rewritten to a temp directory and `docker`, `python3`, `systemctl` ... replaced by stubs that log their arguments. It
pins the contract the callers parse (`DENIED: ...` on stderr with exit 2, `---EXIT:N---` last on stdout, `PREVIEW:` /
`URL:` lines), so that moving code between the script and its helper files cannot weaken a refusal or change a format.
"""
import glob
import os
import shutil
import stat
import subprocess
import sys

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_HOST = os.path.join(REPO_ROOT, "devtools-stacks", "app-host-scripts")

pytestmark = pytest.mark.skipif(sys.platform.startswith("win"), reason="runs sk-run under bash on Linux")

STUBS = {
    "docker": 'echo "docker ${PWD##*/} $*" >> "$STUB_LOG"\nexit 0\n',
    # rigpacks.py (the toolchain packs' one owner) is real: it answers which image a pack runs on, and builds nothing here (manifests only).
    # A pack's suite (`run`, `validate`) is the executor's own business (tests/test_packrun.py): recorded here, never run.
    "python3": 'case "$1" in */rigpacks.py|*/rigimages.py) case "$2" in run|validate) ;; *) exec /usr/bin/python3 "$@" ;; esac ;; '
               '*/pwselect.py) exec /usr/bin/python3 "$@" ;; esac\n'
               'echo "python3 $* [$SKV_PROJECT $SKV_MODE $SKV_KIND]" >> "$STUB_LOG"\necho "stub python3 ran"\nexit 0\n',
    "systemctl": 'echo "systemctl $*" >> "$STUB_LOG"\nexit 0\n',
    "logger": "exit 0\n",
    "getent": "exit 2\n",
    "hostname": "echo 10.0.0.9\n",
}


def _rewrite(text, root):
    for old, new in (("/opt/data/cloud/mega/Domains", root + "/projects"), ("/opt/stacks", root + "/stacks"),
                     ("/var/lock/", root + "/lock/"), ("/var/lib/sk-e2e", root + "/e2e"),
                     ("SK_LIB=/usr/local/lib\n", "SK_LIB=" + root + "/lib\n"),
                     ("/usr/local/lib/", root + "/lib/"), ("/usr/local/bin/", root + "/bin/"),
                     ("/etc/systemd/system", root + "/units"),
                     ("/etc/sk-run.conf", root + "/none-sk-run.conf"), ("/etc/rig.conf", root + "/none-rig.conf")):
        text = text.replace(old, new)
    return text


@pytest.fixture
def host(tmp_path):
    root = str(tmp_path)
    for d in ("bin", "lib", "lock", "units", "cwd", "stacks", "projects"):
        os.makedirs(os.path.join(root, d))
    files = [os.path.join(APP_HOST, "sk-run")] + sorted(glob.glob(os.path.join(APP_HOST, "sk-run-*.sh")))
    for src in files:
        name = os.path.basename(src)
        dst = os.path.join(root, "bin" if name == "sk-run" else "lib", name)
        with open(src, encoding="utf-8") as fh:
            text = _rewrite(fh.read(), root)
        with open(dst, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    for name in ("rigpacks.py", "rigimages.py", "packdemand.py", "rig-images.conf", "pwselect.py"):   # the toolchain packs' owner, beside sk-run-tools.sh as on the host
        shutil.copy(os.path.join(APP_HOST, name), os.path.join(root, "lib", name))
    shutil.copy(os.path.join(REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "common", "packspec.py"), os.path.join(root, "lib", "packspec.py"))
    for manifest in glob.glob(os.path.join(APP_HOST, "toolchains", "*", "pack.toml")):   # manifests only: no Dockerfile, so nothing is built
        pack = os.path.basename(os.path.dirname(manifest))
        os.makedirs(os.path.join(root, "lib", "sk-toolchains", pack))
        shutil.copy(manifest, os.path.join(root, "lib", "sk-toolchains", pack, "pack.toml"))
    for name, body in STUBS.items():
        path = os.path.join(root, "bin", name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\n" + body)
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
    projects, stacks = tmp_path / "projects", tmp_path / "stacks"
    for app in ("kontrl", "vicus"):
        (projects / app).mkdir()
        (stacks / app).mkdir()
        (stacks / app / "docker-compose.yml").write_text("services: {}\n")
    (projects / "kontrl" / "package.json").write_text("{}")
    (stacks / "sandbox").mkdir()
    (stacks / "sandbox" / "docker-compose.yml").write_text("services: {}\n")
    (stacks / "sandbox" / ".sk-managed").write_text("")
    (projects / "components" / "pie-js").mkdir(parents=True)
    (projects / "components" / "pie-js" / "package.json").write_text("{}")
    (projects / "libs" / "@foundation").mkdir(parents=True)
    wt = projects / ".worktrees"
    for key in ("abc12345-aaaa", "abc12345-bbbb", "ff00ff00-0000"):
        (wt / key / "kontrl").mkdir(parents=True)
        (wt / key / "kontrl" / ".git").write_text("gitdir: elsewhere\n")
        (wt / key / "kontrl" / "composer.json").write_text("{}")
    (wt / "dead0000-0000" / "kontrl" / ".git").mkdir(parents=True)
    return tmp_path


def sk(host, command, **env):
    """Run the rewritten sk-run as the forced command would. Returns (rc, stdout, stderr)."""
    root = str(host)
    environ = {"PATH": root + "/bin:/usr/bin:/bin", "HOME": root, "HEAVY_FLOOR_MB": "1", "STUB_LOG": root + "/stub.log",
               "SSH_ORIGINAL_COMMAND": command, "LC_ALL": "C.UTF-8", "SK_IMAGE_LOCKDIR": root + "/lock",
               "SK_CANON": root + "/projects", "HEAVY_SEAT_DIR": root + "/seats"}      # the root sk-run reads (else rigconf's answer; design 2026-10-25 s2)
    environ.update(env)
    r = subprocess.run(["bash", root + "/bin/sk-run"], cwd=root + "/cwd", env=environ, capture_output=True, text=True,
                       timeout=60)
    return r.returncode, r.stdout, r.stderr


def calls(host):
    path = host / "stub.log"
    return path.read_text().splitlines() if path.exists() else []


REFUSED = [
    ("", "DENIED: no command"),
    ("tests kontrl; id", "metacharacters not allowed"),
    ("tests kontrl | cat", "metacharacters not allowed"),
    ("tests kontrl & id", "metacharacters not allowed"),
    ("tests kontrl $HOME", "metacharacters not allowed"),
    ("tests kontrl `id`", "metacharacters not allowed"),
    ("tests kontrl > /tmp/x", "metacharacters not allowed"),
    ("tests kontrl < /etc/passwd", "metacharacters not allowed"),
    ("tests (kontrl)", "metacharacters not allowed"),
    ("tests kontrl\nid", "metacharacters not allowed"),
    ("frobnicate kontrl", "unknown verb 'frobnicate'"),
    ("routes kontrl", "unknown verb 'routes'"),     # no caller and no tool ever sent it; removed with the slimming
    ("tests nosuch", "unknown app 'nosuch'"),
    ("tests Kontrl", "bad app name 'Kontrl'"),
    ("tests kontrl a b c", "too many arguments"),
    ("tests kontrl --in=..", "bad worktree key"),
    ("tests kontrl --in=a/b", "bad worktree key"),
    ("tests kontrl --in=abc12345", "matches 2 trees - be exact"),
    ("tests kontrl --in=zzzz", "room retired: worktree"),
    ("tests kontrl --in=dead0000", "git-init skeleton"),
    ("tests kontrl a,b", "bad argument 'a,b'"),
    ("e2e pie-js a.spec.ts,@x/b.spec.ts", "e2e <component> runs in a room's own tree"),     # the spec list passes the general check (gate.e2e joins with commas)
    ("tests pie-js", "is a component: it has no compose stack"),
    ("validate kontrl", "at least one path"),
    ("validate kontrl a*", "no wildcards"),
    ("fix kontrl a.php", "fix only runs in a room's own tree"),
    ("validate kontrl .worktrees/aaa/x .worktrees/bbb/y", "paths from two different trees"),
    ("preview kontrl", "preview takes <project> <worktree-id"),
    ("preview nosuch abc", "unknown project 'nosuch'"),
    ("preview kontrl ../x", "bad worktree id"),
    ("preview kontrl abc12345", "matches 2 trees and is no branch of kontrl"),
    ("preview kontrl nomatch1", "matches 0 trees and is no branch of kontrl"),
    ("new-app Bad", "bad app name 'Bad'"),
    ("new-app kontrl", "'kontrl' is a managed application"),
    ("new-app sandbox", "stack 'sandbox' already exists"),
    ("new-app foo --for=abc", "--for takes minutes"),
    ("new-app foo --for=9999", "--for is at most"),
    ("tests kontrl --for=5m", "--for is only for new-app"),
    ("new-app foo php ..", "subdirectory must be relative"),
    ("new-app foo php nodir", "no directory"),
    ("new-app foo weird kontrl", "kind must be php or static"),
    ("npm kontrl publish", "npm script 'publish' not allowed"),
    ("npm kontrl test lodash", "is for a workspace library"),
    ("unit kontrl ../x.js", "unit takes one relative spec path"),
    ("seed kontrl notaseeder", "seeder class looks wrong"),
    ("remove-app kontrl", "was not created by sk-run"),
    ("php-cli kontrl x.php", "php-cli is only for stacks created by sk-run"),
    ("mem-free sideways", "mem-free level must be light, deep or hard"),
    ("expire kontrl", "expire takes no arguments"),
    ("apps kontrl", "apps takes no arguments"),
    ("follow-demos kontrl", "follow-demos takes no arguments"),
    ("rebuild-demo kontrl", "is not a project demo stack"),
    ("room-projects ../x", "room-projects takes a tree id"),
    ("refresh-deps kontrl --bogus", "refresh-deps takes <project> [--restart] [--composer|--npm]"),
    ("refresh-deps pie-js --restart", "are for an application: a library has no service that mounts its tree"),
    ("tree-rm kontrl", "tree-rm takes --in="),
]


@pytest.mark.parametrize("command,why", REFUSED)
def test_a_refused_call_says_so_on_stderr_and_exits_2_before_anything_runs(host, command, why):
    rc, out, err = sk(host, command)
    assert rc == 2, (rc, out, err)
    assert err.startswith("DENIED: ") and why in err, err
    assert "---EXIT" not in out
    assert calls(host) == []


def test_validate_over_forty_paths_is_refused(host):
    rc, _, err = sk(host, "validate kontrl " + " ".join("f%d.php" % i for i in range(41)))
    assert rc == 2 and "at most 40 paths" in err


def test_a_migration_path_outside_database_migrations_is_refused_on_the_test_database(host):
    rc, out, err = sk(host, "migrate-test kontrl database/x.php")
    assert rc == 2 and "path must be a file under database/migrations" in err and "---EXIT" not in out


def test_a_tree_that_is_already_gone_is_the_answer_tree_rm_wants(host):
    rc, out, _ = sk(host, "tree-rm kontrl --in=gone0000")
    assert rc == 0 and out.splitlines()[-2:] == ["already gone: %s/projects/.worktrees/gone0000/kontrl" % host, "---EXIT:0---"]


def test_apps_lists_what_the_gate_accepts_line_by_line(host):
    rc, out, _ = sk(host, "apps")
    assert rc == 0
    assert out.splitlines() == [
        "app=kontrl kind=application source=kontrl managed=no expires=- demo=-",
        "app=vicus kind=application source=vicus managed=no expires=- demo=-",
        "app=pie-js kind=component source=components/pie-js managed=no expires=- demo=-",
        "app=@foundation kind=component source=libs/@foundation managed=no expires=- demo=-",
        "app=sandbox kind=stack source=- managed=yes expires=- demo=-",
        "---EXIT:0---",
    ]


def test_room_projects_names_the_projects_of_a_tree_by_a_unique_prefix(host):
    rc, out, _ = sk(host, "room-projects ff00")
    assert (rc, out) == (0, "kontrl\n---EXIT:0---\n")
    rc, _, err = sk(host, "room-projects abc12345")
    assert rc == 2 and "matches no single tree" in err


def test_tests_run_in_the_trees_own_database_with_the_exit_marker_last(host):
    rc, out, _ = sk(host, "tests kontrl SomeTest --in=ff00ff00")
    assert rc == 0 and out.rstrip().splitlines()[-1] == "---EXIT:0---"
    last = calls(host)[-1]
    assert last.startswith("docker kontrl compose -f %s/stacks/kontrl/docker-compose.yml run --rm -e APP_ENV=testing" % host)
    assert "-e DB_DATABASE=kontrl_test_ff00ff00 app php artisan test --filter SomeTest" in last


def test_a_component_npm_runs_in_a_container_with_its_own_dependency_volume(host):
    rc, out, _ = sk(host, "npm pie-js lint")
    assert rc == 0 and out.rstrip().splitlines()[-1] == "---EXIT:0---"
    last = calls(host)[-1]
    assert last.startswith("docker pie-js run --rm") or last.startswith("docker cwd run --rm"), last
    assert "-v nodedeps_pie-js:/components/pie-js/node_modules" in last
    assert "-w /components/pie-js" in last and last.endswith("node:22-slim npm run lint")


def test_a_built_in_packs_suite_is_its_runners_own_verb_and_says_its_header_first(host):
    """Toolchain packs s6/s7: `suite <project> <suite>` of node22 or php83 is the verb sk-run always ran for it (packspec.BUILTIN_SUITES),
    and a run of the node/php runner prints the suite header the rig reads its output with."""
    (host / "projects" / "components" / "pie-js" / "package.json").write_text('{"scripts": {"test": "vitest run"}}')
    rc, out, _ = sk(host, "suite pie-js unit")
    assert rc == 0 and out.splitlines()[0].startswith("---SUITE pack=node22@") and " suite=unit parser=vitest tree=" in out.splitlines()[0]
    assert calls(host)[-1].endswith("node:22-slim npm run test") and "-e NODE_OPTIONS=--max-old-space-size=1024 -e CI=1" in calls(host)[-1]
    (host / "projects" / "kontrl" / "composer.json").write_text("{}")
    rc, out, _ = sk(host, "suite kontrl php83:tests SomeTest --in=ff00ff00")
    assert rc == 0 and "-e DB_DATABASE=kontrl_test_ff00ff00 app php artisan test --filter SomeTest" in calls(host)[-1]
    head = next(line for line in out.splitlines() if line.startswith("---SUITE "))       # after ensure_test_db's own notice
    assert head.startswith("---SUITE pack=php83@") and " suite=tests parser=phpunit " in head
    rc, out, _ = sk(host, "phpunit kontrl")
    assert rc == 0 and " suite=phpunit parser=phpunit " in next(l for l in out.splitlines() if l.startswith("---SUITE ")), "two suites (M8)"
    assert "vendor/bin/phpunit" in calls(host)[-1] and "NODE_OPTIONS" not in calls(host)[-1]
    lib = host / "projects" / "libs" / "php-foundation"
    (lib / "vendor" / "bin").mkdir(parents=True)
    (lib / "vendor" / "bin" / "phpunit").write_text("")
    (lib / "composer.json").write_text("{}")
    (lib / "phpunit.xml").write_text("<phpunit/>")
    rc, out, _ = sk(host, "suite php-foundation phpunit BillingTest")
    assert rc == 0 and out.splitlines()[0].startswith("---SUITE pack=php83@"), out
    assert calls(host)[-1].endswith("php:8.3-cli php -d memory_limit=1G vendor/bin/phpunit --filter BillingTest")
    assert "NODE_OPTIONS" not in calls(host)[-1] and "CI=1" not in calls(host)[-1], "node's heap cap and CI are node's (D8)"
    rc, _out, err = sk(host, "suite pie-js tests")
    assert rc == 2 and "has no suite 'tests'" in err, "pie-js has no php pack: no built-in suite of that name"
    rc, out, _ = sk(host, "suites pie-js")
    assert rc == 0 and "node22 unit arg=- gate=builtin advisory=no parser=vitest" in out and "e2e-mobile" not in out
    assert "node22 e2e-desktop arg=spec gate=builtin" in out


def test_install_of_an_application_without_a_package_json_is_refused(host):
    rc, _, err = sk(host, "install vicus")
    assert rc == 2 and "has no package.json" in err


def test_install_of_an_application_runs_npm_in_its_stack(host):
    rc, out, _ = sk(host, "install kontrl")
    assert rc == 0 and out.rstrip().splitlines()[-1] == "---EXIT:0---"
    assert "app npm install --no-audit --fund=false" in calls(host)[-1]


def test_validate_hands_the_paths_to_sk_validate_in_the_projects_runtime(host):
    rc, out, _ = sk(host, "validate kontrl app/A.php app/B.php")
    assert rc == 0 and out.rstrip().splitlines()[-2:] == ["stub python3 ran", "---EXIT:0---"]
    assert calls(host)[-1] == "python3 %s/lib/sk-validate.py app/A.php app/B.php [kontrl validate application]" % host


def test_e2e_takes_a_lease_runs_and_gives_the_persistent_stack_back(host):
    rc, out, _ = sk(host, "e2e kontrl")
    assert rc == 0 and out.rstrip().splitlines()[-1] == "---EXIT:0---"
    cs = calls(host)
    assert any("exec -T -e PLAYWRIGHT_BASE_URL=http://web app" in c for c in cs)
    assert cs[-1].endswith("compose up -d app web"), cs
    assert not (host / "e2e" / "leases" / "kontrl").exists(), "the lease is released on the way out"


def test_new_app_static_builds_the_stack_routes_it_and_prints_the_urls(host):
    (host / "projects" / "demo").mkdir()
    rc, out, _ = sk(host, "new-app demo1 static demo --for=20m")
    assert rc == 0, out
    lines = out.splitlines()
    assert lines[-1] == "---EXIT:0---"
    assert "URL: http://demo1.now   (through Traefik, wherever *.now resolves to this host)" in lines
    assert any(l.startswith("URL: http://10.0.0.9:84") for l in lines)
    assert any(l.startswith("EXPIRES: ") and "in 20 min" in l for l in lines)
    stack = host / "stacks" / "demo1"
    compose = (stack / "docker-compose.yml").read_text()
    assert "image: nginx:alpine" in compose and "proxy" not in compose
    assert (stack / ".sk-managed").exists() and (stack / ".sk-expires").exists() and (stack / ".sk-port").exists()
    assert (host / "units" / "avahi-publish-demo1.service").exists()
    assert any(c.startswith("python3 ") and "sk-traefik-route.py add demo1" in c for c in calls(host))
    # and it is a managed stack now: removed again through remove-app
    rc, out, _ = sk(host, "remove-app demo1")
    assert rc == 0 and "stack removed; project directory left untouched" in out and not stack.exists()


def test_expire_sweeps_only_a_stack_sk_run_made_whose_time_has_passed(host):
    stacks = host / "stacks"
    for name, managed in (("old-one", True), ("not-ours", False)):
        (stacks / name).mkdir()
        (stacks / name / ".sk-expires").write_text("1\n")
        if managed:
            (stacks / name / ".sk-managed").write_text("")
    (stacks / "later").mkdir()
    (stacks / "later" / ".sk-managed").write_text("")
    (stacks / "later" / ".sk-expires").write_text("99999999999\n")
    rc, out, _ = sk(host, "expire")
    assert rc == 0
    assert "expired: old-one" in out and "swept: 1, still within their lifetime: 1" in out
    assert out.rstrip().splitlines()[-1] == "---EXIT:0---"
    assert not (stacks / "old-one").exists() and (stacks / "not-ours").exists() and (stacks / "later").exists()


def test_the_helpers_are_all_installed_where_sk_run_sources_them():
    text = open(os.path.join(APP_HOST, "sk-run"), encoding="utf-8").read()
    loaded = next(l for l in text.splitlines() if l.startswith("for sk_part in ")).replace(";", " ").split()[3:-1]
    parts = sorted(os.path.basename(p)[len("sk-run-"):-len(".sh")] for p in glob.glob(os.path.join(APP_HOST, "sk-run-*.sh")))
    assert sorted(loaded) == parts, "sk-run sources %s, the directory holds %s" % (loaded, parts)
