"""Toolchain packs on demand (owner, 2026-11-25): a pack's image is on the app host only while an ACTIVE task needs it.

Pinned here, with no docker, no ssh and no host path:
  - the rig is the one source of what is needed: it publishes `.worktrees/.needed` (pinned packs always needed, a pack never needed is dated
    from the pass that first saw it); the app host only enforces it, and a missing or stale file evicts nothing;
  - the eviction rule (packdemand.plan_evictions): needed within the grace -> kept; idle past it -> evicted; used by any container (running or
    stopped, by id or by the name it was created from), named by a stack file, being warmed, or not listed by the rig -> kept; the GC takes
    the pack's build lock first; what goes with an evicted pack spares every ref a kept pack names;
  - the prewarm: `sk-run warm` space-checks first (a refusal is said at once), queues a missing image, one job, one pack at a time;
  - the dispatcher's hold: a start waits for its toolchain ("waiting for toolchain <pack>"), is released when the host says ready, and says it
    failed (told to the owner) after `packs.warm_timeout_min` or when the warm-up failed;
  - what the agent sees when its call meets a missing image: "being prepared ... wait and retry, do not install it yourself".
"""
import fcntl
import os
import sys

import conftest
import pytest

REPO = conftest.REPO_ROOT
APP_HOST = os.path.join(REPO, "devtools-stacks", "app-host-scripts")
PACKS = os.path.join(APP_HOST, "toolchains")
sys.path.insert(0, APP_HOST)
import packdemand  # noqa: E402
import rigpacks  # noqa: E402

import rigcore.common.ondemand as ondemand  # noqa: E402
import rigcore.common.prompts as prompts  # noqa: E402
import rigcore.dispatcher.explain as explain  # noqa: E402
import rigcore.dispatcher.warmup as warmup  # noqa: E402
import rigcore.panel.holds as holds  # noqa: E402

NOW = 1_800_000_000
DAY = 86400
ROOMY = 60.0                      # GB free: no space refusal


@pytest.fixture(autouse=True)
def _host(monkeypatch, tmp_path):
    monkeypatch.setenv("RIG_TOOLCHAINS", PACKS)
    monkeypatch.setenv("RIG_PACKS_DEMAND", str(tmp_path / "demand"))
    monkeypatch.setenv("SK_IMAGE_LOCKDIR", str(tmp_path))
    monkeypatch.setenv("RIG_NEEDED_FILE", str(tmp_path / "trees" / ".needed"))
    os.makedirs(str(tmp_path / "trees"))
    monkeypatch.setenv("RIG_PACKS_STATE", str(tmp_path / "state"))
    monkeypatch.setattr(packdemand, "job_alive", lambda: True)          # no systemd here: a queued record's job is taken to be there


def _packs():
    return {n: p for n, p in rigpacks.packspec.installed().items() if not p.get("broken")}


def _needed(last_by_pack, asof=NOW, grace=3):
    text = "asof=%d\ngrace_days=%d\n" % (asof, grace) + "".join("toolchain %s last=%d by=-\n" % (n, at) for n, at in last_by_pack.items())
    return packdemand.parse_needed(text)


# ---- the rig publishes, the app host enforces --------------------------------------------------------------------------------------

def test_the_rig_publishes_every_pack_with_when_it_was_last_needed_and_the_pinned_ones_as_needed_now():
    state = {}
    needs = {"toolchain": {"flutter344": ["kontrl-mobile/t2"]}}
    text = warmup.needed_text(needs, state, NOW, known=["flutter344", "go127", "node22", "php83"])
    got = packdemand.parse_needed(text)
    assert got["asof"] == NOW and got["grace_days"] == 3
    assert {n: r["last"] for n, r in got["toolchain"].items()} == {"flutter344": NOW, "go127": NOW, "node22": NOW, "php83": NOW}, \
        "go127 was never needed: dated from the first pass that saw it, so nothing is evicted the day this ships"
    assert got["toolchain"]["node22"]["by"] == "pinned" and got["toolchain"]["flutter344"]["by"] == "kontrl-mobile/t2"
    later = packdemand.parse_needed(warmup.needed_text({}, state, NOW + 5 * DAY, known=["flutter344", "go127", "node22", "php83"]))
    assert {n: r["last"] for n, r in later["toolchain"].items()} == {"flutter344": NOW, "go127": NOW, "node22": NOW + 5 * DAY, "php83": NOW + 5 * DAY}


def test_a_pack_needed_within_the_grace_is_kept_and_one_idle_past_it_is_evicted():
    needed = _needed({"node22": NOW, "php83": NOW, "go127": NOW - 2 * DAY, "flutter344": NOW - 4 * DAY})
    evict, kept = packdemand.plan_evictions(_packs(), needed, NOW, set(), set())
    assert evict == [("flutter344", "no active task needed it for 4.0 days (kept 3 days)")]
    assert "needed 48.0 h ago" in kept["go127"] and "needed 0.0 h ago" in kept["node22"]
    evict, kept = packdemand.plan_evictions(_packs(), _needed({"node22": NOW}), NOW, set(), set())
    assert evict == [] and kept["go127"] == "the rig does not list it", "a pack the rig does not list is never evicted"


def test_an_image_a_container_uses_running_or_stopped_or_a_stack_names_is_never_evicted():
    packs = _packs()
    idle = _needed({n: NOW - 30 * DAY for n in packs})
    tag = rigpacks.tag("go127")
    evict, kept = packdemand.plan_evictions(packs, idle, NOW, {tag}, set())
    assert "go127" not in dict(evict) and "a container uses it" in kept["go127"]
    # the demo stacks (stopped: no container at all) name the php pack's stable name in their compose files
    evict, kept = packdemand.plan_evictions(packs, idle, NOW, set(), {"rig-php-demo:8.3"})
    assert "php83" not in dict(evict) and kept["php83"] == "a stack file names it"
    evict, kept = packdemand.plan_evictions(packs, idle, NOW, set(), set(), warming={"flutter344"})
    assert kept["flutter344"] == "it is being prepared"


def test_the_gc_counts_stopped_containers_and_the_name_a_container_was_created_from():
    gc = conftest._load_module_from_path(os.path.join(APP_HOST, "rig-apphost-gc"), "rig_apphost_gc_demand", {})
    rows = [{"id": "i1", "tags": ["rig-php83:abc", "rig-php-demo:8.3"], "tagged": 0, "size": 1, "project": ""},
            {"id": "i2", "tags": ["rig-go127:def"], "tagged": 0, "size": 1, "project": ""}]
    box = [{"id": "c1", "image": "i1", "created_from": "rig-php-demo:8.3", "state": "exited", "project": "foundation", "name": "x"},
           {"id": "c2", "image": "old-id", "created_from": "rig-node22:52b90476ef42", "state": "exited", "project": "", "name": "y"}]
    assert gc.used_refs(rows, box) == {"rig-php83:abc", "rig-php-demo:8.3", "rig-node22:52b90476ef42"}
    refs = {"rig-php83:abc", "rig-php-demo:8.3", "rig-go127:def"}
    assert gc.plan_idle_pack_images(rows, box, refs, [], set(), set()) == ["rig-go127:def"]
    assert gc.plan_idle_pack_images(rows, [], refs, ["rig-go127*"], set(), {"rig-php-demo:8.3"}) == ["rig-php83:abc"]


def test_a_missing_or_stale_needed_file_evicts_nothing(tmp_path):
    evict, kept = packdemand.plan_evictions(_packs(), _needed({"go127": 0}, asof=NOW - 7 * 3600), NOW, set(), set())
    assert evict == [] and "7.0 h old" in kept["*"]
    evict, kept = packdemand.plan_evictions(_packs(), packdemand.read_needed(str(tmp_path / "absent")), NOW, set(), set())
    assert evict == [] and "missing" in kept["*"]
    assert packdemand.parse_needed("toolchain go127 last=1\n") == {}, "no asof: no file"


def test_the_gc_evicts_under_the_packs_build_lock_and_leaves_a_pack_a_build_holds():
    holder = open(rigpacks.lock_path("go127"), "a+")
    fcntl.flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        assert packdemand.try_pack_lock("go127") is None
        mine = packdemand.try_pack_lock("flutter344")
        assert mine is not None
        mine.close()
    finally:
        holder.close()
    assert rigpacks.lock_path("go127").endswith("/sk-image-go127.lock")


def test_what_goes_with_an_evicted_pack_spares_what_a_kept_pack_names():
    packs = _packs()
    refs = packdemand.evict_refs(["flutter344"], packs)
    assert rigpacks.tag("flutter344") in refs
    assert not refs & rigpacks.packspec.keep_refs({n: p for n, p in packs.items() if n != "flutter344"})
    assert packdemand.cache_volumes(["go127"], ["rigcache_go127_gomod", "rigcache_go127_gobuild_u10001", "rigcache_go1_x", "nodedeps_pie-js"]) == \
        ["rigcache_go127_gobuild_u10001", "rigcache_go127_gomod"]


# ---- prewarm -----------------------------------------------------------------------------------------------------------------------

def test_the_prewarm_queues_one_warm_up_for_what_is_missing(monkeypatch):
    here = {rigpacks.tag("node22")}
    monkeypatch.setattr(rigpacks, "has_image", lambda ref: ref in here)
    spawned = []
    lines = packdemand.prewarm(["node22", "go127", "nosuch"], now=NOW, spawn=lambda: spawned.append(1), free_gb=ROOMY)
    said = ondemand.parse_need_answer("\n".join(lines))
    assert said[("toolchain", "node22")]["state"] == "ready"
    assert said[("toolchain", "go127")]["state"] == "warming" and said[("toolchain", "go127")]["started"] == NOW
    assert said[("toolchain", "nosuch")]["state"] == "unknown"
    assert spawned == [1]
    lines = packdemand.prewarm(["go127"], now=NOW + 180, spawn=lambda: spawned.append(2), free_gb=ROOMY)
    assert "state=warming" in lines[0] and spawned == [1], "the next pass: still warming, no second job"


def test_the_space_check_comes_before_any_hold_and_its_refusal_is_said_at_once(monkeypatch):
    monkeypatch.setattr(rigpacks, "has_image", lambda ref: False)
    spawned = []
    lines = packdemand.prewarm(["flutter344"], now=NOW, spawn=lambda: spawned.append(1), free_gb=8.1)
    said = ondemand.parse_need_answer("\n".join(lines))[("toolchain", "flutter344")]
    assert said["state"] == "failed" and said["why"].startswith("the disk floor refuses it: 8.1 GB free") and spawned == []
    packs = _packs()
    assert packdemand.space_refusal(packs["node22"], free_gb=8.1) == "", "a built-in pack keeps the critical floor (5 GB)"
    assert "disk floor" in packdemand.space_refusal(packs["node22"], free_gb=5.1)


def test_the_warm_job_builds_the_queued_packs_one_at_a_time_and_records_a_failure(monkeypatch):
    built = set()
    monkeypatch.setattr(rigpacks, "has_image", lambda ref: ref in built)
    packdemand.queue_warm([_packs()["go127"], _packs()["flutter344"]], NOW, spawn=lambda: None, free_gb=ROOMY)
    order = []

    def build(pack):
        order.append(pack["name"])
        if pack["name"] == "flutter344":
            return False, "the flutter344 image could not be built: apt"
        built.add(rigpacks.tag(pack["name"]))
        return True, ""
    clock = iter(range(NOW, NOW + 1000, 30))
    assert packdemand.warm_job(now_fn=lambda: next(clock), build=build) == 0
    assert sorted(order) == ["flutter344", "go127"] and len(order) == 2
    assert packdemand.warm_record("go127")["state"] == "ready" and packdemand.warm_record("go127")["took_s"] >= 1
    failed = packdemand.warm_record("flutter344")
    assert failed["state"] == "failed" and "could not be built" in failed["why"]
    flutter = _packs()["flutter344"]
    assert packdemand.pack_state(flutter, failed["finished"] + 60)["state"] == "failed", "not queued again on the next pass"
    assert packdemand.pack_state(flutter, failed["finished"] + packdemand.WARM_RETRY_S + 1)["state"] == "missing"


def test_the_warm_job_builds_under_the_hosts_exclusive_heavy_lock():
    text = open(os.path.join(APP_HOST, "packdemand.py"), encoding="utf-8").read()
    assert 'slotenv.heavy_acquire("rigpack-warm:%s" % pack["name"], mode="x")' in text and "slotenv.heavy_release(ticket)" in text


# ---- what the agent sees -----------------------------------------------------------------------------------------------------------

def test_a_room_call_on_a_missing_image_queues_the_warm_up_and_is_told_to_wait_not_to_install(monkeypatch):
    monkeypatch.setattr(rigpacks, "has_image", lambda ref: False)
    monkeypatch.setattr(packdemand, "space_refusal", lambda pack, free_gb=None: "")
    spawned = []
    said = packdemand.cold_answer("node", now=NOW, spawn=lambda: spawned.append(1))
    assert said.startswith("toolchain node22 is being prepared (started ") and "typical 10 min" in said
    assert "wait and retry, do not install it yourself or work around it" in said and spawned == [1]
    packdemand.write_warm("node22", state="failed", finished=NOW, why="the build failed: apt")
    said = packdemand.cold_answer("node22", now=NOW + 60, spawn=lambda: spawned.append(2))
    assert "could not be prepared (the build failed: apt" in said and "do not install it yourself" in said and spawned == [1]
    monkeypatch.setattr(rigpacks, "has_image", lambda ref: True)
    assert packdemand.cold_answer("node22", now=NOW) is None and packdemand.cold_answer("nosuch") is None


def test_sk_run_answers_a_cold_pack_with_that_sentence_and_never_builds_inside_a_call():
    tools = open(os.path.join(APP_HOST, "sk-run-tools.sh"), encoding="utf-8").read()
    verbs = open(os.path.join(APP_HOST, "sk-run-verbs.sh"), encoding="utf-8").read()
    host = open(os.path.join(APP_HOST, "sk-run-host.sh"), encoding="utf-8").read()
    main = open(os.path.join(APP_HOST, "sk-run"), encoding="utf-8").read()
    assert '"$RIG_PACKS_PY" ready "$name"' in tools and '"$RIG_PACKS_PY" ensure "$name"' not in tools
    assert '[ "$tib_rc" != 3 ] || deny' in tools
    assert '"$RIG_PACKS_PY" ready "${su_found%%@*}"' in verbs
    # lint/validate: no more silent fallback to the bare base image for a family the paths need
    assert '"$RIG_PACKS_PY" ref php' not in verbs and 'validate_image php "$vneed_php"' in verbs and '[ "$vi_rc" != 3 ] || deny' in verbs
    assert "warm) verb_warm ;;" in main and "verb_warm() {" in host and '"$RIG_PACKS_PY" prewarm "$arg"' in host
    assert "packdemand.py" in open(os.path.join(REPO, "rig", "rig-ship"), encoding="utf-8").read()


def test_the_room_prompt_says_to_wait_for_a_toolchain_being_prepared():
    """The always-on workspace rules every room reads (the brief itself is held to 300 words and is full): one line where installing is
    forbidden, and the DENIED rule no longer reads the warm-up answer as a refused shell syntax."""
    for path in ("devtools-stacks/oh-skills/01-workspace.md.tmpl", "devtools-stacks/openhands-canvas/skills/01-workspace.md"):
        text = open(os.path.join(REPO, path), encoding="utf-8").read()
        assert "A call that says a toolchain is being prepared: wait and retry it; never install it yourself." in text
        assert "A `DENIED: toolchain ... is being prepared` is not a refusal: wait and retry the same call." in text
    assert "toolchain" not in prompts.RUN_THEM, "the 300-word brief is unchanged"


# ---- the dispatcher: what is needed, the hold, its release and its timeout ---------------------------------------------------------

def test_the_needed_resources_are_the_active_tasks_projects_packs_by_kind():
    got = ondemand.needed_resources([("components/pie-js", "t1"), ("kontrl-mobile", "t2"), ("components/pie-js", "t3"), ("broken", "t4")],
                                    {"toolchain": lambda p: {"components/pie-js": ["node22"], "kontrl-mobile": ["flutter344"]}[p]})
    assert got == {"toolchain": {"node22": ["components/pie-js/t1", "components/pie-js/t3"], "flutter344": ["kontrl-mobile/t2"]}}


def _wire(monkeypatch, answers, holds_it=True):
    monkeypatch.setitem(warmup.RESOLVERS, "toolchain", lambda p: ["flutter344"] if p == "kontrl-mobile" else [])
    monkeypatch.setitem(warmup.HOLDS, "toolchain", lambda p: holds_it)
    told = []
    monkeypatch.setattr(explain, "tell", lambda text, **k: told.append((text, k.get("kind"))))
    asked = []

    def ask(command):
        asked.append(command)
        return True, answers.pop(0) + "\n---EXIT:0---\n"
    return ask, asked, told


KNOWN = ["flutter344", "go127", "node22", "php83"]


def test_a_start_waits_for_its_toolchain_and_is_released_when_it_is_ready(monkeypatch):
    state = {}
    ask, asked, _told = _wire(monkeypatch, ["toolchain flutter344 state=warming started=%d typical_s=540 why=-" % NOW,
                                            "toolchain flutter344 state=ready started=%d typical_s=540 why=-" % NOW])
    warmup.report_pass([("kontrl-mobile", "t2")], state, True, ask=ask, now=NOW, known=KNOWN)
    assert asked == ["warm toolchain flutter344"]
    published = packdemand.read_needed(warmup.needed_file())
    assert published["asof"] == NOW and published["toolchain"]["flutter344"]["by"] == "kontrl-mobile/t2"
    why = warmup.warm_hold("kontrl-mobile", "t2", state, True, now=NOW + 60)
    assert why.startswith("waiting for toolchain flutter344: being prepared since ") and "(typical 9 min)" in why
    assert explain.hold_code(why) == "resource_warming" and holds.line("resource_warming", why)
    assert state[warmup.WAIT_KEY] == {"toolchain/flutter344": NOW + 60}
    warmup.report_pass([("kontrl-mobile", "t2")], state, True, ask=ask, now=NOW + 180, known=KNOWN)
    assert warmup.warm_hold("kontrl-mobile", "t2", state, True, now=NOW + 600) == "" and state[warmup.WAIT_KEY] == {}


def test_a_warm_up_past_the_timeout_or_a_failed_one_holds_with_its_reason_and_tells_the_owner(monkeypatch):
    state = {}
    ask, _asked, told = _wire(monkeypatch, ["toolchain flutter344 state=warming started=%d typical_s=540 why=-" % NOW,
                                            "toolchain flutter344 state=failed started=%d typical_s=540 why=the disk floor refuses it: 8.1 GB free" % NOW])
    warmup.report_pass([("kontrl-mobile", "t2")], state, True, ask=ask, now=NOW, known=KNOWN)
    assert "being prepared" in warmup.warm_hold("kontrl-mobile", "t2", state, True, now=NOW)
    late = warmup.warm_hold("kontrl-mobile", "t2", state, True, now=NOW + 46 * 60)
    assert ": not ready - its warm-up has not finished in 46 min" in late and explain.hold_code(late) == "resource_failed"
    warmup.report_pass([("kontrl-mobile", "t2")], state, True, ask=ask, now=NOW + 47 * 60, known=KNOWN)
    failed = warmup.warm_hold("kontrl-mobile", "t2", state, True, now=NOW + 47 * 60)
    assert failed == "waiting for toolchain flutter344: not ready - the disk floor refuses it: 8.1 GB free; the app host retries it"
    assert holds.line("resource_failed", failed) and [k for _t, k in told] == ["warm-toolchain-flutter344"] * 2


def test_an_application_a_dry_run_or_a_silent_app_host_holds_nothing(monkeypatch):
    state = {}
    ask, _asked, _told = _wire(monkeypatch, ["toolchain flutter344 state=warming started=%d typical_s=540 why=-" % NOW], holds_it=False)
    warmup.report_pass([("kontrl-mobile", "t2")], state, True, ask=ask, now=NOW, known=KNOWN)
    assert warmup.warm_hold("kontrl-mobile", "t2", state, True, now=NOW) == "", "an application's suites run in its own stack"
    os.remove(warmup.needed_file())
    ask, asked, _told = _wire(monkeypatch, ["toolchain flutter344 state=warming started=%d typical_s=540 why=-" % NOW])
    warmup.report_pass([("kontrl-mobile", "t2")], state, False, ask=ask, now=NOW, known=KNOWN)
    assert asked == [], "a dry run starts no build"
    assert packdemand.read_needed(warmup.needed_file())["toolchain"]["flutter344"]["by"] == "kontrl-mobile/t2", "but it publishes what is needed"
    assert warmup.warm_hold("kontrl-mobile", "t2", state, False, now=NOW) == ""
    warmup.report_pass([("kontrl-mobile", "t2")], state, True, ask=lambda command: (False, "ssh: connect timed out"), now=NOW, known=KNOWN)
    assert warmup.warm_hold("kontrl-mobile", "t2", state, True, now=NOW) == ""


def test_the_settings_are_registered_with_safe_defaults():
    import rigcore.common.settings as settings
    assert settings.BY_KEY["packs.idle_evict_days"].default == 3 and settings.BY_KEY["packs.warm_timeout_min"].default == 45
    assert settings.get("packs.pinned") == "node22, php83" and warmup.pinned_packs() == ["node22", "php83"]


# ---- review fixes (integration branch, 2026-11-25) ------------------------------------------------------------------------------------

def test_the_warm_job_does_not_hold_the_heavy_lock_while_validate_runs_its_suites(monkeypatch):
    """validate() takes the heavy lock per suite on a new fd of the same file: held here too it would wait out its own queue timeout."""
    import types
    import packrun
    held = []
    stub = types.ModuleType("slotenv")
    stub.heavy_acquire = lambda label, mode="s", **k: held.append(label) or label
    stub.heavy_release = lambda ticket: held.remove(ticket)
    monkeypatch.setitem(sys.modules, "slotenv", stub)
    monkeypatch.setattr(packdemand, "space_refusal", lambda pack, free_gb=None: "")
    built = []
    monkeypatch.setattr(rigpacks, "ensure", lambda name, log=None: built.append((name, list(held))) or "img")
    monkeypatch.setattr(packrun, "validated", lambda pack: None)
    seen = []
    monkeypatch.setattr(packrun, "validate", lambda name, notify_fail=True, gc=True: seen.append(list(held)) or (True, ""))
    assert packdemand.build_one(_packs()["go127"]) == (True, "")
    assert built == [("go127", ["rigpack-warm:go127"])], "the build itself runs under the exclusive lock"
    assert seen == [[]] and held == [], "validate runs with the lock released"


def test_a_heavy_lock_timeout_ends_the_record_failed_not_stuck_building(monkeypatch):
    import types
    stub = types.ModuleType("slotenv")

    def busy(label, mode="s", **k):
        raise TimeoutError("busy, waiting for a heavy-job slot (1 in use) - timeout after 900s")
    stub.heavy_acquire, stub.heavy_release = busy, lambda ticket: None
    monkeypatch.setitem(sys.modules, "slotenv", stub)
    monkeypatch.setattr(packdemand, "space_refusal", lambda pack, free_gb=None: "")
    ok, why = packdemand.build_one(_packs()["go127"])
    assert not ok and "busy, waiting for a heavy-job slot" in why
    monkeypatch.setattr(rigpacks, "has_image", lambda ref: False)
    packdemand.queue_warm([_packs()["go127"]], NOW, spawn=lambda: None, free_gb=ROOMY)

    def explode(pack):
        raise ValueError("boom")
    assert packdemand.warm_job(now_fn=lambda: NOW + 5, build=explode) == 0
    record = packdemand.warm_record("go127")
    assert record["state"] == "failed" and "boom" in record["why"]


def test_evicting_a_pack_drops_its_deps_stamps_so_the_next_run_runs_deps_again(tmp_path, monkeypatch):
    import packrun
    monkeypatch.setattr(packrun, "STATE", str(tmp_path / "state"))
    stamps = tmp_path / "state" / "stamps"
    for key, name in (("aaaa", "go127-deps"), ("bbbb", "go127-unit"), ("bbbb", "go1-deps"), ("cccc", "node22-deps")):
        (stamps / key).mkdir(parents=True, exist_ok=True)
        (stamps / key / name).write_text("sha\n")
    assert packrun.drop_stamps("go127") == 2
    assert sorted(p.name for p in stamps.glob("*/*")) == ["go1-deps", "node22-deps"], "only that pack's stamps, never a pack whose name is a prefix"
    gc = open(os.path.join(APP_HOST, "rig-apphost-gc"), encoding="utf-8").read()
    assert "packrun.drop_stamps(name)" in gc and gc.index('"volume", "rm"') < gc.index("packrun.drop_stamps(name)")


def _roster(tmp_path, asof, rooms):
    path = tmp_path / "trees" / ".live-rooms"
    path.write_text("asof=%d\n" % asof + "".join(r + "\n" for r in rooms))
    return str(path)


def test_the_gc_keeps_the_packs_of_a_live_rooms_project_whatever_needed_says(tmp_path):
    packs = _packs()
    tree = tmp_path / "trees" / "room-1" / "tool"
    (tree / ".freellm").mkdir(parents=True)
    (tree / ".freellm" / "toolchain").write_text("go127\n")
    (tmp_path / "trees" / "room-gone" / "other" / ".freellm").mkdir(parents=True)
    (tmp_path / "trees" / "room-gone" / "other" / ".freellm" / "toolchain").write_text("flutter344\n")
    roster = _roster(tmp_path, NOW - 60, ["room-1"])
    live = packdemand.live_room_packs(packs, NOW, roster=roster)
    assert list(live) == ["go127"] and "tool" in live["go127"]
    stale = _needed({"go127": 0, "flutter344": 0})                       # both idle for ever by `.needed`
    evict, kept = packdemand.plan_evictions(packs, stale, NOW, set(), set(), live=live)
    assert "go127" not in dict(evict) and "live room" in kept["go127"] and "flutter344" in dict(evict)
    assert packdemand.live_room_packs(packs, NOW + 4 * 3600, roster=roster) is None, "a stale roster names no room"
    assert packdemand.live_room_packs(packs, NOW, roster=str(tmp_path / "absent")) is None


def test_the_off_pass_publishes_needed_so_it_does_not_age(monkeypatch):
    state = {}
    warmup.publish_idle(state, now=NOW, known=KNOWN)
    got = packdemand.read_needed(warmup.needed_file())
    assert got["asof"] == NOW and set(got["toolchain"]) == set(KNOWN)
    text = open(os.path.join(REPO, "devtools-stacks", "host-scripts", "rig-autodispatch"), encoding="utf-8").read()
    assert text.index("the switch is off. Nothing else was read.") < text.index("_warmup.publish_idle(state)") < text.index("write_state(state)", text.index("_warmup.publish_idle(state)"))


def test_a_silent_app_host_keeps_the_holds_and_their_start_times(monkeypatch):
    state = {}
    ask, _asked, _told = _wire(monkeypatch, ["toolchain flutter344 state=warming started=%d typical_s=540 why=-" % NOW])
    warmup.report_pass([("kontrl-mobile", "t2")], state, True, ask=ask, now=NOW, known=KNOWN)
    warmup.warm_hold("kontrl-mobile", "t2", state, True, now=NOW)
    assert state[warmup.WAIT_KEY] == {"toolchain/flutter344": NOW}
    warmup.report_pass([("kontrl-mobile", "t2")], state, True, ask=lambda command: (False, "ssh: timed out"), now=NOW + 600, known=KNOWN)
    assert state[warmup.WAIT_KEY] == {"toolchain/flutter344": NOW}, "no answer: the clock is not reset"
    ask, _asked, _told = _wire(monkeypatch, ["toolchain flutter344 state=ready started=%d typical_s=540 why=-" % NOW])
    warmup.report_pass([("kontrl-mobile", "t2")], state, True, ask=ask, now=NOW + 700, known=KNOWN)
    assert state[warmup.WAIT_KEY] == {}, "an answer that says ready ends the wait"


def test_a_failed_systemd_run_records_failed_with_the_reason_but_a_running_unit_is_fine(monkeypatch):
    monkeypatch.setattr(rigpacks, "has_image", lambda ref: False)
    done = type("Done", (), {"returncode": 1, "stdout": "", "stderr": "Failed to start transient unit"})

    def run_with(unit_state):
        shown = type("Shown", (), {"returncode": 0, "stdout": unit_state + "\n"})
        return lambda argv, **k: done if argv[0] == "systemd-run" else shown
    monkeypatch.setattr(packdemand.subprocess, "run", run_with("inactive"))
    packdemand.queue_warm([_packs()["go127"]], NOW, free_gb=ROOMY)
    record = packdemand.warm_record("go127")
    assert record["state"] == "failed" and "systemd-run exited 1" in record["why"] and "Failed to start" in record["why"]
    monkeypatch.setattr(packdemand.subprocess, "run", run_with("active"))
    packdemand.queue_warm([_packs()["go127"]], NOW + 10, free_gb=ROOMY)
    assert packdemand.warm_record("go127")["state"] == "queued", "the job already running takes the new pack"


def test_a_queued_record_whose_job_is_gone_is_missing_again_at_once(monkeypatch):
    monkeypatch.setattr(rigpacks, "has_image", lambda ref: False)
    pack = _packs()["go127"]
    packdemand.write_warm("go127", state="queued", started=NOW, why="")
    monkeypatch.setattr(packdemand, "job_alive", lambda: False)
    assert packdemand.pack_state(pack, NOW + 30)["state"] == "warming", "just asked: systemd may not show the unit yet"
    assert packdemand.pack_state(pack, NOW + packdemand.JOB_START_GRACE_S + 1)["state"] == "missing", "not after WARM_LIMIT_S"
    monkeypatch.setattr(packdemand, "job_alive", lambda: True)
    assert packdemand.pack_state(pack, NOW + 600)["state"] == "warming"


def test_a_failing_build_is_retried_with_a_doubling_wait_up_to_six_hours_and_a_success_resets_it(monkeypatch):
    built = set()
    monkeypatch.setattr(rigpacks, "has_image", lambda ref: ref in built)
    pack = _packs()["go127"]
    waits = []
    for _n in range(6):
        packdemand.write_warm("go127", state="queued", started=NOW, why="")
        packdemand.warm_job(now_fn=lambda: NOW, build=lambda p: (False, "apt"))
        waits.append(packdemand.retry_s(packdemand.warm_record("go127")))
    assert waits == [1800, 3600, 7200, 14400, 21600, 21600]
    record = packdemand.warm_record("go127")
    assert packdemand.pack_state(pack, record["finished"] + 21599)["state"] == "failed"
    assert packdemand.pack_state(pack, record["finished"] + 21601)["state"] == "missing"

    def good(p):
        built.add(rigpacks.tag("go127"))
        return True, ""
    packdemand.write_warm("go127", state="queued", started=NOW, why="")
    packdemand.warm_job(now_fn=lambda: NOW, build=good)
    assert packdemand.warm_record("go127")["fails"] == 0
    built.clear()
    packdemand.write_warm("go127", state="queued", started=NOW, why="")
    packdemand.warm_job(now_fn=lambda: NOW, build=lambda p: (False, "apt"))
    assert packdemand.retry_s(packdemand.warm_record("go127")) == 1800


def test_a_constraint_with_a_patch_part_admits_the_release_line_it_names():
    allows = rigpacks.packspec.allows
    assert allows(">=3.13.0", "3.13") and allows(">=3.13.0", "3.13.2") and not allows(">=3.14.0", "3.13")
    assert not allows(">3.13.0", "3.13") and allows("<=3.13.0", "3.13") and not allows("<3.13.0", "3.13") and allows("<3.13.1", "3.13")
    assert allows("^3.13.0", "3.13") and allows("3.13", "3.13.4") and not allows("!=3.13", "3.13")
