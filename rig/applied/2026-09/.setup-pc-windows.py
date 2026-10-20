# -*- coding: utf-8 -*-
"""Document the Windows client installer with the output of the run that proved it.

The page told a Windows reader to type four `$env:` lines - which is the exact habit the `lane` alias exists
to remove: a value typed into a profile goes stale the moment the guard moves the lane. `install.ps1` writes
it once, into a file only that account can read, and installs three launchers that re-read it every start.

Everything quoted here is from the real run on 2026-09-08, including the second run that proves the
installer changes nothing when nothing is wrong. The `workstation-key` lines are corrected at the same
time: the tool grew `--name` (one key per machine) and `--refresh` (bring an issued key's model list up to
date without changing its secret), and the second one exists because the key on this workstation could not
reach `lane` at all - the alias was added after the key was issued.
"""
import io

PAGE = "/mnt/mega/free-llm/SETUP-PC.md"
text = io.open(PAGE, encoding="utf-8").read().replace("\r\n", "\n")

OLD_KEY = """```bash
# on the gateway host (LXC 104)
python3 /usr/local/bin/workstation-key        # prints the key once; re-run to see what it may do
```"""
NEW_KEY = """```bash
# on the gateway host (LXC 104)
workstation-key                  # prints the key once; re-run to see what that key may do
workstation-key --name laptop    # one key per machine, so one can be revoked without the others
workstation-key --refresh        # bring an issued key's model list up to date, secret unchanged
```

`--refresh` is not a formality. The key on this workstation was issued before the `lane` alias existed, so
it could not reach the one model name every launcher asks for:

```
  [!!] the key cannot reach: lane, agent
       `workstation-key --refresh` brings it up to date without changing the secret
```"""

WINDOWS = """
### On Windows, one command instead of four variables

```powershell
.\\install.ps1 -Url http://192.168.1.162:4000 -Key sk-...
```

It proves the gateway **before** writing anything - an installer that leaves a working-looking config
pointing at a dead gateway turns into an authentication error inside an agent, which sends the reader
looking in the wrong place. The real run, on 2026-09-08:

```
  gateway   http://192.168.1.162:4000  (health: 200)
  lane      answered (answered as lane)
  config    C:\\Users\\<you>\\.config\\free-llm\\client.env (written)
  launcher  C:\\Users\\<you>\\AppData\\Local\\free-llm\\bin\\llm-agent.ps1 (written)
  launcher  llm-claude.cmd (written)
  launcher  llm-opencode.cmd (written)
  launcher  llm-codex.cmd (written)
  PATH      C:\\Users\\<you>\\AppData\\Local\\free-llm\\bin added for this user
```

Run it again and it changes nothing, which is what an installer must do because re-running is the first
thing anybody does after a failure:

```
  config    ...\\client.env (unchanged)
  launcher  ...\\llm-agent.ps1 (unchanged)
  launcher  llm-claude.cmd (unchanged)
  PATH      ...\\free-llm\\bin already there
```

Then, in a new terminal:

```
> llm-claude --show
  config    C:\\Users\\<you>\\.config\\free-llm\\client.env
  gateway   http://192.168.1.162:4000  (health: 200)
  lane      lane   small: fast
  command   claude
  key       sk-BkT... (25 characters, not printed)

> llm-claude                 # Claude Code against the gateway, on the `lane` alias
> llm-opencode               # opencode, same key, OpenAI protocol (adds --model lane itself)
> llm-codex                  # Codex, same key
> llm-claude --lane code     # pin one session to a lane by hand
```

The key lives in `client.env` and nowhere else: not in the environment of your shell, not in its history.
The file's ACL is broken from inheritance and granted to your account only - the equivalent of `chmod 600`:

```
> icacls %USERPROFILE%\\.config\\free-llm\\client.env
  ...\\client.env DESKTOP\\you:(R,W)
  Successfully processed 1 files; Failed processing 0 files
```

The same three launchers exist for Unix (`llm-claude`, `llm-opencode`, `llm-codex` - symlinks to
`llm-agent`) and read the same path, so a machine with both Git Bash and PowerShell has one configuration
rather than two that drift.

The gateway itself is **not** installed on Windows and should not be: we have never measured LiteLLM there.
`install.ps1` is the client half only.
"""

if "one command instead of four variables" in text:
    print("  the page already documents install.ps1")
else:
    assert OLD_KEY in text, "the key section is not as expected"
    text = text.replace(OLD_KEY, NEW_KEY, 1)
    anchor = "\n## 2. Claude Code"
    assert anchor in text, "the Claude Code heading is not as expected"
    text = text.replace(anchor, WINDOWS + anchor, 1)
    io.open(PAGE + ".bak-windows", "w", encoding="utf-8").write(
        io.open(PAGE, encoding="utf-8").read())
    io.open(PAGE, "w", encoding="utf-8", newline="\n").write(text)
    print("  SETUP-PC.md documents the Windows installer, with the run that proved it")

print("  %d lines" % len(io.open(PAGE, encoding="utf-8").read().splitlines()))
