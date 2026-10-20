"""`/cancel` while a topic waits for a new project's name (docs/TASKS/proposed/rig-bridge-2026-10-18-cancel-during-the-new-project-prompt-
is-answered-as-an-unknown-command.md).

The "new project" button asks for a name and ends with "Або /cancel, щоб не створювати". `commands.handle` refused every `/word` that
is not in the command table before `relay_message` (where `/cancel` is understood) could see it: the answer was "unknown command" and
the topic stayed `awaiting == "new_project"`, so the next ordinary message was read as the project's name.
"""
CHAT, THREAD = "1", 7


def _said(bridge, monkeypatch):
    said = []
    monkeypatch.setattr(bridge.module, "say2", lambda chat, thread, text, quiet=False: said.append(text))
    return said


def test_cancel_clears_the_wait_and_answers_cancelled(bridge, monkeypatch):
    m, said = bridge.module, _said(bridge, monkeypatch)
    key = m.bkey(CHAT, THREAD)
    m.set_awaiting(key, "new_project")
    assert m.awaiting(key) == "new_project"
    m.handle(CHAT, "/cancel", THREAD)
    assert said == ["Скасовано."]
    assert not m.awaiting(key), "the topic must stop waiting for a project name, or its next message is taken as one"


def test_cancel_with_nothing_awaited_is_still_an_unknown_command(bridge, monkeypatch):
    m, said = bridge.module, _said(bridge, monkeypatch)
    m.handle(CHAT, "/cancel", THREAD)
    assert len(said) == 1 and said[0].startswith("Невідома команда.")
    assert not m.awaiting(m.bkey(CHAT, THREAD))


def test_another_unknown_word_during_the_prompt_is_still_refused_and_the_wait_stays(bridge, monkeypatch):
    m, said = bridge.module, _said(bridge, monkeypatch)
    key = m.bkey(CHAT, THREAD)
    m.set_awaiting(key, "new_project")
    m.handle(CHAT, "/nonsense", THREAD)
    assert len(said) == 1 and said[0].startswith("Невідома команда.")
    assert m.awaiting(key) == "new_project"


def test_the_wait_of_one_topic_is_not_cancelled_by_another_topic(bridge, monkeypatch):
    m, said = bridge.module, _said(bridge, monkeypatch)
    m.set_awaiting(m.bkey(CHAT, THREAD), "new_project")
    m.handle(CHAT, "/cancel", THREAD + 1)
    assert said[0].startswith("Невідома команда.")
    assert m.awaiting(m.bkey(CHAT, THREAD)) == "new_project"
