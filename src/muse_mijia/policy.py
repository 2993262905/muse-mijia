import copy
import json
import math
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


RULE_WORDS = ("free", "once", "ask")


def _valid_rule(rule):
    if rule in RULE_WORDS:
        return True
    return (isinstance(rule, dict) and set(rule) == {"step"}
            and isinstance(rule["step"], (int, float))
            and not isinstance(rule["step"], bool)
            and math.isfinite(rule["step"]) and rule["step"] > 0)


def load_policy(path):
    policy = copy.deepcopy(DEFAULT_POLICY)
    if not path.exists():
        return policy
    try:
        custom = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        raise ValueError(f"policy.json 不是合法 JSON：{e}") from e
    if not isinstance(custom, dict):
        raise ValueError("policy.json 顶层必须是对象")
    unknown = sorted(set(custom) - {"reset_minutes", "unlisted", "types"})
    if unknown:
        raise ValueError(f"policy.json 有不认识的键 {unknown}，可用 reset_minutes、unlisted、types")
    if "reset_minutes" in custom:
        minutes = custom["reset_minutes"]
        if (isinstance(minutes, bool) or not isinstance(minutes, (int, float))
                or not math.isfinite(minutes) or minutes <= 0):
            raise ValueError("policy.json 的 reset_minutes 必须是正数")
        policy["reset_minutes"] = minutes
    if "unlisted" in custom:
        if not _valid_rule(custom["unlisted"]):
            raise ValueError(f"policy.json 的 unlisted 规则不合法：{custom['unlisted']!r}，"
                             '可用 free、once、ask 或 {"step": 正数}')
        policy["unlisted"] = custom["unlisted"]
    types = custom.get("types", {})
    if not isinstance(types, dict):
        raise ValueError("policy.json 的 types 必须是对象")
    for kind, rules in types.items():
        if not isinstance(rules, dict):
            raise ValueError(f"policy.json 里 {kind} 的规则必须是对象")
        unknown = sorted(set(rules) - {"props", "actions"})
        if unknown:
            raise ValueError(f"policy.json 里 {kind} 有不认识的键 {unknown}，可用 props、actions")
        slot = policy["types"].setdefault(kind, {})
        for section in ("props", "actions"):
            entries = rules.get(section, {})
            if not isinstance(entries, dict):
                raise ValueError(f"policy.json 里 {kind}.{section} 必须是对象")
            for name, rule in entries.items():
                if not _valid_rule(rule):
                    raise ValueError(f"policy.json 里 {kind}.{section}.{name} 的规则不合法：{rule!r}，"
                                     '可用 free、once、ask 或 {"step": 正数}')
            slot.setdefault(section, {}).update(entries)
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
        if (not isinstance(value, (int, float)) or isinstance(value, bool)
                or not math.isfinite(value)):
            return "这项设置每次都需要确认"
        baseline = record["baseline"] if record else before
        if (not isinstance(baseline, (int, float)) or isinstance(baseline, bool)
                or not math.isfinite(baseline)):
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

