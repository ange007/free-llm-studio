"""Shared engine for `rig/rigcore-move` and `rig/rigcore-move-check` (design section 4.1,
`docs/research/2026-09-29-rig-core-module-design.md`, step 01:
`docs/TASKS/proposed/rig-core-2026-09-29-step-01-a-move-tool-that-proves-a-move-is-only-a-move.md`).

Not part of the `rigcore` package itself (it lives beside it, not under `rigcore/`, so it is never
part of the package's own deploy-parity md5 set or shipped to a host) - this is repo-only tooling that
turns a "move 30 functions by hand" step into one command plus one automated check, on the token
stream so comments and formatting survive untouched.

The two things this file has to get right, because a wrong answer here ships as production code:

1. **Which module-level names does a moved function actually depend on?** Answered with the stdlib
   `symtable` module rather than a hand-rolled scope walker - it already implements Python's real
   scoping rules (nested defs, classes, comprehensions, lambdas, `global`) and marks exactly the names
   a function resolves against its enclosing (module) scope as `is_global()`, explicit or implicit.
2. **Undoing the qualification for `rig/rigcore-move-check`'s AST-equality proof.** Only attribute
   chains on a *known* alias (`_<leaf>` for a module already in `moves.json`, or `_legacy`) are
   unqualified back to a bare name - never every leading-underscore name, because bridge.py already
   has plenty of private globals of its own (`_BUDGET_LAST`, `_TG_LOCK`, `_CACHE`, ...) that must not
   be confused with a move-tool alias.
"""
import ast
import copy
import json
import os
import subprocess
import symtable


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RIGCORE_PKG_ROOT = os.path.join(REPO_ROOT, "devtools-stacks", "rig-core")
RIGCORE_ROOT = os.path.join(RIGCORE_PKG_ROOT, "rigcore")
BRIDGE_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "studio-bridge", "bridge.py")
REVIEW_SERVER_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "host-scripts", "review-server")
AUTODISPATCH_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "host-scripts", "rig-autodispatch")
MOVES_JSON_PATH = os.path.join(RIGCORE_PKG_ROOT, "moves.json")

RE_EXPORT_BEGIN = "# >>> rigcore re-exports (rig/rigcore-move; design section 4.1) >>>"
RE_EXPORT_END = "# <<< rigcore re-exports <<<"


class Package:
    """The package a move goes into: its import name, the directory that holds it, the `moves.json` that records where every moved name
    went, the two marker lines that fence the re-export block in the file moved out of, and the name of the module that file reaches
    its not-yet-moved names through (`_legacy`). `rigcore` is the default of every function below; `modelplan` (the model planner's
    package, docs/research/2026-10-12-model-plan-split-design.md 2.4) is the second. Built per call (`rigcore_package()`), not bound
    at import, so a test that repoints the path constants of this module is read."""

    def __init__(self, name, root, moves_path, begin=None, end=None, legacy="_legacy"):
        self.name = name
        self.root = os.path.abspath(root)
        self.moves_path = moves_path
        # A package that lives in the public core (modelplan) carries no private tool path in its marker (core release 2026-11-25).
        self.begin = begin if begin is not None else "# >>> %s re-exports (design section 4.1) >>>" % name
        self.end = end if end is not None else "# <<< %s re-exports <<<" % name
        self.legacy = legacy

    def relative_root(self):
        return os.path.relpath(self.root, REPO_ROOT).replace(os.sep, "/")


def rigcore_package():
    return Package("rigcore", RIGCORE_ROOT, MOVES_JSON_PATH, RE_EXPORT_BEGIN, RE_EXPORT_END)


def package_in(name, root):
    """A package other than rigcore: `root` is the directory of its modules, its `moves.json` is beside them."""
    return Package(name, root, os.path.join(os.path.abspath(root), "moves.json"))


def _litellm(*parts):
    return os.path.join(REPO_ROOT, "core", "litellm", *parts)       # the planner is part of the pinned core: read-only here, so this is where to READ it; a move is made in a core checkout (--package-root, --source). Read at call time: a test repoints REPO_ROOT


def package_for_cli(name, root=None):
    """The `--package` / `--package-root` of the two tools: rigcore by default, the model planner's by name, any other by name and root."""
    if name == "rigcore" and root is None:
        return rigcore_package()
    if root is None:
        if name != "modelplan":
            raise MoveError("--package %s needs --package-root" % name)
        root = _litellm("modelplan")
    return package_in(name, os.path.abspath(root))


def default_source_for(package):
    """The file a package's code is moved out of when `--source` is not given."""
    return _litellm("model-plan") if package.name == "modelplan" else BRIDGE_PATH
BRIDGE_SHIM_ANCHOR = "    sys.modules[__name__].__class__ = _RigcoreForwardingModule\n"

# rig-core-2026-09-29-the-move-tool-refuses-any-source-file-but-bridge-py: a second source needs its
# own anchor (review-server's own step-00-shaped scaffolding, added in that task's own commit) and
# its own `_legacy`-alias name, so a name still in review-server qualifies as `_legacy_panel.<name>`,
# never as bare `_legacy.<name>` - the single-slot `rigcore._legacy` is bridge.py's own binding, and
# qualifying a review-server-sourced reference against it would silently read whichever of the two
# files a test happened to load last (`rigcore/_legacy_panel.py`'s own docstring has the measured
# reason). Keyed by absolute source path, so a third source could be added the same way later.
REVIEW_SERVER_SHIM_ANCHOR = "        sys.modules[__name__].__class__ = _RigcorePanelForwardingModule\n"
# The third source, rig-autodispatch (the dispatcher on CT 109): its own binding `_legacy_dispatcher`, and its anchor is the line that binds it;
# the re-export block goes under it and `_legacy_dispatcher.install(...)` follows the block (`rigcore/_legacy_dispatcher.py` carries the forwarding
# class, so the script carries no scaffold of its own).
AUTODISPATCH_SHIM_ANCHOR = "_legacy_dispatcher.bind(globals())\n"
_LEGACY_MODULE_FOR_SOURCE = {
    os.path.abspath(REVIEW_SERVER_PATH): "_legacy_panel",
    os.path.abspath(AUTODISPATCH_PATH): "_legacy_dispatcher",
}
_SHIM_ANCHOR_FOR_SOURCE = {
    os.path.abspath(REVIEW_SERVER_PATH): REVIEW_SERVER_SHIM_ANCHOR,
    os.path.abspath(AUTODISPATCH_PATH): AUTODISPATCH_SHIM_ANCHOR,
}
LEGACY_SHIM_FILES = ("_legacy.py", "_legacy_panel.py", "_legacy_dispatcher.py")     # the bindings themselves: never requalified, never a second definition
LEGACY_ALIASES = frozenset(name[:-3] for name in LEGACY_SHIM_FILES)


def legacy_module_for(source_path, package=None):
    """Which `_legacy`-shaped module a move's own left-bare qualification should use, for whichever
    `--source` this run was given - `"_legacy"` (bridge.py's own) unless `source_path` is a source
    this table names its own separate one for, or the package names its own."""
    default = package.legacy if package is not None else "_legacy"
    return _LEGACY_MODULE_FOR_SOURCE.get(os.path.abspath(source_path), default)


def shim_anchor_for(source_path):
    """The step-00-shaped anchor line `_ensure_reexport_line` looks for in whichever file `--source`
    named - `BRIDGE_SHIM_ANCHOR` unless this table names a different one for it."""
    return _SHIM_ANCHOR_FOR_SOURCE.get(os.path.abspath(source_path), BRIDGE_SHIM_ANCHOR)


class MoveError(Exception):
    """A refusal (design 4.1's list) or a usage error. Never caught silently - the CLI prints it and
    exits non-zero, and leaves every file it has not yet written untouched."""


# --------------------------------------------------------------------------------------------------
# Reading a Python source file's top-level symbol table
# --------------------------------------------------------------------------------------------------

def read_text(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def read_lines(path):
    with open(path, encoding="utf-8") as fh:
        return fh.readlines()


def top_level_defs(tree):
    """name -> ast node, for every top-level FunctionDef/AsyncFunctionDef/ClassDef and every simple
    top-level `NAME = ...` / `NAME: T = ...` assignment (a single bare-Name target only - a tuple or
    attribute target is never a name a move could plausibly be asked to move by itself)."""
    out = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out[node.name] = node
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            out[node.targets[0].id] = node
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            out[node.target.id] = node
    return out


def multi_target_consts(tree):
    """Names bound by a top-level tuple/list-unpacking or chained assignment (`A, B = 1, 2`,
    `A = B = 1`). They are module constants a moved function may read, so references to them
    are qualified like a plain `NAME = ...`; they are not themselves movable (moving one of
    several names bound by one statement would split it)."""
    out = set()
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            continue
        for tgt in node.targets:
            for sub in ast.walk(tgt):
                if isinstance(sub, ast.Name):
                    out.add(sub.id)
    return out


# design 1.2/8: the pairs both sources define with identical bodies; a name moved from either
# source resolves to the shared rigcore module for both.
IDENTICAL_PAIRS = frozenset({"render_outcome_section", "_trim_note", "crlf_only_dirt", "latinize",
                             "outcome_tool_call"})


def split_unresolved(names):
    """(genuine Python builtins, names to verify by hand) - the dry-run report keeps the two apart
    so a real unmoved source constant cannot hide among `str`/`int`."""
    import builtins
    return ([n for n in names if hasattr(builtins, n)],
            [n for n in names if not hasattr(builtins, n)])


def node_kind(node):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return "def"
    if isinstance(node, ast.ClassDef):
        return "class"
    return "const"


# --------------------------------------------------------------------------------------------------
# Source spans (comments attached, decorators included)
# --------------------------------------------------------------------------------------------------

def _leading_comment_start(lines, first_code_line):
    """`first_code_line` is 1-indexed. Walk upward including contiguous comment-only lines - "the
    comment block directly above it" (design 4.1). A blank line breaks the chain immediately, so a
    move never reaches backward past the previous def's own trailing blank line."""
    idx = first_code_line - 1  # 0-indexed line just above
    top = first_code_line
    j = idx - 1
    while j >= 0:
        stripped = lines[j].strip()
        if stripped.startswith("#"):
            top = j + 1  # back to 1-indexed
            j -= 1
            continue
        break
    return top


def node_span(lines, node):
    """`(start, end)`, both 1-indexed and inclusive, of the full text a move takes for `node`:
    its leading comment block (if any), its decorators (if any) and the statement itself."""
    start = node.lineno
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.decorator_list:
        start = min(start, node.decorator_list[0].lineno)
    start = _leading_comment_start(lines, start)
    return start, node.end_lineno


def node_text(lines, node):
    start, end = node_span(lines, node)
    return "".join(lines[start - 1:end])


def _byte_col_to_char_col(line_text, byte_col):
    """`ast`'s `col_offset`/`end_col_offset` are offsets into the line's **UTF-8 encoded bytes**
    (CPython's tokenizer works on bytes), not into the `str`'s characters - the same value for
    every ASCII line, silently wrong on any line with a multi-byte character before the column in
    question. bridge.py is full of Cyrillic strings, so this matters on real lines, not only in
    theory - measured live: moving `load_state` without this conversion corrupted the line printing
    a Cyrillic "not readable" message, because `STATE_PATH` sits after that string on the same
    line."""
    encoded = line_text.encode("utf-8")
    return len(encoded[:byte_col].decode("utf-8"))


# --------------------------------------------------------------------------------------------------
# Free-variable analysis: which module-level names does this node actually read/write?
# --------------------------------------------------------------------------------------------------

def _find_child_table(parent, name, lineno):
    for child in parent.get_children():
        if child.get_name() == name and child.get_lineno() == lineno:
            return child
    return None


def free_globals_of_def(module_table, node):
    """Every name this def (or class) resolves against module scope, anywhere in its own body or any
    scope nested inside it (a nested def, a class body, a comprehension, a lambda) - found with
    `symtable` rather than a hand-rolled walker, so real closures, comprehensions and `global` all
    resolve the way CPython itself resolves them."""
    table = _find_child_table(module_table, node.name, node.lineno)
    if table is None:
        raise MoveError(
            "%s: could not find its symtable entry (decorator/lineno mismatch?) - refusing" % node.name)
    names = set()
    globals_written = set()

    def walk(tbl):
        for sym in tbl.get_symbols():
            if sym.is_global():
                names.add(sym.get_name())
                if sym.is_assigned():
                    globals_written.add(sym.get_name())
        for child in tbl.get_children():
            walk(child)

    walk(table)
    return names, globals_written


def _lambda_and_comprehension_bound_names(expr):
    """For a module-level constant's RHS (no function scope of its own), the only binders that can
    appear are a `lambda`'s parameters and a comprehension's `for` targets. Collected so they are
    never mistaken for a free reference to a moved/legacy name."""
    bound = set()
    for node in ast.walk(expr):
        if isinstance(node, ast.Lambda):
            for arg in node.args.args + node.args.posonlyargs + node.args.kwonlyargs:
                bound.add(arg.arg)
            if node.args.vararg:
                bound.add(node.args.vararg.arg)
            if node.args.kwarg:
                bound.add(node.args.kwarg.arg)
        elif isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            for gen in node.generators:
                for target in ast.walk(gen.target):
                    if isinstance(target, ast.Name):
                        bound.add(target.id)
    return bound


def free_globals_of_const(node):
    """A top-level constant has no scope of its own - every bare Name load in its RHS is either a
    reference to another module-level name, or (rarely) a lambda/comprehension-bound local."""
    value = node.value if isinstance(node, (ast.Assign, ast.AnnAssign)) else None
    if value is None:
        return set(), set()
    bound = _lambda_and_comprehension_bound_names(value)
    names = set()
    for n in ast.walk(value):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in bound:
            names.add(n.id)
    return names, set()


def free_globals(module_table, node):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return free_globals_of_def(module_table, node)
    return free_globals_of_const(node)


def immediate_local_names(module_table, node):
    """Names bound directly in this def's own scope (parameters and locals) - not in a nested scope -
    used only for the local-name-collision refusal. Empty for a constant (no scope of its own)."""
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return set()
    table = _find_child_table(module_table, node.name, node.lineno)
    if table is None:
        return set()
    return {sym.get_name() for sym in table.get_symbols() if sym.is_local() and not sym.is_global()}


def default_and_decorator_names(node):
    """Names read by a default argument value or a decorator expression - both evaluated once, at
    `def` time, in the *enclosing* scope, so qualifying one to `_module.NAME` changes when/whether it
    is safe to evaluate relative to that module's own import - the design refuses this outright rather
    than reason about it move by move."""
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return set()
    names = set()
    exprs = list(node.args.defaults) + list(node.args.kw_defaults) + list(node.decorator_list)
    for expr in exprs:
        if expr is None:
            continue
        for n in ast.walk(expr):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                names.add(n.id)
    return names


# --------------------------------------------------------------------------------------------------
# moves.json
# --------------------------------------------------------------------------------------------------

def load_moves(path=None):
    # `path=None` rather than `path=MOVES_JSON_PATH`, deliberately: a default argument value is
    # bound once, at import time (the exact footgun design section 4.1 refuses to move code past -
    # see MovePlan's own refusal for it below). A test pointed at a fixture tree must get *this*
    # call's `MOVES_JSON_PATH`, not whatever it was when `_movelib` first loaded.
    path = path if path is not None else MOVES_JSON_PATH
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save_moves(moves, path=None):
    path = path if path is not None else MOVES_JSON_PATH
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(moves, fh, indent=2, sort_keys=True, ensure_ascii=False)
        fh.write("\n")


def module_dotted_path(dest_path, package=None):
    """`.../rigcore/gate/tests.py` -> `"gate.tests"`; `.../rigcore/records.py` -> `"records"` (the same under any package's root)."""
    package = package or rigcore_package()
    rel = os.path.relpath(os.path.abspath(dest_path), package.root)
    rel = rel.replace(os.sep, "/")
    if not rel.endswith(".py") or rel.startswith("../"):
        raise MoveError("--to must name a .py file under %s/, got %r" % (package.relative_root(), dest_path))
    parts = rel[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    if not parts:
        raise MoveError("--to may not be %s/__init__.py itself" % package.name)
    return ".".join(parts)


def module_alias(dotted):
    """`"gate.tests"` -> `"tests"`; `"records"` -> `"records"` - the alias design 3.2 fixes as
    `_<module>` (the last path segment, since every leaf name in the target layout is unique)."""
    return dotted.split(".")[-1]


def import_line_for(dotted, package=None):
    """The one legal import shape (design 3.2): a module, never a name out of it.

    A plain `import rigcore.a.b as _b` for a nested module rather than
    `from rigcore.a import b as _b` - both bind `_b` to the same module object, but
    `tests/test_rigcore_layers.py`'s AST check (`test_imports_are_modules_not_names`) only ever
    inspects `ImportFrom` nodes, and cannot tell a submodule name apart from a name imported out of
    a module by syntax alone - it would flag the `from`-form on any nested module. A single-level
    module (e.g. `rigcore.records`) keeps the `from rigcore import x as _x` shape verbatim, since
    that is the exact form the design's own prose gives as the rule."""
    name = (package or rigcore_package()).name
    if "." in dotted:
        leaf = dotted.rsplit(".", 1)[1]
        return "import %s.%s as _%s\n" % (name, dotted, leaf)
    return "from %s import %s as _%s\n" % (name, dotted, dotted)


LEGACY_IMPORT_LINE = "from rigcore import _legacy\n"


# --------------------------------------------------------------------------------------------------
# Planning a move: classify every free name, run every refusal check, before anything is written
# --------------------------------------------------------------------------------------------------

class MovePlan:
    def __init__(self):
        self.dest_path = None
        self.dest_dotted = None
        self.names = []          # requested order, functions/classes/constants together
        self.nodes = {}          # name -> ast node (from the source tree)
        self.rewrites = {}       # name -> [(lineno0based, col_start, col_end, new_text), ...]
        self.needs_legacy = False
        self.needs_modules = set()   # dotted paths of other rigcore modules this batch now imports
        self.unresolved = {}     # name -> sorted list of free names left bare (report only)
        self.legacy_module = "_legacy"   # "_legacy" (bridge.py) or "_legacy_panel" (review-server)
        self.package = None              # the Package this move goes into (rigcore unless asked)


def _parse_requested_names(raw_list, what):
    names = []
    for entry in raw_list:
        entry = entry.strip()
        if not entry:
            continue
        if ":" in entry or "=" in entry:
            raise MoveError(
                "--%s %r looks like a rename (old:new) - a move changes no name (design 4.1); "
                "split the rename into its own commit, after the move" % (what, entry))
        names.append(entry)
    return names


def plan_move(name_args, constant_args, dest_path, source_path=None, moves_path=None, package=None):
    package = package or rigcore_package()
    source_path = source_path if source_path is not None else BRIDGE_PATH
    moves_path = moves_path if moves_path is not None else package.moves_path
    names = _parse_requested_names(name_args, "names")
    constants = _parse_requested_names(constant_args, "constants")
    dupes = set(names) & set(constants)
    if dupes:
        raise MoveError("named in both --names and --constants: %s" % ", ".join(sorted(dupes)))
    batch = names + constants
    if not batch:
        raise MoveError("nothing to move: pass --names and/or --constants")
    if len(batch) != len(set(batch)):
        raise MoveError("duplicate name in the request")

    source_text = read_text(source_path)
    lines = source_text.splitlines(keepends=True)
    tree = ast.parse(source_text, filename=source_path)
    module_table = symtable.symtable(source_text, source_path, "exec")
    top = top_level_defs(tree)
    multi_consts = multi_target_consts(tree)
    moves = load_moves(moves_path)

    dest_dotted = module_dotted_path(dest_path, package)
    dest_alias = module_alias(dest_dotted)
    legacy_mod = legacy_module_for(source_path, package)

    # --- not-already-moved, then existence + kind ---------------------------------------------
    # Checked in this order deliberately: a name already in moves.json has *correctly* already been
    # cut out of bridge.py by an earlier commit, so it would fail an existence check below for a
    # completely different (and much more confusing) reason if that ran first.
    for n in batch:
        if n in moves:
            raise MoveError(
                "%r already moved to %s.%s - the move tool does not move a name a second time"
                % (n, package.name, moves[n]))
    for n in names:
        if n not in top:
            raise MoveError("%r: no top-level def/class named this in %s" % (n, source_path))
        if node_kind(top[n]) not in ("def", "class"):
            raise MoveError("%r was passed with --names but is a constant - use --constants" % n)
    for n in constants:
        if n not in top:
            raise MoveError("%r: no top-level constant named this in %s" % (n, source_path))
        if node_kind(top[n]) != "const":
            raise MoveError("%r was passed with --constants but is a def/class - use --names" % n)

    batch_set = set(batch)
    nodes = {n: top[n] for n in batch}

    # --- global-rebind consistency: every writer of a moved name must be in this same batch ------
    # `all_writers`: global name -> set of top-level def/class names that rebind it with `global`.
    all_writers = {}
    for def_name, def_node in top.items():
        if node_kind(def_node) not in ("def", "class"):
            continue
        _free, written = free_globals_of_def(module_table, def_node)
        for w in written:
            all_writers.setdefault(w, set()).add(def_name)
    # Every global name this batch's own defs write, plus every constant the batch moves directly,
    # must have *all* its writers inside the batch - never just the ones this invocation happens to
    # name.
    globals_this_batch_writes = set()
    for n in batch:
        if node_kind(nodes[n]) in ("def", "class"):
            _free, written = free_globals_of_def(module_table, nodes[n])
            globals_this_batch_writes |= written
        else:
            globals_this_batch_writes.add(n)
    for w in sorted(globals_this_batch_writes):
        stray = all_writers.get(w, set()) - batch_set
        if stray:
            raise MoveError(
                "%r is rebound with `global` by %s, which is not moving with it (design 4.1: a "
                "global moves only with every writer)" % (w, ", ".join(sorted(stray))))

    # --- per-node classification + refusals --------------------------------------------------
    plan = MovePlan()
    plan.dest_path = dest_path
    plan.dest_dotted = dest_dotted
    plan.names = batch
    plan.nodes = nodes

    alias_needed = set()  # "_<alias>" tokens this batch's own file header will import
    for n in batch:
        node = nodes[n]
        free, _written = free_globals(module_table, node)
        qualify = {}  # name -> replacement text, for Load-context Name nodes only
        unresolved = []
        for fn in sorted(free):
            if fn in batch_set:
                continue  # lands in the same destination file - stays bare
            if moves.get(fn) == dest_dotted:
                continue  # already in this destination file from an earlier invocation - stays bare
            if fn in moves and fn in top and fn not in IDENTICAL_PAIRS:
                # moved out of the OTHER source, but this source still has its own, independent
                # definition (moves.json is one flat dict shared by both sources)
                qualify[fn] = "%s.%s" % (legacy_mod, fn)
                alias_needed.add(legacy_mod)
                plan.needs_legacy = True
            elif fn in moves:
                target_dotted = moves[fn]
                qualify[fn] = "_%s.%s" % (module_alias(target_dotted), fn)
                alias_needed.add("_%s" % module_alias(target_dotted))
                plan.needs_modules.add(target_dotted)
            elif (fn in top or fn in multi_consts) and fn not in batch_set:
                qualify[fn] = "%s.%s" % (legacy_mod, fn)
                alias_needed.add(legacy_mod)
                plan.needs_legacy = True
            else:
                unresolved.append(fn)  # builtin, stdlib import, or a genuine local - left bare
        if unresolved:
            plan.unresolved[n] = unresolved

        # refusal: a default argument or decorator reading a name that would change owner. These
        # names are evaluated in the *enclosing* scope, at def time, so they never show up in
        # `free` (a function's own body scope, from `free_globals` above) even when they plainly
        # need the same qualification a body reference would - checked against `moves`/`top`
        # directly rather than against `qualify`, which only ever covers body references.
        for dn in sorted(default_and_decorator_names(node)):
            if dn in batch_set:
                continue  # moving into the same destination file - stays bare, stays safe
            if dn in moves and moves[dn] != dest_dotted:
                raise MoveError(
                    "%s: a default argument or decorator reads %r, which lives in %s.%s - "
                    "defaults/decorators are evaluated at def time in the enclosing scope, so the "
                    "design refuses to move this rather than qualify it (design 4.1)"
                    % (n, dn, package.name, moves[dn]))
            if (dn in top or dn in multi_consts) and dn not in moves:
                raise MoveError(
                    "%s: a default argument or decorator reads %r, still in bridge.py - "
                    "defaults/decorators are evaluated at def time in the enclosing scope, so the "
                    "design refuses to move this rather than qualify it as _legacy.%s (design 4.1)"
                    % (n, dn, dn))

        # refusal: a local name (parameter or local variable) collides with a module alias
        locals_here = immediate_local_names(module_table, node)
        needed_here = set(qualify.values())
        aliases_here = {v.split(".", 1)[0] for v in needed_here} | {"_" + dest_alias}
        collision = locals_here & aliases_here
        if collision:
            raise MoveError(
                "%s: local name(s) %s collide with a module alias this move needs - rename the "
                "local first, in its own commit, before moving this function (design 4.1)"
                % (n, ", ".join(sorted(collision))))
        # refusal: a bare name this function reads from its SOURCE file's own imports (`_admission`: the source's alias of one module) that is
        # also an alias the destination binds for ANOTHER module - the two would share one name and the function would call the wrong module
        # (review-server's `_admission` was `rigcore.admission`, the new `panel/admission.py` bound `_admission` too: a refused dispatch answered ok)
        shadowed = set(unresolved) & aliases_here
        if shadowed:
            raise MoveError(
                "%s: reads %s from %s's own imports, and the destination binds that name for a different module (%s) - name the "
                "destination module so its alias is free, or rename the import in the source first (design 4.1)"
                % (n, ", ".join(sorted(shadowed)), os.path.basename(source_path), plan.dest_dotted))

        # record token-level rewrites: only Load-context Name nodes whose id is in `qualify`.
        # `ast`'s col_offset/end_col_offset are *byte* offsets into the line's UTF-8 encoding, not
        # character offsets - identical to character offsets for pure-ASCII source, silently wrong
        # on any line with non-ASCII text before the token (bridge.py's Cyrillic strings, all over
        # it) - `_byte_col_to_char_col` converts before this is ever used to slice a `str` line.
        rewrites = []
        for sub in ast.walk(node):
            if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load) and sub.id in qualify:
                line_text = lines[sub.lineno - 1]
                cs = _byte_col_to_char_col(line_text, sub.col_offset)
                ce = _byte_col_to_char_col(line_text, sub.end_col_offset)
                rewrites.append((sub.lineno - 1, cs, ce, qualify[sub.id]))
        plan.rewrites[n] = rewrites

    plan.source_lines = lines
    plan.source_tree = tree
    plan.moves = moves
    plan.source_path = source_path
    plan.moves_path = moves_path
    plan.legacy_module = legacy_mod
    plan.package = package
    return plan


# --------------------------------------------------------------------------------------------------
# Applying a planned move: write the destination file, trim bridge.py, update moves.json
# --------------------------------------------------------------------------------------------------

def _apply_rewrites(lines, all_rewrites):
    """`all_rewrites`: list of (lineno0based, col_start, col_end, new_text). Applied on a *copy* of
    `lines`, grouped and ordered right-to-left per line, so earlier column offsets on the same line
    stay valid after a later (rightward) replacement runs first."""
    out = list(lines)
    by_line = {}
    for lineno0, cs, ce, text in all_rewrites:
        by_line.setdefault(lineno0, []).append((cs, ce, text))
    for lineno0, repls in by_line.items():
        line = out[lineno0]
        for cs, ce, text in sorted(repls, key=lambda r: r[0], reverse=True):
            line = line[:cs] + text + line[ce:]
        out[lineno0] = line
    return out


def _existing_all_names(dest_text):
    import re as _re
    m = _re.search(r'^__all__\s*=\s*\[([^\]]*)\]\s*$', dest_text, _re.MULTILINE)
    if not m:
        return []
    names = _re.findall(r'["\']([^"\']+)["\']', m.group(1))
    return names


def _strip_existing_all(dest_text):
    import re as _re
    return _re.sub(r'^__all__\s*=\s*\[[^\]]*\]\s*\n?', "", dest_text, flags=_re.MULTILINE)


def _insert_after_imports(dest_text, new_import_lines):
    """Insert `new_import_lines` (already-formatted, deduped against what's there) right after the
    last existing top-level import statement, or right after the module docstring if there is
    none, or at the very top of a brand-new file."""
    if not new_import_lines:
        return dest_text
    dest_lines = dest_text.splitlines(keepends=True)
    if not dest_lines:
        return "".join(new_import_lines)
    tree = ast.parse(dest_text) if dest_text.strip() else None
    insert_at = 0
    after_docstring_only = False
    if tree is not None and tree.body:
        idx = 0
        if isinstance(tree.body[0], ast.Expr) and isinstance(getattr(tree.body[0], "value", None), ast.Constant):
            insert_at = tree.body[0].end_lineno
            idx = 1
            after_docstring_only = True
        for node in tree.body[idx:]:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                insert_at = node.end_lineno
                after_docstring_only = False
            else:
                break
    existing = set(dest_lines)
    to_add = [ln for ln in new_import_lines if ln not in existing]
    if not to_add:
        return dest_text
    if after_docstring_only:
        to_add = ["\n"] + to_add             # a blank line between the docstring and the imports
    return "".join(dest_lines[:insert_at]) + "".join(to_add) + "".join(dest_lines[insert_at:])


def _new_file_header(dest_dotted, dest_path, package=None):
    package = package or rigcore_package()
    return (
        '"""`%s.%s` - built by `rig/rigcore-move` (design section 4.1,\n'
        "docs/research/2026-09-29-rig-core-module-design.md). Extend this docstring by hand with what\n"
        'the module actually is; the tool only ever appends code below it."""\n' % (package.name, dest_dotted)
    )


def apply_move(plan, write=True):
    """Writes the destination file, the trimmed bridge.py and moves.json. Returns a summary dict.
    `write=False` is used by tests that only want the computed text, never touching disk."""
    dest_path = plan.dest_path
    dest_dotted = plan.dest_dotted
    package = plan.package or rigcore_package()

    # 1. destination file: header (new file) or existing content, imports, then appended defs
    if os.path.isfile(dest_path):
        dest_text = read_text(dest_path)
    else:
        dest_text = _new_file_header(dest_dotted, dest_path, package)

    legacy_import_line = "from %s import %s\n" % (package.name, plan.legacy_module)
    new_imports = []
    if plan.needs_legacy and legacy_import_line not in dest_text:
        new_imports.append(legacy_import_line)
    for mod in sorted(plan.needs_modules):
        line = import_line_for(mod, package)
        if line not in dest_text:
            new_imports.append(line)
    dest_text = _insert_after_imports(dest_text, new_imports)

    prior_all = _existing_all_names(dest_text)
    dest_text = _strip_existing_all(dest_text)
    if dest_text.strip():
        dest_text = dest_text.rstrip("\n") + "\n\n\n"

    rewritten_lines = _apply_rewrites(plan.source_lines, [r for rs in plan.rewrites.values() for r in rs])
    # Appended in *original source order*, never the order --names/--constants happened to list them
    # in: a same-batch constant can legitimately read an earlier same-batch constant at module level
    # (bridge.py's own REVIEW_DIR reads STATE_PATH this way) - that only keeps working if the two
    # land in the same relative order they had in bridge.py, where it already had to hold.
    append_order = sorted(plan.names, key=lambda n: node_span(plan.source_lines, plan.nodes[n])[0])
    pieces = []
    for n in append_order:
        node = plan.nodes[n]
        start, end = node_span(plan.source_lines, node)
        text = "".join(rewritten_lines[start - 1:end])
        if not text.endswith("\n"):
            text += "\n"
        pieces.append(text)
    # Two blank lines around every def and class, one between two constants: the layout a hand-written module has (a
    # moved def used to be glued to the next one, so a reader could not see where a function ended).
    heavy = [node_kind(plan.nodes[n]) in ("def", "class") for n in append_order]
    body = pieces[0].rstrip("\n") if pieces else ""
    for index in range(1, len(pieces)):
        body += ("\n\n\n" if heavy[index - 1] or heavy[index] else "\n\n") + pieces[index].rstrip("\n")
    dest_text += body + "\n"

    all_names = sorted(set(prior_all) | set(plan.names))
    last_heavy = bool(heavy) and heavy[-1]
    dest_text = dest_text.rstrip("\n") + ("\n\n\n" if last_heavy else "\n\n") + "__all__ = [%s]\n" % ", ".join(repr(n) for n in all_names)

    # 2. bridge.py: remove every moved span, add/extend the re-export block
    remove = set()
    for n in plan.names:
        start, end = node_span(plan.source_lines, plan.nodes[n])
        remove.update(range(start, end + 1))
    # The blank lines a removed span leaves behind collapse to the two a def is separated by: three or more in a row would
    # pile up over a long series of moves. Only blank lines that directly follow a removed span are touched.
    kept = []
    after_removal = False
    for i, ln in enumerate(rewritten_lines, start=1):
        if i in remove:
            after_removal = True
            continue
        if not ln.strip():
            if after_removal:
                trailing = 0
                for earlier in reversed(kept):
                    if earlier.strip():
                        break
                    trailing += 1
                if trailing >= 2:
                    continue
        else:
            after_removal = False
        kept.append(ln)
    bridge_text = _ensure_reexport_line(kept, dest_dotted, anchor=shim_anchor_for(plan.source_path), package=package)

    # 3. moves.json
    moves = dict(plan.moves)
    for n in plan.names:
        moves[n] = dest_dotted

    # 4. requalify `_legacy.<name>` -> the new owner, everywhere else under rigcore/
    other_updates = _requalify_legacy_everywhere(
        plan.names, dest_dotted, exclude={dest_path}, legacy_module=plan.legacy_module, package=package)

    if write:
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)
        _ensure_package_inits(dest_path, package)
        with open(dest_path, "w", encoding="utf-8") as fh:
            fh.write(dest_text)
        with open(plan.source_path, "w", encoding="utf-8") as fh:
            fh.write(bridge_text)
        save_moves(moves, plan.moves_path)
        for path, text in other_updates.items():
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)

    return {
        "dest_path": dest_path,
        "dest_text": dest_text,
        "bridge_text": bridge_text,
        "moves": moves,
        "other_updates": sorted(other_updates),
        "unresolved": plan.unresolved,
    }


def _ensure_package_inits(dest_path, package=None):
    """A brand-new package directory under rigcore/ (e.g. rigcore/gate/) needs its own __init__.py -
    empty is fine, Python only needs the file to exist."""
    package = package or rigcore_package()
    d = os.path.dirname(dest_path)
    while os.path.abspath(d) != package.root and os.path.abspath(d).startswith(package.root):
        init_path = os.path.join(d, "__init__.py")
        if not os.path.isfile(init_path):
            os.makedirs(d, exist_ok=True)
            with open(init_path, "w", encoding="utf-8") as fh:
                fh.write('"""`%s.%s` - a sub-package, no code of its own."""\n'
                         % (package.name, module_dotted_path(init_path, package)))
        d = os.path.dirname(d)


def _ensure_reexport_line(bridge_lines, dest_dotted, anchor=BRIDGE_SHIM_ANCHOR, package=None):
    package = package or rigcore_package()
    text = "".join(bridge_lines)
    new_line = "from %s.%s import *  # noqa: F401,F403\n" % (package.name, dest_dotted)
    if package.begin in text:
        if new_line in text:
            return text
        return text.replace(package.begin + "\n", package.begin + "\n" + new_line, 1)
    if anchor not in text:
        raise MoveError(
            "this source's own step-00 shim anchor line is missing - has it changed shape since "
            "step 00 (or, for review-server, since rig-core-2026-09-29-the-move-tool-refuses-any-"
            "source-file-but-bridge-py)? (%r)" % anchor.strip())
    block = "\n" + package.begin + "\n" + new_line + package.end + "\n"
    return text.replace(anchor, anchor + block, 1)


def _iter_rigcore_files(exclude=(), package=None):
    package = package or rigcore_package()
    exclude = {os.path.abspath(p) for p in exclude}
    for dirpath, _dirnames, filenames in os.walk(package.root):
        for fn in sorted(filenames):
            if not fn.endswith(".py") or fn in LEGACY_SHIM_FILES:
                continue                   # the shims are the binding itself: never requalified, never a second definition
            full = os.path.join(dirpath, fn)
            if os.path.abspath(full) in exclude:
                continue
            yield full


def _requalify_legacy_everywhere(moved_names, dest_dotted, exclude=(), legacy_module="_legacy", package=None):
    """After this batch moves, any *other* rigcore file that still reads one of these names as
    `<legacy_module>.<name>` must be rewritten to the real new owner - `_<alias>.<name>`, or bare if
    that other file *is* the destination itself (never true here, since it is excluded, but a later
    invocation appending more names to the same file re-enters this function with a fresh batch and
    the same exclude, so a same-file self-reference is simply never produced in the first place).
    `legacy_module` is whichever of `_legacy`/`_legacy_panel` this batch's own source used - a name
    moved out of review-server was never reachable as bare `_legacy.<name>` in the first place, so
    there is nothing to requalify under that alias for it."""
    dest_alias = module_alias(dest_dotted)
    updates = {}
    for path in _iter_rigcore_files(exclude=exclude, package=package):
        text = read_text(path)
        original = text
        needed_import = False
        for name in moved_names:
            token = "%s.%s" % (legacy_module, name)
            if token in text:
                text = text.replace(token, "_%s.%s" % (dest_alias, name))
                needed_import = True
        if text != original:
            if needed_import:
                line = import_line_for(dest_dotted, package)
                if line not in text:
                    text = _insert_after_imports(text, [line])
            updates[path] = text
    return updates


# --------------------------------------------------------------------------------------------------
# rig/rigcore-move-check: prove a move changed no behaviour (design 4.1's second tool)
# --------------------------------------------------------------------------------------------------

class _Unqualify(ast.NodeTransformer):
    """Turns `_<alias>.NAME` back into bare `NAME` for every alias this move-check run actually
    knows about (`_legacy`, plus `_<module_alias>` for every module `moves.json` names) - never for
    an arbitrary leading-underscore name, so bridge.py's own private globals (`_BUDGET_LAST`,
    `_CACHE`, `_TG_LOCK`, ...) are never mistaken for a move-tool alias."""

    def __init__(self, aliases):
        self.aliases = aliases

    def visit_Attribute(self, node):
        self.generic_visit(node)
        if (isinstance(node.value, ast.Name) and node.value.id in self.aliases
                and isinstance(node.ctx, ast.Load)):
            return ast.copy_location(ast.Name(id=node.attr, ctx=node.ctx), node)
        return node


def _git_show(ref, rel_path, repo_root):
    # encoding="utf-8" explicitly: `text=True` alone decodes with the platform's locale encoding
    # (cp1251/cp1252 on a Windows box), which mis-decodes bridge.py's Cyrillic text - measured live
    # running this on Windows, not a theoretical concern.
    result = subprocess.run(
        ["git", "show", "%s:%s" % (ref, rel_path)],
        cwd=repo_root, capture_output=True, text=True, encoding="utf-8")
    if result.returncode != 0:
        raise MoveError("git show %s:%s failed: %s" % (ref, rel_path, result.stderr.strip()))
    return result.stdout


def _dump_normalized(node, aliases):
    clone = copy.deepcopy(node)
    clone = _Unqualify(aliases).visit(clone)
    return ast.dump(clone, annotate_fields=True, include_attributes=False)


def check_move(base_ref, repo_root=None, extra_source_paths=(), package=None, primary_source=None):
    """Every top-level def/class/constant of `base_ref`'s bridge.py, and separately (one at a time)
    of `base_ref`'s copy of each path in `extra_source_paths` (e.g. review-server, once something has
    moved out of it), must exist exactly once across {that same source's current file, every file
    under `rigcore/`}, AST-equal once `_<alias>.name` is normalised back to `name`. Also refuses any
    top-level def/class/constant in a source's current file that its own base did not have - a move
    adds only imports, `__all__`, re-export lines and the `_legacy`/`_legacy_panel` binding.

    Each source is checked against `rigcore/` **independently** - never against another source's own
    names - because bridge.py and review-server legitimately share several same-named, independent
    duplicates by design (design section 1.2's own list: `render_outcome_section`, `latinize`,
    `cached`, `tag_fit`, `known_projects`, `branch_state`, ...). Folding every source into one flat
    namespace would flag every one of those as "defined twice", for sources this run never touched.

    Returns a list of problem strings; empty means the step passes."""
    repo_root = repo_root if repo_root is not None else REPO_ROOT
    package = package or rigcore_package()
    primary_source = primary_source if primary_source is not None else BRIDGE_PATH
    problems = []
    moves = load_moves(package.moves_path)
    alias_set = set(LEGACY_ALIASES)
    for dotted in set(moves.values()):
        alias_set.add("_" + module_alias(dotted))

    def _collect_base(rel_path):
        text = _git_show(base_ref, rel_path, repo_root)
        try:
            tree = ast.parse(text, filename="%s:%s" % (base_ref, rel_path))
        except SyntaxError as exc:
            problems.append("%s at %s: does not parse (%s)" % (rel_path, base_ref, exc))
            return {}
        return top_level_defs(tree)

    # Scanned once, shared by every source's own check below - a name a step actually moved shows up
    # here regardless of which source it moved out of.
    rigcore_locations = {}  # name -> [(label, node), ...]
    for path in _iter_rigcore_files(package=package):
        if package.name == "rigcore" and os.path.relpath(path, package.root).replace(os.sep, "/").startswith("audit/"):
            continue                       # room-outcome-audit's own namespace (`common.forward`, never `moves.json`): same-named PANEL, GOAL_DIR, tell are its own
        text = read_text(path)
        try:
            tree = ast.parse(text, filename=path)
        except SyntaxError as exc:
            problems.append("%s: does not parse (%s)" % (path, exc))
            continue
        rel = os.path.relpath(path, repo_root).replace(os.sep, "/")
        for name, node in top_level_defs(tree).items():
            rigcore_locations.setdefault(name, []).append((rel, node))

    def _check_one_source(source_path, source_label):
        """A name still defined in this source's own current file is checked *only* against its own
        base copy - it never moved, so an unrelated same-named rigcore entry (the other source's own
        duplicate, already moved) is none of this name's business, and `test_every_name_defined_once_
        across_bridge_and_rigcore` already guards the real "left in both places" bug separately. Only
        a name genuinely absent from the current file is looked up in rigcore/, where it must be
        exactly one place."""
        rel = os.path.relpath(source_path, repo_root).replace(os.sep, "/")
        base_top = _collect_base(rel)
        current_text = read_text(source_path)
        current_tree = ast.parse(current_text, filename=source_path)
        current_top = top_level_defs(current_tree)

        for name, base_node in base_top.items():
            if name in current_top:
                cur_node = current_top[name]
                base_dump = _dump_normalized(base_node, alias_set)
                cur_dump = _dump_normalized(cur_node, alias_set)
                if base_dump != cur_dump:
                    problems.append(
                        "%r: changed in %s itself (still defined there) - a move changes no "
                        "behaviour" % (name, source_label))
                continue
            found = rigcore_locations.get(name, [])
            if not found:
                problems.append(
                    "%r: defined in %s at %s but not found anywhere in the current tree "
                    "(moved without a trace, or renamed)" % (name, source_label, base_ref))
                continue
            if len(found) > 1:
                problems.append(
                    "%r: defined %d times in rigcore (%s) - must be exactly once"
                    % (name, len(found), ", ".join(l for l, _ in found)))
                continue
            label, cur_node = found[0]
            base_dump = _dump_normalized(base_node, alias_set)
            cur_dump = _dump_normalized(cur_node, alias_set)
            if base_dump != cur_dump:
                problems.append(
                    "%r: changed by the move (now in %s) - a move changes no behaviour" % (name, label))

        new_names = sorted(set(current_top) - set(base_top))
        for n in new_names:
            kind = node_kind(current_top[n])
            problems.append(
                "%s: new top-level %s %r not present at %s - a move may only add imports, "
                "__all__, re-export lines and the _legacy/_legacy_panel binding"
                % (source_label, kind, n, base_ref))

    _check_one_source(primary_source, os.path.relpath(primary_source, repo_root).replace(os.sep, "/") if package.name != "rigcore"
                      else "bridge.py")
    for p in extra_source_paths:
        _check_one_source(p, os.path.relpath(p, repo_root).replace(os.sep, "/"))

    return problems
