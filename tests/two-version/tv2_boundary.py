"""The s4 two-version gate's host boundary stub: the one place a sealed run is cut off from this host's
own files, libraries and commands.

A reader or writer of this gate really runs the code that shipped at its commit, and that code reaches
past the fixture: `model-usage-json` shells out to `su - postgres` for the spend log and runs
`/usr/local/bin/model-cooldowns`; several tools read `/etc/litellm/{providers,config}.yaml`,
`/etc/litellm/.env` and the registry at module level; `model-watch` puts `/usr/local/lib/free-llm` on
`sys.path` before its first import. On a live host those are the host's own database, its own installed
libraries and its own secrets, and a gate that reached them would prove nothing about the two revisions -
it would compare one live host against itself. So each one is a stub, installed before the revision's
module body runs: the spend log answers with fixture rows in the shape each statement's own columns
describe, the cooldown list with a fixture document, the host's config files with the fixture copies the
actor laid down beside them, and the host's library path is not put on `sys.path` at all.

This file is stub, not behaviour: the version checks, the field names, the snapshot's shape, the ordering
rules and every assertion of the gate are the revision's own code, running unchanged. A stub that stands
in for a behaviour under test would make the gate vacuous; that is why it is this small, and why the rows
it answers with are named here rather than invented inside a reader.
"""
import contextlib
import io
import json
import os
import subprocess
import sys

# The host trees a sealed run may neither read nor write. Every path under one of them is relocated into
# the run's fixture directory, where the actor lays the fixture copies down (`<fixture>/host/<rest>`): a
# tool that reads the gateway's policy reads the policy the writer of this case wrote, and a tool that
# would write there writes into the fixture instead of onto the host.
HOST_PREFIXES = ("/etc/litellm/", "/var/lib/free-llm/", "/var/lib/free-llm-studio/", "/var/lib/model-health/")

# The host library paths a sealed run may not put on `sys.path`: a revision under test resolves its own
# imports from its extracted tree, and the host's installed copy of the same module is a different version.
HOST_SYS_PATHS = ("/usr/local/lib/free-llm", "/etc/litellm")

# The commands a sealed run may still run, beside the two stubs below. A surface's own code shells out to
# `su`/psql and to `model-cooldowns`; a script the run laid down in its own fixture directory is the run's
# own. Anything else is refused, because a command that reached the host would be a boundary this file
# does not know.
ALLOWED_COMMANDS = ("git",)

# The spend log, as the fixtures the gate answers with. Each statement the readers send is answered with
# the row set its own columns describe - a fixture row a reader's parser drops is the same as no row at
# all, so the shapes are the ones the statements select. The addresses are documentation addresses
# (RFC 5737) and the numbers are invented; nothing here is a reading of a live database.
SPEND_ROWS = (
    ('"error_information"', "code|ContextWindowExceeded|maximum context length exceeded|2|900"),
    ('"AS healthcheck"', "40|30|5|1|4"),                                   # total, room, bridge, healthcheck, other
    ('"last-chance%"', "room-abc12345|https://203.0.113.10/v1|prov-a|openrouter/code-x|code-x|last-chance|success|primary|4|1500|0.10000"),
    ('"lead-fb%"', "lead-review|https://203.0.113.10/v1|prov-a|openrouter/code-x|code-x|lead|success|3|1200|0.06000"),
    ('avg(EXTRACT(EPOCH', "code|openrouter/code-x|12|1|1.2|5000|1500|0.25000"),
    ("date_trunc('hour'", "2026-11-30 09:00|12|1|5000"),
    ('"startTime" >= ', "https://203.0.113.10/v1|prov-a|openrouter/code-x|code-x|code|success|12|1|5000"),
)

# The router's own cooldown list, as `model-cooldowns --json` prints it: one deployment held out, no lane
# entirely out, so a reader sees a real list rather than an empty one.
COOLDOWNS = {"known": True, "why": "", "checked": 0, "deployments": [
    {"model": "openrouter/code-x", "provider": "prov-a", "until": 4102444800,
     "why": "the fixture cooldown", "kind": "provider_rate_limit"}],
    "lanes_out": {}, "chains_out": {}, "holds": [], "clamped_recent": []}

_STATE = {"depth": 0, "fixture": "", "patched": None}


def _fixture():
    """The run's fixture directory: the caller's, else the environment of a sealed child process."""
    return _STATE["fixture"] or os.environ.get("TV2_FIXTURE", "")


def _redirect(path):
    """A host path, relocated under the fixture; anything else unchanged."""
    if not isinstance(path, str):
        return path
    for prefix in HOST_PREFIXES:
        if path.startswith(prefix):
            return os.path.join(_fixture(), "host", path[len(prefix):])
    return path


def _sql_of(argv):
    """The SQL of a `su - postgres -c 'psql ... -c "SELECT ..."'` command line, or ""."""
    text = " ".join(str(item) for item in argv)
    marker = '-c "'
    where = text.find(marker)
    if where < 0:
        return ""
    tail = text[where + len(marker):]
    return tail[:tail.rfind('"')] if '"' in tail else tail


def _spend_rows(sql):
    text = " ".join(str(sql or "").split()).replace('\\"', '"')
    for marker, row in SPEND_ROWS:
        if marker in text:
            return row + "\n"
    return ""


# ------------------------------------------------------------------ the patches
class _SealedPath(list):
    """`sys.path` with the host's library directories refused: a revision under test resolves its own
    imports from its extracted tree, and the host's installed copy of the same module is a different
    version. A real `list` refuses an attribute assignment, so the path itself is this object - every
    other operation on it (slicing, iteration, `in`) stays the list's own."""

    def insert(self, index, path):
        if str(path) in HOST_SYS_PATHS:
            return None                     # the host's installed library is not a source for this revision
        return list.insert(self, index, path)

    def append(self, path):
        if str(path) in HOST_SYS_PATHS:
            return None
        return list.append(self, path)


_real_open = io.open
_real_run = subprocess.run
_real_call = subprocess.call
_real_output = subprocess.check_output
_real_sys_path = sys.path


def _open(file, mode="r", *args, **kwargs):
    return _real_open(_redirect(file), mode, *args, **kwargs)


def _run(argv, *args, **kwargs):
    argv = [str(item) for item in (argv or [])]
    head = argv[0] if argv else ""
    if head == "su":
        sql = _sql_of(argv)
        return subprocess.CompletedProcess(argv, 0, _spend_rows(sql), "")
    if os.path.basename(head) == "model-cooldowns":
        return subprocess.CompletedProcess(argv, 0, json.dumps(COOLDOWNS, ensure_ascii=False, indent=1), "")
    if os.path.basename(head) in ALLOWED_COMMANDS:
        return _real_run(argv, *args, **kwargs)
    if _inside_fixture(head):
        return _real_run(argv, *args, **kwargs)      # a script this run laid down for itself (its notify stub)
    raise RuntimeError("a sealed run refuses to execute %r: every command a surface's own code shells out "
                       "to is stubbed here" % head)


def _inside_fixture(path):
    """A path inside the run's fixture directory: the run's own script, not the host's."""
    fixture = _fixture()
    if not fixture:
        return False
    return os.path.abspath(path).startswith(os.path.abspath(fixture) + os.sep)


def _call(argv, *args, **kwargs):
    return _run(argv, *args, **kwargs).returncode


def _output(argv, *args, **kwargs):
    return _run(argv, *args, **kwargs).stdout


def _sys_insert(index, path):
    if str(path) in HOST_SYS_PATHS:
        return None                     # the host's installed library is not a source for this revision
    return list.insert(_real_sys_path, index, path)


def _sys_append(path):
    if str(path) in HOST_SYS_PATHS:
        return None
    return list.append(_real_sys_path, path)


def _patch():
    builtins = sys.modules.get("builtins")
    if builtins is not None:
        builtins.open = _open
    io.open = _open
    subprocess.run = _run
    subprocess.call = _call
    subprocess.check_output = _output
    sys.path = _SealedPath(_real_sys_path)


def _unpatch():
    builtins = sys.modules.get("builtins")
    if builtins is not None:
        builtins.open = _real_open
    io.open = _real_open
    subprocess.run = _real_run
    subprocess.call = _real_call
    subprocess.check_output = _real_output
    sys.path = _real_sys_path


def seal(fixture=""):
    """Stub the host's files, libraries and commands from here on. Reference-counted: a nested seal is one
    seal, and the patches come off when the outermost `unseal` runs."""
    if fixture:
        _STATE["fixture"] = fixture
    if _STATE["depth"] == 0:
        _patch()
    _STATE["depth"] += 1


def unseal():
    if _STATE["depth"] == 0:
        return
    _STATE["depth"] -= 1
    if _STATE["depth"] == 0:
        _unpatch()


@contextlib.contextmanager
def sealed(fixture=""):
    """`with sealed(fixture):` - sealed for the duration of a load, unsealed after it."""
    seal(fixture)
    try:
        yield
    finally:
        unseal()


def spawn(argv, **kwargs):
    """A child of a sealed run that is not one of the stubbed boundaries: this run's own child process,
    which installs this seal itself (`sitecustomize`) before its first import. Called on the real
    `subprocess.run`, so the stub does not mistake its own actor's work for a host command."""
    return _real_run(argv, **kwargs)