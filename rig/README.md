# rig/

Reusable tools (`rigcore-move`, `run-tests`, `mcp/`, builders, panel assets) and the one-off scripts that
install a change on a host.

## Rule: a one-off install script is deleted once it is installed and verified

A patch or installer script has one job: put a change on a host. Once the change is installed and
verified (the script's own "already installed" check passes on the mirror, and the mirror matches the live
file by md5), delete the script in the same commit that records the verification. Git history is its
archive: `git log --follow -- rig/<name>` finds it. Do not move it to `rig/applied/` and do not keep it
"in case"; a script whose anchors have moved on can never apply again and only costs reading time.

Keep a script only while something still needs it: a test, a unit or timer, a doc or an open task names
it, or it has not been installed yet. A script that is a reusable tool (it is run more than once, by design)
is not a one-off; it stays and is named in the doc that tells how to run it.

A script nothing names by file name (no test, doc, unit, tool or another live script) that cannot be proven spent is moved to
`rig/applied/<yyyy-mm>/` with a row in `rig/applied/INDEX.tsv` (2026-11-21: 251 moved, `rig/applied/2026-11/`), out of the "read as live"
set; deleting it later is the same call as above.

`docs/research/2026-10-05-rig-scripts-inventory.md` is the evidence for the first clean-out and lists what
was left because it could not be proven spent.
