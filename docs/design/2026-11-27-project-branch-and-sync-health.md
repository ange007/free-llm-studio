# Project base branch and sync health

## Decision

Studio owns the selected base branch for Git automation. MEGA and rclone
remain file transports, not Git transports. Git tasks use separate worktrees
outside the synced project tree. Never sync `.git` or worktree metadata.

**Approach:** Keep Git gates fail-closed for pinned projects. Add a global
rollout setting (`monitor` or `enforce`, initially `monitor`). In enforce mode
pause the affected project's file sync when an observed branch disagrees with
its pin. This limits exposure but does not replace a pause-before-switch flow.

## Configure the base

- Offer the field at Git project creation and in project settings. Show
  verified remote heads for an approved origin, or exact local heads with no
  origin. A new local Git project can choose its initial branch before its
  first commit. Existing callers retain their defaults, including temporary
  Studio projects on `main` without an origin.
- Suggest `future`, then `dev`, then `master` when onboarding an eligible remote
  project. Never silently replace a selected branch. Files-only projects keep
  current sync and editor behavior, with no automatic Git initialization.
- Store the pin in one server-owned, non-synced per-project policy record using
  a narrow atomic update. Do not edit `source.branch` (provisioning history).
  Preserve existing unpinned resolution. Surface legacy declarations and
  preview their effect before explicitly pinning a project.
- Bind confirmation to project identity, approved source, previous policy and
  selected ref. Revalidate on apply. Refuse stale updates, unavailable or
  missing refs, and changes while work based on the previous branch can still
  land. Serialize changes with start and landing decisions. Never switch HEAD,
  reset files, push, or create a tracking branch by saving settings.

## Start and land safely

- The host-side projection, if needed, lives outside all sync roots and
  checkouts. Use a versioned read-only copy keyed by project identity; never
  write a policy marker inside the synced project. A missing, stale or
  unreadable projection must not be interpreted as an absent pin. Preserve
  fallback only for a confirmed unpinned project.

- For pinned projects, use the same strict policy in dispatch, review and
  merge, including host-side callers. Never fall back when the pin is missing
  or invalid. Bypass origin repair that would choose a different default.
- Before cleanup, reset or room creation, check exact repository root (no
  parent capture), named HEAD, exact base ref and commit. Accept a valid linked
  worktree, not a broken pointer. Verify the idle room belongs to the same
  repository and starts at the selected commit before sending the brief.
  Handle explicit continuation/checkpoint separately, not by resetting it.
- A room's named HEAD is its task branch, not the base branch. Bind the
  initial checkout to the approved base SHA and Git common directory, not to
  the base branch name. Serialize policy changes with dispatch and landing
  critical sections; a scheduler hold by itself cannot stop in-flight work.
- Verify real remote heads when selecting a remote-backed base, not cached
  tracking refs or tags. Keep credentials and raw remote errors out of panel
  output. Do not require origin for local Git or temporary Studio lifecycle.

## Show health in Studio

Show configured base and observed server checkout separately from sync pair
state and error. Give the observation time and distinguish disabled, not
configured, stale, and unavailable. Show PC status as unknown without a fresh
client report. Pair state is not proof of transfer freshness, matching client
branches, or byte equality. A base change that requires manual checkout
coordination must show that explicitly before confirmation.

## Pause only the affected project

- On a confirmed branch mismatch, block Git work and request a pause without
  waiting for another periodic check. Use the existing controls for each
  configured sync backend, not just MEGA. Do not touch sibling projects, global
  services, or sync pairs shared with other projects. A backend that cannot
  isolate the project is unsupported for enforcement; show that clearly.
- Report detection and pause separately: would pause, pause requested, paused
  (acknowledged per backend), partial or failed, unsupported, and unknown.
  Do not claim that the PC is paused without its own acknowledgment. A
  project's pause must survive restarts and must not clear or override a
  separate manual or backend pause.
- Observe pinned server checkouts even when no tasks are queued. Dispatch
  and landing use fresh checks and request pause at detection; a bounded
  background check covers idle projects. Opening the panel is not a trigger
  for mutations.
- A backend acknowledgment must identify the same pair and explicitly
  confirm its paused state. Pending, loading, a missing pair, or an
  unreadable status are not acknowledgments. Serialize pause, resume and
  job start per backend scope; persist intent before a backend action so
  a restart or ambiguous response cannot silently lose pause ownership.
  Recheck scope and policy revision at the host mutation boundary.
- Test in monitor mode first, then enable enforcement on a pilot allowlist
  before a wider rollout. Unpinned and files-only projects keep current sync.
  Do not automatically resume after a branch is restored or enforcement is
  disabled. Recheck the base, show unresolved sync issues, and require
  confirmation to resume only pauses owned by this guard.
- Post-detection pause cannot undo transfers that already started. A later
  coordinated switch must hold Git work, obtain pause acknowledgments before
  switching, check pending writes, and verify the resulting refs before resume.

## Acceptance

Use Studio's `rig/slot-test` on targeted base parity, dispatch, landing,
onboarding, sync status and temporary-project fixtures; run affected tests
before shipping. Include missing/deleted/unborn refs, detached HEAD, wrong
room SHA, concurrent policy updates, a correctly linked worktree vs. parent
capture, unknown/stale PC and MEGA data, and origin-free project lifecycle.
Verify refusal precedes mutating actions and unpinned projects retain existing
behavior. Pilot each execution context before enabling a pin on a live project.
Also test monitor mode (no mutations), project isolation for each backend,
shared or unsupported pairs, partial pause, restart, and confirmed resume
without lifting unrelated pauses.

## Contracts between the three workstreams

1. **Git policy** owns the configured ref and policy revision. Its fresh probe
   returns the project identity, branch, base commit, and a reason code that
   distinguishes confirmed mismatch from missing Git or unavailable evidence.
   Dispatch and landing consume this probe, not the panel's cached view.
2. **Sync guard** consumes confirmed mismatches tagged with the policy revision.
   It rechecks the revision before pause, deduplicates by project and backend
scope, and stores only pauses it owns. A missing observation is not a
   mismatch and must not trigger a project pause. Late results must not lift a
   pause or overwrite a newer observation.
3. **Studio** reads the policy, probe and pause acknowledgments as separate
   fields. Editing the base calls the policy owner; resuming calls the sync
   guard. The browser never issues checkout or direct backend commands.

Land the Git policy and all Git gates together before allowing edits to a
base pin. Build the health display and backend capability inventory in
parallel against these contracts. Keep enforcement inactive until project
isolation and acknowledgment tests pass for each supported backend.

### Integration checks before release

- Confirm that existing rooms still eligible to land block a base change. If
  the room inventory is unavailable, refuse the change and leave the pin and
  checkout untouched.
- Confirm that a copied host observation cannot authorize a pause after its
  policy revision is superseded. If the host cannot establish current policy
  at the mutation boundary, stay in monitor mode.
- Do not ship the proposed `autopause enforce` command until a lost SSH
  response cannot release the policy-change fence. Persist an in-flight
  authorization before sending the command; the base-change door must refuse
  while that authorization is outstanding. Clear it only with a verified
  terminal host result or a cancellation that fences late execution. Bind
  replay records to project, unit, request identity and policy revision.
  Test timeout followed by a base-change attempt and late delivery, plus
  independent replay for two units of the same project.
- Verify the installed MEGAcmd pause state on an isolated pair. Keep resume
  disabled while manual actions do not share ownership arbitration.
- Record the final host-side test verdict. If SSH disconnects before the
  verdict, mark the run unknown and confirm it stopped before retrying.

### Implementation ownership

- **Git worker:** policy storage, strict resolver, dispatch/review/landing
  checks and Git fixtures. Do not modify UI or sync adapters.
- **Sync worker:** host pause ownership, backend-specific adapters, idle
  observation and adapter fixtures. Do not expose an unguarded public
  pause or resume endpoint.
- **Panel worker:** project creation/settings and health UI, HTTP validation
  and UI tests. Keep branch editing disabled until wired to the strict policy
  and its gates.
- **Coordinator:** own shared settings registration, API composition and
  deployment wiring; resolve integration conflicts, run targeted and affected
  slot checks, and validate rollout in monitor mode.
