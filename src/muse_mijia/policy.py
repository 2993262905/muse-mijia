import copy
import json
import re
import secrets
import time

# 默认规则

DEFAULT_POLICY = {
    "reset_minutes": 30,
    "unlisted": "ask",
    "types": {
        "light": {
            "props": {"on": "once", "brightness": {"step": 20}, "color-temperature": {"step": 500}},
            "actions": {"toggle": "once"},
        },
        "night-light": {
            "props": {"on": "once", "brightness": {"step": 20}},
            "actions": {"toggle": "once"},
        },
        "air-conditioner": {
            "props": {"on": "once", "target-temperature": {"step": 1}, "fan-level": {"step": 1}},
        },
        "fan": {
            "props": {"on": "once", "fan-level": {"step": 1}, "horizontal-swing": "once"},
        },
        "air-purifier": {
            "props": {"on": "once", "fan-level": {"step": 1}},
        },
        "humidifier": {
            "props": {"on": "once", "target-humidity": {"step": 10}},
        },
        "speaker": {
            "props": {"volume": {"step": 10}},
        },
    },
}

PENDING_TTL = 300
MAX_BAD_CODES = 3


def base_name(name):
    return re.sub(r"(-\d+)+$", "", name)


def load_policy(path):
    policy = copy.deepcopy(DEFAULT_POLICY)
    if path.exists():
        custom = json.loads(path.read_text())
        for key in ("reset_minutes", "unlisted"):
            if key in custom:
                policy[key] = custom[key]
        for kind, rules in custom.get("types", {}).items():
            slot = policy["types"].setdefault(kind, {})
            for section in ("props", "actions"):
                if section in rules:
                    slot.setdefault(section, {}).update(rules[section])
    return policy


def rule_for(policy, kind, section, name):
    rules = policy["types"].get(kind, {}).get(section, {})
    return rules.get(base_name(name), policy["unlisted"])


# 判定

def check(policy, state, key, rule, before, value, now=None):
    now = now or time.time()
    window = policy["reset_minutes"] * 60
    record = state["changes"].get(key)
    if record and now - record["time"] > window:
        record = None

    if rule == "free":
        return None
    if rule == "ask":
        return "这项设置每次都需要确认"
    if rule == "once":
        if record:
            return f"{policy['reset_minutes']} 分钟内已经自动改过一次"
        return None
    if isinstance(rule, dict) and "step" in rule:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return "这项设置每次都需要确认"
        baseline = record["baseline"] if record else before
        if baseline is None:
            return "读不到当前值，无法判断调整幅度"
        if abs(value - baseline) > rule["step"] + 1e-9:
            return f"自动调整最多 {rule['step']}，从 {baseline} 到 {value} 超出了"
        return None
    return "这项设置每次都需要确认"


def record_change(state, key, before, window, now=None):
    now = now or time.time()
    old = state["changes"].get(key)
    if old and now - old["time"] <= window:
        return
    state["changes"][key] = {"baseline": before, "time": now}


def rebase(state, key, value, now=None):
    state["changes"][key] = {"baseline": value, "time": now or time.time()}


# 待确认

def add_pending(state, command, summary, now=None):
    now = now or time.time()
    state["pending"] = {k: v for k, v in state["pending"].items() if now - v["time"] < PENDING_TTL}
    code = secrets.token_hex(4)
    state["pending"][code] = {"command": command, "summary": summary, "time": now}
    return code


def take_pending(state, code, now=None):
    now = now or time.time()
    item = state["pending"].pop(code, None)
    if not item:
        state["bad_codes"] = state.get("bad_codes", 0) + 1
        if state["bad_codes"] >= MAX_BAD_CODES:
            state["pending"] = {}
            state["bad_codes"] = 0
        return None
    state["bad_codes"] = 0
    if now - item["time"] >= PENDING_TTL:
        return None
    return item
