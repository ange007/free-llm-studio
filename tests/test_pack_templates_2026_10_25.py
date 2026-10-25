"""Toolchain packs, step s9 (docs/design/2026-10-25-toolchain-packs.md, section 4): templates and their ONE renderer.

What is pinned: every template lints and renders with its defaults into a pack the rig's own lint passes (the parser registry included)
and that carries its fixtures; the flutter template at 3.44.6 with flutter344's pins IS flutter344 (the same suites, run, deps, detection,
fixtures and Dockerfile steps); a form value that is not the template's - a shell fragment, a version off the pattern, a choice off the list,
a field the template does not have - never renders; the names a version makes (node26, php85, go127, python313, rust190, flutter344); the
(family, version) allowlist and the folder name refuse a second pack of the same version; `rig/toolchain new` writes a folder that lints
and refuses what the form refuses. No network: pins are handed in.
"""
import importlib.machinery
import importlib.util
import os
import shutil
import sys
import tomllib

import conftest
import pytest

from rigcore.actions import parsers
from rigcore.common import packspec, packtemplate

PACKS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "toolchains")
TEMPLATES = ("flutter", "go", "node", "php", "python", "rust")
DIGEST = "sha256:" + "a" * 64
COMMIT = "b" * 40


def fake_fetch(want):
    return DIGEST if "image" in want else COMMIT


def spec(name):
    return packtemplate.templates(PACKS)[name]


def rendered(tmp_path, name, given=None):
    tpl = spec(name)
    values, problems = packtemplate.check_values(tpl, given or {})
    assert problems == []
    pins, problems = packtemplate.resolve_pins(tpl, values, fetcher=fake_fetch)
    assert problems == []
    pack = packtemplate.pack_name(tpl, values)
    files = packtemplate.render_pack(tpl, values, pins)
    return pack, files, packtemplate.write_pack(files, str(tmp_path / pack))


def test_the_six_templates_are_there_and_none_is_a_pack():
    assert sorted(packtemplate.templates(PACKS)) == sorted(TEMPLATES)
    assert not any(name.startswith("_") for name in packspec.installed(PACKS))      # a template folder is never read as an installed pack


@pytest.mark.parametrize("name", TEMPLATES)
def test_a_template_lints_and_its_defaults_render_a_pack_that_lints_with_its_fixtures(tmp_path, name):
    assert packtemplate.lint_template(spec(name)) == []
    pack, files, folder = rendered(tmp_path, name)
    assert {"pack.toml", "Dockerfile"} <= set(files)
    assert any(f.startswith("fixture/") for f in files) and any(f.startswith("fixture-red/") for f in files)
    assert not any(f.endswith(".tmpl") for f in files) and "template.toml" not in files
    assert not any("%%" in text for text in files.values()), "a token was left unfilled"
    read = packspec.read_pack(folder)
    assert packspec.lint(read, parsers.names()) == []
    assert read["name"] == pack and read["family"] == spec(name)["family"] and read["default"] is False      # a new version is never the family's default
    assert packspec.tag(read).startswith("rig-%s:" % pack)
    with open(os.path.join(folder, "Dockerfile"), encoding="utf-8") as handle:
        assert "@" + DIGEST in handle.read()                                         # every FROM / COPY --from pinned


@pytest.mark.parametrize("name, version, pack", [("node", "26", "node26"), ("php", "8.5", "php85"), ("go", "1.27.3", "go127"),
                                                 ("python", "3.13", "python313"), ("rust", "1.90", "rust190"), ("flutter", "3.44.6", "flutter344")])
def test_the_name_a_version_makes(name, version, pack):
    values, problems = packtemplate.check_values(spec(name), {"version": version})
    assert problems == [] and packtemplate.pack_name(spec(name), values) == pack


def test_the_flutter_template_at_3_44_6_with_its_pins_is_flutter344(tmp_path):
    installed = packspec.read_pack(os.path.join(PACKS, "flutter344"))
    pins = {"BASE": "sha256:7ff6ba31527b9e336162fa061746c366c4b2032f4d2cff2078bea43f78efe3f8", "FLUTTER_COMMIT": installed["image"]["args"]["FLUTTER_COMMIT"]}
    tpl = spec("flutter")
    values, _ = packtemplate.check_values(tpl, {"version": "3.44.6"})
    got, problems = packtemplate.resolve_pins(tpl, values, given=pins, fetcher=lambda want: pytest.fail("no lookup when pins are given"))
    assert problems == []
    files = packtemplate.render_pack(tpl, values, got)
    made = packspec.read_pack(packtemplate.write_pack(files, str(tmp_path / "flutter344")))
    for key in ("suite", "deps", "detect", "validate", "fixture", "run"):
        assert made[key] == installed[key], key
    assert made["image"]["args"] == installed["image"]["args"] and made["image"]["base"] == installed["image"]["base"]
    assert (made["version"], made["budget_mb"], made["default"]) == (installed["version"], installed["budget_mb"], False)

    def steps(path):
        with open(path, encoding="utf-8") as handle:
            return [line for line in handle.read().splitlines() if not line.startswith("#")]
    assert steps(os.path.join(made["dir"], "Dockerfile")) == steps(os.path.join(installed["dir"], "Dockerfile"))
    for side in ("fixture", "fixture-red"):
        for folder, _dirs, names in os.walk(os.path.join(installed["dir"], side)):
            for leaf in names:
                rel = os.path.relpath(os.path.join(folder, leaf), installed["dir"])
                with open(os.path.join(folder, leaf), "rb") as a, open(os.path.join(made["dir"], rel), "rb") as b:
                    assert a.read() == b.read(), rel


@pytest.mark.parametrize("name, given, said", [
    ("node", {"version": "26; rm -rf /"}, "does not match"),
    ("node", {"version": "$(id)"}, "does not match"),
    ("node", {"version": "26\nRUN curl x"}, "does not match"),
    ("node", {"version": "16"}, "does not match"),
    ("node", {"apt": ["python3", "curl"]}, "not in"),
    ("node", {"apt": "python3,python3"}, "each once"),
    ("node", {"dockerfile": "FROM evil"}, "is not a field"),
    ("go", {"target_os": "darwin"}, "is not one of"),
    ("php", {"extensions": ["pdo_mysql && curl x"]}, "not in"),
    ("python", {"unit": "nose"}, "is not one of"),
    ("flutter", {"version": "3.44.6 "}, ""),                    # surrounding blanks are not part of a value: taken as 3.44.6
])
def test_a_value_that_is_not_the_templates_never_renders(name, given, said):
    values, problems = packtemplate.check_values(spec(name), given)
    if not said:
        assert problems == [] and values["version"] == "3.44.6"
        return
    assert problems and said in " ".join(problems)


def test_the_choices_render_in_the_templates_order_and_only_they(tmp_path):
    _pack, files, _folder = rendered(tmp_path, "node", {"version": "26", "apt": "g++,python3"})
    assert "libxrandr2 python3 g++;" in files["Dockerfile"]
    _pack, files, _folder = rendered(tmp_path / "b", "php", {"version": "8.5", "extensions": ["exif", "pdo_mysql"]})
    assert "pdo_pgsql pgsql zip gd bcmath intl pcntl pdo_mysql exif;" in files["Dockerfile"]
    _pack, files, _folder = rendered(tmp_path / "c", "python", {"version": "3.13", "unit": "unittest"})
    unit = tomllib.loads(files["pack.toml"])["suite"]["unit"]
    assert unit["parser"] == "unittest" and unit["cmd"].startswith(".venv/bin/python -m unittest") and unit["check"] == [{"form": "python -m unittest", "arg": "spec"}]
    _pack, files, _folder = rendered(tmp_path / "d", "go", {"version": "1.27.3", "target_os": "windows"})
    assert tomllib.loads(files["pack.toml"])["run"]["params"]["target_os"]["default"] == "windows"


def test_the_pins_are_what_the_version_names_and_have_their_shape():
    tpl = spec("flutter")
    values, _ = packtemplate.check_values(tpl, {"version": "3.44.6"})
    assert packtemplate.pin_requests(tpl, values) == {"BASE": {"image": "debian:bookworm-slim"},
                                                      "FLUTTER_COMMIT": {"git": "https://github.com/flutter/flutter.git", "tag": "3.44.6"}}
    values, _ = packtemplate.check_values(spec("node"), {"version": "26"})
    assert packtemplate.pin_requests(spec("node"), values) == {"BASE": {"image": "node:26-slim"}}
    pins, problems = packtemplate.resolve_pins(spec("node"), values, fetcher=lambda want: "sha256:nothex")
    assert pins == {} and "is not a sha256 digest" in problems[0]
    pins, problems = packtemplate.resolve_pins(spec("node"), values, fetcher=lambda want: (_ for _ in ()).throw(OSError("no network")))
    assert pins == {} and "could not be pinned: no network" in problems[0]
    pins, problems = packtemplate.resolve_pins(spec("node"), values, given={"BASE": DIGEST})
    assert problems == [] and pins["BASE"]["value"] == "node:26-slim@" + DIGEST and pins["BASE"]["ref"] == "node:26-slim"


def test_the_form_travels_as_one_safe_token():
    token = packtemplate.encode_form("node", {"version": "26", "apt": ["python3"]})
    assert set(token) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
    assert packtemplate.decode_form(token) == {"template": "node", "values": {"version": "26", "apt": ["python3"]}}
    for bad in ("", "a b", "x;id", "A" * 5000, "!!!!"):
        with pytest.raises(packtemplate.Refused):
            packtemplate.decode_form(bad)


def test_a_render_never_overwrites_a_folder(tmp_path):
    (tmp_path / "node26").mkdir()
    with pytest.raises(packtemplate.Refused):
        packtemplate.write_pack({"pack.toml": "x"}, str(tmp_path / "node26"))
    with pytest.raises(packtemplate.Refused):
        packtemplate.write_pack({"../evil": "x"}, str(tmp_path / "other"))


def test_a_token_the_template_does_not_define_is_refused(tmp_path):
    folder = tmp_path / "_templates" / "bad"
    shutil.copytree(os.path.join(PACKS, "_templates", "go"), folder)
    with open(folder / "Dockerfile.tmpl", "a", encoding="utf-8") as handle:
        handle.write("RUN echo %%secret%%\n")
    assert any("%%secret%%" in p for p in packtemplate.lint_template(packtemplate.read_template(str(folder))))


# ---- rig/toolchain new ---------------------------------------------------------------------------------------------------------

def cli(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "path", list(sys.path))                # the tool puts rigcore/common first on the path: undone after the test
    loader = importlib.machinery.SourceFileLoader("rig_toolchain", os.path.join(conftest.REPO_ROOT, "rig", "toolchain"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("rig_toolchain", loader))
    loader.exec_module(module)
    packs = tmp_path / "toolchains"
    shutil.copytree(PACKS, packs)
    monkeypatch.setattr(module, "PACKS", str(packs))
    return module, packs


def test_rig_toolchain_new_writes_a_pack_folder_that_lints(tmp_path, monkeypatch, capsys):
    module, packs = cli(tmp_path, monkeypatch)
    assert module.main(["new", "node26", "--from", "node", "--version", "26", "--set", "apt=python3,make", "--pin", "BASE=" + DIGEST]) == 0
    pack = packspec.read_pack(str(packs / "node26"))
    assert packspec.lint(pack, parsers.names()) == [] and pack["runner"] == "builtin:node"
    assert "wrote" in capsys.readouterr().out
    with open(packs / "node26" / "Dockerfile", encoding="utf-8") as handle:
        assert "FROM node:26-slim@" + DIGEST in handle.read()


@pytest.mark.parametrize("argv, said", [
    (["new", "node22", "--from", "node", "--version", "22"], "already here"),            # (node, 22) is node22's
    (["new", "nodex", "--from", "node", "--version", "26"], "make the pack node26"),
    (["new", "node26", "--from", "node", "--version", "26;id"], "does not match"),
    (["new", "node26", "--from", "nope"], "no template"),
    (["new", "node26", "--from", "node", "--version", "26", "--pin", "BASE=latest"], "is not a sha256 digest"),
])
def test_rig_toolchain_new_refuses_what_the_form_refuses(tmp_path, monkeypatch, argv, said):
    module, packs = cli(tmp_path, monkeypatch)
    with pytest.raises(SystemExit) as stop:
        module.main(argv)
    assert said in str(stop.value)
    assert not (packs / "node26").exists() and not (packs / "nodex").exists()
