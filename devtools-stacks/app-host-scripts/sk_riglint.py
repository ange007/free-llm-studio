"""sk_riglint - the rig's default linters for a project that configures none of its own (rig-gate-2026-10-31-php-without-its-own-linter-gets-no-lint).

The project's own config always wins; without one, `sk-run lint` (never `fix`, never `validate`) runs the rig's: PHPStan level 0 from a
pinned phar. Everything lives in LIB (`rig-lint-install` fills it, rig-ship lays the configs), mounted read-only into the project's own
container at MOUNT. A finding of a default linter carries TAG in its text, so the gate can keep only the ones the branch added.
Sits beside sk-validate.py, which imports it.
"""
import os

LIB = "/usr/local/lib/rig-lint"
MOUNT = "/rig-lint"
PHPSTAN_TAG = "phpstan(rig)"


def phpstan_default(root, canon, project_cfg, mode, lib=LIB):
    """The command line of the rig's PHPStan for this tree (run with the project's root as its working directory), or "" when the
    project's own config is there, the mode is not `lint`, the phar or its config is missing, or no vendor/autoload.php can load the
    project's classes (a room's tree borrows the canonical vendor)."""
    if project_cfg or mode != "lint":
        return ""
    if not (os.path.isfile(os.path.join(lib, "phpstan.phar")) and os.path.isfile(os.path.join(lib, "rig-phpstan-default.neon"))):
        return ""
    if not any(os.path.isfile(os.path.join(d, "vendor", "autoload.php")) for d in (root, canon)):
        return ""
    return ("php %s/phpstan.phar analyse -c %s/rig-phpstan-default.neon --autoload-file=vendor/autoload.php --no-progress "
            "--error-format=raw --memory-limit=1G" % (MOUNT, MOUNT))
