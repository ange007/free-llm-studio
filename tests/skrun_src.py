"""sk-run's source for the tests that read it: the script and the helper files it sources.

sk-run (the ssh key's forced command) keeps the argument parsing, the refusals and the dispatch; the code that does
the work sits in `sk-run-<part>.sh` beside it (installed as /usr/local/lib/sk-run-<part>.sh). A test that cuts a
function out of the text asks for the part that holds it: `lib("tools")`, `lib("deps")`, ... or `text()` for all.
"""
import glob
import os

APP_HOST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "devtools-stacks", "app-host-scripts")
SK_RUN = os.path.join(APP_HOST, "sk-run")


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def script():
    """sk-run itself."""
    return _read(SK_RUN)


def lib(part):
    """One helper file: lib("tools") is sk-run-tools.sh."""
    return _read(os.path.join(APP_HOST, "sk-run-%s.sh" % part))


def parts():
    return sorted(os.path.basename(p)[len("sk-run-"):-len(".sh")] for p in glob.glob(os.path.join(APP_HOST, "sk-run-*.sh")))


def text():
    """The script followed by every helper file (in name order): for a test that only asks `x in text`."""
    return script() + "".join("\n" + lib(p) for p in parts())
