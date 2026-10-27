"""`rigcore.common.packtemplate` - the ONE renderer of a toolchain pack from a template (toolchain packs design 2026-10-25, section 4, step s9).

A template is a folder `toolchains/_templates/<name>/`: `template.toml` (what a person may choose, what must be pinned), `pack.toml.tmpl`,
`Dockerfile.tmpl` (when the pack builds an image), `fixture/` and `fixture-red/`. Rendering fills `%%token%%` in every `*.tmpl` file (the
suffix is dropped) and copies every other file as it is. The template fixes the base image family and the install steps; a person only picks
the values `[fields]` exposes, each checked against the template (a version against its pattern, a choice against its list): nothing a person
types reaches a Dockerfile, a command or a TOML string unchecked. Pins (`[pins]`) are what a version needs to be reproducible - a base image's
digest, a release tag's commit - resolved from the registry or the repository, never typed.

Three callers, one file: `rig/toolchain new` (the operator writes a pack folder into the repository), the app host's sandbox
(`packsandbox.py`: render, build and validate a candidate in a scratch place) and the panel (checks the form against the same schema before it
asks the app host). Stdlib only; installed beside packspec.py on the app host as /usr/local/lib/packtemplate.py.
"""
import base64
import json
import os
import re
import subprocess
import tomllib
import urllib.parse
import urllib.request

try:
    import rigcore.common.packspec as packspec
except ImportError:                       # the app host: beside packspec.py, imported by bare name
    import packspec  # noqa: F401
try:
    import rigcore.common.filestore as _fs
except ImportError:                       # the app host: filestore.py is installed beside it (/usr/local/lib), imported by bare name
    import filestore as _fs

TEMPLATE_FILE = "template.toml"
TEMPLATES = "_templates"
TOKEN = re.compile(r"%%([A-Za-z][A-Za-z0-9_.]*)%%")
KINDS = ("version", "choice", "multi")
VERSION_SAFE = re.compile(r"^[0-9]{1,4}(\.[0-9]{1,4}){0,2}$")
CHOICE_SAFE = re.compile(r"^[a-z0-9][a-z0-9+._-]{0,40}$")
OPTION_SAFE = re.compile(r"^[^'\n\r]{0,400}$")           # an option's text goes inside a TOML literal string ('...'): no quote, no newline
PIN_KEY = re.compile(r"^[A-Z][A-Z0-9_]{0,31}$")
IMAGE_REF = re.compile(r"^[a-z0-9][a-z0-9._/-]{0,80}:[A-Za-z0-9._-]{1,64}$")
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
GIT_URL = re.compile(r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\.git$")
MAX_FILES, MAX_BYTES, MAX_FORM = 60, 200000, 4096
REGISTRY_ACCEPT = ", ".join(("application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json",
                             "application/vnd.oci.image.manifest.v1+json", "application/vnd.docker.distribution.manifest.v2+json"))


class Refused(ValueError):
    """A template, a value or a pin that cannot be rendered: said, never rendered half."""


def templates_dir(root=None):
    return os.path.join(root or packspec.packs_dir(), TEMPLATES)


def read_template(path):
    """The template in folder `path`: `{name, dir, family, runner, summary, name_pattern, fields, pins}`, or None when it has none."""
    try:
        with open(os.path.join(path, TEMPLATE_FILE), "rb") as handle:
            data = tomllib.loads(handle.read().decode("utf-8"))
    except OSError:
        return None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        return {"name": os.path.basename(path), "dir": path, "broken": str(error)}
    head = data.get("template") or {}
    fields = {}
    for key, raw in (data.get("fields") or {}).items():
        raw = raw if isinstance(raw, dict) else {}
        options = raw.get("options") if isinstance(raw.get("options"), dict) else {}
        choices = list(raw.get("choices") or options)
        fields[key] = {"kind": raw.get("kind", ""), "pattern": raw.get("pattern", ""), "default": raw.get("default"),
                       "choices": choices, "options": options}
    return {"schema": data.get("schema"), "name": os.path.basename(os.path.normpath(path)), "dir": path,
            "family": head.get("family", ""), "runner": head.get("runner", ""), "summary": head.get("summary", ""),
            "name_pattern": head.get("name", ""), "fields": fields, "pins": dict(data.get("pins") or {})}


def templates(root=None):
    """{name: template} of every template folder under `<packs>/_templates/`."""
    base, out = templates_dir(root), {}
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return out
    for name in names:
        spec = read_template(os.path.join(base, name)) if packspec.NAME.fullmatch(name) else None
        if spec is not None:
            out[name] = spec
    return out


def describe(spec):
    """What a form needs of a template, JSON-safe: its fields with their kinds, patterns, defaults and choices (no option bodies)."""
    return {"name": spec["name"], "family": spec.get("family", ""), "runner": spec.get("runner", ""), "summary": spec.get("summary", ""),
            "name_pattern": spec.get("name_pattern", ""),
            "fields": [{"key": key, "kind": f["kind"], "pattern": f["pattern"], "default": f["default"], "choices": f["choices"]}
                       for key, f in spec.get("fields", {}).items()]}


# ---- values -------------------------------------------------------------------------------------------------------------------------
def check_values(spec, given):
    """(values, [problem]): the form's values checked against the template - every field the template declares and nothing else, a version
    against its pattern (and the one safe shape every version has), a choice in its list, a multi a subset of its list. A missing field
    takes its default."""
    given = dict(given or {})
    values, problems = {}, []
    for key in sorted(set(given) - set(spec["fields"])):
        problems.append("%s is not a field of the %s template" % (str(key)[:40], spec["name"]))
    for key, field in spec["fields"].items():
        raw = given.get(key, field["default"])
        if field["kind"] == "version":
            text = str(raw if raw is not None else "").strip()
            if not VERSION_SAFE.fullmatch(text) or not re.fullmatch(field["pattern"] or r"$^", text):
                problems.append("%s %r does not match %s" % (key, text[:40], field["pattern"]))
            values[key] = text
        elif field["kind"] == "choice":
            text = str(raw if raw is not None else "").strip()
            if text not in field["choices"]:
                problems.append("%s %r is not one of %s" % (key, text[:40], ", ".join(field["choices"])))
            values[key] = text
        elif field["kind"] == "multi":
            items = raw if isinstance(raw, (list, tuple)) else [p for p in re.split(r"[,\s]+", str(raw or "")) if p]
            items = [str(i).strip() for i in items]
            bad = [i for i in items if i not in field["choices"]]
            if bad or len(set(items)) != len(items):
                problems.append("%s: %s not in %s (each once)" % (key, ", ".join(i[:40] for i in bad) or "a repeat", ", ".join(field["choices"])))
            values[key] = [c for c in field["choices"] if c in items]      # the template's order: one set of choices renders one way
        else:
            problems.append("%s: unknown field kind %r" % (key, field["kind"]))
    return values, problems


def version_values(values):
    """The values a template may name: the fields, and the version split (`major`, `minor`, `patch`) for names and image tags."""
    parts = (str(values.get("version") or "").split(".") + ["", "", ""])[:3]
    return dict(values, major=parts[0], minor=parts[1], patch=parts[2])


def _template_tokens(spec, values, pins=None):
    """{token: text} a template's files may name: every field (a multi joined by spaces, a choice's option keys as `field.key`), the version
    parts, the pack's name and family, and every pin (`KEY` the pinned reference, `KEY_REF` the reference without its pin)."""
    out = {}
    for key, value in version_values(values).items():
        out[key] = " ".join(value) if isinstance(value, list) else str(value)
        option = (spec["fields"].get(key) or {}).get("options", {}).get(value) if isinstance(value, str) else None
        for sub, text in (option or {}).items():
            out["%s.%s" % (key, sub)] = str(text)
    out["family"] = spec.get("family", "")
    for key, pin in (pins or {}).items():
        out[key], out[key + "_REF"] = pin["value"], pin["ref"]
    return out


def fill_template(text, tokens):
    """`text` with every `%%token%%` filled; Refused naming the first token the template does not define."""
    def one(found):
        if found.group(1) not in tokens:
            raise Refused("%%%%%s%%%% is not a value of this template" % found.group(1))
        return tokens[found.group(1)]
    return TOKEN.sub(one, text)


def pack_name(spec, values):
    """The name of the pack these values make (`node%%major%%` -> node26): the folder and `.freellm/toolchain` name it."""
    name = fill_template(spec.get("name_pattern") or "", _template_tokens(spec, values))
    if not packspec.NAME.fullmatch(name):
        raise Refused("the template names the pack %r, not ^[a-z][a-z0-9]{1,15}$" % name[:40])
    return name


# ---- pins ---------------------------------------------------------------------------------------------------------------------------
def pin_requests(spec, values):
    """{KEY: {"image": ref} | {"git": url, "tag": tag}}: what must be pinned for these values, the references filled."""
    tokens, out = _template_tokens(spec, values), {}
    for key, want in spec.get("pins", {}).items():
        want = want if isinstance(want, dict) else {}
        if "image" in want:
            out[key] = {"image": fill_template(str(want["image"]), tokens)}
        elif "git" in want:
            out[key] = {"git": str(want["git"]), "tag": fill_template(str(want.get("tag", "")), tokens)}
        else:
            out[key] = {}
    return out


def hub_digest(image, timeout=30):
    """The digest a Docker Hub tag points at now (the index of a multi-platform image: what `docker pull` records), by the registry's own
    API with an anonymous pull token. A HEAD on a manifest is not counted as a pull."""
    repo, _colon, tag = image.rpartition(":")
    repo = repo if "/" in repo else "library/" + repo
    query = urllib.parse.urlencode({"service": "registry.docker.io", "scope": "repository:%s:pull" % repo})
    with urllib.request.urlopen("https://auth.docker.io/token?" + query, timeout=timeout) as answer:
        token = json.loads(answer.read().decode("utf-8")).get("token", "")
    request = urllib.request.Request("https://registry-1.docker.io/v2/%s/manifests/%s" % (repo, tag), method="HEAD",
                                     headers={"Authorization": "Bearer " + token, "Accept": REGISTRY_ACCEPT})
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        return answer.headers.get("Docker-Content-Digest", "")


def git_tag_commit(url, tag, timeout=60):
    """The commit a release tag names (the peeled `^{}` line of an annotated tag), by `git ls-remote`."""
    done = subprocess.run(["git", "ls-remote", url, "refs/tags/%s" % tag, "refs/tags/%s^{}" % tag], capture_output=True, text=True,
                          timeout=timeout)
    lines = [line.split() for line in done.stdout.splitlines() if line.strip()]
    peeled = [sha for sha, ref in lines if ref.endswith("^{}")]
    return (peeled or [sha for sha, _ref in lines] or [""])[0]


def fetch_pin(want):
    """The pin of one request: an image's digest or a tag's commit."""
    if "image" in want:
        return hub_digest(want["image"])
    return git_tag_commit(want["git"], want["tag"])


def resolve_pins(spec, values, given=None, fetcher=None):
    """({KEY: {ref, value}}, [problem]). `given` ({KEY: digest or commit}) wins over a lookup (`rig/toolchain new --pin`); `fetcher` is the
    lookup (tests hand in their own). Every pin is checked for its shape whoever gave it."""
    fetcher, given = fetcher or fetch_pin, dict(given or {})
    out, problems = {}, []
    for key, want in pin_requests(spec, values).items():
        ref = want.get("image") or ("%s@%s" % (want.get("git", ""), want.get("tag", "")))
        try:
            got = str(given.get(key) or fetcher(want) or "").strip()
        except Exception as error:                     # noqa: BLE001 - a registry or a network that does not answer is a refusal, said
            problems.append("%s (%s) could not be pinned: %s" % (key, ref, str(error)[:160]))
            continue
        if "image" in want and DIGEST.fullmatch(got):
            out[key] = {"ref": want["image"], "value": "%s@%s" % (want["image"], got), "pin": got}
        elif "git" in want and COMMIT.fullmatch(got):
            out[key] = {"ref": want["tag"], "value": got, "pin": got}
        else:
            problems.append("%s (%s): %r is not a %s" % (key, ref, got[:80], "sha256 digest" if "image" in want else "40-hex commit"))
    return out, problems


# ---- the template itself ------------------------------------------------------------------------------------------------------------
def template_files(spec):
    """[(relative path of the rendered pack, full path in the template, rendered?)]: every file but template.toml, sorted."""
    out = []
    for folder, dirs, files in os.walk(spec["dir"]):
        dirs.sort()
        for name in sorted(files):
            full = os.path.join(folder, name)
            rel = os.path.relpath(full, spec["dir"]).replace(os.sep, "/")
            if rel == TEMPLATE_FILE:
                continue
            out.append((rel[:-len(".tmpl")] if rel.endswith(".tmpl") else rel, full, rel.endswith(".tmpl")))
    return out


def lint_template(spec):
    """[problem] of a template: empty when it can render. Pure on its folder."""
    if spec is None:
        return ["no template.toml"]
    if spec.get("broken"):
        return ["template.toml does not parse: %s" % spec["broken"]]
    out = []
    if spec["schema"] != 1:
        out.append("schema must be 1")
    if not packspec.NAME.fullmatch(spec["family"] or ""):
        out.append("family %r is not a name" % spec["family"])
    if spec["runner"] not in packspec.RUNNERS:
        out.append("runner %r: builtin:node, builtin:php or none" % spec["runner"])
    fields = spec["fields"]
    if (fields.get("version") or {}).get("kind") != "version":
        out.append("a template has a version field (kind = \"version\")")
    for key, field in fields.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,23}", key) or field["kind"] not in KINDS:
            out.append("field %s: a lower-case key and a kind of %s" % (key, ", ".join(KINDS)))
        if field["kind"] == "version" and not field["pattern"]:
            out.append("field %s: a version needs its pattern" % key)
        if field["kind"] in ("choice", "multi"):
            if not field["choices"] or any(not CHOICE_SAFE.fullmatch(str(c)) for c in field["choices"]):
                out.append("field %s: its choices are names (%s)" % (key, CHOICE_SAFE.pattern))
            for option in field["options"].values():
                if not isinstance(option, dict) or any(not OPTION_SAFE.fullmatch(str(v)) for v in option.values()):
                    out.append("field %s: an option's values carry no single quote or newline (they render into '...')" % key)
    for key, want in spec["pins"].items():
        if not PIN_KEY.fullmatch(key) or not isinstance(want, dict) or not ("image" in want or "git" in want):
            out.append("pin %s: an upper-case key and an image or a git repository" % key)
        elif "git" in want and not GIT_URL.fullmatch(str(want["git"])):
            out.append("pin %s: a git pin names an https://github.com/<owner>/<repo>.git" % key)
    values, problems = check_values(spec, {})
    out += ["the defaults: %s" % p for p in problems]
    if not problems:
        try:
            pack_name(spec, values)
            for key, want in pin_requests(spec, values).items():
                if "image" in want and not IMAGE_REF.fullmatch(want["image"]):
                    out.append("pin %s: %r is not an image reference" % (key, want["image"]))
            render_pack(spec, values, {k: {"ref": "x", "value": "x"} for k in spec["pins"]})
        except Refused as why:
            out.append(str(why))
    files = [rel for rel, _full, _t in template_files(spec)]
    if "pack.toml" not in files:
        out.append("the template has no pack.toml.tmpl")
    if not any(f.startswith("fixture/") for f in files) or not any(f.startswith("fixture-red/") for f in files):
        out.append("the template carries fixture/ (green) and fixture-red/ (its red test)")
    return out


def render_pack(spec, values, pins):
    """{relative path: text} of the pack these values make. `values` must be check_values' answer, `pins` resolve_pins'. Every `*.tmpl` is
    filled; the rest is copied. Refused when a file names a token the template does not define or the pack grows past its bounds."""
    tokens = dict(_template_tokens(spec, values, pins), name=pack_name(spec, values))
    out, size = {}, 0
    for rel, full, rendered in template_files(spec):
        with open(full, encoding="utf-8") as handle:
            text = handle.read()
        out[rel] = fill_template(text, tokens) if rendered else text
        size += len(out[rel])
    if len(out) > MAX_FILES or size > MAX_BYTES:
        raise Refused("the rendered pack is %d files, %d bytes: over %d files or %d bytes" % (len(out), size, MAX_FILES, MAX_BYTES))
    return out


def encode_form(template, values):
    """The token a form travels as from the panel to the app host (one sk-run argument): base64url, no padding, of `{template, values}`."""
    raw = json.dumps({"template": template, "values": values}, sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_form(token):
    """`{template, values}` out of a token; Refused when it is not one."""
    if not token or len(token) > MAX_FORM or not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        raise Refused("the form is not a base64url token")
    try:
        form = json.loads(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as error:
        raise Refused("the form does not decode: %s" % str(error)[:80])
    if not isinstance(form, dict) or not isinstance(form.get("values", {}), dict):
        raise Refused("the form is not {template, values}")
    return form


def write_pack(files, target):
    """Write a rendered pack into the folder `target`, which must not exist yet (a pack is never overwritten by a render)."""
    if os.path.exists(target):
        raise Refused("%s already exists" % target)
    for rel, text in sorted(files.items()):
        if rel.startswith(("/", "../")) or "/../" in rel:
            raise Refused("%r leaves the pack folder" % rel)
        path = os.path.join(target, *rel.split("/"))
        _fs.atomic_write(path, text)
    return target


__all__ = ["Refused", "TEMPLATES", "check_values", "decode_form", "version_values", "describe", "encode_form", "fill_template", "lint_template", "pack_name", "pin_requests",
           "read_template", "hub_digest", "render_pack", "resolve_pins", "template_files", "templates", "templates_dir", "write_pack"]
