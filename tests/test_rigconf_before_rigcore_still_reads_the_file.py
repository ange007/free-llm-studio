"""A program that imports `rigconf` BEFORE `rigcore` (review-server did) still reads /etc/rig.conf.

`rigconf` imports `envfile`, which used to import `rigcore.common.filestore`: that loads the `rigcore.common` package, whose
`config` imports `rigconf` while it is half loaded. The error was swallowed, so review-server never read the file (DEFAULT_LANG
came out `en`, autodispatch's `uk`). Now `envfile` takes the `filestore.py` beside it, and when `config` cannot read the file
it says so once on stderr.
"""
import os
import shutil
import subprocess
import sys

import conftest

LIB = os.path.join(conftest.REPO_ROOT, "devtools-stacks")
CORE = os.path.join(LIB, "rig-core")
# %s: with no filestore beside envfile, a host that has one installed elsewhere on the default path (109 does, in
# /usr/local/lib, since the stores install) would still satisfy `import filestore`; None in sys.modules makes that import
# fail the way it does on a host without it. %s: `import rigconf` first, which is the order review-server had.
PROBE = ("import sys; sys.path[:0] = %r\n"
         "%s"
         "%s"
         "from rigcore.common import config\n"
         "print(config.DEFAULT_LANG)\n")


def _run(tmp_path, with_filestore):
    lib = tmp_path / "lib"
    lib.mkdir()
    shutil.copy(os.path.join(LIB, "host-scripts", "rigconf.py"), lib)
    shutil.copy(os.path.join(conftest.GATEWAY_LIB, "envfile.py"), lib)      # a core file since design step 2
    if with_filestore:
        shutil.copy(os.path.join(CORE, "rigcore", "common", "filestore.py"), lib)
    conf = tmp_path / "rig.conf"
    conf.write_text("DEFAULT_LANG=uk\n")
    env = {k: v for k, v in os.environ.items() if k != "DEFAULT_LANG"}
    env["RIG_CONF"] = str(conf)
    probe = PROBE % ([str(lib), CORE], "" if with_filestore else "sys.modules['filestore'] = None\n",
                     "import rigconf\n" if with_filestore else "")
    return subprocess.run([sys.executable, "-c", probe], env=env, cwd=str(tmp_path),
                          capture_output=True, text=True, timeout=60)


def test_config_sees_a_value_only_the_rig_conf_fixture_holds(tmp_path):
    done = _run(tmp_path, with_filestore=True)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "uk"
    assert "not read" not in done.stderr


def test_config_says_once_on_stderr_when_it_cannot_read_the_file(tmp_path):
    done = _run(tmp_path, with_filestore=False)      # no filestore beside envfile: envfile says where it must be, config says once
    assert done.returncode == 0, done.stderr
    assert done.stderr.count("/etc/rig.conf not read") == 1
    assert "envfile needs filestore.py beside it, in $FREE_LLM_LIB or in /usr/local/lib/free-llm" in done.stderr
