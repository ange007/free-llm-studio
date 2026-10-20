"""pytest plugin for the CT 109 test venv (installed by rig/pt-install.sh, loaded by rig/pt.py with `-p rig_testmon_compat`).

pytest-testmon 2.2.0 reads a file's extension with `filename.rsplit(".", 1)[1]` and dies with an IndexError (a pytest INTERNALERROR,
exit 3, after a few hundred tests) on the first covered file that has none. This suite has such files: tests/conftest.py and many
tests load `rig/rig-ship`, `rig/rig-autodispatch`, `devtools-stacks/.../review-server` and the like with importlib's SourceFileLoader,
so coverage records them as executed. An extensionless file is tracked as one block (the whole file): any change to it re-selects
every test that executed it. That is coarse and safe. Remove this plugin when testmon handles it.
"""
import os

from testmon.process_code import Module, get_source_sha
from testmon.testmon_core import SourceTree

_original = SourceTree.get_file


def get_file(self, filename):
    try:
        return _original(self, filename)
    except IndexError:
        pass
    code, fsha = get_source_sha(directory=self.rootdir, filename=filename)
    module = None
    if fsha:
        try:
            module = Module(source_code=code, mtime=os.path.getmtime(os.path.join(self.rootdir, filename)), ext="",
                            fs_fsha=fsha, filename=filename, rootdir=self.rootdir)
        except FileNotFoundError:
            module = None
    self.cache[filename] = module
    return module


SourceTree.get_file = get_file
