"""An account's name says what the account is, and a renamed one is moved everywhere (owner, 2026-10-18: the OpenRouter account was filed as
`openrouter-free` although it has a free daily band AND paid credit).

Three halves. The registry: every allowance is its own, no allowance names a band (`-free`), an alias names one account and resolves to it,
and the three copies of the registry agree on it. The reading: `provider_map` takes a former name for the account it names, so a policy or a
store not yet moved keeps working. The move: `allowance-rename` on fixture stores - a dry run changes nothing, `--apply` renames every key,
value and text and merges two entries that became one by one rule, a second `--apply` writes nothing."""
import fcntl
import json
import os
import subprocess
import sys

import pytest
import yaml

import conftest

LITELLM = conftest.GATEWAY_DIR
RIGCORE = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core")
TOOL = os.path.join(LITELLM, "allowance-rename")
REGISTRIES = (os.path.join(LITELLM, "providers-registry.json"), os.path.join(conftest.REPO_ROOT, "docs", "providers-registry.json"),
              os.path.join(conftest.REPO_ROOT, "tests", "golden", "fixture", "providers-registry.json"))

# Where an allowance differs from its id, and why that is not a misleading leftover (audit 2026-10-18). A new difference fails the test: say
# here what the second name tells that the first does not, or make the two one.
DIFFERS = {
    "nvidia_nim": ("nim", "the vendor's product is NIM; the id is LiteLLM's prefix, the allowance the short name every store uses"),
    "opencode": ("opencode-go", "the Go subscription plan; `opencode_zen` is a second, pay-per-use account of the same vendor with its own key"),
    "opencode_zen": ("opencode-zen", "the Zen pay-per-use plan, a separate account from the Go subscription (underscore in the id, hyphen in the allowance)"),
}
FORMER = "openrouter-free"


@pytest.fixture
def pm():
    module = conftest.load_provider_map()
    module.RECHECK_SECONDS = 0
    return module


def _providers(path):
    return json.load(open(path, encoding="utf-8"))["providers"]


# ------------------------------------------------------------------------------------------------ the registry
@pytest.mark.parametrize("path", REGISTRIES, ids=("litellm", "docs", "golden"))
def test_allowances_are_unique_say_what_the_account_is_and_every_alias_resolves(path, tmp_path, monkeypatch):
    providers = _providers(path)
    allowances = [str(p.get("allowance") or p["id"]) for p in providers]
    assert len(allowances) == len(set(allowances)), "two entries share an allowance"
    ids = [str(p["id"]) for p in providers]
    assert not [a for a in allowances if a.endswith("-free")], "an allowance names an account, never a band of it (`openrouter-free` was one account)"
    aliases = [(p, a) for p in providers for a in p.get("aliases") or []]
    names = set(allowances) | set(ids)
    assert len({a for _p, a in aliases}) == len(aliases), "an alias names one account"
    assert not [a for _p, a in aliases if a in names], "an alias is a former name: it is no live allowance or id"
    monkeypatch.setenv("LITELLM_REGISTRY", path)
    module = conftest.load_provider_map()
    module.RECHECK_SECONDS = 0
    for entry, alias in aliases:
        allowance = str(entry.get("allowance") or entry["id"])
        assert module.basket_of(alias) == allowance and module.entry_of(alias)["id"] == entry["id"], alias
        assert module.same_account(alias, entry["id"]) and {alias, allowance, entry["id"]} <= module.account_names(alias)
    assert FORMER in {a for _p, a in aliases} and module.basket_of(FORMER) == "openrouter"


def test_an_allowance_differs_from_its_id_only_where_that_is_said_to_mean_something():
    found = {p["id"]: p.get("allowance") or p["id"] for p in _providers(REGISTRIES[0]) if (p.get("allowance") or p["id"]) != p["id"]}
    assert found == {key: value[0] for key, value in DIFFERS.items()}, "an entry's allowance differs from its id: list it in DIFFERS with the reason"
    openrouter = next(p for p in _providers(REGISTRIES[0]) if p["id"] == "openrouter")
    assert (openrouter.get("allowance") or openrouter["id"]) == "openrouter" and "store_basket" not in openrouter
    assert any(m.get("free_only") for m in openrouter["adapter"]["quota"]["meters"]), "the free band is a meter of the account, not a second account"


def test_the_registry_copies_are_one_file():
    assert open(REGISTRIES[0], "rb").read() == open(REGISTRIES[1], "rb").read()


# ------------------------------------------------------------------------------------------------ reading a former name
def test_a_former_name_is_the_account_it_names_for_every_lookup(pm):
    assert pm.basket_of("openrouter-free") == pm.basket_of("openrouter") == pm.basket_of("openrouter/qwen/x:free") == "openrouter"
    assert pm.store_basket_of_params({"model": "openrouter/x"}) == "openrouter", "the stores file the account under its own name now"
    assert pm.names_of("openrouter-free") >= {"openrouter", "openrouter-free"}
    assert pm.account_names("openrouter") == {"openrouter", "openrouter-free"}
    assert pm.prefix_of("openrouter-free") == "openrouter" and pm.env_of("openrouter-free") == "OPENROUTER_API_KEY"
    assert pm.alias_table() == {"openrouter-free": "openrouter"}
    assert pm.free_band("openrouter") and pm.free_band("openrouter-free") and not pm.free_band("nim"), "a free band is a registry meter, not a `-free` name"


def test_rename_tree_renames_keys_values_and_text_and_merges_what_became_one(pm):
    table = {"old": "new"}
    data = {"old": {"a": 1, "list": ["x"]}, "new": {"a": 2, "b": 3, "list": ["x", "y"]}, "keep": ["old", "new", "old", "z"],
            "text": "old|m", "note": "tried (old) and old-x and bold", 7: "old"}
    stats = {}
    exact = pm.rename_tree(data, table, stats=stats)
    assert exact["new"] == {"a": 2, "b": 3, "list": ["x", "y"]}, "the key already under the new name wins a clash and the other fills what it lacks"
    assert exact["keep"] == ["new", "z"], "list items that became one are one"
    assert exact["text"] == "old|m" and exact["note"] == "tried (old) and old-x and bold" and exact[7] == "new"
    assert stats["merged"] >= 2 and data["old"] == {"a": 1, "list": ["x"]}, "the input is not touched"
    full = pm.rename_tree(data, table, text=True)
    assert full["text"] == "new|m" and full["note"] == "tried (new) and old-x and bold", "a whole name only, never part of a longer one"
    assert pm.rename_tree({"a": 1}, {}) == {"a": 1}
    assert pm.rename_text("direct:old and old-free", table) == "direct:new and old-free"
    assert pm.count_aliases("old old|x (old) old-x", table) == 3


def test_a_policy_not_yet_moved_is_read_under_the_new_name(pm):
    import importlib.util
    spec = importlib.util.spec_from_file_location("lp_alias", os.path.join(LITELLM, "lane_policy.py"))
    sys.path.insert(0, LITELLM)
    lp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lp)
    policy = {"enabled": ["nim", "openrouter-free"], "free_providers": ["openrouter-free"], "capacity": {"openrouter-free": 1000},
              "lanes": {"openrouter-free": {"free": "all", "paid": "last", "order": 2}}, "deny": {"x": {"reason": "openrouter-free said so"}}}
    lp.normalise(policy)
    assert policy["enabled"] == ["nim", "openrouter"] and policy["free_providers"] == ["openrouter"] and policy["capacity"] == {"openrouter": 1000}
    assert "openrouter" in policy["lanes"] and "openrouter-free" not in policy["lanes"]
    assert policy["deny"]["x"]["reason"] == "openrouter-free said so", "a sentence is the owner's text, left as written by the in-memory read"
    assert lp.setting(policy, "openrouter-free", "paid") == "last", "either spelling asks the same account"


# ------------------------------------------------------------------------------------------------ the move
POLICY = """# the policy
enabled:
- nim
- openrouter-free   # the free band
free_providers:
- openrouter-free
- nim
capacity:
  nim: 5
  # the old name's number
  openrouter-free: 1000
  openrouter: 1000
provider_rpm:
  openrouter-free: 20
lanes:
  openrouter-free:
    free: all
    paid: "off"
    owner_set: {free: false, paid: true}
deny:
  gemma:
    reason: ok
    recheck: 'openrouter-free:google/gemma:free answered 429'
"""
WANT_POLICY = {"enabled": ["nim", "openrouter"], "free_providers": ["openrouter", "nim"], "capacity": {"nim": 5, "openrouter": 1000},
               "provider_rpm": {"openrouter": 20},
               "lanes": {"openrouter": {"free": "all", "paid": "off", "owner_set": {"free": False, "paid": True}}},
               "deny": {"gemma": {"reason": "ok", "recheck": "openrouter:google/gemma:free answered 429"}}}
REGISTRY = {"providers": [{"id": "openrouter", "allowance": "openrouter", "aliases": ["openrouter-free"], "prefix": "openrouter/"},
                          {"id": "nvidia_nim", "allowance": "nim", "prefix": "nvidia_nim/"}]}
OLD_ROW = {"big_ok": 1, "big_tries": 1, "big_correct": 1, "big_latency": 3156, "chars": 119323, "when": "2026-10-03 03:23", "tools_ok": True,
           "tools_rate": 1.0, "tools_path": "direct:openrouter-free", "tools_when": "2026-10-03 03:23", "tools_declared": True}
NEW_ROW = {"big_ok": 0, "big_tries": 0, "chars": 119316, "when": "2026-10-15 04:48", "tools_note": "HTTP 429", "tools_path": "direct:openrouter"}
STORES = {
    "quota-state.json": {"nim": {"basket": "nim", "windows": []},
                         "openrouter-free": {"basket": "openrouter-free", "billing": "metered",
                                             "windows": [{"kind": "free band", "free_only": True, "why": "used up (openrouter-free)"}]}},
    "plan-membership.json": {"openrouter-free": {"lanes": {"code": 1}}, "nim": {"lanes": {}}},
    "bench-big.json": {"openrouter-free|a:free": OLD_ROW, "openrouter|a:free": NEW_ROW, "openrouter-free|only-old": dict(OLD_ROW), "nim|n": {"big_ok": 1}},
    "probe.json": {"openrouter-free|p": {"ok": True, "ts": 1700000900}, "openrouter|p": {"ok": False, "ts": 1700000100}, "nim|p": {"ok": True, "ts": 5}},
    "model-catalog.json": {"counts": {"openrouter-free": 2, "openrouter": 1, "nim": 1},
                           "models": {"openrouter-free": [{"id": "f1", "provider": "openrouter-free", "free": True},
                                                          {"id": "f2", "provider": "openrouter-free", "free": True}],
                                      "openrouter": [{"id": "p1", "provider": "openrouter", "free": False}],
                                      "nim": [{"id": "n1", "provider": "nim"}]}},
    "usage.json": {"nothing": "to rename here"},
}


def _world(tmp_path):
    folder = tmp_path / "live"
    folder.mkdir()
    (folder / "providers.yaml").write_text(POLICY, encoding="utf-8")
    (folder / "config.yaml").write_text("model_list: []\n", encoding="utf-8")
    for name, data in STORES.items():
        (folder / name).write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps(REGISTRY), encoding="utf-8")
    return folder, registry


def _snapshot(folder):
    return {name: (open(os.path.join(folder, name), "rb").read(), os.stat(os.path.join(folder, name)).st_mtime_ns) for name in sorted(os.listdir(folder))}


def _run(tmp_path, folder, registry, *args, wait="1"):
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [RIGCORE, os.environ.get("PYTHONPATH")])), LITELLM_CONFIG=str(folder / "config.yaml"),
               LITELLM_POLICY=str(folder / "providers.yaml"), LITELLM_PLAN_LOCK=str(tmp_path / "plan.lock"), LITELLM_PLAN_LOCK_WAIT=wait)
    for name in list(env):
        if name.endswith("_FILE") and name.split("_")[0] in ("QUOTA", "BENCH", "PROBE", "USAGE", "LITELLM"):
            env.pop(name)
    return subprocess.run([sys.executable, TOOL, "--registry", str(registry)] + list(args), capture_output=True, text=True, env=env, timeout=120)


posix_only = pytest.mark.skipif(os.name == "nt", reason="flock and file modes: the gateway is Linux")


@posix_only
def test_a_dry_run_changes_nothing_and_says_what_it_would_rename(tmp_path):
    folder, registry = _world(tmp_path)
    before = _snapshot(folder)
    done = _run(tmp_path, folder, registry)
    assert done.returncode == 0, done.stdout + done.stderr
    assert _snapshot(folder) == before, "nothing is written, nothing is created beside it"
    assert "dry run" in done.stdout and "would be renamed" in done.stdout
    for name in ("policy", "quota-state", "plan-membership", "bench-big", "probe", "model-catalog"):
        assert name in done.stdout, name
    assert "usage" not in done.stdout.replace("name(s)", ""), "a store with no old name in it is not mentioned"


@posix_only
def test_apply_renames_every_key_value_and_text_merges_what_became_one_and_a_second_apply_writes_nothing(tmp_path):
    folder, registry = _world(tmp_path)
    done = _run(tmp_path, folder, registry, "--apply")
    assert done.returncode == 0, done.stdout + done.stderr
    for name in sorted(os.listdir(folder)):
        if ".bak-" not in name and not name.endswith(".lock"):
            assert "openrouter-free" not in open(folder / name, encoding="utf-8").read(), name
    text = (folder / "providers.yaml").read_text(encoding="utf-8")
    assert yaml.safe_load(text) == WANT_POLICY
    assert "# the policy" in text and "# the free band" in text, "the rest of the file's text and comments stay"
    assert (folder / "providers.yaml.bak-allowance-rename").exists()
    load = lambda name: json.load(open(folder / name, encoding="utf-8"))          # noqa: E731
    quota = load("quota-state.json")
    assert set(quota) == {"nim", "openrouter"} and quota["openrouter"]["basket"] == "openrouter"
    assert quota["openrouter"]["windows"][0]["why"] == "used up (openrouter)"
    assert load("plan-membership.json")["openrouter"] == {"lanes": {"code": 1}}
    bench = load("bench-big.json")
    assert set(bench) == {"openrouter|a:free", "openrouter|only-old", "nim|n"}
    merged = bench["openrouter|a:free"]
    assert merged["tools_ok"] is True and merged["tools_path"] == "direct:openrouter" and merged["tools_when"] == "2026-10-03 03:23", \
        "the newest tool verdict that has a verdict (the old record's), text renamed"
    assert merged["big_ok"] == 1 and merged["when"] == "2026-10-03 03:23" and merged["chars"] == 119323, "the newest size measurement that measured"
    assert merged["tools_declared"] is True, "a fact only the other record held is kept"
    assert load("probe.json")["openrouter|p"] == {"ok": True, "ts": 1700000900}, "a probe keeps the later stamp"
    catalogue = load("model-catalog.json")
    assert [r["id"] for r in catalogue["models"]["openrouter"]] == ["p1", "f1", "f2"] and catalogue["counts"] == {"nim": 1, "openrouter": 3}
    assert all(r["provider"] == "openrouter" for r in catalogue["models"]["openrouter"])
    assert os.path.exists(folder / "bench-big.json.bak-allowance-rename") and not os.path.exists(folder / "usage.json.bak-allowance-rename")
    # the second apply: nothing to rename, nothing written - not a byte, not a modification time
    settled = _snapshot(folder)
    again = _run(tmp_path, folder, registry, "--apply")
    assert again.returncode == 0 and "0 name(s)" in again.stdout, again.stdout + again.stderr
    assert _snapshot(folder) == settled
    dry = _run(tmp_path, folder, registry)
    assert "0 name(s) would be renamed" in dry.stdout


@posix_only
def test_a_corrupt_store_is_left_alone_and_said_and_the_others_are_still_moved(tmp_path):
    folder, registry = _world(tmp_path)
    (folder / "health.json").write_text('{"openrouter-free|x": ', encoding="utf-8")
    done = _run(tmp_path, folder, registry, "--apply")
    assert done.returncode == 1, "a file that needs a look is an exit status, not a silent skip"
    assert "not valid JSON - left alone" in done.stdout
    assert (folder / "health.json").read_text(encoding="utf-8") == '{"openrouter-free|x": '
    assert "openrouter-free" not in (folder / "quota-state.json").read_text(encoding="utf-8")


@posix_only
@pytest.mark.parametrize("policy", [
    "capacity: {openrouter-free: 1, openrouter: 2}\n",                                                  # one inline mapping holds both
    "lanes:\n  openrouter-free:\n    free: all\n    paid: 'off'\n  openrouter:\n    free: all\n    paid: all\n",    # money: the owner's two answers differ
    "paused:\n  openrouter-free:\n    retry_after: 2026-10-20\n  openrouter:\n    retry_after: 2026-10-21\n",
    "deny:\n  openrouter-free:\n    reason: a\n  openrouter:\n    reason: b\n",
    "paid:\n  openrouter-free: false\n  openrouter: true\n",
    "capacity:\n  openrouter-free: 1000\n  openrouter: 500\n"])
def test_two_entries_that_differ_stop_the_whole_run_before_anything_is_written(tmp_path, policy):
    folder, registry = _world(tmp_path)
    (folder / "providers.yaml").write_text(policy, encoding="utf-8")
    before = _snapshot(folder)
    for flags in ((), ("--apply",)):
        done = _run(tmp_path, folder, registry, *flags)
        assert done.returncode == 1, (flags, done.stdout + done.stderr)
        assert "left alone:" in done.stdout
        assert _snapshot(folder) == before, "nothing is written, not even the stores that could have been moved"
    assert "refused" in done.stdout and "nothing was written" in done.stdout


@posix_only
def test_two_entries_that_are_equal_are_one_afterwards(tmp_path):
    folder, registry = _world(tmp_path)
    (folder / "providers.yaml").write_text("lanes:\n  openrouter-free: {free: all, paid: 'off'}\n  openrouter: {free: all, paid: 'off'}\n", encoding="utf-8")
    done = _run(tmp_path, folder, registry, "--apply")
    assert done.returncode == 0, done.stdout + done.stderr
    assert yaml.safe_load((folder / "providers.yaml").read_text(encoding="utf-8")) == {"lanes": {"openrouter": {"free": "all", "paid": "off"}}}


@posix_only
def test_a_planner_run_in_progress_is_waited_for_then_refused_and_nothing_is_written(tmp_path):
    folder, registry = _world(tmp_path)
    before = _snapshot(folder)
    with open(tmp_path / "plan.lock", "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        done = _run(tmp_path, folder, registry, "--apply", wait="1")
    assert done.returncode == 3 and "refused" in done.stdout, done.stdout + done.stderr
    assert _snapshot(folder) == before


@posix_only
def test_a_directory_and_an_extra_pair_can_be_given_and_an_unknown_registry_changes_nothing(tmp_path):
    folder, registry = _world(tmp_path)
    (folder / "extra.json").write_text(json.dumps({"x|1": 1, "old-name": 2}), encoding="utf-8")
    done = _run(tmp_path, folder, registry, "--dir", str(folder), "--rename", "old-name=new-name", "--also", str(folder / "extra.json"), "--apply")
    assert done.returncode == 0, done.stdout + done.stderr
    assert json.load(open(folder / "extra.json", encoding="utf-8")) == {"x|1": 1, "new-name": 2}
    none = tmp_path / "none.json"
    none.write_text(json.dumps({"providers": [{"id": "acme", "prefix": "acme/"}]}), encoding="utf-8")
    snap = _snapshot(folder)
    again = _run(tmp_path, folder, none, "--apply")
    assert again.returncode == 0 and "nothing to rename" in again.stdout and _snapshot(folder) == snap


def test_the_bench_field_groups_are_the_planners():
    sys.path.insert(0, LITELLM)
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("allowance_rename_t", TOOL)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    tool = importlib.util.module_from_spec(spec)
    sys.path.insert(0, RIGCORE)
    spec.loader.exec_module(tool)
    source = open(os.path.join(LITELLM, "modelplan", "settings.py"), encoding="utf-8").read()
    for name, mine in (("BIG_TOOL_FIELDS", tool.BENCH_TOOL_FIELDS), ("BIG_SIZE_FIELDS", tool.BENCH_SIZE_FIELDS)):
        start = source.index(name + " = (")
        theirs = eval(source[start + len(name) + 3:source.index(")", start) + 1])        # noqa: S307 - a tuple literal of our own source
        assert tuple(theirs) == tuple(mine), name
