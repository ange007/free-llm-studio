"""The install docs and install.sh describe ANY rig, not the owner's.

SETUP-NEW-RIG.md and its Ukrainian twin used to mix instructions with a journal of one instance: its guest
ids, its private addresses, its projects. A reader on another rig then ran `pct exec <our id>`. Every
instance fact now lives in docs/instance/our-rig-notes.md, and a role gets its id and address from the one
install config (`/etc/rig.conf`, documented in devtools-stacks/host-scripts/rig.conf.example).

This test fails when a guest-id-like literal, a private IP, `serv1` or one of our project names comes back
into the docs or the installer. The names come from tests/setup_doc_denylist.txt. The only file allowed to
hold placeholder values is the config example, and it is checked for names and private IPs but not for ids.
"""
import os
import re

import conftest

ROOT = conftest.REPO_ROOT
DOCS = ["SETUP-NEW-RIG.md", "SETUP-NEW-RIG.uk.md", "install.sh"]
CONFIG_EXAMPLE = "devtools-stacks/host-scripts/rig.conf.example"
NOTES = "docs/instance/our-rig-notes.md"
DENYLIST = os.path.join(os.path.dirname(__file__), "setup_doc_denylist.txt")

PRIVATE_IP = re.compile(
    r"(?<![\d.])(?:10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d{1,3}\.\d{1,3}(?![\d])")
# `CT 104`, `LXC 110`, `VM 105`, `pct exec 109`, `qm guest exec 105`, `--vmids 104,109`: a guest id after a word
# that introduces one, whatever the number is.
GUEST_ID_AFTER_WORD = re.compile(
    r"\b(?:LXC|CT|VM|VMID|vmid|pct\s+(?:exec|enter|status|config|snapshot)|"
    r"qm\s+(?:guest\s+exec|status|snapshot|config)|--vmids|--guests)[=\s]+\d{3,4}\b")


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def _denylist():
    words = []
    with open(DENYLIST, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line and not line.startswith("#"):
                words.append(line)
    return words


def _word_re(word):
    # Not part of a longer word, a version (1.104.0), a range (-c1-110) or a number.
    return re.compile(r"(?<![\w.-])" + re.escape(word) + r"(?![\w])")


def _hits(text, patterns):
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        for label, pattern in patterns:
            match = pattern.search(line)
            if match:
                found.append("%d: %s (%s)" % (number, match.group(0), label))
    return found


def _patterns(with_ids):
    patterns = [("private ip", PRIVATE_IP)]
    for word in _denylist():
        if word.isdigit() and not with_ids:
            continue
        patterns.append(("denylist: " + word, _word_re(word)))
    if with_ids:
        patterns.append(("guest id", GUEST_ID_AFTER_WORD))
    return patterns


def test_the_denylist_is_not_empty():
    words = _denylist()
    assert "serv1" in words and "kontrl" in words and "104" in words


def test_the_install_docs_and_installer_name_no_instance():
    problems = []
    for rel in DOCS:
        for hit in _hits(_read(rel), _patterns(with_ids=True)):
            problems.append("%s:%s" % (rel, hit))
    assert not problems, (
        "instance facts in the universal docs; move them to %s or use a role and a variable from "
        "/etc/rig.conf:\n  %s" % (NOTES, "\n  ".join(problems)))


def test_the_config_example_has_no_private_ip_and_no_instance_name():
    # It may hold placeholder values (that is what it is for), never a real address or a project of ours.
    hits = _hits(_read(CONFIG_EXAMPLE), _patterns(with_ids=False))
    assert not hits, "%s:\n  %s" % (CONFIG_EXAMPLE, "\n  ".join(hits))


def test_the_english_and_ukrainian_docs_have_the_same_sections():
    def headings(rel):
        out = []
        in_code = False
        for line in _read(rel).splitlines():
            if line.startswith("```"):
                in_code = not in_code
            elif not in_code and re.match(r"#{2,3} ", line):
                out.append(len(line.split(" ", 1)[0]))
        return out

    assert headings("SETUP-NEW-RIG.md") == headings("SETUP-NEW-RIG.uk.md"), \
        "the two setup docs differ in their section structure"


def test_the_docs_point_at_the_instance_notes_and_the_config_example():
    for rel in ("SETUP-NEW-RIG.md", "SETUP-NEW-RIG.uk.md"):
        text = _read(rel)
        assert NOTES in text, rel + " does not link " + NOTES
        assert "rig.conf.example" in text, rel + " does not name rig.conf.example"
    assert os.path.exists(os.path.join(ROOT, NOTES))
    assert os.path.exists(os.path.join(ROOT, CONFIG_EXAMPLE))


def test_a_role_is_resolved_through_the_install_config_not_a_typed_id():
    for rel in ("SETUP-NEW-RIG.md", "SETUP-NEW-RIG.uk.md"):
        text = _read(rel)
        assert 'pct exec "$' in text, rel + " has no command that takes a guest id from the config"
        assert "RIG_GATEWAY_CT" in text and "RIG_DEVTOOLS_CT" in text
