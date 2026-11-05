"""`rigcore.common.reviewstrength` - how much a review's word weighs: an approval by a model rated under the review lane's floor does not merge alone.

rig-review-2026-10-20-a-weaker-reviewer-approves-alone. pie-js-40 (2026-10-18) merged on the `ok` of a last-chance reviewer, rated far under the
review lane, over a blocker an earlier and stronger round had raised and that was still in the code: the record held `review_ok` and nothing
said whose it was. Now every landed round records its strength (`note`):

* `strong` - the reviewer's `overall` rating is known, at least the floor of the review lane (`independence.review_floor`: the number the planner
  publishes for the lane in guard.json, else - the file missing or older than a day - the planner's rule over what the gateway serves; no floor, nothing to be under) and not more than
  the author's tolerance under the author's (rig-review-2026-10-21: the model that served the turns the round judged, `author_overall`; unknown, and that clause is not applied;
  rig-review-2026-10-22: the tolerance, `AUTHOR_TOLERANCE` points unless the pick carries another, because the author of most rooms is the top model, no other reaches
  its rating and the author is refused as its own reader - an exact `>=` made every merge of its work the owner's);
* `weak` - the rating is under the floor (`below_floor`), more than the tolerance under the author's (`below_author`), or unknown (`unknown`: the fail-closed side, an unrated
  model is not evidence), or the round carries no pick. The record says which clause made it weak (`review_strength_info.clause`).

The second review's order (`start.second_review`): the best available non-author model at or over `needed_rating`; with none, the AUTHOR'S OWN model as the reader of
a fresh reviewer room (a new conversation, the reviewer's brief and the branch as any reviewer gets them, none of the author's context; `review_second_same` on the
record) and that approval is strong, its clause `SAME_FRESH`; only when neither can run, the owner's card. A FIRST review still prefers a different model.

A weak `no` blocks exactly as any `no` does. A weak `ok` is not merged on: `weak_refusal` is the merge gate's refusal for it (read by the
button, the command, auto-merge and the watchdog alike), and `start.second_review` asks once for a review on a model rated at or above
`needed_rating` (the larger of the floor and the author's rating less the tolerance); with none to ask, the refusal is what the owner reads - the reviewer's model, its
rating against the bar that failed and the findings still open. The owner's overrule (`review_overruled`) is as it always was, and the owner's own merge of a
weak approval is the owner's word on that head (`owner_accepts`, from `merge.policy.owner_merge_allowed`: it makes the approval strong, clause `OWNER`). A round whose pick
carries no `overall` at all was chosen before this was installed: it is not judged (the record is as one from before, `note_strength`).

rig-review-2026-10-24-a-reviewer-answered-by-a-fallback. A reviewer room is sent to a LANE; the pick is judged by the lane's head, the landed round by the
model that answered (`independence.judged_pick`), and a lane's chain falls through to weaker `-fbN` links when its head does not answer. 2026-10-23: three rooms
(pie-js-30 s4, efi-a11y-combobox s1, pie-js-text-styles s1) were sent to heads rated 74.7 and 77 against a bar of 72; every call of those heads failed and a 70.7
link of the same chain answered - the first round AND the second review, both weak, the card the owner's. No lane's chain holds only models at the bar (every one
ends in a weaker or unrated link), so the cure is not at the pick but at the landing: a weak round whose answering model is not the one asked while the asked one
would have cleared the bar (`answered_under_ask`) is not the reviewer's word on the head. The asked model is remembered as one that did not answer the head
(`review_unanswered`, `unanswered_models`: the next pick and `bar_reachable` leave it out) and a second review that landed that way is asked again (`reask_second`),
at most `REASK_MAX` times per head - each time on another model, since each leaves one more out - and only then is it `done` and the owner's.

rig-review-2026-10-26-second-reviews-landed-under-the-bar. 1e09d3a4, 5f91db9d and aa54c740: the second review's pick (the author's own model, fresh, on
the one-shot `lead`/`review-static` lane) reached the bar, the static read did not land, and `start_reviewer`'s agent-pool fallback picked again with
nothing at the bar - the ranking stood and a 61.1 head (bar 72 and 65.6) read the head. It answered as asked, so `answered_under_ask` saw nothing and the
round was `done`. Two rules now, one predicate each: a reader starts a second review only when it reaches the bar (`reaches_bar`, asked by
`second_review` AND by `start_reviewer` for whichever pick it really starts), and a second review counts only when the model that ANSWERED it is
strong (`lands_short`): a weak one is asked again like the fallback case, at most `REASK_MAX` times, then `done` and the card says that every
answer stayed under the bar (`merge.weak_short`).
Pure functions over a record: no I/O."""
import rigcore.common.i18n as _i18n

STRONG, WEAK = "strong", "weak"
BELOW_FLOOR, BELOW_AUTHOR, UNKNOWN = "below_floor", "below_author", "unknown"
SAME_FRESH = "same_model_fresh"     # not a weakness: the clause of a strong approval whose reader is the author's own model, in a room that holds none of the author's context
SAME_FIRST = "same_model_first"   # weak: a FIRST review a lane handed to the author's own model through a fallback link - the author approving its own work
OWNER = "owner_accepted"          # not a weakness: a weak approval the owner merged on (`owner_accepts`) - the owner's word on that head
AUTHOR_TOLERANCE = 5.0    # `overall` points a reviewer may stand under the author's and still count (`tolerance_of`); data: the planner's `lane_floors` entry or RIG_AUTHOR_TOLERANCE override it (`independence.author_tolerance`)
OPEN_SHOWN = 3            # findings the refusal names
REASK_MAX = 2             # times one head's second review is asked again because it was answered under the bar (`reask_second`)
REJECTED_VERDICTS = ("changes", "diagnosis")    # `parked.REJECTED_VERDICTS`; not imported from there (parked imports cause, cause imports refusal, refusal imports this)


def tolerance_of(info):
    """The author tolerance a pick or an info dict carries (`author_tolerance`, points >= 0), else `AUTHOR_TOLERANCE`: a record written before the
    tolerance existed has none and is read with the default."""
    try:
        value = float((info or {}).get("author_tolerance"))
    except (TypeError, ValueError):
        return AUTHOR_TOLERANCE
    return value if value >= 0 else AUTHOR_TOLERANCE


def assess(pick):
    """`{strength, clause, model, rating, floor, floor_source, author_rating, author_tolerance, why}` for a round whose reviewer choice was `pick`
    (`independence.pick_for_task`: `model`, `overall`, `floor`, `floor_source`, `author_overall`, `author_tolerance`, `same_model`). `clause` is why it is
    weak (`BELOW_FLOOR`, `BELOW_AUTHOR`: more than the tolerance under the author's rating, `UNKNOWN`), `SAME_FRESH` when strong and the author's own model
    read it (a second review's last resort: a fresh reviewer room has none of the author's context, only the reviewer's brief), "" otherwise; the floor is read first. `why` is a short English reason, kept on the record."""
    pick = pick if isinstance(pick, dict) else {}
    rating, floor, author = pick.get("overall"), pick.get("floor"), pick.get("author_overall")
    if pick.get("reader_overall") is not None:
        rating = pick["reader_overall"]            # a lane whose head is under the bar, read by its chain's reader at it (`independence.choose_reviewer_lane`)
    tol = tolerance_of(pick)
    out = {"model": str(pick.get("model") or ""), "rating": rating, "floor": floor, "floor_source": str(pick.get("floor_source") or ""),
           "author_rating": author, "author_tolerance": tol, "source": str(pick.get("reviewer_source") or "lane head"),
           "picked_model": str(pick.get("picked_model") or ""), "picked_rating": pick.get("picked_overall")}
    if "answered_other" in pick:
        out["answered_other"] = bool(pick["answered_other"])     # `independence.judged_pick`'s canonical answer: another model than the one asked
    if rating is None:
        return dict(out, strength=WEAK, clause=UNKNOWN, why="the reviewer's rating is unknown" if out["model"] else "the round names no reviewer model")
    if floor is not None and float(rating) < float(floor):
        return dict(out, strength=WEAK, clause=BELOW_FLOOR, why="rated %g, under the review lane's floor %g" % (rating, floor))
    if author is not None and float(rating) < float(author) - tol:
        return dict(out, strength=WEAK, clause=BELOW_AUTHOR, why="rated %g, under the author's %g by more than %g" % (rating, author, tol))
    return dict(out, strength=STRONG, clause=SAME_FRESH if pick.get("same_model") else "", why="rated %g, floor %s, author %s%s" % (
        rating, "%g" % floor if floor is not None else "none", "%g" % author if author is not None else "unknown",
        " (tolerance %g)" % tol if author is not None else ""))


def needed_rating(info):
    """The `overall` rating a second review must reach: the larger of the floor and the author's rating less the tolerance (0 when neither is known)."""
    info = info or {}
    author = info.get("author_rating")
    return max(float(info.get("floor") or 0.0), float(author) - tolerance_of(info) if author is not None else 0.0)


def answered_under_ask(info):
    """True when a weak round is weak only because another model answered it than the one it was asked of: `model` (who answered the reviewer room,
    `independence.judged_pick`) is not `picked_model` (the lane head the room was sent to) and the asked one, rated `picked_rating`, would have cleared the bar
    (`needed_rating`). Such a round is not the reviewer's word on the head: the review did not happen on the asked model (`reask_second`). A round judged by
    its head (a static review, a round with no call known) or one whose asked model was under the bar too is weak as it is. Whether another model answered is
    `answered_other` (`independence.judged_pick`, by the canonical model identity); a record from before it compares the names."""
    info = info or {}
    asked, rating = str(info.get("picked_model") or ""), info.get("picked_rating")
    other = info.get("answered_other")
    other = asked != str(info.get("model") or "") if other is None else bool(other)
    if info.get("strength") != WEAK or not asked or not other or rating is None:
        return False
    return float(rating) >= needed_rating(info)


def lands_short(info, second):
    """True when a weak `ok` round is not the word the bar asks for, so the head is asked again (`reask_second`): a SECOND review (`second`) whose
    answering model is not strong (`info`: `assess` of `independence.judged_pick`, the model that answered, whoever it was asked of - 1e09d3a4 and 5f91db9d
    were answered by the very 61.1 model they were sent to, under bars of 72 and 65.6), or any round answered under the ask (`answered_under_ask`)."""
    info = info or {}
    return bool(second and info.get("strength") == WEAK) or answered_under_ask(info)


def reaches_bar(pick, need, same_ok=False):
    """Whether a reviewer choice (`independence.pick_for_task`: `model`, `overall`, floor, author) may read a head for its second review: a known `overall`
    at or over `need` (`needed_rating`, the record's `review_min_rating`), strong by the rule in force, and not the author's own model unless `same_ok` (the
    second review's last resort, `review_second_same`). The one test of the reader: `start.second_review` asks it of its pick and `start.start_reviewer` of
    the pick it really starts a room for (a static read that did not land and an agent-pool pick that fell back to the ranking are not the pick that was asked)."""
    pick = pick if isinstance(pick, dict) else {}
    return bool(pick.get("model") and pick.get("overall") is not None and float(pick["overall"]) >= float(need or 0.0)
                and assess(pick)["strength"] == STRONG and (same_ok or not pick.get("same_model")))


def unanswered_models(row):
    """The models a reviewer room of the standing approval's head was sent to and that did not answer it (`review_unanswered`, written by `reask_second`), or []
    when there are none or they belong to another head. The next pick (`independence.pick_for_task`) and the wait for a reader (`bar_reachable`) leave them out,
    so the head is not sent to the same failing lane head again."""
    row = row or {}
    got = row.get("review_unanswered") if isinstance(row.get("review_unanswered"), dict) else {}
    head = str(row.get("review_ok_head") or "")
    return [str(m) for m in (got.get("models") or []) if m] if head and str(got.get("head") or "") == head else []


def reask_second(row, head, info, second, now):
    """In place, on a goal record: a weak `ok` of `head` is not the word the bar asks for (`lands_short` of its `info`: answered under the ask, or a second
    review answered under the bar). The asked model is remembered as one not to send this head to again (`review_unanswered`: head, models, asks - it did not
    answer, or it answered under the bar), and when the round was itself a second review (`second`) and fewer than
    `REASK_MAX` were asked again for this head, the second review is `pending` again - its wait starts anew (`review_second_since`) - instead of `done`:
    `start.second_review` asks once more, those models left out. Returns True when it is to be asked again; past the bound the state is left as it is
    (`done`: the refusal is the owner's, and says every answer stayed under the bar, `next_key`)."""
    got = row.get("review_unanswered") if isinstance(row.get("review_unanswered"), dict) else {}
    got = got if str(got.get("head") or "") == str(head) else {}
    models = [str(m) for m in (got.get("models") or []) if m]
    asked = str(info.get("picked_model") or "")
    if asked and asked not in models:
        models.append(asked)
    asks = int(got.get("asks") or 0)
    again = bool(second) and asks < REASK_MAX
    row["review_unanswered"] = {"head": str(head), "models": models, "asks": asks + (1 if again else 0)}
    if again:
        row["review_second"], row["review_second_head"], row["review_second_since"] = "pending", str(head), now
    return again


def bar_text(info):
    """The bar the reviewer failed, in words in the language in effect: its rating against the floor, against the author's (and the tolerance), or unknown."""
    info = info or {}
    rating, floor, author = info.get("rating"), info.get("floor"), info.get("author_rating")
    clause = info.get("clause") or (BELOW_FLOOR if floor is not None and rating is not None and rating < floor else UNKNOWN if rating is None else BELOW_AUTHOR)
    if clause == BELOW_AUTHOR:
        return _i18n.t("merge.weak_bar_author", rating="%g" % rating, author="%g" % author, tolerance="%g" % tolerance_of(info))
    if clause == BELOW_FLOOR:
        return _i18n.t("merge.weak_bar_floor", rating="%g" % rating, floor="%g" % floor)
    if clause == SAME_FIRST:
        return _i18n.t("merge.weak_bar_same")
    return _i18n.t("merge.weak_bar_unknown")


def note_strength(prow, entry, pick):
    """Write the round's strength: on its history `entry` (`strength`) and on the record `prow` (`review_strength`: strong or weak, and
    `review_strength_info`: model, rating, floor, floor source, author rating, clause, reason, round). Returns the assessment. A pick that
    carries no `overall` (chosen before this existed: a reviewer in flight at the install) is not judged: the record loses any strength it had
    and is read as one from before. A round with no pick at all is weak."""
    if isinstance(pick, dict) and "overall" not in pick:
        prow.pop("review_strength", None)
        prow.pop("review_strength_info", None)
        return None
    got = assess(pick)
    if got["strength"] == STRONG and isinstance(pick, dict) and pick.get("same_model") and not prow.get("review_second_same") \
            and not pick.get("fresh_same"):
        # SAME_FRESH is the deliberate choice only: the second review's last resort (`review_second_same`) or a first review started on the author's own model in a
        # fresh room because no other model reached the bar (`pick.fresh_same`, `independence.first_review_pick`); a first round that fell to the author's model goes to the second review
        got = dict(got, strength=WEAK, clause=SAME_FIRST, why="the author's own model answered through a fallback link, not chosen as a fresh reader")
    entry["strength"] = got["strength"]
    entry.update(reviewer_rating=got["rating"], floor=got["floor"], author_rating=got["author_rating"], strength_clause=got["clause"])
    prow["review_strength"] = got["strength"]
    prow["review_strength_info"] = dict(got, round=entry.get("round"))
    return got


def still_open(row):
    """The findings still open against a weakly approved head: those of the last round that asked for changes (an `ok` that follows it
    did not say they were fixed) and those the approving round itself left, newest first, without repeats."""
    row = row or {}
    out, seen = [], set()
    rejected = [h for h in (row.get("review_rounds_history") or []) if isinstance(h, dict) and h.get("verdict") in REJECTED_VERDICTS]
    for item in list(row.get("review_findings") or []) + list((rejected[-1].get("findings") if rejected else None) or []):
        if not isinstance(item, dict):
            continue
        key = (str(item.get("where") or ""), str(item.get("what") or "")[:60])
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def weak_refusal(row):
    """Why a weak `ok` does not let a merge through, or "" (the approval is strong, none, an owner's overrule, or a record from before the
    strength was kept). The text names the reviewer's model, the bar its rating failed (`bar_text`) and the open findings, and says what happens next
    (`second_state` of the CURRENT head: `asked` a second review is running on a model at or over the bar, `pending` it will be asked as soon as it can
    start, anything else none could be asked and it is the owner's), in the language in effect."""
    row = row or {}
    if not row.get("review_ok") or row.get("review_overruled") or row.get("review_strength") != WEAK:
        return ""
    info = row.get("review_strength_info") or {}
    items = still_open(row)
    shown = "; ".join("%s - %s" % (str(f.get("where") or "?")[:60], " ".join(str(f.get("what") or "").split())[:90]) for f in items[:OPEN_SHOWN])
    return _i18n.t("merge.weak_approval", model=info.get("model") or "?", bar=bar_text(info),
                   findings=shown or _i18n.t("merge.weak_no_findings"),
                   next=_i18n.t(next_key(row)))


def next_key(row):
    """The catalogue id of the sentence that says what happens next to a weak `ok` (`second_state` of the CURRENT head): a second review is `asked` - on the
    author's own model in a fresh room when no other model reached the bar (`review_second_same`) - or `pending`; `done` with the approval still weak: the
    second review was asked (and asked again, `reask_second`) and every answer stayed under the bar; anything else: none could be asked."""
    state = second_state(row)
    if state == "asked" and row.get("review_second_same"):
        return "merge.weak_asked_same"
    return {"asked": "merge.weak_asked", "pending": "merge.weak_pending", "done": "merge.weak_short"}.get(state, "merge.weak_none")


def second_state(row):
    """The state of the second review of the head the standing approval is bound to: `asked` (a reviewer is running), `pending` (not started yet, the
    rig tries again), `done`, `none` (no model at the bar: the owner's), or "" - and "" for a state that belongs to ANOTHER head (`review_second_head`)."""
    row = row or {}
    if str(row.get("review_second_head") or "") != str(row.get("review_ok_head") or "") or not row.get("review_second_head"):
        return ""
    return str(row.get("review_second") or "")


def give_up_second(row):
    """In place, on a goal record: a second review that was `asked` or `pending` for the standing approval will not come (its reader gave no verdict
    and no other is to follow, or it was lost) - say `none` and drop the rating it asked for, so the record never claims a review runs when none
    does and the refusal is the owner's. Touches nothing in any other state (a round with no verdict also clears `review_ok`, so the head the state
    belongs to may already be gone: it is read as the record has it). Returns the row (a `records.update_goal` function)."""
    if str((row or {}).get("review_second") or "") in ("asked", "pending"):
        row["review_second"] = "none"
        row.pop("review_min_rating", None)
        row.pop("review_second_same", None)
    return row


def lift_refusal(row, head, got, rejudged_at, stamp=None):
    """In place, on a goal record (a `records.update_goal` function): the weak approval of `head` is strong by the rule in force (`got`: `assess` of the recorded
    reviewer) - the record says `strong`, its info takes the new clause, reason and tolerance (`rejudged`: when; `stamp` replaces that mark) and loses the second
    review's state, which belonged to a refusal that is no more. Touches nothing when the record is no longer a weak approval of that head. The history row of the
    round keeps what was judged then."""
    if row.get("review_strength") != WEAK or str(row.get("review_ok_head") or "") != str(head):
        return row
    row["review_strength"] = STRONG
    row["review_strength_info"] = dict(row.get("review_strength_info") or {}, strength=STRONG, clause=got.get("clause") or "", why=got.get("why") or "",
                                       author_tolerance=got.get("author_tolerance"), **(stamp if stamp is not None else {"rejudged": rejudged_at}))
    for key in ("review_second", "review_second_head", "review_second_since", "review_second_tried_at", "review_second_same", "review_min_rating", "review_unanswered"):
        row.pop(key, None)
    return row


def owner_accepts(row, head, by, at):
    """In place, on a goal record (a `records.update_goal` function): the owner's own merge of the weak approval of `head` (the card's, the task page's,
    the Telegram card's "merge" or `/merge`: `merge.policy.owner_merge_allowed`; `by` is where it was asked) is the owner's word on that approval - the one decision the weak refusal hands over (2026-10-26:
    5f91db9d and 1e09d3a4, "merge" pressed on the card, refused again by the same weak clause, card and disabled button left in place). The approval becomes
    strong with clause `OWNER` (`accepted_by`, `accepted_at`) through `lift_refusal`, so every reader of the strength - the gate, the second-review sweep, the
    card, the superseded-review rule - reads the same answer. Bound to `head`: a later head is judged anew. Not an overrule: the review's verdict and the other
    gates (validate, hygiene, the run) still stand."""
    info = row.get("review_strength_info") or {}
    return lift_refusal(row, head, {"clause": OWNER, "why": "the owner merged on this approval (%s)" % (by or "?"),
                                    "author_tolerance": info.get("author_tolerance")}, at, stamp={"accepted_by": str(by or ""), "accepted_at": at})


def waiting_for_second(row):
    """True while a weak `ok` stands and a second review of its head is `asked` or `pending`: the merge refusal is the rig's own wait, not a decision
    for the owner (`common.refusal`)."""
    row = row or {}
    return bool(row.get("review_ok") and not row.get("review_overruled") and row.get("review_strength") == WEAK
                and second_state(row) in ("asked", "pending"))


__all__ = ["AUTHOR_TOLERANCE", "BELOW_AUTHOR", "BELOW_FLOOR", "OPEN_SHOWN", "OWNER", "REASK_MAX", "SAME_FIRST", "SAME_FRESH", "STRONG", "UNKNOWN", "WEAK", "answered_under_ask", "assess",
           "bar_text", "give_up_second", "lands_short", "lift_refusal", "needed_rating", "next_key", "note_strength", "owner_accepts", "reaches_bar", "reask_second",
           "second_state", "still_open",
           "tolerance_of", "unanswered_models", "waiting_for_second", "weak_refusal"]
