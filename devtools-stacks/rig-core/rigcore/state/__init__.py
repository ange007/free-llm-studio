"""`rigcore.state` - the one state model of tasks and rooms (docs/research/2026-10-22-one-state-model-for-tasks-and-rooms-design.md).

Every page used to decide a task's or a room's state from its own inputs, so two pages could name two rooms for one task. Here
the inputs are gathered once (`inputs`), a room's role and the task's holder are decided once (`roles`), the task's answer, its
card, its stages and the counts are built once (`model`), and the impossible combinations are named (`invariants`). The result
is one JSON snapshot (`publish`) that a unit builds every few seconds (`producer`) and the panel serves.

Only `inputs` and `producer` read or write anything; `roles`, `model` and `invariants` are pure.
"""

VERSION = 1            # the shape of the input bundle and of the snapshot: a reader that does not know a version says so and stops
