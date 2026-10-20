"""What the golden cases do not reach, per future module (design 4.2: "a module's unreached branches get a unit test before its move step").

`report(hits, source)`: `hits` is the union of the lines every golden case executed (tests/golden/run_plan.py --cover), `source` the
planner text. The executable lines are those the compiler gives a line number to (every code object's `co_lines`); a line no case executed
is unreached. They are grouped by the module that will own them (tests/golden/modules.py) and, inside a module, by top-level name with the
line as an offset from the name's first line - so the list stays valid while the file above a name grows or shrinks, and a step that moves
a name carries its entry to the module it moved to.

Regenerate with `MODEL_PLAN_COVERAGE_UPDATE=1 pytest tests/test_model_plan_golden.py -k unreached` and commit tests/golden/unreached.json.
"""
import ast
import types

import modules


def executable_lines(source):
    lines = set()
    stack = [compile(source, "model-plan", "exec")]
    while stack:
        code = stack.pop()
        for _start, _end, line in code.co_lines():
            if line:
                lines.add(line)
        stack += [c for c in code.co_consts if isinstance(c, types.CodeType)]
    return lines


def _docstring_lines(tree):
    """Lines of docstrings and bare string statements: the compiler gives them no code, but a def's docstring line is listed on 3.12."""
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.Module)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                out.update(range(first.lineno, first.end_lineno + 1))
    return out


def report(hits, source):
    tree = ast.parse(source)
    owner, missing = modules.assign(source)
    skip = _docstring_lines(tree)
    executable = {n for n in executable_lines(source) if n not in skip}
    unreached = sorted(executable - set(hits))
    starts = {}
    for node in tree.body:
        for number in range(node.lineno, node.end_lineno + 1):
            starts[number] = node
    out = {"modules": {}, "unassigned": missing, "executable": len(executable), "unreached": len(unreached)}
    for number in unreached:
        module = owner.get(number, "settings")
        node = starts.get(number)
        name = getattr(node, "name", None)
        if name is None:
            names = modules._names_of(node) if node is not None else []
            name = names[0] if names else "<module level>"
        base = node.lineno if node is not None else 1
        entry = out["modules"].setdefault(module, {"executable": 0, "unreached": 0, "names": {}})
        entry["unreached"] += 1
        entry["names"].setdefault(name, []).append(number - base)
    for number in executable:
        module = owner.get(number, "settings")
        out["modules"].setdefault(module, {"executable": 0, "unreached": 0, "names": {}})["executable"] += 1
    out["modules"] = {module: out["modules"][module] for module in sorted(out["modules"])}
    for entry in out["modules"].values():
        entry["names"] = {name: ranges(offsets) for name, offsets in sorted(entry["names"].items())}
    return out


def ranges(offsets):
    """[1, 2, 3, 7] -> ["1-3", "7"]"""
    out, run = [], []
    for number in sorted(offsets):
        if run and number == run[-1] + 1:
            run.append(number)
            continue
        if run:
            out.append("%d-%d" % (run[0], run[-1]) if len(run) > 1 else str(run[0]))
        run = [number]
    if run:
        out.append("%d-%d" % (run[0], run[-1]) if len(run) > 1 else str(run[0]))
    return out
