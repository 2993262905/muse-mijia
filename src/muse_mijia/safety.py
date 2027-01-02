import math

# 设备分类

SAFE_TYPES = {
    "light", "night-light", "fan", "ceiling-fan", "air-purifier", "humidifier",
    "dehumidifier", "air-conditioner", "air-condition-outlet", "air-fresh",
    "speaker", "television", "tv-box", "projector", "curtain", "airer",
    "vacuum", "sweeper", "mopping-robot", "dishwasher", "washer", "dryer",
    "temperature-humidity-sensor", "motion-sensor", "magnet-sensor",
    "illumination-sensor", "air-monitor", "gateway", "router", "remote-control",
    "plant-monitor", "toothbrush", "scale", "body-fat-scale", "clock",
}

CONFIRM_TYPES = {
    "outlet", "switch", "plug", "heater", "water-heater", "bath-heater",
    "electric-blanket", "towel-rack", "kettle", "oven", "microwave-oven",
    "cooker", "rice-cooker", "induction-cooker", "pressure-cooker",
    "health-pot", "valve", "irrigation-system", "water-purifier",
    "window-opener", "motor-controller", "garage-door-opener", "gate",
    "pet-feeder", "fridge",
}

STATUS_ONLY_TYPES = {"lock", "door-lock"}

STATUS_ONLY_PROPS = {"door-state"}

BLOCKED_TYPES = {"safe-box", "camera", "doorbell", "cat-eye"}


def device_type(spec_type):
    parts = (spec_type or "").split(":")
    return parts[3] if len(parts) > 3 else ""


def risk_level(spec_type):
    kind = device_type(spec_type)
    if kind in STATUS_ONLY_TYPES:
        return "status_only"
    if kind in BLOCKED_TYPES:
        return "blocked"
    if kind in SAFE_TYPES:
        return "safe"
    return "confirm"


# 取值校验

def _number(raw, kind):
    if isinstance(raw, bool):
        raise ValueError("需要数字")
    if isinstance(raw, (int, float)):
        num = raw
    else:
        num = float(str(raw).strip())
    if not math.isfinite(num):
        raise ValueError("需要有限的数字")
    if kind == "uint" and num < 0:
        raise ValueError("需要非负整数")
    if kind in ("int", "uint"):
        if num != int(num):
            raise ValueError("需要整数")
        return int(num)
    return float(num)


def _bool(raw):
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text in ("true", "1", "on", "yes", "开"):
        return True
    if text in ("false", "0", "off", "no", "关"):
        return False
    raise ValueError("需要 true 或 false")


def coerce_value(prop, raw):
    kind = prop.get("type")
    if "w" not in (prop.get("rw") or ""):
        raise ValueError(f"{prop['name']} 只读")

    if kind == "bool":
        return _bool(raw)

    if kind in ("int", "uint", "float"):
        value = _number(raw, kind)
        allowed = prop.get("value-list")
        if allowed:
            options = [item["value"] for item in allowed]
            if value not in options:
                raise ValueError(f"可选值为 {options}")
            return value
        bounds = prop.get("range")
        if bounds:
            low, high = bounds[0], bounds[1]
            if value < low or value > high:
                raise ValueError(f"范围为 {low} 到 {high}")
            step = bounds[2] if len(bounds) > 2 else 0
            if step and abs((value - low) / step - round((value - low) / step)) > 1e-9:
                raise ValueError(f"步长为 {step}")
        return value

    if kind == "string":
        return str(raw)

    raise ValueError(f"不支持写入 {kind} 类型")


def find_by_name(items, name):
    matches = [item for item in items if item["name"] == name]
    if not matches:
        names = sorted({item["name"] for item in items})
        raise KeyError(f"没有 {name}，可用的有 {names}")
    if len(matches) > 1:
        raise KeyError(f"有多个 {name}，无法确定要操作哪一个")
    return matches[0]
