"""Install `model-usage-json`'s failure *message*, so a reason stops being only a class name.

The measurement that justifies it (LXC 104, `LiteLLM_SpendLogs`, 2026-09-15 19:13:58 UTC, 24h window)
---------------------------------------------------------------------------------------------------
462 of 2294 calls failed. 259 of those - a clear majority of everything not already understood as a
rate limit - carried one of three class names that name nothing:

    Exception          151
    HTTPException       61
    KeyNotFoundError    47

Grouping the same rows by `metadata->'error_information'->>'error_message'` attributed **all 259 with
no residue**:

    Exception          146  "No api key passed in."
    Exception            5  "Malformed API Key passed in. Ensure Key has `Bearer ` prefix."
    HTTPException       61  "401: LiteLLM Virtual Key expected. Received=gAAA****…=, …"
    KeyNotFoundError    47  "Authentication Error, Invalid proxy server token passed. …"

which is one client, one route (`GET /v1/model/info`), and three different broken credentials. Getting
from the class names to that took a `journalctl -u litellm` correlation plus six hand-written SQL
queries; every fact used was already sitting in the column beside the one the snapshot reads.

What changes
------------
`FAILURES_SQL` selects the message beside the class, groups on it, and `LIMIT` goes 20 -> 40 because
the group gained a dimension. The message is flattened (newline/tab/`|` -> space, because `rows_of()`
splits this file's own `-F'|'` output and silently drops any line with the wrong field count) and
redacted (`gAAA…` -> `<ciphertext>`, `sk-...XXXX` -> `<key>`, 16+ hex -> `<hash>`), since
`litellm-usage-push` copies this file into the MEGA-synced mirror and the rejection text quotes a
masked key and the full sha256 token hash - see `[[keys-on-the-mega-mirror]]`.

No version bump, on purpose: `docs/contract.md` §2 tells a consumer to check `version` and refuse
rather than guess, so bumping to 3 would make every current reader refuse a file that is a strict
superset of what it already reads. The field is additive and documented in the contract instead.

Safety
------
Pre-change live md5 confirmed `2bb291641a8ed1bd57234103a2c0ba19`, which is exactly
`git show HEAD:devtools-stacks/litellm/model-usage-json` - so what is live is the committed version and
nothing else is being overwritten. Following `rig/.deploy-refuses-a-no-op.py`, this refuses to install a
file that does not contain the change, and refuses to install one identical to what is already there:
a deploy today reported success while installing a byte-identical file taken from the wrong ref, and
the usual md5 check passed precisely because the replacement was also the old content.
"""
import ast
import hashlib
import io
import os
import shutil

PATH = "/usr/local/bin/model-usage-json"
STAGED = "/root/model-usage-json.a-class-name-is-not-a-cause"
BAK = PATH + ".bak-a-class-name-is-not-a-cause"

# Every one of these must be present, and each is a distinct part of the change rather than three
# spellings of one: the new column, the flattening that keeps `rows_of()` from dropping the row, and
# the redaction that both protects the mirror and collapses 17 ciphertexts into one honest count.
MARKERS = (
    '"message"',
    "<ciphertext>",
    "<hash>",
    "GROUP BY 1, 2, 3",
    "LIMIT 40",
)
# What is expected to be live before this runs: the committed version, measured by hand first.
EXPECTED_LIVE_MD5 = "2bb291641a8ed1bd57234103a2c0ba19"

text = io.open(STAGED, encoding="utf-8").read()
ast.parse(text)                                    # it is Python; refuse before touching anything

missing = [m for m in MARKERS if m not in text]
if missing:
    raise SystemExit("REFUSING: the staged file is missing %r - wrong source" % missing)

current = io.open(PATH, "rb").read()
live_md5 = hashlib.md5(current).hexdigest()
fresh = text.encode("utf-8")

# Idempotence, and the anti-no-op guard, are the same test read in two directions. "Live already equals
# staged" can only mean *this* change is already installed, because the marker check above has already
# proved the staged file carries it - so that case is success, not a refusal. Any other mismatch with
# the recorded pre-change md5 means someone else edited the file since it was measured, and this script
# has no business overwriting that blind.
if hashlib.sha256(current).digest() == hashlib.sha256(fresh).digest():
    print("already installed: %s is byte-identical to the staged file (md5 %s), nothing to do"
          % (PATH, live_md5))
    raise SystemExit(0)

if live_md5 != EXPECTED_LIVE_MD5:
    raise SystemExit("REFUSING: live md5 is %s, expected %s and it is not the staged content either"
                     " - something else changed this file first" % (live_md5, EXPECTED_LIVE_MD5))

mode = os.stat(PATH).st_mode
if not os.path.exists(BAK):
    shutil.copyfile(PATH, BAK)

tmp = PATH + ".tmp-a-class-name-is-not-a-cause"
with io.open(tmp, "wb") as fh:
    fh.write(fresh)
os.chmod(tmp, mode)
os.replace(tmp, PATH)

installed = io.open(PATH, "rb").read()
if hashlib.sha256(installed).digest() != hashlib.sha256(fresh).digest():
    raise SystemExit("REFUSING to claim success: what is on disk is not what was staged")
print("deployed %s (%d -> %d bytes), md5 %s -> %s, backup %s"
      % (PATH, len(current), len(installed), live_md5, hashlib.md5(installed).hexdigest(), BAK))
