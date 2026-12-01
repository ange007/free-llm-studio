"""make-public builds the public tree from a commit, not from the working directory (2026-11-25).

`rig/make-public.sh --ref <commit>` assembles the tree with `git archive`, so a git-ignored local file (a copied worktree, browser
snapshots) cannot travel; docs/TASKS and docs/research are excluded; the first commit of the output repository carries a public
author (`--author`, default a noreply placeholder), never the local git identity.
"""
# slot-test: runs rig/make-public.sh against a throwaway git repository
import os
import shutil
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_BASE = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}


def _git(repo, *args, env=None):
    full = dict(os.environ, **ENV_BASE)
    full.update(env or {})
    done = subprocess.run(["git", "-C", str(repo)] + list(args), capture_output=True, text=True, env=full)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _write(repo, rel, text="x\n"):
    path = os.path.join(str(repo), rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _commit(repo, message):
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=Local Person", "-c", "user.email=local.person@example.org", "commit", "-qm", message)


def _repo(tmp_path):
    """A repository with the script copied in, one tracked file, a docs/TASKS file, and an ignored file that exists on disk."""
    repo = tmp_path / "src"
    (repo / "rig").mkdir(parents=True)
    for name in ("make-public.sh", "key-shapes.pcre"):
        shutil.copy(os.path.join(ROOT, "rig", name), str(repo / "rig" / name))
    _git(repo, "init", "-q", "-b", "main")
    _write(repo, ".gitignore", "local-only/\nignored.txt\n")
    _write(repo, "docs/guide.md", "tracked\n")
    _write(repo, "docs/TASKS/proposed/a-task.md", "room 9f2c41ab\n")
    _write(repo, "docs/research/note.md", "numbers\n")
    _write(repo, "keep.txt", "tracked\n")
    _commit(repo, "first")
    _write(repo, "ignored.txt", "secret local file\n")
    _write(repo, "local-only/page.html", "someone@example.org\n")
    return repo


def _run(repo, *args):
    return subprocess.run(["bash", os.path.join(str(repo), "rig", "make-public.sh")] + list(args),
                          capture_output=True, text=True, env=dict(os.environ, **ENV_BASE))


def test_a_key_shaped_file_in_the_tree_makes_the_public_build_refuse(tmp_path):
    """A tracked key-shaped file must stop the build before git init and before the first commit.

    Before this guard the scan set `leak=1` and never read it: the build printed `KEY? <path>` and
    still exited 0, creating the public repository. The key below is assembled at run time so the test
    text itself stays clear of the scanner, while the committed bytes match the real shape.
    """
    repo = _repo(tmp_path)
    key = "sk-" + "Ab3dEfGh12JkLmNoPqRsTuVwXyZ0123456789abcdEFG"
    _write(repo, "docs/leaky.md", "OPENAI_API_KEY=%s\n" % key)
    _commit(repo, "leak")
    out = tmp_path / "out"
    done = _run(repo, "--ref", "HEAD", "--out", str(out))
    assert done.returncode != 0
    assert "KEY?" in done.stdout
    assert "NOT ready" in done.stdout
    assert not (out / ".git").exists()


def test_the_clean_tree_still_builds_after_the_refusal_guard(tmp_path):
    """The clean fixture must still build: the guard refuses only when a key shape really is there."""
    repo = _repo(tmp_path)
    out = tmp_path / "out"
    done = _run(repo, "--ref", "HEAD", "--out", str(out))
    assert done.returncode == 0, done.stdout + done.stderr
    assert (out / ".git").exists()


def test_a_scan_that_cannot_run_refuses_instead_of_passing(tmp_path):
    """A scan that cannot run (grep exit 2) is a refusal, not "no keys found".

    The clean-tree tests cannot reach this: with the pattern table gone the scan itself breaks, and a
    broken gate must not open.
    """
    repo = _repo(tmp_path)
    os.remove(repo / "rig" / "key-shapes.pcre")
    out = tmp_path / "out"
    done = _run(repo, "--ref", "HEAD", "--out", str(out))
    assert done.returncode != 0
    assert "NOT ready" in done.stdout
    assert not (out / ".git").exists()


def test_ignored_files_and_task_records_do_not_travel_a_tracked_file_does(tmp_path):
    repo = _repo(tmp_path)
    out = tmp_path / "out"
    done = _run(repo, "--ref", "HEAD", "--out", str(out))
    assert done.returncode == 0, done.stdout + done.stderr
    assert (out / "keep.txt").is_file() and (out / "docs" / "guide.md").is_file()
    assert not (out / "ignored.txt").exists()
    assert not (out / "local-only").exists()
    assert not (out / "docs" / "TASKS").exists()
    assert not (out / "docs" / "research").exists()
    assert not (out / ".git" / "refs" / "heads" / "nothing").exists()


def test_the_tree_is_the_given_commit_not_the_head_and_not_the_working_directory(tmp_path):
    repo = _repo(tmp_path)
    first = _git(repo, "rev-parse", "HEAD")
    _write(repo, "later.txt", "second commit\n")
    _write(repo, "keep.txt", "changed in the second commit\n")
    _commit(repo, "second")
    _write(repo, "keep.txt", "edited but not committed\n")
    out = tmp_path / "out"
    done = _run(repo, "--ref", first, "--out", str(out))
    assert done.returncode == 0, done.stdout + done.stderr
    assert not (out / "later.txt").exists()
    assert (out / "keep.txt").read_text(encoding="utf-8") == "tracked\n"
    bad = _run(repo, "--ref", "no-such-ref", "--out", str(tmp_path / "out2"))
    assert bad.returncode != 0 and not (tmp_path / "out2").exists()


def test_the_first_commit_has_a_public_author_not_the_local_identity(tmp_path):
    repo = _repo(tmp_path)
    out = tmp_path / "out"
    assert _run(repo, "--out", str(out)).returncode == 0
    who = _git(out, "log", "-1", "--format=%an <%ae> | %cn <%ce>")
    assert "local.person" not in who and "Local Person" not in who
    assert "noreply" in who
    assert _git(out, "config", "--get", "core.autocrlf") == "false"
    out2 = tmp_path / "out2"
    assert _run(repo, "--out", str(out2), "--author", "Public Name <public@example.org>").returncode == 0
    assert _git(out2, "log", "-1", "--format=%an <%ae>") == "Public Name <public@example.org>"
    assert _run(repo, "--out", str(tmp_path / "out3"), "--author", "no-address").returncode == 2
