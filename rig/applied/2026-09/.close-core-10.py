# -*- coding: utf-8 -*-
"""Close rig-core-10 with the run that proved it, and record what that run broke on.

Every line of the acceptance is now answered by output rather than by intention:

* a container created from the Debian 13 template and installed with one command answered
  `/v1/models` 200 and `/v1/messages` 200;
* the second run of `install.sh` on that host kept the policy and the keys, did not rewrite `config.yaml`,
  and both protocols still answered - the only differences are timer timestamps;
* `llm-claude` started Claude Code on Windows with nothing typed and got "ready" back through the `lane`
  alias, on a machine where only `client.env` exists;
* `SETUP-CORE.md` and `SETUP-PC.md` quote those runs;
* `make-core.sh` finishes with "ready: nothing private survived the build" - 101 files.

Three faults surfaced only because it was a real clean host, and they are written into the task file rather
than quietly fixed, because each one is a class of failure rather than an incident:

1. `model-bootstrap` was **0 bytes** in the mirror and in the Windows copy alongside it. The build shipped
   it and still said "ready", and the only surviving copy was in a previous build under /tmp. The build now
   refuses to publish an empty file.
2. `install.ps1` reached the build with our own gateway address, because the anonymiser's extension set
   predated Windows scripts. It now covers `.ps1/.psm1/.cmd/.bat`.
3. The workstation key could not reach `lane` - the alias every launcher asks for was added after the key
   was issued - and `workstation-key` could not see the key it had already made, because
   `/key/list?key_alias=` needs `return_full_object=true` and pages at 100.
"""
import io
import re

PATH = "/mnt/mega/free-llm/docs/TASKS/rig-core-10-installers-and-launchers.md"
text = io.open(PATH, encoding="utf-8").read().replace("\r\n", "\n")

CLOSE = """
## Closed 2026-09-08

```
== on a clean Debian 13 container (created, installed, destroyed)
   health/readiness: 200
   GET  /v1/models    -> 200
   POST /v1/messages  -> 200
   the routes: 0 claim tools and a 32k window; using 7 of them
               reasoning openai/gpt-oss-120b | code openai/gpt-oss-20b | review groq/compound-mini
               plan groq/compound | fast openai/gpt-oss-safeguard-20b | bulk qwen/qwen3.6-27b
               wrote /etc/litellm/config.yaml: 18 entries, 6 lanes with fallbacks
== the second run, same host
   policy: /etc/litellm/providers.yaml exists and will be kept
   keys: /etc/litellm/.env exists and will be kept
   (the routing block is absent - config.yaml is written once)
   GET /v1/models -> 200 | POST /v1/messages -> 200
== on Windows, with only client.env
   > llm-claude -p "reply with the single word ready" --max-turns 4 --output-format json
   {"subtype":"success","num_turns":3,"result":"ready","modelUsage":{"lane":{"inputTokens":44421}}}
   > workstation-key --name pc
     rpm 60 | budget 2.0 USD / 30d | spent 0.0        <- the free lane billed nothing
== the build
   files: 101 | tools: 52 | units: 27 | documents: 11
   ready: nothing private survived the build.
```

One thing the installer offers a Windows reader was deliberately left out: it does **not** install the
gateway there, and should not - LiteLLM has never been measured on Windows. `install.ps1` writes
`client.env` with an ACL granted to one account, installs three launchers, and proves the gateway answers
before writing anything.

### What only a clean host could have told us

* **`model-bootstrap` was 0 bytes** in the mirror, and in the Windows copy that syncs with it. The build
  copied the empty file and still reported "ready: nothing private survived the build" - which was true and
  useless. The only intact copy was in a previous build under `/tmp/core-build`. `make-core.sh` now fails
  the pre-publication check on any empty file, and that check was proved by planting one.
* **`install.ps1` carried our gateway address into the build**: the anonymiser's extension list was written
  when everything shippable was `.md`, `.sh` or `.py`. It now covers `.ps1/.psm1/.cmd/.bat`.
* **The workstation key could not reach `lane`.** The alias every launcher sets as the model was created
  after the key was issued, so a fresh `llm-claude` would have failed on its first turn with what looks
  like an authentication error. `workstation-key` also could not find the key it had itself created -
  `/key/list?key_alias=` returns token hashes without `return_full_object=true`, so the tool concluded
  nothing existed and `/key/generate` then refused the duplicate alias with a bare 400. It now pages the
  listing, takes `--name` for one key per machine, and has `--refresh` to bring an issued key's model list
  up to date without changing its secret.
* **`-p "prompt"` never reached the agent** through the first version of the launcher. A `[Parameter()]`
  attribute makes a PowerShell script an advanced function, and `-p` then uniquely prefix-matches the common
  parameter `-PipelineVariable` and swallows the next token. The launcher reads `$args` and takes the agent
  name from an environment variable instead; the trap is written into SETUP-PC.md for anybody wrapping it
  themselves.
"""

if "## Closed 2026-09-08" in text:
    print("  the task file already carries the closing run")
else:
    text = text.rstrip() + "\n" + CLOSE
    # `severity` stays; the status the dashboard reads is the front-matter `state`.
    if re.search(r"^state:", text, re.M):
        text = re.sub(r"^state:.*$", "state: done", text, count=1, flags=re.M)
    else:
        text = text.replace("generated_by: decision", "generated_by: decision\nstate: done", 1)
    io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
    print("  rig-core-10 closed with its evidence")
