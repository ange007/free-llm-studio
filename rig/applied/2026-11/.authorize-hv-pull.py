"""Register the hypervisor's outbound pull key on the git-mirror host, restricted to one read verb.

Per docs/TASKS/proposed/rig-host-33, section 5.2. The forced command follows the precedent already in
this file for the `sk-run` key: the key may run exactly one program and nothing else, with every
forwarding and pty off. `git-upload-archive` rather than `git-upload-pack` - the latter would also
permit a plain clone/fetch of the whole history, which buys nothing for a tool that only ever asks for
named files.

Idempotent: matched by the key's base64 body, not by comment or line number, so a re-run adds nothing.
The file is backed up once beside itself before any write.
"""
import io
import os
import shutil

PATH = "/root/.ssh/authorized_keys"
BAK = PATH + ".bak-hv-pull"
BODY = "AAAAC3NzaC1lZDI1NTE5AAAAIIuHZ7lkfCp25yuB2vXrvSzn2KE4l9F34M0T3SFEot+P"
LINE = ('command="git-upload-archive /srv/git/free-rig.git",no-agent-forwarding,'
        'no-port-forwarding,no-pty,no-user-rc,no-X11-forwarding '
        'ssh-ed25519 %s serv1-free-rig-pull' % BODY)

if os.path.islink(PATH):
    raise SystemExit("refusing: %s is a symlink" % PATH)

text = io.open(PATH, encoding="utf-8").read()
if BODY in text:
    print("already authorised - nothing to do")
    raise SystemExit(0)

if not os.path.exists(BAK):
    shutil.copyfile(PATH, BAK)

mode = os.stat(PATH).st_mode
tmp = PATH + ".tmp-hv-pull"
with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(text if text.endswith("\n") else text + "\n")
    fh.write(LINE + "\n")
os.chmod(tmp, mode)
os.replace(tmp, PATH)
print("authorised serv1-free-rig-pull, restricted to git-upload-archive")
print("lines now:", len(io.open(PATH, encoding="utf-8").read().strip().splitlines()))
