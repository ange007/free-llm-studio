---
id: rig-host-2026-09-21-two-safe-first-commits-auctia-and-piaro-online
project: free-llm-studio
source: measurement
severity: major
evidence:
  - "auctia: measured 2026-09-21, 5.0M / 462 files under /opt/data/cloud/mega/Domains/auctia, real PHP source (gulpfile.js, package.json, src/ with admin/ajax/classes/cron/css/functions/images/js/lib/services/static/tpl, dated 2015 with the most recent edits 2026-09-07); no .env file anywhere in the tree (find -iname '.env*' returns nothing); no node_modules/ or vendor/ present (never installed)"
  - "auctia: src/cron/sitemapGeneration.php lines 5-8 define SQL_HOST, SQL_USER, SQL_PASS and SQL_DBNAME as literal string constants - a live-looking MySQL username and password hardcoded in a tracked source file (values not reproduced here; presence confirmed by grep on the define() call, not by printing them). This is the only file in the tree matching a define() of a PASS/KEY/SECRET/TOKEN/API-named constant (grep -rniE across all of src/*.php)"
  - "auctia: src/settings/ (the directory src/index.php requires for its DB bootstrap on a real deployment) is empty in this checkout - the production credentials that would normally live there are not present here, only the standalone copy embedded in sitemapGeneration.php"
  - "auctia: non-source items present that are not project files: .debris/ (16K, a MEGA sync scratch dir with one empty lock file), .megaignore (575B, MEGA's own ignore list), .openhands/ (8K, agent tooling), nbproject/ (24K, NetBeans IDE metadata), PROJECT-MAP.md (a timer-generated map, excluded from git in every other project in this tree e.g. vicus's and kontrl's .gitignore both have '/PROJECT-MAP.md')"
  - "auctia: excluding those five paths removes about 60K from a 5.0M tree - the tracked size after a correct .gitignore would still be approximately 4.9M, effectively unchanged, because none of the excluded material is large"
  - "piaro-online: measured 2026-09-21, 16M / 869 files under /opt/data/cloud/mega/Domains/piaro-online, a full Laravel 5 application (composer.json, artisan, app/ with 18 subdirectories, database/ with 22 migrations, config/ with 31 files, phpunit.xml, routes/); most-recent source edit 2026-09-07"
  - "piaro-online: a real .env file is present (954 bytes, dated 2021-06-20) - grep of variable names only (values never read or printed) shows APP_KEY, DB_CONNECTION, DB_DATABASE, DB_HOST, DB_USERNAME, DB_PASSWORD, INSTAGRAM_KEY, INSTAGRAM_SECRET, INSTAGRAM_REDIRECT_URI, VKONTAKTE_KEY, VKONTAKTE_SECRET, VKONTAKTE_REDIRECT_URI, MAIL_DRIVER, QUEUE_DRIVER, SESSION_DRIVER, CACHE_DRIVER - a Laravel app key plus a database password plus two third-party OAuth client secrets, all live-shaped, none of them placeholders"
  - "piaro-online: two example env files sit alongside it, .env.example-dev (440B) and .env.example-qa (431B), both smaller and dated 2016-12-06 - i.e. authored as templates, not copies of the real file; a .settings-development (1074B) and .settings-qa.example (1012B) pair exists the same way"
  - "piaro-online: storage/app/attaches/ holds 7 files with hashed filenames (10KB-456KB, dated Feb-Jul 2017) that are real user-uploaded images, not fixtures; storage/app/lists/ holds one hashed, empty .txt; storage/app/settings.json, billing.txt and modules.json are runtime state, not source; storage/app/ already carries its own nested .gitignore ('*' then '!.gitignore', dated 2016-12-05) recording the original author's own intent never to track this content"
  - "piaro-online already carries an authored .gitignore (961 bytes, dated 2017-04-06, left over from when this was a git checkout) that excludes /vendor/, .env, .env~, storage/, node_modules/, _ide_helper.php, .settings-*, nbproject/, and OS/IDE cruft - i.e. the owner already worked out most of this policy once; no vendor/ or node_modules/ exist in the current tree (never installed) so neither shows up in a du today, but both must stay excluded for when someone runs composer install / npm install"
  - "piaro-online: _ide_helper.php is an 808K generated file already covered by the inherited .gitignore; public/js (6.3M) and public/frontend (2.8M) are vendored front-end libraries (datatables, jqgrid, jquery-file-upload, jquery-logviewer, jquery-ui, jstree) checked in directly rather than via node_modules, and the inherited .gitignore does not exclude them - they were originally committed as source, matching the pattern in every other measured 'legitimately excluded... but this is real source' case in this tree"
  - "piaro-online: excluding storage/ (1.9M), _ide_helper.php (808K), .env (1K), plus the same five non-project paths found in auctia (.debris/, .megaignore, .openhands/, PROJECT-MAP.md - .settings-* files are already excluded by the inherited .gitignore) brings the tracked tree from 16M to approximately 13M"
acceptance: "auctia and piaro-online each have an owner-approved .gitignore and an owner-approved list of files requiring rotation or redaction before any git history exists for them; until an owner acts on this file, neither directory is git-initialised and neither can hold a dispatched room"
generated_by: measurement
priority: P2
estimate_h: 1
triage: "apphost: neither auctia nor piaro-online has `.git`; owner approval pending (2026-10-13)"
---

# Two real projects with no git history - what a safe first commit looks like, and what must not be in it

`auctia` and `piaro-online` are the two directories the 2026-09-21 preflight found to be real, substantial,
unversioned source trees (as opposed to vendor copies, plugins or diagnostics - see
`rig-host-2026-09-21-twelve-directories-that-cannot-hold-a-room-and-one-lane-that-cannot-answer.md`). Both
are somebody's working project. Neither has been touched here beyond reading it: **no `git init` was run on
either**, per instruction - initialising a repository over an owner's working tree, on a directory that MEGA
syncs straight to their workstation, is their call, not an agent's, and a careless first commit would sweep
real secrets into permanent history.

This is what that first commit would need to look like for each, so it can be approved in one reading.

## auctia

**What it is.** A PHP 5-era auction/marketplace aggregator (jQuery front end, gulp build, no framework) -
462 files, 5.0M, last touched 2026-09-07. `package.json` and `gulpfile.js` exist but `node_modules/` was
never created, so the build has never been run in this checkout.

**What must never be committed.** `src/cron/sitemapGeneration.php` hardcodes a MySQL host, username,
password and database name as PHP constants (lines 5-8). That is a live-looking credential sitting in a file
that a naive `git add .` would happily track forever. It has to be pulled out - into an environment variable
or an untracked config file the same way `src/functions/db.php` already expects one (it reads `SQL_HOST` /
`SQL_USER` / `SQL_PASS` / `SQL_DBNAME` from `src/settings/main.php`, a file that does not exist in this
checkout at all) - **before** the first commit, not after. If that database password is still valid anywhere,
it should be rotated regardless of what happens to the repository.

**What a `.gitignore` would exclude.**

```
/nbproject/
/.debris/
/.megaignore
/.openhands/
/PROJECT-MAP.md
/node_modules/
/vendor/
.env*
```

`node_modules/`, `vendor/` and `.env*` are precautionary - none currently exist - matching the pattern
already used in this rig's other `.gitignore` files (vicus, kontrl) for exactly these paths.

**Tracked size after exclusion.** About 4.9M - almost unchanged, because everything excluded is small
(nbproject/ 24K, .debris/ 16K, the rest under 10K combined). The bulk of the 5.0M, `src/` at 4.9M, is real
source and belongs in the first commit whole.

## piaro-online

**What it is.** A Laravel 5 application - social-media task/scheduling tooling with Instagram and VKontakte
integrations (`app/`, 18 subdirectories; `database/migrations/`, 22 files; `config/`, 31 files;
`phpunit.xml`; `artisan`) - 869 files, 16M, last touched 2026-09-07. Unlike `auctia`, this was a git
repository once: a `.gitignore` from 2017-04-06 is still sitting in the tree, and it already encodes most of
the right policy (`/vendor/`, `.env`, `storage/`, `node_modules/`, `_ide_helper.php`, `.settings-*`,
`nbproject/`). Whoever owns this project has already thought about this once.

**What must never be committed.** The live `.env` (954 bytes, 2021-06-20) contains a real Laravel `APP_KEY`,
a database username and password, and OAuth client key/secret pairs for both Instagram and VKontakte
integrations - confirmed by variable names only, values never read. `storage/app/attaches/` holds seven real
user-uploaded images (hashed filenames, 10K-456K each, 2017) that are user data, not fixtures - they must
stay out of history the same way the original author's own `storage/app/.gitignore` (`*` / `!.gitignore`)
already says. If any of the Instagram/VKontakte credentials or the database password are still live, they
should be rotated regardless of what happens here; an inherited `.env` sitting unversioned on a MEGA-synced
share is already exposure enough to warrant that on its own.

**What a `.gitignore` would exclude**, extending what is already on disk:

```
/vendor/
.env
.env~
storage/
node_modules/
_ide_helper.php
.settings
.settings-*
/nbproject/
/.debris/
/.megaignore
/.openhands/
/PROJECT-MAP.md
```

The first eight lines are already present in the file on disk and need no change. The last five are this
rig's own additions - the same non-project paths found in `auctia`, plus the agent-tooling directory this
checkout also carries. `.env.example-dev` and `.env.example-qa` are template files with no real values
(smaller than `.env`, dated years earlier) and are safe to keep tracked, matching the original author's own
choice not to ignore them.

**Tracked size after exclusion.** About 13M of the current 16M. `storage/` (1.9M, entirely the real user
uploads above) and `_ide_helper.php` (808K, a generated IDE stub) account for most of the difference.
`public/js/` (6.3M) and `public/frontend/` (2.8M) are vendored front-end libraries checked in directly
rather than through `node_modules/` - that is how the original author shipped them, and it is real source,
not something to strip.

## What the owner needs to decide

1. For `auctia`: extract the hardcoded database credential from `sitemapGeneration.php` (or accept it into
   history and rotate the password immediately after), then `git init`, add the `.gitignore` above, and
   commit `src/`, `gulpfile.js`, `package.json`.
2. For `piaro-online`: confirm the `.env` secrets are either already rotated/dead or get rotated, extend the
   existing `.gitignore` with the five rig-tooling lines above, `git init`, and commit everything except
   `storage/`, `.env`, `_ide_helper.php` and the paths already excluded.
3. Once either repository exists, it still needs a `docs/TASKS/` directory before a room can be dispatched
   into it - the same requirement this pass already met for `components/JQueryFormStyler-Modern`,
   `components/jQuery.myData` and `components/vue-image-crop`.

No commands beyond read-only inspection (`find`, `du`, `grep` for names/patterns, never for values) were run
against either directory for this file.
