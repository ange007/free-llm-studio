"""`rigcore.common.branchpreview` - the read-only preview of a project's base-branch selection (design 2026-11-27).

A preview is a decision-support object, never a write: it binds the project's identity, the pin's current receipt
(the project's current revision, from `rigcore.common.basepinstore`), the source identity the app host attests
(a safe fingerprint: kind, from, branch and an opaque id - never a URL, a credential's name or a host path), the
exact local head set the app host read, and the ref or SHA the owner is considering, into one object with a
digest. The same digest over the same inputs is the same object; a store that moves (a pin that lands, or an
unpin) changes the revision and so changes the digest, so a preview carried from before the move can never be
applied after it (the ABA receipt).

The app host (`rig-projects branches NAME`) is the one reader of the tree, the mirror and the remote: it reads
the exact local heads with a fresh `for-each-ref refs/heads` by full refname, reads the source's heads from the
mirror's bare repository or from `git ls-remote` (with the credential through GIT_ASKPASS, never in the URL), and
refuses when either read fails. This module does not touch the network or the tree: it takes the host's attested
answer and validates the owner's choice against the exact head set the host read, failing closed when the answer
is missing, malformed, or for another project.
"""
import hashlib
import json

import rigcore.common.basepin as _basepin
import rigcore.common.basepinstore as _basepinstore

NO_PROJECT = "no_project"
UNREADABLE = "unreadable"
NO_DOOR = "no_door"
BAD_REF = "bad_ref"
NOT_A_HEAD = "not_a_head"
AMBIGUOUS = "ambiguous"

# A source identity is attested opaquely (a fingerprint), never by its naming material: a door that still names a
# URL, a credential, or a host mirror is not one this service will bind a digest to.
_SOURCE_LEAK_KEYS = ("url", "cred", "mirror", "token", "password", "secret")


def _refusal(code, why):
    return {"ok": False, "refused": code, "problems": [why]}


def _pin_dict(state, value):
    if state == _basepinstore.PINNED:
        return {"state": state, "branch": value["branch"], "revision": value["revision"]}
    if state == _basepinstore.UNPINNED:
        return {"state": state, "branch": "", "revision": value["revision"]}
    return {"state": state, "branch": "", "revision": None}


def selected(heads, source_heads, ref):
    """Choose `ref` against the exact local head set `heads` ({branch: sha}). Returns (chosen, "") or (None, code).
    chosen = {"ref": ref-as-given, "name": <branch>, "sha": <lowercase hex>, "on_source": True|False|None}."""
    ref = str(ref or "").strip()
    if not ref:
        return None, ""
    if not isinstance(heads, dict):
        return None, NO_DOOR
    if _basepin._is_hex_object_id(ref):
        hits = sorted(name for name, sha in heads.items()
                      if isinstance(sha, str) and sha.lower() == ref.lower())
        if len(hits) == 0:
            return None, NOT_A_HEAD
        if len(hits) > 1:
            return None, AMBIGUOUS
        name = hits[0]
    else:
        if not _basepinstore.valid_branch(ref):
            return None, BAD_REF
        if ref not in heads:
            return None, NOT_A_HEAD
        name = ref
    sha = str(heads[name]).lower()
    if not isinstance(source_heads, dict):
        on_source = None
    else:
        on_source = (name in source_heads and isinstance(source_heads[name], str)
                     and source_heads[name].lower() == sha)
    return {"ref": ref, "name": name, "sha": sha, "on_source": on_source}, ""


def preview(project, ref, answer, read_pin=None):
    if not isinstance(project, str) or not project:
        return _refusal(NO_PROJECT, "no project")
    if read_pin is None:
        read_pin = _basepinstore.read_pin
    try:
        state, value = read_pin(project)
    except (ValueError, TypeError):
        return _refusal(NO_PROJECT, "no such project: %s" % str(project)[:120])
    if not isinstance(answer, dict):
        return _refusal(NO_DOOR, "the app host did not answer")
    if answer.get("ok") is not True:
        code = str(answer.get("refused") or NO_DOOR)
        problems = answer.get("problems")
        why = "; ".join(str(x) for x in problems) if isinstance(problems, list) else str(problems or "")
        return _refusal(code, why or code)
    if answer.get("project") != project:
        return _refusal(NO_PROJECT, "the answer is for another project")
    top_level = answer.get("top_level")
    common_dir = answer.get("common_dir")
    if not isinstance(top_level, str) or not top_level or not isinstance(common_dir, str) or not common_dir:
        return _refusal(NO_DOOR, "the app host did not attest the repository")
    heads = answer.get("heads")
    if not isinstance(heads, dict):
        return _refusal(NO_DOOR, "the app host did not attest the heads")
    if not all(isinstance(k, str) and k and isinstance(v, str) and _basepin._is_hex_object_id(v) for k, v in heads.items()):
        return _refusal(NO_DOOR, "the app host's head attestation is malformed")
    source_heads = answer.get("source_heads")
    if source_heads is not None:
        if not isinstance(source_heads, dict) or not all(isinstance(k, str) and k and isinstance(v, str) and _basepin._is_hex_object_id(v) for k, v in source_heads.items()):
            return _refusal(NO_DOOR, "the app host's source head attestation is malformed")
    source = answer.get("source")
    if not isinstance(source, dict):
        source = {"kind": "local"}
    leaked = sorted(k for k in source if k in _SOURCE_LEAK_KEYS)
    if leaked:
        return _refusal(NO_DOOR, "the app host named its source by %s: it must attest a fingerprint, not the naming"
                          % ", ".join(leaked))
    if state == _basepinstore.UNREADABLE:
        return _refusal(UNREADABLE, "the pin store is unreadable - the preview cannot claim a revision")
    pin = _pin_dict(state, value)
    chosen, code = selected(heads, source_heads, ref)
    if code:
        return _refusal(code, code)
    digest_input = {
        "project": project,
        "pin": pin,
        "source": source,
        "top_level": top_level,
        "common_dir": common_dir,
        "heads": sorted(heads.items()),
        "source_heads": (sorted(source_heads.items()) if source_heads is not None else None),
        "chosen": (sorted(chosen.items()) if chosen else None),
    }
    digest = hashlib.sha1(json.dumps(digest_input, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()[:16]
    return {"ok": True, "preview": {
        "project": project,
        "pin": pin,
        "source": source,
        "top_level": top_level,
        "common_dir": common_dir,
        "heads": heads,
        "source_heads": source_heads,
        "chosen": chosen,
        "digest": digest,
    }}


__all__ = ["NO_PROJECT", "UNREADABLE", "NO_DOOR", "BAD_REF", "NOT_A_HEAD", "AMBIGUOUS",
           "selected", "preview"]
