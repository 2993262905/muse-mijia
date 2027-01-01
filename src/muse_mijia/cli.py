import argparse
import json
import logging
import math
import os
import sys
import time
from pathlib import Path

from mijiaAPI import get_device_info, mijiaAPI
from mijiaAPI.errors import LoginError

from .policy import add_pending, base_name, check, load_policy, rebase, record_change, rule_for, take_pending
from .safety import STATUS_ONLY_PROPS, coerce_value, device_type, find_by_name, risk_level

CONFIG_DIR = Path(os.environ.get("MUSE_MIJIA_HOME", Path.home() / ".config" / "muse-mijia"))
AUTH_FILE = CONFIG_DIR / "auth.json"
PENDING_FILE = CONFIG_DIR / "pending-login.json"
SPEC_CACHE = CONFIG_DIR / "spec-cache"
POLICY_FILE = CONFIG_DIR / "policy.json"
STATE_FILE = CONFIG_DIR / "state.json"
AUDIT_FILE = CONFIG_DIR / "audit.log"
READBACK_DELAY = 1.5

logging.getLogger("mijiaAPI").setLevel(logging.WARNING)

REQUIRED_PRIVATE = ("_get_qr_login_data", "_complete_qr_login", "_refresh_token")


class Fail(Exception):
    def __init__(self, code, message, **extra):
        super().__init__(message)
        self.payload = {"ok": False, "error": code, "message": message, **extra}


# 输出与文件

def emit(payload):
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def write_private(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    if hasattr(os, "fchmod"):
        os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)


def secure_auth_file():
    if AUTH_FILE.exists():
        os.chmod(AUTH_FILE, 0o600)


def current_policy():
    try:
        return load_policy(POLICY_FILE)
    except ValueError as e:
        raise Fail("invalid_policy", str(e))


def _valid_time(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def load_state():
    if not STATE_FILE.exists():
        return {"changes": {}, "pending": {}}
    try:
        state = json.loads(STATE_FILE.read_text())
    except json.JSONDecodeError as e:
        raise Fail("invalid_state", f"state.json 不是合法 JSON：{e}，为安全起见已停止，请检查或删除 {STATE_FILE}")
    if not isinstance(state, dict):
        raise Fail("invalid_state", f"state.json 顶层必须是对象，为安全起见已停止，请检查或删除 {STATE_FILE}")
    for key in ("changes", "pending"):
        if key in state and not isinstance(state[key], dict):
            raise Fail("invalid_state", f"state.json 的 {key} 必须是对象，为安全起见已停止，请检查或删除 {STATE_FILE}")
        state.setdefault(key, {})
    bad_codes = state.get("bad_codes", 0)
    if isinstance(bad_codes, bool) or not isinstance(bad_codes, int) or bad_codes < 0:
        raise Fail("invalid_state", f"state.json 的 bad_codes 必须是非负整数，为安全起见已停止，请检查或删除 {STATE_FILE}")
    for key, record in state["changes"].items():
        if not isinstance(record, dict) or "baseline" not in record or not _valid_time(record.get("time")):
            raise Fail("invalid_state", f"state.json 的 changes.{key} 记录损坏，为安全起见已停止，请检查或删除 {STATE_FILE}")
    required = {"set": ("did", "prop", "value"), "action": ("did", "action", "params"), "scene": ("scene",)}
    for code, item in state["pending"].items():
        command = item.get("command") if isinstance(item, dict) else None
        if (not isinstance(item, dict) or not isinstance(command, dict)
                or not isinstance(command.get("op"), str) or command.get("op") not in required
                or any(field not in command for field in required.get(command.get("op"), ()))
                or not isinstance(item.get("summary"), str) or not _valid_time(item.get("time"))):
            raise Fail("invalid_state", f"state.json 的 pending.{code} 记录损坏，为安全起见已停止，请检查或删除 {STATE_FILE}")
    return state


def save_state(state):
    write_private(STATE_FILE, state)


def audit(entry):
    AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), **entry}, ensure_ascii=False)
    fd = os.open(AUDIT_FILE, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    if hasattr(os, "fchmod"):
        os.fchmod(fd, 0o600)
    with os.fdopen(fd, "a") as f:
        f.write(line + "\n")


# 登录

def new_api():
    api = mijiaAPI(str(AUTH_FILE))
    missing = [name for name in REQUIRED_PRIVATE if not hasattr(api, name)]
    if missing:
        raise Fail("incompatible_mijiaapi", f"当前 mijiaAPI 版本缺少 {missing}，请安装 5.0.x")
    return api


def open_api():
    api = new_api()
    if not api.auth_data:
        raise Fail("not_logged_in", "还没有登录米家，先运行 muse-mijia login start")
    if not api.available:
        try:
            api._refresh_token()
        except LoginError:
            raise Fail("login_expired", "米家登录已过期，先运行 muse-mijia login start")
        secure_auth_file()
    return api


def cmd_login_start(args):
    api = new_api()
    if api.auth_data and api.available:
        return {"ok": True, "status": "logged_in"}
    data = api._get_qr_login_data()
    if data.get("refreshed"):
        secure_auth_file()
        return {"ok": True, "status": "logged_in"}
    write_private(PENDING_FILE, {"lp": data["lp"], "created": int(time.time())})
    return {
        "ok": True,
        "status": "scan_required",
        "qr_image_url": data["qr"],
        "login_url": data["loginUrl"],
        "next": "让用户用米家 APP 扫码，然后运行 muse-mijia login wait",
    }


def cmd_login_wait(args):
    if not PENDING_FILE.exists():
        raise Fail("no_pending_login", "没有待完成的登录，先运行 muse-mijia login start")
    pending = json.loads(PENDING_FILE.read_text())
    api = new_api()
    try:
        api._complete_qr_login(pending)
    except LoginError:
        if time.time() - pending["created"] > 600:
            PENDING_FILE.unlink(missing_ok=True)
            return {"ok": False, "status": "expired", "message": "二维码已过期，重新运行 login start"}
        return {"ok": False, "status": "waiting", "message": "还没扫码，可以再运行一次 login wait"}
    PENDING_FILE.unlink(missing_ok=True)
    secure_auth_file()
    return {"ok": True, "status": "logged_in"}


def cmd_login_status(args):
    api = mijiaAPI(str(AUTH_FILE))
    if not api.auth_data:
        return {"ok": True, "status": "not_logged_in"}
    return {"ok": True, "status": "logged_in" if api.available else "expired"}


def cmd_logout(args):
    for path in (AUTH_FILE, PENDING_FILE):
        path.unlink(missing_ok=True)
    return {"ok": True, "status": "logged_out"}


# 设备

def room_index(api):
    rooms = {}
    for home in api.get_homes_list():
        for room in home.get("roomlist", []):
            for did in room.get("dids") or []:
                rooms[str(did)] = {"home": home.get("name"), "room": room.get("name")}
    return rooms


def all_devices(api):
    rooms = room_index(api)
    devices = []
    seen = set()
    for dev in api.get_devices_list() + api.get_shared_devices_list():
        did = str(dev.get("did"))
        if did in seen:
            continue
        seen.add(did)
        where = rooms.get(did, {})
        devices.append({
            "did": did,
            "name": dev.get("name"),
            "model": dev.get("model"),
            "type": device_type(dev.get("spec_type")),
            "spec_type": dev.get("spec_type"),
            "online": bool(dev.get("isOnline", dev.get("online", False))),
            "home": where.get("home"),
            "room": where.get("room"),
            "risk": risk_level(dev.get("spec_type")),
        })
    return devices


def pick_device(api, target):
    devices = all_devices(api)
    hits = [d for d in devices if d["did"] == target] or [d for d in devices if d["name"] == target]
    if not hits:
        raise Fail("device_not_found", f"找不到设备 {target}")
    if len(hits) > 1:
        raise Fail("ambiguous_device", f"有多个设备叫 {target}，请用 did",
                   candidates=[{k: d[k] for k in ("did", "name", "room")} for d in hits])
    return hits[0]


def load_spec(dev):
    if not dev["spec_type"]:
        raise Fail("no_spec", f"{dev['name']} 没有 spec_type，无法控制")
    return get_device_info(dev["spec_type"], cache_path=SPEC_CACHE)


def guard(dev):
    if dev["risk"] == "status_only":
        raise Fail("status_only", f"{dev['name']} 只能查看是否锁住，不能操作")
    if dev["risk"] == "blocked":
        raise Fail("blocked_type", f"{dev['type']} 类设备不在本工具的控制范围内，请在米家 APP 操作")
    if not dev["online"]:
        raise Fail("offline", f"{dev['name']} 离线")


def ask(state, command, summary, reason):
    code = add_pending(state, command, summary)
    save_state(state)
    audit({"op": "confirm_issued", "summary": summary, "reason": reason})
    return {"ok": False, "error": "confirm_required", "reason": reason, "summary": summary,
            "confirm_code": code, "expires_in": 300,
            "next": "把 summary 念给用户，用户同意后运行 muse-mijia confirm " + code}


def status_props(dev, props):
    if dev["risk"] != "status_only":
        return props
    return [p for p in props if base_name(p["name"]) in STATUS_ONLY_PROPS]


def label(prop, value):
    for item in prop.get("value-list") or []:
        if item["value"] == value:
            return item.get("desc_zh_cn") or item["description"]
    return None


def read_props(api, did, props):
    query = [{"did": did, **p["method"]} for p in props]
    result = api.get_devices_prop(query)
    if isinstance(result, dict):
        result = [result]
    values = {}
    for prop, item in zip(props, result):
        values[prop["name"]] = item.get("value") if item.get("code", 0) == 0 else None
    return values


def cmd_devices(args):
    api = open_api()
    devices = all_devices(api)
    if args.room:
        devices = [d for d in devices if d["room"] == args.room]
    return {"ok": True, "devices": devices}


def cmd_spec(args):
    api = open_api()
    dev = pick_device(api, args.device)
    if dev["risk"] == "blocked":
        guard(dev)
    spec = load_spec(dev)
    props = [{k: p.get(k) for k in ("name", "description", "type", "rw", "range", "value-list")}
             for p in status_props(dev, spec["properties"])]
    actions = [] if dev["risk"] == "status_only" else [{k: a.get(k) for k in ("name", "description")} for a in spec["actions"]]
    return {"ok": True, "device": dev, "properties": props, "actions": actions}


def cmd_get(args):
    api = open_api()
    dev = pick_device(api, args.device)
    if dev["risk"] == "blocked":
        guard(dev)
    spec = load_spec(dev)
    readable = status_props(dev, [p for p in spec["properties"] if "r" in p["rw"]])
    if not readable:
        raise Fail("no_readable_state", f"{dev['name']} 没有可读取的状态")
    try:
        props = [find_by_name(readable, n) for n in args.props] if args.props else readable
    except KeyError as e:
        raise Fail("unknown_property", str(e.args[0]))
    values = read_props(api, dev["did"], props)
    labels = {p["name"]: label(p, values[p["name"]]) for p in props if label(p, values[p["name"]])}
    return {"ok": True, "device": dev["name"], "online": dev["online"], "values": values, "labels": labels}


def do_set(api, dev, prop_name, raw, confirmed):
    guard(dev)
    spec = load_spec(dev)
    try:
        prop = find_by_name(spec["properties"], prop_name)
        value = coerce_value(prop, raw)
    except (KeyError, ValueError) as e:
        raise Fail("invalid_value", str(e.args[0]))

    readable = "r" in prop["rw"]
    before = read_props(api, dev["did"], [prop])[prop["name"]] if readable else None
    if readable and before == value:
        return {"ok": True, "device": dev["name"], "prop": prop["name"],
                "value": value, "verified": True, "changed": False}

    policy = current_policy()
    state = load_state()
    key = f"{dev['did']}:{prop['name']}"
    summary = f"把{dev['room'] or ''}{dev['name']}的 {prop['name']} 从 {before} 改成 {value}"
    if not confirmed:
        if dev["risk"] == "confirm":
            reason = f"{dev['type']} 类设备每次都需要确认"
        else:
            rule = rule_for(policy, dev["type"], "props", prop["name"])
            reason = check(policy, state, key, rule, before, value)
        if reason:
            return ask(state, {"op": "set", "did": dev["did"], "prop": prop["name"], "value": value},
                       summary, reason)

    result = api.set_devices_prop({"did": dev["did"], **prop["method"], "value": value})
    if result.get("code", 0) not in (0, 1):
        raise Fail("set_failed", result.get("message", "设置失败"), api_code=result.get("code"))
    if confirmed:
        rebase(state, key, value)
    else:
        record_change(state, key, before, policy["reset_minutes"] * 60)
    save_state(state)
    audit({"op": "set", "device": dev["name"], "prop": prop["name"], "before": before,
           "value": value, "confirmed": confirmed})

    if not readable:
        return {"ok": True, "device": dev["name"], "prop": prop["name"],
                "value": value, "verified": False, "note": "只写属性，无法回读确认"}
    time.sleep(READBACK_DELAY)
    after = read_props(api, dev["did"], [prop])[prop["name"]]
    return {"ok": after == value, "device": dev["name"], "prop": prop["name"],
            "before": before, "after": after, "value": value, "verified": after == value}


def do_action(api, dev, action_name, params, confirmed):
    guard(dev)
    spec = load_spec(dev)
    try:
        act = find_by_name(spec["actions"], action_name)
    except KeyError as e:
        raise Fail("unknown_action", str(e.args[0]))

    policy = current_policy()
    state = load_state()
    rule = rule_for(policy, dev["type"], "actions", act["name"])
    key = f"{dev['did']}:on" if act["name"] == "toggle" else f"{dev['did']}:action:{act['name']}"
    summary = f"让{dev['room'] or ''}{dev['name']}执行 {act['name']}"
    if params is not None:
        summary += f"，参数 {json.dumps(params, ensure_ascii=False)}"
    if not confirmed:
        if dev["risk"] == "confirm":
            reason = f"{dev['type']} 类设备每次都需要确认"
        elif params is not None:
            reason = "带参数的动作每次都需要确认"
        else:
            reason = check(policy, state, key, rule, None, None)
        if reason:
            return ask(state, {"op": "action", "did": dev["did"], "action": act["name"], "params": params},
                       summary, reason)

    payload = {"did": dev["did"], **act["method"]}
    if params is not None:
        payload["value"] = params
    result = api.run_action(payload)
    if result.get("code", 0) not in (0, 1):
        raise Fail("action_failed", result.get("message", "执行失败"), api_code=result.get("code"))
    if confirmed:
        rebase(state, key, None)
    else:
        record_change(state, key, None, policy["reset_minutes"] * 60)
    save_state(state)
    audit({"op": "action", "device": dev["name"], "action": act["name"], "confirmed": confirmed})
    return {"ok": True, "device": dev["name"], "action": act["name"], "verified": False,
            "note": "动作已被接受，结果请用 get 回读"}


def cmd_set(args):
    api = open_api()
    return do_set(api, pick_device(api, args.device), args.prop, args.value, False)


def cmd_action(args):
    api = open_api()
    params = json.loads(args.params) if args.params is not None else None
    return do_action(api, pick_device(api, args.device), args.action, params, False)


# 场景

def all_scenes(api):
    scenes = []
    for home in api.get_homes_list():
        for scene in api.get_scenes_list(home["id"]):
            scenes.append({"scene_id": str(scene.get("scene_id")), "name": scene.get("name"),
                           "home_id": str(home["id"]), "home": home.get("name")})
    return scenes


def cmd_scenes(args):
    return {"ok": True, "scenes": all_scenes(open_api())}


def find_scene(api, target):
    scenes = all_scenes(api)
    hits = [x for x in scenes if x["scene_id"] == target] or [x for x in scenes if x["name"] == target]
    if not hits:
        raise Fail("scene_not_found", f"找不到场景 {target}")
    if len(hits) > 1:
        raise Fail("ambiguous_scene", f"有多个场景叫 {target}，请用 scene_id", candidates=hits)
    return hits[0]


def do_scene(api, scene_id, confirmed):
    scene = find_scene(api, scene_id)
    if not confirmed:
        return ask(load_state(), {"op": "scene", "scene": scene["scene_id"]},
                   f"运行场景 {scene['name']}", "场景可能同时控制多台设备，每次都需要确认")
    ok = api.run_scene(scene["scene_id"], scene["home_id"])
    audit({"op": "scene", "scene": scene["name"], "confirmed": True})
    return {"ok": bool(ok), "scene": scene["name"]}


def cmd_scene_run(args):
    return do_scene(open_api(), args.scene, False)


# 确认

def cmd_confirm(args):
    state = load_state()
    item = take_pending(state, args.code)
    save_state(state)
    if not item:
        audit({"op": "bad_code"})
        raise Fail("bad_code", "确认码不存在、已用过或已过期，连错 3 次会清空所有待确认操作")
    command = item["command"]
    api = open_api()
    if command["op"] == "scene":
        return do_scene(api, command["scene"], True)
    dev = pick_device(api, command["did"])
    if command["op"] == "set":
        return do_set(api, dev, command["prop"], command["value"], True)
    return do_action(api, dev, command["action"], command["params"], True)


def cmd_limits(args):
    policy = current_policy()
    return {"ok": True, "policy": policy, "custom_file": str(POLICY_FILE)}


# 命令行

def build_parser():
    parser = argparse.ArgumentParser(prog="muse-mijia", description="让 Muse 控制米家设备")
    sub = parser.add_subparsers(dest="command", required=True)

    login = sub.add_parser("login").add_subparsers(dest="step", required=True)
    login.add_parser("start").set_defaults(func=cmd_login_start)
    login.add_parser("wait").set_defaults(func=cmd_login_wait)
    login.add_parser("status").set_defaults(func=cmd_login_status)
    sub.add_parser("logout").set_defaults(func=cmd_logout)

    p = sub.add_parser("devices")
    p.add_argument("--room")
    p.set_defaults(func=cmd_devices)

    p = sub.add_parser("spec")
    p.add_argument("device")
    p.set_defaults(func=cmd_spec)

    p = sub.add_parser("get")
    p.add_argument("device")
    p.add_argument("props", nargs="*")
    p.set_defaults(func=cmd_get)

    p = sub.add_parser("set")
    p.add_argument("device")
    p.add_argument("prop")
    p.add_argument("value")
    p.set_defaults(func=cmd_set)

    p = sub.add_parser("action")
    p.add_argument("device")
    p.add_argument("action")
    p.add_argument("--params")
    p.set_defaults(func=cmd_action)

    sub.add_parser("scenes").set_defaults(func=cmd_scenes)
    p = sub.add_parser("scene")
    p.add_argument("scene")
    p.set_defaults(func=cmd_scene_run)

    p = sub.add_parser("confirm")
    p.add_argument("code")
    p.set_defaults(func=cmd_confirm)
    sub.add_parser("limits").set_defaults(func=cmd_limits)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        payload = args.func(args)
    except Fail as e:
        payload = e.payload
    except Exception as e:
        payload = {"ok": False, "error": "unexpected", "message": str(e)}
    emit(payload)
    return 0 if payload.get("ok") or payload.get("status") == "waiting" else 1


if __name__ == "__main__":
    sys.exit(main())
