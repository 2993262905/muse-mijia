import pytest

from muse_mijia.safety import _number, coerce_value, device_type, find_by_name, risk_level

LAMP = "urn:miot-spec-v2:device:light:0000A001:yeelink-lamp4:1"
PLUG = "urn:miot-spec-v2:device:outlet:0000A002:cuco-v3:1"
LOCK = "urn:miot-spec-v2:device:lock:0000A038:loock-v1:1"
ODD = "urn:miot-spec-v2:device:something-new:0000A0FF:x-y:1"


def prop(**kw):
    base = {"name": "brightness", "type": "uint", "rw": "rw", "range": [1, 100, 1], "value-list": None}
    base.update(kw)
    return base


def test_device_type():
    assert device_type(LAMP) == "light"
    assert device_type("") == ""
    assert device_type(None) == ""


def test_risk_levels():
    assert risk_level(LAMP) == "safe"
    assert risk_level(PLUG) == "confirm"
    assert risk_level(LOCK) == "status_only"
    assert risk_level("urn:miot-spec-v2:device:camera:0000A01C:chuangmi-c1:1") == "blocked"
    assert risk_level(ODD) == "confirm"


def test_bool():
    on = prop(name="on", type="bool", range=None)
    assert coerce_value(on, "true") is True
    assert coerce_value(on, "关") is False
    with pytest.raises(ValueError):
        coerce_value(on, "maybe")


def test_range_and_step():
    assert coerce_value(prop(), "60") == 60
    with pytest.raises(ValueError):
        coerce_value(prop(), "0")
    with pytest.raises(ValueError):
        coerce_value(prop(), "50.5")
    temp = prop(name="color-temperature", range=[2700, 6500, 100])
    assert coerce_value(temp, "3000") == 3000
    with pytest.raises(ValueError):
        coerce_value(temp, "3050")


def test_enum():
    mode = prop(name="mode", range=None, **{"value-list": [{"value": 0, "description": "Auto"}, {"value": 2, "description": "Sleep"}]})
    assert coerce_value(mode, "2") == 2
    with pytest.raises(ValueError):
        coerce_value(mode, "1")


def test_read_only_and_bad_types():
    with pytest.raises(ValueError):
        coerce_value(prop(rw="r"), "10")
    with pytest.raises(ValueError):
        coerce_value(prop(), "true")
    with pytest.raises(ValueError):
        coerce_value(prop(type="float", range=None), "nan")


def test_find_by_name():
    items = [{"name": "on"}, {"name": "brightness"}]
    assert find_by_name(items, "on")["name"] == "on"
    with pytest.raises(KeyError):
        find_by_name(items, "volume")


def test_find_by_name_rejects_duplicates():
    items = [{"name": "on"}, {"name": "on"}]
    with pytest.raises(KeyError):
        find_by_name(items, "on")


def test_int_rejects_infinity():
    for raw in ("inf", "-inf", "nan", float("inf")):
        with pytest.raises(ValueError):
            _number(raw, "int")


def test_uint_rejects_negative():
    assert coerce_value(prop(range=None), "0") == 0
    with pytest.raises(ValueError):
        coerce_value(prop(range=None), "-1")
    with pytest.raises(ValueError):
        _number(-1, "uint")
