"""The repository root holds entry files only (task rig-release-2026-11-25-repository-root-holds-entry-files-only).

`git ls-files` lists the tracked files that sit directly in the root; they must be exactly the allow-list below. A
document that is not an entry point lives under docs/ (model and provider notes under docs/models/). To add a root file,
add it here with the reason it has to be at the root.
"""
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ALLOWED = {
    # Read by name by tools and by the first person to open the repository.
    "README.md": "the front page",
    "README.uk.md": "the front page, Ukrainian",
    "LICENSE": "the licence",
    "SECURITY.md": "how to report something (the code host looks for it at the root)",
    "CONTRIBUTING.md": "how to contribute (the code host looks for it at the root)",
    "CODE_OF_CONDUCT.md": "the code of conduct (the code host looks for it at the root)",
    "CHANGELOG.md": "the change log",
    "AGENTS.md": "read by coding agents at the root",
    "CLAUDE.md": "read by Claude Code at the root",
    "agent-rules.md": "the behaviour layer written down; named in AGENTS.md and the installers",
    "release.toml": "read by rig-release",
    "core.pin": "the commit of core/ this checkout is pinned to",
    "setup.sh": "the one entry point",
    "bootstrap.sh": "from a mounted mirror to a working oh-provision",
    "install.sh": "the client install",
    "install.ps1": "the client install on Windows",
    "install-local-model.sh": "the local-model installer: an entry script like install.sh",
    # The guides a reader is sent to by name.
    "SETUP-NEW-RIG.md": "the runbook",
    "SETUP-NEW-RIG.uk.md": "the runbook, Ukrainian",
    "SETUP-CORE.md": "the core install guide",
    "SETUP-PC.md": "the workstation guide",
    "TROUBLESHOOTING.md": "symptoms and their causes; named by the guides",
    # Repository configuration.
    ".gitattributes": "git",
    ".gitignore": "git",
    ".megaignore": "the file sync",
    ".mcp.json": "read by Claude Code at the root",
    # Kept at the root because a writer or a reader is pinned to the root path.
    "log.md": "the diary: appended by the rig's session tools and read by name; excluded from the public tree by rig/make-public.sh",
    "model-audit.md": "written by the host script model-audit-report into the kit directory of every host that installs it; "
                      "excluded from the public tree by rig/make-public.sh",
    "shared-map.md": "written by the host script shared-map-gen into <KIT_DIR>/shared-map.md on the host; moving it would "
                     "make an installed copy of that script write a file nobody reads",
    "README-public.draft.md": "rig/make-public.sh renames it to README.md in the export (that script is edited by the "
                              "public-release work, so the path stays until it moves with it)",
}


def _root_files():
    out = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf-8")
    return sorted(p for p in out.split("\0") if p and "/" not in p)


def test_the_root_holds_only_the_allowed_files():
    have = set(_root_files())
    extra = sorted(have - set(ALLOWED))
    assert not extra, (
        "tracked files at the repository root that are not entry files (move them under docs/, or add them to ALLOWED "
        "with a reason): %s" % ", ".join(extra))


def test_the_allow_list_has_no_stale_rows():
    missing = sorted(set(ALLOWED) - set(_root_files()))
    assert not missing, "ALLOWED names files that are not at the root any more: %s" % ", ".join(missing)
