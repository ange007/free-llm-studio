"""sk_riglint - the rig's default linters for a project that configures none of its own (rig-gate-2026-10-31-php-without-its-own-linter-gets-no-lint).

The project's own config always wins; without one, `sk-run lint` (never `fix`, never `validate`) runs the rig's: PHPStan level 0 from a
pinned phar, and ESLint's recommended rules with Vue's essential ones from pinned packages. Everything lives in LIB (`rig-lint-install` fills it, rig-ship lays the configs), mounted read-only into the project's own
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


ESLINT_TAG = "eslint(rig)"
# a project's own `eslint-disable` comment naming a plugin the rig's config does not load: about the comment, not the code
UNKNOWN_RULE = "Definition for rule "


def eslint_default(project_cfg, mode, lib=LIB):
    """The rig's ESLint command (rig-gate-2026-10-31-js-without-its-own-eslint-gets-no-lint), or "" when the project's own config is there,
    the mode is not `lint`, or `rig-lint-install` has not built it yet. Runs in the project's own node image; its packages are the rig's."""
    if project_cfg or mode != "lint":
        return ""
    base = os.path.join(lib, "eslint")
    if not (os.path.isfile(os.path.join(base, "node_modules", "eslint", "bin", "eslint.js"))
            and os.path.isfile(os.path.join(base, "rig-eslint-default.mjs"))):
        return ""
    return "node %s/eslint/node_modules/eslint/bin/eslint.js --no-config-lookup -c %s/eslint/rig-eslint-default.mjs" % (MOUNT, MOUNT)
