"""`rigcore.common.projectkind` - the rig side's ONE reader of what kind a project is (toolchain packs design 2026-10-25, section 1, B1).

`component` (components/*, libs/*), `application` (a top-level project with a compose stack on the app host) or `standalone` (a top-level
project with no stack whose files resolve to a declarative toolchain pack - kontrl-mobile). The app host decides it (`sk-run apps` prints
`kind=`), project-shapes publishes that answer in project-shapes.json (`.serverkit.apps`), and this reads it: the gate, the measurement
plan and the base runs ask here, so a top-level project is never taken for a PHP application because it is not a library. "" when the
app host has never said (an application then keeps today's path). Host-safe, stdlib and the store helper only.
"""
import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.packspec as _packspec

COMPONENT, APPLICATION, STANDALONE = "component", "application", "standalone"
# The trees libraries live in. The value is `packspec.LIBRARY_ROOTS` because packspec is the one file the app host loads too (proj-test,
# sk-run); every rig reader asks here (`in_library_tree`), never a literal of its own (tests/test_one_place_rules_2026_11_11.py).
LIBRARY_ROOTS = _packspec.LIBRARY_ROOTS


def in_library_tree(project):
    """True for a project under a library tree (`components/x`, `libs/x`): a package with no compose stack of its own."""
    return str(project or "").strip().strip("/").startswith(LIBRARY_ROOTS)


def published_kinds(path=None):
    """{app name: kind} of the last `sk-run apps` answer project-shapes published, {} when there is none."""
    section = (_fs.read_json(path or _config.SHAPES_FILE, {}, dict) or {}).get(".serverkit")
    apps = section.get("apps") if isinstance(section, dict) else None
    return {name: str(row.get("kind") or "") for name, row in (apps or {}).items() if isinstance(row, dict)}


def kind_of_project(project, kinds=None):
    """`component` | `application` | `standalone` | "" (not known) for a project path (`components/pie-js`, `kontrl-mobile`)."""
    name = str(project or "").strip().strip("/")
    if in_library_tree(name):
        return COMPONENT
    kinds = published_kinds() if kinds is None else kinds
    return kinds.get(name.rsplit("/", 1)[-1], "")


def is_standalone(project, kinds=None):
    return kind_of_project(project, kinds) == STANDALONE


__all__ = ["APPLICATION", "COMPONENT", "LIBRARY_ROOTS", "STANDALONE", "in_library_tree", "is_standalone", "kind_of_project", "published_kinds"]
