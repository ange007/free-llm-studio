
def enrolled(ctx):
    return os.path.exists(ctx.path("/etc/rig-backup/key")) and os.path.exists(ctx.path("/etc/rig-backup/rest-auth"))


def timers_done(ctx):
    if not enrolled(ctx):
        return True                                  # nothing to enable until `rig-backup enroll` has delivered the key
    return all(ctx.run(["systemctl", "is-enabled", n]).returncode == 0 for n in ("rig-backup.timer", "rig-backup-verify.timer"))


def timers_do(ctx):
    systemd(ctx, ("systemctl", "enable", "--now", "rig-backup.timer", "rig-backup-verify.timer"))


def timers_undo(ctx):
    systemd(ctx, ("systemctl", "disable", "--now", "rig-backup.timer", "rig-backup-verify.timer"))


STEPS = list(globals().get("EXTRA_STEPS", [])) + [      # a host's own steps (apphost.part.py) come first
    {"label": "enable rig-backup.timer (02:40) and rig-backup-verify.timer (monthly) - only once this host is enrolled",
     "done": timers_done, "do": timers_do, "undo": timers_undo, "real_only": True, "needs_units": True},
]
