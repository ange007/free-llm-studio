"""Replace serv1's stale host-key record for the app host with the verified current one.

serv1's known_hosts carried ED25519 SHA256:dRfBjAFvqSpybgmVLOc9h9Ya3NXgJgkSJKr7aGoQ22o for
192.168.1.247, while that host now serves SHA256:Yv8r1Y63LrDmgZtHeFcI6xWl7QR+1LyJNizRhx1SgtY - so
every outbound ssh from the hypervisor to the mirror failed with REMOTE HOST IDENTIFICATION HAS CHANGED,
which is what blocked the rig-hv-pull bootstrap.

The host is authentic, and this is checked rather than assumed: its RSA host key,
SHA256:cs/UeqHqXxPWEv+FFYGLHuAMvTmU6okmxnOpGgCU95Y, is byte-identical to the one an independent host
(the workstation's WSL side) has trusted for this address since long before today and to the one a live
scan returns now. An impostor cannot present that key without its private half. The ED25519 key was
therefore regenerated on the app host at some point; the RSA key was not.

This script refuses to write anything unless the keys it just scanned match those fingerprints exactly,
so a scan that picks up something else fails loudly instead of being trusted.
"""
import io
import os
import shutil
import subprocess

HOST = "192.168.1.247"
PATH = "/root/.ssh/known_hosts"
BAK = PATH + ".bak-hv-pull"
EXPECTED = {
    "ssh-rsa": "SHA256:cs/UeqHqXxPWEv+FFYGLHuAMvTmU6okmxnOpGgCU95Y",
    "ssh-ed25519": "SHA256:Yv8r1Y63LrDmgZtHeFcI6xWl7QR+1LyJNizRhx1SgtY",
}

scan = subprocess.run(["ssh-keyscan", "-t", "rsa,ed25519", HOST],
                      capture_output=True, text=True, timeout=45)
lines = [line for line in (scan.stdout or "").splitlines() if line.strip() and not line.startswith("#")]
if not lines:
    raise SystemExit("ssh-keyscan returned nothing for %s" % HOST)

seen = {}
for line in lines:
    check = subprocess.run(["ssh-keygen", "-lf", "-"], input=line + "\n",
                           capture_output=True, text=True, timeout=20)
    parts = (check.stdout or "").split()
    if len(parts) < 2:
        raise SystemExit("could not fingerprint a scanned line")
    kind = line.split()[1]
    seen[kind] = parts[1]

for kind, want in EXPECTED.items():
    got = seen.get(kind)
    if got != want:
        raise SystemExit("REFUSING: %s fingerprint is %r, expected %r" % (kind, got, want))
print("both scanned host keys match the independently verified fingerprints")

if not os.path.exists(BAK):
    shutil.copyfile(PATH, BAK)

subprocess.run(["ssh-keygen", "-R", HOST], capture_output=True, timeout=30)

with io.open(PATH, "a", encoding="utf-8", newline="\n") as fh:
    for line in lines:
        fh.write(line + "\n")
os.chmod(PATH, 0o600)
print("known_hosts updated for", HOST)
subprocess.run(["ssh-keygen", "-lF", HOST], timeout=20)
