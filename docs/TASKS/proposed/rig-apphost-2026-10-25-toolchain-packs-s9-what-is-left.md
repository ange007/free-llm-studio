---
id: rig-apphost-2026-10-25-toolchain-packs-s9-what-is-left
project: free-llm-studio
source: operator
severity: minor
priority: P3
estimate_h: 4
depends_on: []
evidence:
  - "2026-10-25, VM 105 scratch copy (RIG_TOOLCHAINS/RIG_PACKS_SANDBOX in /root/s9, removed after): packsandbox checked go127 (241 MB, 9 fixture runs), python313 pytest and unittest (112 MB, 5 runs each), node26 (477 MB: refused over its then budget of 450; 752 MB with python3+make+g++ under 900), php85 + pdo_mysql (697 MB), rust190 (851 MB). Free space went 19 -> 17 GB over the six builds with no candidate image, volume or container left; `docker builder prune --keep-storage 1GB` (rig-apphost-gc's own rule) freed 0.8 GB, the build cache then held 3.9 GB of which 1.0 GB reclaimable."
  - "rust190 was refused by the space check at 16.9 GB free (2.1 GB with its cache cap, floor DISK_GC_MIN_FREE_GB 15) and checked with DISK_GC_MIN_FREE_GB=14 for that scratch run only. A flutter candidate (3.1 GB with its cap) is refused at today's 17 GB: the flutter template was not built in scratch; tests/test_pack_templates_2026_10_25.py holds its render at 3.44.6 equal to the validated flutter344 (suites, run, deps, detection, fixtures, Dockerfile steps)."
  - "docs/design/2026-10-25-toolchain-packs.md 10.2 s9 also lists the new-project wizard's toolchain step (`panel/projectnew.py` NOT_DONE suite) and deleting the old result chain after the corpus test; neither is in the s9 change (39e37b8d and after)."
acceptance: "(1) A sandbox check leaves no build cache of its own behind, or the residue is measured and bounded: two checks in a row on VM 105 leave free space within 0.3 GB of before (measured with `df` and `docker system df`), with a test of the cleanup. (2) The new-project wizard offers the packs the folder resolves to and writes `.freellm/toolchain`, `NOT_DONE` loses `suite`; a tier3 walk of the wizard. (3) The old result chain is deleted after a corpus replay of /var/lib/rig/sk-raw through it and the registry gives identical states, counts and failing ids."
generated_by: operator
proposed_on: 2026-10-25
---

# Toolchain packs s9: what is left after the templates, the form and the admit card

The s9 change made six templates (node, php, flutter, go, python, rust), one renderer (`rigcore.common.packtemplate`), `rig/toolchain`, the
panel's `/toolchains` page with its form, the app host's sandbox check (`sk-run pack-check`, `packsandbox.py`) and the owner's `pack` card
with admit. Three pieces of the design's s9 row are not in it:

1. **The sandbox's disk residue.** Each candidate's image, cache volumes and scratch folder are removed after its check; the base image a
   BuildKit build pulled stays in the build cache, which rig-apphost-gc bounds hourly. Six checks moved free space by about 2 GB. Either
   prune the candidate's own build records after the check, or measure that the hourly bound is enough and say so in OPERATOR.md.
2. **The new-project wizard's toolchain step** (design section 4): detected packs, `.freellm/toolchain` written by the wizard.
3. **The old result chain** (`actions/result.py`'s blended parsers) deleted after the corpus test (design section 8).

Update 2026-10-25 (s6/s7): item 3 is done - the chain moved into the registry as `parsers.testrunner` after the corpus replay (docs/TASKS/done/rig-core-2026-10-25-the-node-and-php-result-parsers-join-the-registry.md). Items 1 and 2 stay.
