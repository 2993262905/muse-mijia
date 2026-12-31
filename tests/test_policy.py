from muse_mijia.policy import (DEFAULT_POLICY, add_pending, base_name, check, record_change,
                               rebase, rule_for, take_pending)

WINDOW = DEFAULT_POLICY["reset_minutes"] * 60


def fresh():
    return {"changes": {}, "pending": {}}


def test_base_name():
    assert base_name("on-2") == "on"
    assert base_name("fan-level-2-4") == "fan-level"
    assert base_name("target-temperature") == "target-temperature"


def test_rule_lookup():
    assert rule_for(DEFAULT_POLICY, "air-conditioner", "props", "on-2") == "once"
    assert rule_for(DEFAULT_POLICY, "air-conditioner", "props", "mode") == "ask"
    assert rule_for(DEFAULT_POLICY, "light", "actions", "toggle") == "once"
    assert rule_for(DEFAULT_POLICY, "light", "actions", "start-flicker-mode") == "ask"


def test_once_then_ask():
    state = fresh()
    assert check(DEFAULT_POLICY, state, "d:on", "once", False, True, now=1000) is None
    record_change(state, "d:on", False, WINDOW, now=1000)
    assert check(DEFAULT_POLICY, state, "d:on", "once", True, False, now=1100)
    assert check(DEFAULT_POLICY, state, "d:on", "once", True, False, now=1000 + WINDOW + 1) is None


def test_step_is_cumulative():
    state = fresh()
    rule = {"step": 1}
    assert check(DEFAULT_POLICY, state, "d:t", rule, 26, 25, now=1000) is None
    record_change(state, "d:t", 26, WINDOW, now=1000)
    assert check(DEFAULT_POLICY, state, "d:t", rule, 25, 24, now=1100)
    assert check(DEFAULT_POLICY, state, "d:t", rule, 25, 27, now=1100) is None
    assert check(DEFAULT_POLICY, state, "d:t", rule, 25, 27.5, now=1100)
    assert check(DEFAULT_POLICY, state, "d:t", rule, 26, 28, now=1000)


def test_confirm_rebases():
    state = fresh()
    rebase(state, "d:t", 22, now=1000)
    assert check(DEFAULT_POLICY, state, "d:t", {"step": 1}, 22, 23, now=1100) is None
    assert check(DEFAULT_POLICY, state, "d:on", "once", True, False, now=1100) is None
    rebase(state, "d:on", False, now=1100)
    assert check(DEFAULT_POLICY, state, "d:on", "once", False, True, now=1200)


def test_unknown_value_needs_ask():
    state = fresh()
    assert check(DEFAULT_POLICY, state, "d:t", {"step": 1}, None, 25, now=1000)
    assert check(DEFAULT_POLICY, state, "d:m", "ask", 1, 2, now=1000)


def test_step_rejects_non_finite_and_non_numeric():
    state = fresh()
    rule = {"step": 1}
    for before, value in [(26, float("nan")), (26, float("inf")), (float("nan"), 25),
                          ("26", 25), (True, 25), (26, "25")]:
        assert check(DEFAULT_POLICY, state, "d:t", rule, before, value, now=1000), (before, value)
    state["changes"]["d:t"] = {"baseline": "26", "time": 1000}
    assert check(DEFAULT_POLICY, state, "d:t", rule, 26, 25, now=1100)


def test_pending_single_use_and_expiry():
    state = fresh()
    code = add_pending(state, {"op": "set"}, "s", now=1000)
    assert take_pending(state, code, now=1010)["command"] == {"op": "set"}
    assert take_pending(state, code, now=1010) is None
    code = add_pending(state, {"op": "set"}, "s", now=1000)
    assert take_pending(state, code, now=1400) is None


def test_bad_codes_clear_pending():
    state = fresh()
    code = add_pending(state, {"op": "set"}, "s", now=1000)
    assert len(code) == 8
    for _ in range(3):
        take_pending(state, "00000000", now=1001)
    assert take_pending(state, code, now=1002) is None

