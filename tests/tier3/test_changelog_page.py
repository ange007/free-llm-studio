"""Tier 3: the Changelog page (`/changelog`) in a real browser: a squashed task commit is a row with its task link, a plain commit says "not a task", and the
project filter in the URL fragment narrows the list."""
import subprocess

import test_inbox_page as inbox


def _repo(root, commits):
    (root / "docs" / "TASKS").mkdir(parents=True)
    for args in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
        subprocess.run(["git", "-C", str(root)] + args, check=True, capture_output=True)
    for message in commits:
        subprocess.run(["git", "-C", str(root), "commit", "-q", "--allow-empty", "-m", message], check=True, capture_output=True)


def test_the_changelog_lists_a_task_and_a_plain_commit_and_filters_by_project(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _repo(tmp_path / "projects" / "demo", ["plain start", "demo-1-widget\n\nWidget works\n\nrooms: aaaaaaaa\nbranch: task/demo-1-widget at deadbeef, its commits kept as refs/rig/merged/x/y\n"])
    _repo(tmp_path / "projects" / "other", ["other plain"])
    rs._CACHE.clear()
    context, page = inbox._context(browser, "desk", "light")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base_url + "/changelog", wait_until="networkidle", timeout=20000)
    page.wait_for_selector(".crow", timeout=10000)
    assert page.locator(".crow").count() == 3
    link = page.locator(".crow a.tid[href*='task=demo-1-widget']")
    assert link.count() == 1 and "project=demo" in link.get_attribute("href")
    assert page.locator(".crow", has_text="plain start").inner_text().count("не задача") == 1
    page.goto(base_url + "/changelog#project=other", wait_until="networkidle")
    page.wait_for_function("document.querySelectorAll('.crow').length === 1")
    context.close()
    assert not errors, errors
