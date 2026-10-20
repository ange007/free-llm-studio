"""litellm-snapshot rebuilds a zeroed git index instead of failing every ten minutes.

Measured on 104, journal 10-03..10-11: 8 runs of `error: bad signature 0x00000000 / fatal: index file corrupt`
(10-04 02:41-03:55, after an unclean stop) and one `unable to stat '.health.json.<random>'` (10-08 03:52)."""
import os
import subprocess

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "core", "litellm", "litellm-snapshot")


def _git(where, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(where)] + list(args),
                          capture_output=True, text=True)


def test_a_zeroed_index_is_rebuilt_and_the_change_is_committed(tmp_path):
    repo = tmp_path / "litellm"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "config.yaml").write_text("a: 1\n")
    (repo / "providers.yaml").write_text("b: 1\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "first")
    (repo / ".git" / "index").write_bytes(b"\0" * 64)            # what the unclean stop left
    (repo / "config.yaml").write_text("a: 2\n")

    script = tmp_path / "snapshot"
    script.write_text(open(SCRIPT, encoding="utf-8").read().replace("/etc/litellm", str(repo)))
    done = subprocess.run(["sh", str(script)], capture_output=True, text=True)

    assert done.returncode == 0, done.stderr
    assert _git(repo, "log", "--format=%s").stdout.count("\n") == 2
    assert _git(repo, "status", "--short").stdout == ""
