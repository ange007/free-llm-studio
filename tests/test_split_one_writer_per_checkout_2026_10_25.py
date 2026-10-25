"""One rig write into a checkout at a time (2026-10-25): the panel started five splits at once, three in pie-js; two `merge --ff-only`
raced, HEAD took one commit and the index the other's tree, and every later write into those task files refused "uncommitted edits"."""
import os
import threading
import time

import rigcore.split as split


def test_two_writes_into_one_checkout_never_overlap(tmp_path, monkeypatch):
    os.makedirs(str(tmp_path / ".git"))
    inside, overlap = [], []

    def write(root, scratch_base, key, files, message, rig, author):
        if inside:
            overlap.append(key)
        inside.append(key)
        time.sleep(0.3)
        inside.remove(key)
        return "sha-" + key, ""

    monkeypatch.setattr(split, "_commit_files_unlocked", write)
    got = []
    threads = [threading.Thread(target=lambda k=k: got.append(split.commit_files(str(tmp_path), str(tmp_path), k, {}, "m")))
               for k in ("a", "b", "c")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert overlap == [] and sorted(got) == [("sha-a", ""), ("sha-b", ""), ("sha-c", "")]


def test_a_directory_with_no_git_is_refused_before_any_lock(tmp_path):
    assert split.commit_files(str(tmp_path), str(tmp_path), "k", {}, "m") == ("", "not a git checkout")
