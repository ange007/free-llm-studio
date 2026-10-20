"""2026-10-10, host 109: review findings repeated verbatim round after round (vicus-e2e-60: five rounds on a committed
`test-results/.last-run.json`; pie-js-15/17: the same TS error three rounds; poster-gen-01: tmp_*.php scratch left in the branch).

Pure rules only: the stable finding hash and the `repeat_of` mark, the ladder moving on a repeat, git's quoted paths (the reason a junk
file under a non-ASCII `test-results/` directory was never recognised), and the junk set covering scratch files."""
import rigcore.common.ladder as ladder
import rigcore.findings as findings
import rigcore.gate.hygiene as hygiene
import rigcore.git as git


def f(where, what, sev="blocker"):
    return {"severity": sev, "where": where, "what": what}


def test_the_hash_ignores_the_line_and_the_suggestion_tail():
    a = f("src/types.ts:296", "TS compile fails: Type 'X' is not assignable to type 'Y'. -> change the cast")
    b = f("src/types.ts:310", "TS compile fails: Type 'X' is not assignable to type 'Y' -> use a guard instead")
    assert findings.finding_hash(a) == findings.finding_hash(b)
    assert findings.finding_hash(a) != findings.finding_hash(f("src/other.ts:296", a["what"]))
    assert findings.finding_hash(a) != findings.finding_hash(f("src/types.ts:296", "an unrelated null dereference in the parser"))


def test_a_round_marks_what_an_earlier_round_raised():
    first, repeats, seen = findings.mark_repeats([f("a.ts:1", "boom happens here again")], {}, 1)
    assert repeats == 0 and "repeat_of" not in first[0] and first[0]["hash"]
    second, repeats, seen = findings.mark_repeats(
        [f("a.ts:9", "boom happens here again"), f("b.ts:2", "a different problem entirely")], seen, 2)
    assert repeats == 1 and second[0]["repeat_of"] == 1 and "repeat_of" not in second[1]
    assert findings.mark_repeats([f("a.ts:9", "boom happens here again")], seen, 1)[1] == 0     # the round is not its own repeat


def test_a_repeat_counts_as_one_more_failed_round():
    lad = ["code", "strong"]
    assert ladder.failed_with_repeats(1, 0) == 1 and ladder.failed_with_repeats(1, None) == 1
    assert ladder.pick_lane(lad, {}, 0, set(lad)) == "code"                       # nothing rejected yet: the first rung
    assert ladder.failed_with_repeats(1, 1) == 2                                  # a rejection that repeats an earlier finding is two failed rounds
    assert ladder.pick_lane(lad, {"code": 2}, ladder.failed_with_repeats(1, 1), set(lad)) == "strong"


def test_git_quoted_paths_become_real_names():
    quoted = '"test-results/visual-\\320\\262\\321\\226/error-context.md"'
    assert hygiene.unquote_path(quoted) == "test-results/visual-ві/error-context.md"
    assert hygiene.unquote_path("plain/path.ts") == "plain/path.ts"
    assert hygiene.unquote_path('"a\\tb\\"c"') == 'a\tb"c'
    lines = git.hygiene_junk_lines()
    assert hygiene.path_is_junk(hygiene.unquote_path(quoted), lines)
    assert not hygiene.path_is_junk(quoted, lines)         # what the matcher saw before: the whole reason it was missed


def test_test_artefacts_and_scratch_files_are_junk_and_their_findings_are_not_a_review_round():
    lines = git.hygiene_junk_lines()
    for path in ("test-results/.last-run.json", "playwright-report/index.html", "tmp_probe.php", "a/b/tmp_x.py", ".scratch/p.py"):
        assert hygiene.path_is_junk(path, lines), path
    assert not hygiene.path_is_junk("src/template.php", lines)
    items = [f("test-results/.last-run.json:3", "committed artefact"), f("src/app.ts:5", "real bug"), f("tmp_probe.php", "scratch")]
    kept, dropped = hygiene.drop_junk_findings(items, lines)
    assert [x["where"] for x in kept] == ["src/app.ts:5"] and len(dropped) == 2
