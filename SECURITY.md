# Security

## Reporting

Found something that lets an agent do more than it should? Open an issue with the shape of the problem
and no live values, or write to the address in the repository owner's profile if the details are
sensitive.

## What this rig assumes

The design has one boundary it does not compromise on, and a few weaker ones worth knowing before you
install it.

**The agent never gets a shell on the machine that runs your applications.** The ssh key carries a
forced command, so the far side receives a verb from a whitelist (`sk-run tests|e2e|npm|migrate|status`)
and never a command line. If you replace that key with a normal one, the agent has root on that host and
nothing in this repository will stop it.

**The agent cannot write to git.** The `deny-git-writes` hook rejects `commit`, `add` and `push` before
they run. Commits at the end of a task are made by the bridge, never by the model, and nothing is ever
pushed. Before a commit, the staged diff is scanned for key shapes (`sk-`, `sk_live_`, `AIza`, `ghp_`,
private keys); a match cancels the commit instead of "fixing" it.

**Secrets live in `.env` files, never in compose files** — because compose files go into the
configuration mirror, and the mirror is what gets shared.

**Two files must never be published**, and `.gitignore` covers both: `keys.md` (provider keys) and
`devtools-stacks/studio-bridge/data/state.json` (chat ids and topic bindings).

**The Telegram allowlist is empty by default.** `TG_ALLOWED_CHATS` with no value lets nobody in. That is
deliberate: a bot token leaks more easily than a chat id, and an open bridge is a shell for whoever
finds it.

**The review panel's read routes carry no token by design, and are confined to this rig's own task
files by construction.** Writes require `X-Panel-Token`; a `GET` does not, because the panel's own data
is meant to be readable without it. That confinement is enforced by resolving both `project` and `task`
query values to a bare filename (`os.path.basename()`) before either reaches a path join, so neither can
carry a `/` or `..` — a query cannot walk out of `<PROJECTS_ROOT>/<project>/docs/TASKS/` no matter what it
names.

## Known weaker spots

- **The sandbox is a container, not a VM.** An agent that escapes it is on the devtools host. Do not run
  this on a machine that also holds something you cannot lose.
- **MCP tool descriptions are trusted input.** A malicious MCP server can shape what the model does; only
  connect ones you control or read.
- **Model output is not sanitised before it reaches your terminal.** Rendering it in a terminal that
  interprets escape sequences is your risk, not ours.
- **A public model provider sees your prompts.** That includes file contents the agent reads. Which
  providers are allowed is a policy decision in `providers.yaml`; models that train on submitted data are
  denied by name there.
