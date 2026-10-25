---
id: rig-tests-2026-10-19-a-no-stall-router-test-fails-on-a-half-second-margin
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "tests/test_gateway_no_stall_router.py::test_every_link_cooling_one_wait_then_the_room_is_answered failed in 2 of 4 runs of the file in a CT 109
    slot on 2026-10-19 (uv run --with litellm==1.99.0): `assert 1.5 < elapsed < 6` with elapsed 1.04 s, and passed in the other two. The test
    sets every link to answer 429 until `time.time() + 1.0`, expects exactly one wait, and requires the whole request to take more than 1.5 s;
    the first walk and the wait together can end at about 1.0 s when the stub's clock edge falls early."
  - "The first failure was seen before any change of the gateway code that day (a slot holding the installed core), so it is the test's own margin."
acceptance: "The lower bound of the test is the stub's own 1.0 s (the request cannot end before the links heal), not 1.5 s, and the file passes 20
  runs in a row in a 109 slot: `for i in $(seq 20)` over `uv run --no-project --with pytest --with pyyaml --with requests --with litellm==1.99.0 --
  python -m pytest tests/test_gateway_no_stall_router.py -q`."
generated_by: measurement
proposed_on: 2026-10-19
priority: P3
estimate_h: 1
---

# A no-stall router test fails on a half-second margin

See the evidence. The assertion `1.5 < elapsed < 6` expects a wait the stub does not guarantee: the links heal at `started + 1.0`, the walk
that finds them healed can start at about `started + 1.0`, so `elapsed` can be just over 1.0 s.
