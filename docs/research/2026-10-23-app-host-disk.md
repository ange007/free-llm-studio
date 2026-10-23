# The app host's disk, 2026-10-23: who uses which image, and the one table that replaces the literals

VM 105 (192.168.1.247): the root disk was 100% full twice on 2026-10-23, grown from 51 to 72 GB (22 GB free after). Everything below was read on the host without
changing it (`docker system df -v`, `docker images`, grep of /usr/local/bin, /usr/local/lib, /etc/systemd/system, /opt/stacks, and the repo's `devtools-stacks/`).

## What takes the disk

| what | size | note |
|---|---|---|
| docker images | 14.2 GB, 7.1 GB used by no container | the table below |
| docker local volumes | 3.9 GB, 1.9 GB unused | `nodedeps_*` (rig, rebuildable by `sk-run install`), `sk_pw_browsers` 688 MB (the Chromium of every e2e run), the apps' own `*_playwright_browsers` and databases, four anonymous 64-hex volumes (316 MB, no label: not rig's, left alone) |
| docker build cache | regrows about 2.2 GB between builds | `rig-apphost-gc` already cuts it to `DOCKER_BUILD_CACHE_GB=3` hourly |
| /opt/data/cloud/mega/Domains | 16 GB | `.worktrees` 8.4 GB (165 room trees; their own GC), `.shadow-git` 835 MB, kontrl 1.9 GB, vicus 1.6 GB, `.rig-backup-offsite` 654 MB, node_modules inside canonical trees (kontrl 652 MB, vicus 482 MB, pie-js 299 MB, vbb 187 MB, libs/@foundation 153 MB - stale, see the task) |
| test slots | bounded | `slotenv.gc` (idle 2 h, 8 GB cap), `rig-apphost-gc` hourly |

## Every image, and what names it

"Unique" is `docker system df -v`'s UNIQUE SIZE: what removing the image frees, shared layers not counted. Scripts are in `devtools-stacks/app-host-scripts/` unless said.

| image | unique | referenced by | verdict |
|---|---|---|---|
| `mcr.microsoft.com/playwright:v1.63.0-jammy` | 2.34 GB | `slotenv.playwright_image_for` built the tag from the pie-js lockfile (`-jammy` literal); `proj-test _run_e2e` ran e2e-desktop and e2e-mobile in it | replaced: proj-test e2e runs on the node image + the `sk_pw_browsers` volume; the two functions are deleted |
| `mcr.microsoft.com/playwright:v1.63.0-noble` | 2.51 GB | nothing: no script, compose, unit or task names `-noble` (pulled by hand once, 2026-09-04) | removable now |
| `node:22` | 1.14 GB | nothing in the repo or on the host's scripts (a container `admiring_kare` started from it by hand while this was measured) | removable when no container uses it |
| `node:22-slim` | 0 (base layers of the two rig-node22 images) | `tool_image node22`; `images/node22/Dockerfile` FROM; `sk-validate.py` (`node --check`); `sk-demo.py` IMAGES/DEFAULT; `proj-test DEFAULT_NODE_IMAGE` | kept: the base of THE node image |
| `node:20-slim` | 0.2 GB | `tool_image node20`, `sk-demo.py` IMAGES; no project declares node20 (`.freellm/toolchain`: only pie-js, `node22`) | pulled on demand, removable |
| `rig-node22:c9ad702a5594` | 5 MB | `sk-run` tool_image_built, `proj-test _node_image` (hash of `images/node22/Dockerfile`) | THE node image; its tag changes with the Dockerfile (now includes the browser libraries) |
| `rig-node22-e2e:1381d55d5e89` | 45 MB | `sk-run e2e` (`TOOL_VARIANT=e2e`) | folded into node22; Dockerfile and variant mechanism deleted |
| `php:8.3-cli` | 0 (base layers) | `tool_image php83`; `images/php83` and `images/php-demo` FROM; `sk-run-newapp.sh`, `sk-run-verbs.sh`, `sk-validate.py` fallbacks; `sk-demo.py` | kept: base of THE php image |
| `rig-php83:5212451381ce` | 162 MB | `sk-run` tool_image_built (php83 toolchain: composer install, phpunit) | THE php image (tag follows its Dockerfile) |
| `rig-php-demo:8.3` | 463 MB | `sk-run-newapp.sh` and `sk-run-verbs.sh` (inspect + literal), and by name the composes of five stacks under /opt/stacks (`foundation`, `phpf-test`, `poster-gen-demo`, `poster-gen-test`, `dx12-probe`); `images/php-demo/Dockerfile` (app-stacks/.images, built by hand) | folded into php83 (GD with FreeType added); the name stays as a stable tag moved onto the php83 build, so the five composes need no edit |
| `php-foundation-dev:latest` | 28 MB | nothing in the repo or in /opt/stacks (built by hand 2026-10-22 23:58, `php -a`, workdir /app) | removable after its 2-day grace |
| `composer:2` | 225 MB | `images/php83/Dockerfile` `COPY --from`, `sk-demo.py` (`FROM composer:2 AS vendor` in a generated demo Dockerfile) | kept (named in the table): a rebuild does not pull it again |
| `pie-js-pv-<id>-web` x3, `pie-js-demo-web` | 1.3 MB each (62 MB shared nginx layers) | `sk-run serve_for`/`new-app` preview stacks `/opt/stacks/pie-js-pv-*`; removed with the stack by `remove_stack` (by compose label, since 2026-10-22) | the stack's own; the GC removes one only when its stack directory is gone |
| `kontrl-*`, `vicus-*` (5 + 4 images) | 0 (1.35 GB shared) | `/opt/stacks/kontrl|vicus/docker-compose.yml` builds | app stacks: never touched |
| owner / other stacks: lampac 2.04 GB, dockge 755 MB, serverkit 338 MB, proxmoxmcp 249 MB, server-mcp 263 MB, traefik 178 MB, postgres 294 MB, mailpit 35 MB, nginx 62 MB, rustdesk 13 MB, alpine, curl | | `/opt/stacks/<name>/compose.yaml` | never touched (KEEP_IMAGES + the stack-directory rule) |

Script and unit references found (live host, non-backup files): `/usr/local/bin/proj-test`, `/usr/local/bin/sk-run`, `/usr/local/lib/sk-run-{tools,newapp,verbs,e2e}.sh`, `/usr/local/lib/sk-validate.py`, `/usr/local/lib/sk-demo.py`, `/usr/local/lib/slotenv.py`, `/usr/local/lib/sk-images/{node22,node22-e2e,php83}/Dockerfile`, `/opt/stacks/*/docker-compose.yml`. No systemd unit names an image. The rig's own timers on 105 are `rig-apphost-gc` (hourly), `sk-worktree-gc`, `sk-serve-expire`, `sk-follow-demos`. (`/usr/local/bin` also holds some 40 `sk-run.bak-*` and `proj-test.bak-*` copies, 87 MB: not an image problem, noted for the operator.)

Names built from variables: `rig-<name>:<md5 of images/<name>/Dockerfile>` (sk-run `tool_image_built`, proj-test `_node_image`), `<project>-pv-<8 chars>-web` and `<project>-demo-web` (compose project + service), `mcr.microsoft.com/playwright:v<lock version>-jammy` (slotenv). All are now in one place, `rigimages.py`, or are compose names the GC reads from labels.

## The image table

One file, `rig-images.conf` (installed beside `rigimages.py` in /usr/local/lib; bash and python read it, `rigimages.py` is the one reader and the one builder, a test forbids a quoted image literal in any script):

| role | toolchain | image | runs |
|---|---|---|---|
| `node` | `node22` | `rig-node22:<md5 of images/node22/Dockerfile>` = `node:22-slim` + pinned DejaVu fonts + Chromium's system libraries (about 275 MB) | sk-run unit, npm, build, typecheck, e2e; proj-test unit, typecheck, build, e2e-desktop, e2e-mobile; sk-validate `node --check`/lint/tsc; the browser itself is the pinned `@playwright/test` version's, downloaded once per version into the `sk_pw_browsers` volume |
| `php` | `php83` | `rig-php83:<md5 of images/php83/Dockerfile>` = `php:8.3-cli` + composer + the apps' extensions + GD with FreeType; stable tag `rig-php-demo:8.3` | sk-run install, phpunit, validate; demo stacks (new-app ... php) |
| build stage | | `composer:2` | `COPY --from`, generated demo Dockerfiles |
| other toolchains | node20, node24, php82, php84 | their `-slim`/`-cli` base | on demand, only when a project declares them; not kept by the GC |

## Expected saving

Unique sizes of what leaves, after the operator copies the two Dockerfiles and the GC runs: playwright jammy 2.34 + noble 2.51 + node:22 1.14 + node:20-slim 0.20 + rig-node22-e2e 0.045 + rig-php-demo 0.46 + the old rig-node22/rig-php83 tags 0.17 + php-foundation-dev 0.03 = about **6.9 GB** of the 14.2 GB, against +0.04 GB for the browser libraries in node22 and +0.03 GB for FreeType in php83. A dry run of the GC on the host (2026-10-23, the table as shipped, old Dockerfiles still in place) already listed five images, 6.46 GB, and nothing of the owner's. `sk_pw_browsers` (688 MB) is used by both e2e routes now and is not duplicated.

## The GC

`rig-apphost-gc` (the existing hourly timer, one owner of the app host's disk bound) gets a deep run: when less than `DISK_GC_MIN_FREE_GB` (15) is free, or 7 days since the last, or `--deep`. It removes (1) containers and networks of a preview stack that has no directory under /opt/stacks, (2) every tag of an unused image that the table, the owner list and the stacks do not name and that is older than 2 days, (3) `nodedeps_*` volumes of packages gone from components/ and libs/. Hourly as before: slots (`slotenv.gc`, not duplicated), build cache cut to 3 GB, dangling images. `--dry-run` lists what would go. After a run that freed space, `fstrim -v /` returns the blocks to serv1's thin pool at once: the daily `rig-guest-trim` (02:30) already trims every guest, but between two runs the pool held about 12 GB the guest had freed (2026-10-23, 73 -> 78%). After a run with under 5 GB free: one critical rig-notify.

Deliberately not done: an idle-but-live `nodedeps_*` volume (nodedeps_vue-edit-form-inputs, 301 MB, unused right now) - a missing one makes the next test run fail until `sk-run install`, and docker keeps no last-use time; the four anonymous volumes (316 MB, not rig-named); canonical node_modules (consumers link them: a proposed task for libs/@foundation).
