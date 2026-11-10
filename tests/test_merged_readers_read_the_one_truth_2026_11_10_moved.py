"""rig-records-2026-10-13-readers-of-merged-move-to-the-git-truth, the last readers (2026-11-10): each one, given a record git proved
merged with no flag set, now answers "merged" - and a tag that says the word `false` is not a yes. What a wrong answer did there:
previewgc kept a merged room's preview, places.ended_reason let a merged room be resumed, nofinish answered a merged room's
ending, the dispatcher counted a merged room against the scheduler and as holding its task, the panel's state showed it open."""
import conftest  # noqa: F401
import rigcore.common.places as places
import rigcore.dispatcher.rooms as rooms
import rigcore.panel.states as states
import rigcore.previewgc as previewgc
import rigcore.supervise.nofinish as nofinish

GIT_ONLY = {"merged_git": True, "merged_via": "git:same"}


def test_previewgc_drops_the_preview_of_a_git_proved_merge():
    assert previewgc.finished_reason(dict(GIT_ONLY, branch="task/x"), {}, {}) == "merged"


def test_a_git_proved_merge_is_an_ended_room_and_a_false_tag_is_not():
    assert places.ended_reason(GIT_ONLY)
    assert places.ended_reason({}, {"mergedgit": "True"})
    assert not places.ended_reason({}, {"merged": "false"})
    assert places.ended_reason({}, {"closed": "true"}), "the other two words still end a room"


def test_nofinish_leaves_a_git_proved_merge_alone():
    assert nofinish.eligible(dict(GIT_ONLY, branch="task/x")) is False


def test_the_dispatcher_reads_a_git_proved_merge():
    assert rooms.room_ended_badly("p", dict(GIT_ONLY, status="error", cid="c1")) == (False, "merged")
    assert rooms.merged_tasks({"c1": dict(GIT_ONLY, task="t", project="p")}) == {("p", "t")}
    assert rooms.merged_tasks({"c1": {"merged": "false", "task": "t", "project": "p"}}) == set()


def test_the_panel_state_of_a_git_proved_merge_is_merged():
    assert states.mergeable_attempt({"room": dict(GIT_ONLY, merge_ok=True)}) is None
