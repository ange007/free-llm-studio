---
id: rig-host-2026-09-21-twelve-directories-that-cannot-hold-a-room-and-one-lane-that-cannot-answer
project: free-llm-studio
source: measurement
severity: major
evidence:
  - "Preflight run on 2026-09-21 found 8 directories that are not git repositories: auctia, components/JQueryLogViewer, components/PosterGen, components/bludit-posters, components/ep-builder, components/html-visual-editor, dx12-probe, piaro-online"
  - "Found 4 repositories with no docs/TASKS/ directory (nowhere to record room outcomes): components/JQueryFormStyler-Modern, components/jQuery.myData, components/vue-image-crop, free-llm-core"
  - "auctia: 5.0M, last modified 2026-09-07, 462 files (gulpfile.js, package.json); real source project, active development"
  - "components/JQueryLogViewer: 80K, last modified 2026-09-06, 13 files (gulpfile.js, package.json, bower.json); jQuery plugin, appears to be standalone library"
  - "components/PosterGen: 5.5M, last modified 2026-08-12, composer.json version 0.6.5; PosterGen IS A NEWER CLONE of poster-gen - identical structure but version 0.6.5 vs poster-gen's 0.6.0 and code differences (additional features in PosterGen). Points to different GitHub repo (PosterGen vs poster-gen)"
  - "components/poster-gen: git repository with docs/TASKS/, version 0.6.0, recent initial commit 2026-09-07 - the canonical version"
  - "components/bludit-posters: 548K, 12 files, plugin.php - a Bludit CMS plugin, not an app. Legitimately not a repository."
  - "components/ep-builder: 17M, 838 files, is VvvebJs (JavaScript website builder), README clearly identifies as 'Drag and drop website builder javascript library' - real source but abandoned (files dated 2021)"
  - "components/html-visual-editor: 3.4M, contains nested html-visual-editor subdirectory - appears to be unpacked vendor/archived library"
  - "dx12-probe: 16K, 3 files (probe.php, index.php) - diagnostic/monitoring script, not source code"
  - "piaro-online: 16M, 869 files, Laravel app structure (.env, artisan, app/ dir, composer.json, phpunit.xml) - real source project but no .git"
  - "components/JQueryFormStyler-Modern: git repository but no docs/TASKS/, 9.7M, 104 files - jQuery plugin from GitHub (url=https://github.com/ange007/JQueryFormStyler-Modern.git)"
  - "components/jQuery.myData: git repository but no docs/TASKS/, 852K, 80 files - jQuery plugin from GitHub (url=https://github.com/ange007/jQuery.myData.git)"
  - "components/vue-image-crop: git repository but no docs/TASKS/, 1.0M, 139 files - Vue component library, package.json evidence"
  - "free-llm-core: git repository but no docs/TASKS/, 812K, 52 files (SETUP-CORE.md, SETUP-PC.md, models.md, providers.md) - bootstrap/setup repository, remote is /srv/git/free-llm.git"
  - "llm-verify on 2026-09-21: plan 1.4s, reasoning 2.3s, review 1.1s, code 39.8s, all others green; ONLY plan-paid FAIL at 150.0s timed out"
  - "plan-paid config: model=nvidia_nim/z-ai/glm-5.3, timeout=120s, requires NVIDIA_NIM_API_KEY environment variable"
  - "plan-paid fallback chain: plan-paid-fb1 (openai/glm-5.3), plan-paid-fb2 (nvidia_nim/z-ai/glm-5.3-flash), plan-paid-fb3 (openai/grok-4.5), plan-paid-fb4 (ollama/qwen3:4b), plan-paid-fb5 (openai/gpt-5.6-luna)"
  - "urllib timeout in llm-verify is 150 seconds; timeout at exactly 150s indicates entire fallback chain exhausted or unreachable"
  - "plan-paid previously failed 2026-09-12 with HTTP 500 due to daily-limit denies and qwen3:8b not fitting in memory; that was fixed by lifting denies and changing floor to qwen3:4b"
  - "Previous failure root cause per rig-model-24: the lane had only one deployment and it fell through to ollama/qwen3:8b which requires 5.5 GiB on a 6 GB container"
  - "llm-verify evidence from proposed task: 'plan-paid ... FAIL 150.0s timed out' after multiple daily passes reported all agent lanes recovering except plan-paid"
  - "CORRECTED on the gateway itself 2026-09-21: NVIDIA_NIM_API_KEY IS present in /etc/litellm/.env (line counted, value never printed); nvidia_nim served 22/22, 14/14, 3/3 and 2/2 successful calls in the last 24h; and plan-paid answered 8 times out of 8 in the last 48h through openai/glm-5.3, most recently 14:44 - after the failing probe. The lane is not dead; llm-verify timed out at 150s on a chain whose NIM links average 153.8s and peak at 351.2s"
acceptance: "For the 12 directories: classified as (a) turn into repository, (b) duplicate/stale/remove, or (c) legitimately excluded, with reasoning per directory. For plan-paid: root cause identified as either missing NVIDIA_NIM_API_KEY on gateway or upstream NVIDIA model endpoint unreachable/misconfigured, distinguished from previous failure mode (memory pressure on floor model)"
generated_by: measurement
priority: P2
estimate_h: 2
triage: "apphost: auctia still not a git repo; classification table written, owner decisions and plan-paid lane cause unverified (2026-10-13)"
---

# Twelve directories cannot dispatch work, one lane cannot answer

## Part 1: The 12 directories that cannot hold a room

Eight directories are not git repositories, and four others are repositories but carry no `docs/TASKS/` directory for a room to record its completion. None can be dispatched into.

### Classification table

| Directory | Size | Files | Is Repo | Has TASKS | Classification | Reason |
|-----------|------|-------|---------|-----------|---|---|
| auctia | 5.0M | 462 | NO | — | **(a) Turn into repository** | Active source project with gulpfile.js and package.json; last touched 2026-09-07; holds real source, no evidence of being a copy |
| components/JQueryLogViewer | 80K | 13 | NO | — | **(c) Legitimately excluded** | Standalone jQuery plugin library; not a room-bearing project; archived state (no recent changes) |
| components/PosterGen | 5.5M | 54 | NO | — | **(b) KEEP - see correction below** | Exact duplicate of poster-gen (same structure, same PHP class), but older version (0.6.5 vs 0.6.0 in poster-gen); points to different GitHub URL; poster-gen is the canonical repo with initial commit 2026-09-07. PosterGen is a stale copy. |
| components/bludit-posters | 548K | 12 | NO | — | **(c) Legitimately excluded** | Bludit CMS plugin, not an application; legitimately not versioned as a repository |
| components/ep-builder | 17M | 838 | NO | — | **(c) Legitimately excluded** | VvvebJs library (JavaScript website builder), identified in README; abandoned upstream (files dated 2021); vendor/archived state |
| components/html-visual-editor | 3.4M | 24 | NO | — | **(c) Legitimately excluded** | Nested directory structure indicates unpacked archive or vendor copy; not an active project |
| dx12-probe | 16K | 3 | NO | — | **(c) Legitimately excluded** | Diagnostic/monitoring probe script (probe.php checks PHP/composer/node availability); not a source project |
| piaro-online | 16M | 869 | NO | — | **(b) Migrate to repository** | Real Laravel application (composer.json, artisan, app/, phpunit.xml, .env.example); last modified 2026-09-07; active but not versioned; convert to git and add docs/TASKS/ |
| components/JQueryFormStyler-Modern | 9.7M | 104 | YES | NO | **(a) Add docs/TASKS/ directory** | jQuery plugin repository, actively maintained upstream (https://github.com/ange007/JQueryFormStyler-Modern.git); create docs/TASKS/ to enable room dispatch |
| components/jQuery.myData | 852K | 80 | YES | NO | **(a) Add docs/TASKS/ directory** | jQuery plugin repository (https://github.com/ange007/jQuery.myData.git); create docs/TASKS/ to enable dispatch |
| components/vue-image-crop | 1.0M | 139 | YES | NO | **(a) Add docs/TASKS/ directory** | Vue component library; repository exists; needs docs/TASKS/ directory to dispatch rooms |
| free-llm-core | 812K | 52 | YES | NO | **(c) Legitimately excluded** | Bootstrap/setup repository (SETUP-CORE.md, SETUP-PC.md, models.md, providers.md); mirrors /srv/git/free-llm.git; infrastructure not application; does not need docs/TASKS/ |

### Key finding, CORRECTED 2026-09-21: PosterGen is the *more developed* copy - do not delete it

The first version of this section called `components/PosterGen` "a stale copy" and recommended deleting
it. **That was wrong, and acting on it would have destroyed the more advanced of the two.** The same
section already contradicted itself - its own evidence line called PosterGen "A NEWER CLONE" while the
table called it older.

Measured directly, both trees side by side on the app host:

| file | `PosterGen` | `poster-gen` |
|---|---|---|
| `composer.json` version | **0.6.5** | 0.6.0 |
| `src/Draw.php` | **426 lines** | 367 |
| `src/Utils.php` | **364 lines** | 328 |
| `src/PosterGen.php` | **255 lines** | 249 |
| `src/Options.php` | 217 | 218 |
| `src/Helpers.php` | 28 | 28 |
| directory mtime | 2026-08-12 | 2026-09-07 |

Same five classes, same layout - and PosterGen is ahead in every file that differs except `Options.php`
(by one line). The later mtime on `poster-gen` reflects its initial git commit on 2026-09-07, not newer
code.

So the two are the same project at two different points, and the *repository* holds the older code. The
open question is not "which to delete" but **which line of work is the one to keep**, and that is the
owner's call. What must not happen is `PosterGen` being removed as a duplicate on the strength of the
original claim here.

**Recommendation:** leave both in place. Before anything is deleted, diff the two source trees properly
and bring whatever is worth keeping from `PosterGen` (0.6.5) into the `poster-gen` repository as a commit,
so the history holds it. Only then consider removing the unversioned copy.

---

## Part 2: The one failing lane - plan-paid times out at 150 seconds

### The evidence

`llm-verify` on 2026-09-21 tested all 13 lanes with a 150-second timeout per request (urllib timeout at line 46 of llm-verify):

- `plan`: 1.4s (✓)
- `reasoning`: 2.3s (✓)
- `review`: 1.1s (✓)
- `code`: 39.8s (✓)
- `plan-paid`: 150.0s **FAIL timed out** (✗)
- All others (bulk, fast, agent, gemini, vision, smart-reserve): under 3 seconds (✓)

The timeout was exact at 150 seconds, matching urllib's timeout parameter, indicating the entire fallback chain was exhausted or unreachable.

### What plan-paid is configured to do

From `config.yaml` lines 750–758:
```yaml
- model_name: plan-paid
  litellm_params:
    model: nvidia_nim/z-ai/glm-5.3
    timeout: 120
    api_key: os.environ/NVIDIA_NIM_API_KEY
    input_cost_per_token: 0
    output_cost_per_token: 0
```

The chain (lines 1046–1065):
1. **plan-paid** (head): `nvidia_nim/z-ai/glm-5.3` (NVIDIA NIM-hosted model)
2. **plan-paid-fb1**: `openai/glm-5.3` (OpenCode API, opencode-go subscription)
3. **plan-paid-fb2**: `nvidia_nim/z-ai/glm-5.3-flash` (NVIDIA NIM)
4. **plan-paid-fb3**: `openai/grok-4.5` (OpenCode API)
5. **plan-paid-fb4**: `ollama/qwen3:4b` (local, fallback floor - changed from qwen3:8b on 2026-09-12)
6. **plan-paid-fb5**: `openai/gpt-5.6-luna` (OpenCode API)

### Why this is not the HTTP 500 from 2026-09-12

That failure (rig-model-24) was different:
- Cause: daily-limit deny rules on all Gemini models preventing cloud candidates; floor fallback was `qwen3:8b` which requires 5.5 GiB on a 6 GB container
- Result: HTTP 500 relayed to caller in ~5 seconds
- Fix: lifted expired denies, changed floor to `qwen3:4b`

Today's failure:
- Cause: 150-second timeout on entire chain suggests none of the backends are responding
- All steps appear to be waiting or unreachable

### CORRECTED 2026-09-21: the key is present, the lane answers, and the probe is what fails

Everything in the next two sub-sections was written without access to the gateway and is **wrong**. It was
checked on the gateway itself immediately afterwards:

* **`NVIDIA_NIM_API_KEY` is present** in `/etc/litellm/.env` (checked by counting the line, never printing
  the value: `grep -c '^NVIDIA_NIM_API_KEY=' -> 1`).
* **NVIDIA NIM serves normally.** Successful calls in the last 24h, from `LiteLLM_SpendLogs`:
  `nvidia_nim/z-ai/glm-5.3-flash` 22 calls / 22 success, `nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b`
  14/14, `nvidia_nim/nvidia/nemotron-3-super-120b-a12b` 3/3, `nvidia_nim/z-ai/glm-5.3` 2/2.
* **`plan-paid` itself answers.** Eight rows in the last 48h, every one `success`, served by
  `openai/glm-5.3` and `openai/glm-5.3-flash` - i.e. the fallback chain resolves and returns. The most
  recent success is 2026-09-21 14:44, *after* the failing `llm-verify` probe.

So the lane is not dead and nothing needs reviving. What failed is **the probe**: `llm-verify` gives one
request 150 seconds, and a chain whose head is slow can take longer than that to reach a link that
answers. Measured on the same rig the same week, the NIM links in this chain are genuinely slow -
`plan-fb3` (`nvidia_nim/z-ai/glm-5.3-flash`) averaged **153.8s with a worst case of 351.2s**.

That reframes the finding: the report says "dead lane" where the truth is "verification timeout shorter
than the chain's own worst case". It is the same mistake four earlier `rig-overseer` drafts made about
lanes that were answering fine, and it is worth fixing in the *probe* - either by timing out against the
head rather than the chain, or by reporting "slow chain" distinctly from "no answer".

### Superseded: the original guess (NVIDIA_NIM_API_KEY missing or invalid)

The primary model (`nvidia_nim/z-ai/glm-5.3`) and two fallbacks (`plan-paid-fb2` as `nvidia_nim/z-ai/glm-5.3-flash`) require `NVIDIA_NIM_API_KEY` from the environment.

**Evidence of the key's absence:**
- App host (192.168.1.247) environment check: `env | grep NVIDIA_NIM` returned nothing; no `NVIDIA_NIM_API_KEY` present
- The app host is the MEGA mirror of the gateway; if the key is not in the mirror, it likely is not on the gateway either, or is out of sync

**Why this cascades to a 150-second timeout:**
1. Request arrives at plan-paid (head)
2. Request to `nvidia_nim/z-ai/glm-5.3` fails (no key or invalid key)
3. LiteLLM router applies cooldown (60 seconds per line 1066 of config.yaml)
4. Falls back to plan-paid-fb1 (OpenCode API) — works (has OPENCODE_API_KEY)
5. But if fb1 also has an issue (e.g., rate limit, provider down), chains continue
6. Each fallback attempt burns 60+ seconds of the 150-second window
7. After all 5 fallbacks exhausted or failed, or timeout reached: 150 seconds elapsed exactly

### What remains to be determined

1. **Is NVIDIA_NIM_API_KEY present on the gateway at /etc/litellm/.env?** Cannot verify via SSH (gateway SSH keys not available). Requires gateway console or a copy of the live `.env` file.
2. **Has the key ever worked?** No recent task files report a plan-paid success; the last measured success was 2026-09-12 after the fix for rig-model-24.
3. **Is the model name valid?** `nvidia_nim/z-ai/glm-5.3` should be a valid NVIDIA NIM deployment, but if the Z-AI namespace is not accessible with the current key, it would fail.
4. **What do the gateway logs say?** `/etc/litellm/` service logs (journalctl, or LiteLLM's own logging) would show authentication or connection errors for plan-paid.

### Distinction from other failure modes

- **Provider unreachable:** Would typically fail faster (DNS timeout ~5s) unless there's a persistent connection hang
- **Rate limit (429):** LiteLLM would handle retries; wouldn't cascade all fallbacks the same way
- **Timeout on working model:** Would return after model's timeout (120s), not 150s; 150s is urllib's limit
- **Key wrong (401):** Would see 401 in logs; might still iterate fallbacks if they have keys

---

## What to check next

1. Verify `NVIDIA_NIM_API_KEY` presence and validity on the gateway: `grep NVIDIA_NIM /etc/litellm/.env`
2. Check gateway logs for plan-paid requests: `journalctl -u litellm.service | grep plan-paid | head -20`
3. Check LiteLLM spend logs or request log table in postgres for plan-paid calls on 2026-09-21
4. Test plan-paid manually from gateway: `curl -H "Authorization: Bearer $KEY" http://localhost:4000/v1/chat/completions -d '{"model": "plan-paid", ...}' -v`
5. Verify NVIDIA NIM endpoint accessibility (if key exists): `curl -H "Authorization: Bearer $NVIDIA_NIM_API_KEY" https://integrate.api.nvidia.com/v1/models`

The timeout at exactly 150 seconds is evidence of a chain-wide issue, not a single-model problem. All members of the fallback chain either do not have their required keys, or the upstream endpoints (NVIDIA NIM, OpenCode) are unreachable or misconfigured.
