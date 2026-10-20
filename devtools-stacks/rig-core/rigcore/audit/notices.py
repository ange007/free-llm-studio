"""`rigcore.audit.notices` - What the audit says: a line on its own output (`say`), a notice through rig-notify (`tell`), and the hand-off of the room list to `room-failures`.

rig-panel-2026-09-24-nine-scripts-send-to-telegram-past-the-one-channel: the script used to carry its own Telegram client. All of that is rig-notify's now, once: the
notice lands in the notices file the panel reads first, and Telegram or ntfy only mirror it, as the panel's settings say."""
import subprocess
import sys

import rigcore.audit.config as _config


def say(text):
    print(text)
    sys.stdout.flush()


def rig_notify(text, event, title, dry_run=False, markdown=True, urgent=False, extra=(), env=None, kind="", room=""):
    """True when rig-notify kept the notice (exit 0). Its own report goes into this run's output.

    `room`: the room the notice is about. rig-notify then says it in that room's task topic instead of the rig topic,
    and folds a repeat per (room, kind), or per (room, wording) when no `kind` is given - so a notice about a room
    takes no shared default kind: all of this script's texts about one room would otherwise alternate under it.

    `kind`, when given, is a stable subject - a room, a task - that folds a repeat of the *same* subject
    into one row in the notices file instead of a fresh one every run (rig-host-2026-09-29-the-notice-
    feed-repeats-itself); the default, `SOURCE/event`, is what every call before this made shared
    across every subject this script ever reports on, which is why that repeat-fold never held.
    """
    kind = kind or ("" if room else "%s/%s" % (_config.SOURCE, event))
    argv = [_config.RIG_NOTIFY, "--source", _config.SOURCE, "--event", event, "--title", title] + list(extra)
    argv += ["--kind", kind] if kind else []
    argv += ["--room", room] if room else []
    argv += ["--markdown"] if markdown else []
    argv += ["--urgent"] if urgent else []
    argv += ["--dry-run"] if dry_run else []
    try:
        done = subprocess.run(argv + [text], capture_output=True, text=True, timeout=240, env=env)
    except Exception as error:                                    # noqa: BLE001 - a notice is not worth a crash
        print("  [!!] rig-notify: %s" % str(error)[:120], flush=True)
        return False
    for line in (done.stdout + done.stderr).splitlines():
        print("  " + line, flush=True)
    return done.returncode == 0


def tell(text, kind="", severity="", room=""):
    """One notice through rig-notify. The outbox is for files: a JSON payload left there is either sent as
    an attachment or, at the root where no conversation owns it, not sent at all - which is how two of
    these notices sat unread.

    `kind` names a stable subject (see `rig_notify()`); `severity`, when given, overrides rig-notify's
    own default ("warning") - `task_has_rig_outcome()`'s callers use "info" for a task the rig itself
    already closed out, so it does not also count against the panel's unread badge.
    """
    extra = ["--severity", severity] if severity else []
    rig_notify(text, "rooms", "free-llm: room outcome", extra=extra, kind=kind, room=room)


def record_failures(rooms):
    """Record every settled room that ended badly. Returns how many new records were written, or -1."""
    try:
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader("room_failures_hook", _config.ROOM_FAILURES_BIN)
        spec = importlib.util.spec_from_loader("room_failures_hook", loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        written, seen = module.record_settled(rooms)
    except Exception as error:                                    # noqa: BLE001 - never stops the audit
        say("[!!] room-failures did not run: %s" % str(error)[:140])
        return -1
    for rec in written:
        say("  failure recorded: %s %s -> %s" % (rec["cid8"], ",".join(rec["ending"]), ",".join(rec["classes"])))
    return len(written)


__all__ = ['record_failures', 'rig_notify', 'say', 'tell']
