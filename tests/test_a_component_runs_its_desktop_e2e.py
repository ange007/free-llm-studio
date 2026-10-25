"""A component with its own Playwright setup runs its DESKTOP e2e through sk-run (2026-10-15).

pie-js has `packages/element/playwright.config.ts` with a desktop, a mobile and a `wrappers` project; the mobile one has killed hosts (an
8 MP fixture at 2.625 dpr is a 55 MP canvas). `sk-run e2e <component> [spec] --in=<tree>` reads the tree's config, passes every project that
is not mobile and never the others. Tier 1: sk-run's own selector (the python in `pw_select`) is run on temp configs; the collected rule
and the allow-lists are read from source. No docker, no browser.
"""
import importlib
import os
import re
import subprocess
import sys

import conftest
import skrun_src

SK_RUN = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "sk-run")

PIE_CONFIG = """import { defineConfig, devices } from '@playwright/test';
const VITEST_FILES = /[\\\\/]__tests__[\\\\/]/;
export default defineConfig({
  testDir: './e2e',
  // a comment about the projects: [ { name: 'ghost', use: { isMobile: true } } ]
  projects: [
    { name: 'desktop', testIgnore: [/wrappers\\.spec\\.ts/, VITEST_FILES], use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 900 } } },
    {
      name: 'mobile',
      testIgnore: [/wrappers\\.spec\\.ts|panels\\.spec\\.ts/, VITEST_FILES],
      use: { ...devices['Pixel 5'], isMobile: false },
    },
    { name: 'wrappers', testMatch: /wrappers\\.spec\\.ts/, use: { ...devices['Desktop Chrome'] } },
  ],
});
"""


def _src():
    return skrun_src.text()


PWSELECT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "pwselect.py")


def _selector():
    """pwselect.py: the one reader of a Playwright config, sk-run's pw_select and proj-test's e2e suites (design D7)."""
    with open(PWSELECT, encoding="utf-8") as fh:
        return fh.read()


def _select(tmp_path, config, package=None, name="packages/element/playwright.config.ts", given=True):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(config, encoding="utf-8")
    (tmp_path / "package.json").write_text(package or "{}", encoding="utf-8")
    out = subprocess.run([sys.executable, "-I", PWSELECT, str(tmp_path)] + ([name] if given else []), capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    lines = out.stdout.splitlines()
    assert lines[0] == "cfg " + name, lines
    return lines[1:]


def test_the_config_is_found_shallowest_first_within_four_levels_outside_node_modules(tmp_path):
    (tmp_path / "node_modules" / "x").mkdir(parents=True)
    (tmp_path / "node_modules" / "x" / "playwright.config.ts").write_text("export default {};")
    (tmp_path / "a" / "b" / "c" / "d").mkdir(parents=True)
    (tmp_path / "a" / "b" / "c" / "d" / "playwright.config.ts").write_text("export default {};")
    got = subprocess.run([sys.executable, "-I", PWSELECT, str(tmp_path)], capture_output=True, text=True, timeout=30).stdout
    assert got.startswith("error ") and "no Playwright config" in got, "five levels down and node_modules are not looked in"
    assert _select(tmp_path, PIE_CONFIG, given=False)[0] == "config", "packages/element is found by itself"
    (tmp_path / "e2e").mkdir()
    (tmp_path / "e2e" / "playwright.config.js").write_text("export default {};")
    shallow = subprocess.run([sys.executable, "-I", PWSELECT, str(tmp_path)], capture_output=True, text=True, timeout=30).stdout
    assert shallow.splitlines()[0] == "cfg e2e/playwright.config.js"


def test_the_desktop_projects_of_pie_js_are_picked_and_the_mobile_one_never(tmp_path):
    got = _select(tmp_path, PIE_CONFIG)
    assert got == ["config", "project desktop", "skip mobile", "project wrappers"]


def test_the_script_is_used_when_its_last_step_is_playwright(tmp_path):
    script = '{"scripts": {"test:e2e": "npm run build && node packages/element/e2e/prepare.mjs && playwright test --config packages/element/playwright.config.ts"}}'
    assert _select(tmp_path, PIE_CONFIG, script)[0] == "script"
    after = '{"scripts": {"test:e2e": "playwright test --config x.ts && node report.mjs"}}'
    assert _select(tmp_path, PIE_CONFIG, after)[0] == "config", "arguments appended after another step would go to that step"


def test_a_project_is_mobile_by_its_settings_even_when_its_name_is_neutral(tmp_path):
    cfg = """export default {
      projects: [
        { name: 'chrome', use: { ...devices['Desktop Chrome'] } },
        { name: 'small', use: { ...devices['iPhone 13'] } },
        { name: 'touchy', use: { hasTouch: true } },
        { name: 'emulated', use: { isMobile: true } },
        { name: 'Tablet-wide', use: {} },
      ],
    };"""
    assert _select(tmp_path, cfg)[1:] == ["project chrome", "skip small", "skip touchy", "skip emulated", "skip Tablet-wide"]


def test_a_config_with_nothing_desktop_is_refused_with_the_reason(tmp_path):
    cfg = "export default { projects: [ { name: 'mobile', use: { ...devices['Pixel 5'] } } ] };"
    got = _select(tmp_path, cfg)
    assert got[-1].startswith("error ") and "mobile" in got[-1]
    unnamed = "export default { projects: [ { use: {} } ] };"
    assert _select(tmp_path, unnamed)[-1].startswith("error ")
    odd = "export default { projects: [ { name: 'a b', use: {} } ] };"
    assert _select(tmp_path, odd)[-1].startswith("error ")


def test_a_config_without_projects_is_one_implicit_project_unless_it_says_mobile(tmp_path):
    assert _select(tmp_path, "export default { testDir: './e2e' };")[1:] == ["implicit"]
    assert _select(tmp_path, "export default { use: { ...devices['Pixel 7'] } };")[-1].startswith("error ")


def test_the_mobile_words_are_the_ones_the_check_rule_holds():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    plan = importlib.import_module("rigcore.common.checkplan")
    words = re.search(r'MOBILE_WORDS = re\.compile\(r"([^"]+)"', _selector()).group(1)
    assert words == plan._MOBILE_WORDS.pattern


def test_sk_run_takes_e2e_for_a_component_only_in_a_room_s_tree_and_under_the_heavy_queue_with_a_memory_cap():
    sk = _src()
    allow = re.search(r"  case \"\$verb\" in\n    ([a-z0-9|-]+)\) : ;;\n    \*\) deny \"'\$app' is a component", sk).group(1).split("|")
    assert "e2e" in allow and "tests" not in allow
    e2e = skrun_src.lib("e2e")
    body = e2e[e2e.index("component_e2e() {"):e2e.index("verb_e2e() {")]
    assert body.index("--in=<tree id>") < body.index("heavy_guard -x") < body.index("tool_mounts") < body.index("docker run")
    assert "--memory 3g --memory-swap 3g" in body and "--shm-size" in body
    assert "docker rm -f" in body and "trap " in body                       # the container goes with the call
    assert "--project=mobile" not in body and "$e2e_projects" in body
    # the e2e case hands a component over before it reaches the compose stack code
    assert "  e2e) verb_e2e ;;\n" in skrun_src.script()
    case = e2e[e2e.index("verb_e2e() {"):]
    assert case.index('if is_component "$app"; then component_e2e; fi') < case.index("e2e_lease_take")


def test_the_e2e_runs_on_the_one_node_image_which_has_the_browser_libraries():
    """2026-10-23: one node image for unit, build and the browser (the node22 pack, the node family's default) - no variant image of its own,
    no second Dockerfile."""
    sk = _src()
    assert "TOOL_VARIANT" not in sk and "TOOL_VARIANT" not in skrun_src.lib("e2e") and "TOOL_IMAGE_NAME" not in sk
    packs = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "toolchains")
    assert not os.path.exists(os.path.join(packs, "node22-e2e")) and "default = true" in open(os.path.join(packs, "node22", "pack.toml")).read()
    with open(os.path.join(packs, "node22", "Dockerfile"), encoding="utf-8") as fh:
        text = fh.read()
    assert "libnss3" in text and "libgbm1" in text and "fonts-dejavu-core" in text


# ------------------------------------------------------------------------------------------ the collected rule

def _collected():
    conftest._reassert_rigcore_path_priority()
    mod = importlib.import_module("rigcore.common.collected")
    mod.forget()
    return mod


def test_a_playwright_spec_under_the_config_s_test_dir_is_collected_not_refused_as_a_vitest_miss(tmp_path):
    c = _collected()
    files = {"package.json": "{}", "vitest.config.ts": "export default { test: { include: ['packages/*/src/**/*.test.ts'] } };",
             "packages/element/playwright.config.ts": PIE_CONFIG, "packages/element/e2e/draw.spec.ts": "",
             "packages/element/e2e/__tests__/stage.spec.ts": "", "packages/core/src/a.ts": "", "packages/core/src/a.test.ts": ""}
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    root = str(tmp_path)
    verdict, why = c.collected_by_runner(root, "packages/element/e2e/new-feature.spec.ts")
    assert verdict is True and "playwright" in why and "packages/element/playwright.config.ts" in why
    assert c.spec_problem("components/pie-js", "packages/element/e2e/new-feature.spec.ts", root) == ""
    # a spec outside its testDir is still vitest's to judge; the vitest-owned __tests__ folder is not claimed
    assert c.collected_by_runner(root, "packages/core/src/__tests__/x.spec.ts")[0] is False
    assert c.playwright_config_for(root, "packages/element/e2e/__tests__/stage.spec.ts") == ""
    assert c.playwright_config_for(root, "packages/element/e2e/notes.md") == ""
