---
id: rig-canvas-2026-09-23-the-agent-has-passwordless-sudo-in-the-canvas
project: free-llm
source: measurement
severity: major
evidence:
  - "`docker exec agent-canvas sh -c 'id; sudo -n true && echo SUDO-OK'` on LXC 109, 2026-09-23:
    uid=10001(openhands) groups=10001(openhands),27(sudo) / SUDO-OK. The agent's terminal runs as that
    user."
  - "Every guard inside the container - the pre_tool_use hooks, git-guard.py's core.hooksPath, the
    canvas gitconfig, /root/oh-workspace/no-git over /workspace/.git - is a file the same uid can edit,
    and root can edit anything. They stop a model that forgets; they cannot stop one that tries."
  - "The hooks directory and the gitconfig are on the /root/.openhands-canvas bind mount and owned by
    10001, so they are writable without sudo as well (deny-git-writes now refuses edits to them, which
    is again a guard the agent's own uid could remove)."
  - "2026-09-28 measurement (LXC 109, `/root/.openhands-canvas/agent-canvas/bash_events`, 774,605 event
    files spanning 2026-08-05 through today): the literal string `sudo` appears in exactly 3 of them, all
    `BashOutput` events, none an actual sudo invocation - two are a destructive-command detector's own
    regex source (`\\bsudo\\s+rm\\b`) echoed back, one is the output of the same `id; sudo -n true`
    diagnostic this task's own first evidence line used. In the busiest recent slice (last 6 hours,
    28,666 `BashCommand` events across every active room) neither `sudo` nor any package-manager
    invocation (`apt`, `dpkg`, `pip install`, `npm install -g`) appears at all. No room, ever recorded,
    has used sudo for its stated purpose (package installs) or any other purpose - the grant has been
    pure risk with zero measured benefit. `gen-image`, `rg` and every other tool a room needs are
    vendored and bind-mounted precisely so a room never has to install anything (agent-canvas/compose.yaml)."
acceptance: "Either the canvas user has no sudo (and the rooms that relied on it - package installs -
  have another path, measured on one room of each project shape), or the decision to keep it is written
  into SETUP-NEW-RIG.md with what it means for every in-container guard; in both cases the hooks
  directory and gitconfig are not writable by uid 10001."
generated_by: measurement
proposed_on: 2026-09-23
owner_decision: "2026-09-28: restrict sudo to package installs only (apt-get/apt/dpkg), not remove it"
---

# The agent has passwordless sudo in the canvas

Found while fixing rig-canvas-2026-09-23-an-agent-committed-past-deny-git-writes. A decision for the
owner first: what rooms use sudo for today has not been measured.

## Outcome (2026-09-28)

**Sudo**, narrowed rather than removed, per the owner's decision. The image's own `/etc/sudoers` carries
a trailing `openhands ALL=(ALL) NOPASSWD:ALL` - and because that line sits textually *after*
`@includedir /etc/sudoers.d`, it is the last rule sudo evaluates and would out-rank anything dropped into
`sudoers.d` instead. The fix replaces the file itself:
`devtools-stacks/canvas-workspace/sudoers-openhands` is the same stock Debian `/etc/sudoers` with only
that trailing line changed to
`openhands ALL=(root) NOPASSWD: /usr/bin/apt-get, /usr/bin/apt, /usr/bin/dpkg`, bind-mounted onto
`/etc/sudoers` in `devtools-stacks/agent-canvas/compose.yaml` (mode 0440 root:root, the one mode sudo
accepts for that path; installed there by `oh-provision`, which gained a case branch for it).

This grants the three full binaries rather than an `apt-get install <pkg>` / `apt-get update` argument
allow-list on purpose: sudoers argument patterns are globs, not regexes, and cannot reject an
`-o Dpkg::Pre-Invoke::=...` while still allowing a package name, so a narrower-looking pattern would have
been the same security boundary with worse ergonomics. **Residual risk, left open knowingly**: any
`apt-get`/`apt`/`dpkg` invocation with `-o Dpkg::Pre-Invoke::=...` / `-o APT::Update::Pre-Invoke::=...`
runs arbitrary code as root, and `dpkg -i` of a crafted `.deb` runs its maintainer scripts as root
unconditionally - both are how the tools themselves work, not a sudoers gap, and no sudoers rule closes
them without a wrapper that was not built here. A room that wants root can still get it through the very
access it needs for real installs.

**The hooks directory and gitconfig**, the acceptance's second clause: both live on the
`/root/.openhands-canvas` bind mount and were owned by uid 10001 (writable by the room's own terminal).
`oh-provision` re-chowned them to 10001 on every re-provision (`for owned in skills hooks`, and an
unconditional `chown 10001:10001` on the gitconfig) - a real regression risk, since a prior fix
(rig-canvas-2026-09-23-an-agent-committed-past-deny-git-writes) had already hand-corrected the live
ownership, and the next re-provision would have silently undone it. `oh-provision` now only chowns
`skills` to 10001 (the app itself needs to write there); `hooks` and the `gitconfig` stay root:root,
0755/0644 - readable and executable by uid 10001, not writable.

**Measurement of actual sudo use**: see the appended evidence line above. In this rig's entire recorded
history (774,605 bash-event files back to 2026-08-05), no room has ever invoked sudo, `apt`, `dpkg`, `pip
install` or `npm install -g` for a real purpose. The grant was pure unexercised risk.

**Live proof** (LXC 109, `agent-canvas`, no room ever interrupted - two rooms were continuously live for
the ~55 minutes this took, so the `/etc/sudoers` swap was applied with `docker exec` directly into the
*running* container rather than by recreating it; `compose.yaml` on disk carries the same bind mount for
every future restart, so nothing has to be remembered):

```
$ docker exec agent-canvas sh -c 'id; sudo -n true'
uid=10001(openhands) gid=10001(openhands) groups=10001(openhands),27(sudo)
sudo: a password is required          # sudo -n true: FAILS (was SUDO-OK before)

$ docker exec agent-canvas sh -c 'sudo -n apt-get update'
Hit:2 https://cli.github.com/packages stable InRelease
...
Fetched 46.6 kB in 0s (121 kB/s)
Reading package lists...             # sudo -n apt-get update: SUCCEEDS

$ docker exec agent-canvas sh -c 'sudo -n sh -c id; sudo -n -i true; sudo -n cp /etc/hostname /tmp/x; sudo -n chown root /tmp'
sudo: a password is required          # all four: FAIL

$ docker exec agent-canvas sh -c 'echo x >> /home/openhands/.openhands/gitconfig'
sh: cannot create /home/openhands/.openhands/gitconfig: Permission denied

$ docker exec agent-canvas sh -c 'touch /home/openhands/.openhands/hooks/pwned'
touch: cannot touch '.../hooks/pwned': Permission denied

$ docker exec agent-canvas sh -c '/home/openhands/.openhands/hooks/git-guard.d/reference-transaction committed'
exit=0   # hook still executes cleanly as uid 10001 - the ownership change did not break it
```

md5 parity, live host == repo (`origin/main` after this commit):
- `devtools-stacks/canvas-workspace/sudoers-openhands`: `05fcbe6537ac9b94f4be1a6a2963c46e`
  (repo == `/root/canvas-workspace/sudoers-openhands` == the live `/etc/sudoers` inside `agent-canvas`)
- `devtools-stacks/host-scripts/oh-provision`: `1fb5f6f1105c4da1d6cdab6c5c762af0` (repo ==
  `/usr/local/bin/oh-provision`)
- `devtools-stacks/agent-canvas/compose.yaml`: `6fa609fdd4c08d265bd913b37a1f2e8c` (repo ==
  `/opt/stacks/agent-canvas/compose.yaml`; not yet applied by a container recreate, deliberately - see
  above - but it will take effect with the current content the next time anything restarts the
  container, planned or not)

Not exercised live: a genuine LLM-driven room's own `pre_tool_use` hook path (the tool-call interceptor,
distinct from the git hooks tested above) was not re-triggered by this change, since doing so would have
meant dispatching a new room mid-measurement; the git-hook layer under it was proven directly instead,
and nothing this task touched (`hooks-dispatch.py`, `hooks.json`, the pre_tool_use guards themselves) was
modified.
