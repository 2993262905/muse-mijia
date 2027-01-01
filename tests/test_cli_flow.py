import json
import os
import stat

import pytest

from muse_mijia import cli

SPEC = {
    "properties": [
        {"name": "on-2", "type": "bool", "rw": "rw", "range": None, "value-list": None, "method": {"siid": 2, "piid": 1}},
        {"name": "mode", "type": "uint", "rw": "rw", "range": None,
         "value-list": [{"value": 2}, {"value": 3}], "method": {"siid": 2, "piid": 2}},
        {"name": "target-temperature", "type": "float", "rw": "rw", "range": [16, 31, 0.5],
         "value-list": None, "method": {"siid": 2, "piid": 4}},
    ],
    "actions": [],
}

DEV = {"did": "1", "name": "空调", "model": "x", "type": "air-conditioner", "spec_type": "s",
       "online": True, "home": "家", "room": "卧室", "risk": "safe"}


class FakeApi:
    def __init__(self):
        self.values = {(2, 1): True, (2, 2): 2, (2, 4): 26.0}

    def get_devices_prop(self, query):
        return [{"value": self.values[(q["siid"], q["piid"])], "code": 0} for q in query]

    def set_devices_prop(self, item):
        self.values[(item["siid"], item["piid"])] = item["value"]
        return {"code": 0}


@pytest.fixture
def env(tmp_path, monkeypatch):
    for name in ("POLICY_FILE", "STATE_FILE", "AUDIT_FILE"):
        monkeypatch.setattr(cli, name, tmp_path / getattr(cli, name).name)
    monkeypatch.setattr(cli, "READBACK_DELAY", 0)
    api = FakeApi()
    monkeypatch.setattr(cli, "open_api", lambda: api)
    monkeypatch.setattr(cli, "pick_device", lambda api, target: dict(DEV))
    monkeypatch.setattr(cli, "load_spec", lambda dev: SPEC)
    return api


def run(argv, capsys):
    cli.main(argv)
    return json.loads(capsys.readouterr().out)


def test_temperature_one_degree_then_ask(env, capsys):
    assert run(["set", "1", "target-temperature", "25"], capsys)["verified"]
    out = run(["set", "1", "target-temperature", "24"], capsys)
    assert out["error"] == "confirm_required"
    assert env.values[(2, 4)] == 25
    done = run(["confirm", out["confirm_code"]], capsys)
    assert done["verified"] and env.values[(2, 4)] == 24
    assert run(["confirm", out["confirm_code"]], capsys)["error"] == "bad_code"


def test_power_once(env, capsys):
    assert run(["set", "1", "on-2", "false"], capsys)["ok"]
    assert run(["set", "1", "on-2", "true"], capsys)["error"] == "confirm_required"


def test_mode_always_asks(env, capsys):
    assert run(["set", "1", "mode", "3"], capsys)["error"] == "confirm_required"


def test_custom_policy_file(env, capsys):
    cli.POLICY_FILE.write_text(json.dumps({"types": {"air-conditioner": {"props": {"mode": "free"}}}}))
    assert run(["set", "1", "mode", "3"], capsys)["ok"]


LOCK_SPEC = {
    "properties": [
        {"name": "door-state", "type": "uint", "rw": "r", "range": None,
         "value-list": [{"value": 1, "description": "Locked"}, {"value": 2, "description": "Unlocked"}],
         "method": {"siid": 3, "piid": 1}},
        {"name": "lock-history-string", "type": "string", "rw": "r", "range": None, "value-list": None,
         "method": {"siid": 3, "piid": 2}},
        {"name": "door-operation-volume", "type": "uint", "rw": "rw", "range": None,
         "value-list": [{"value": 0, "description": "Silent"}], "method": {"siid": 3, "piid": 3}},
    ],
    "actions": [{"name": "lock-action", "description": "", "method": {"siid": 3, "aiid": 1}}],
}

LOCK = dict(DEV, did="9", name="大门锁", type="lock", risk="status_only")


@pytest.fixture
def lock_env(env, monkeypatch):
    env.values.update({(3, 1): 1, (3, 2): "secret", (3, 3): 2})
    monkeypatch.setattr(cli, "pick_device", lambda api, target: dict(LOCK))
    monkeypatch.setattr(cli, "load_spec", lambda dev: LOCK_SPEC)
    return env


def test_lock_reads_only_door_state(lock_env, capsys):
    out = run(["get", "9"], capsys)
    assert out["values"] == {"door-state": 1}
    assert out["labels"] == {"door-state": "Locked"}
    assert run(["get", "9", "lock-history-string"], capsys)["error"] == "unknown_property"


def test_lock_cannot_be_changed(lock_env, capsys):
    assert run(["set", "9", "door-operation-volume", "0"], capsys)["error"] == "status_only"
    assert run(["action", "9", "lock-action"], capsys)["error"] == "status_only"
    spec = run(["spec", "9"], capsys)
    assert [p["name"] for p in spec["properties"]] == ["door-state"] and spec["actions"] == []


def test_invalid_policy_file_blocks_set(env, capsys):
    cli.POLICY_FILE.write_text('{"types": {"air-conditioner": {"props": {"mode": "freee"}}}}')
    out = run(["set", "1", "target-temperature", "25"], capsys)
    assert out["error"] == "invalid_policy"
    assert "air-conditioner.props.mode" in out["message"]
    assert env.values[(2, 4)] == 26.0
    assert run(["limits"], capsys)["error"] == "invalid_policy"


def test_corrupt_state_file_blocks_set(env, capsys):
    cli.STATE_FILE.write_text("{not json")
    out = run(["set", "1", "target-temperature", "25"], capsys)
    assert out["error"] == "invalid_state"
    assert env.values[(2, 4)] == 26.0
    cli.STATE_FILE.write_text('{"changes": []}')
    out = run(["set", "1", "target-temperature", "25"], capsys)
    assert out["error"] == "invalid_state"
    assert env.values[(2, 4)] == 26.0


@pytest.mark.skipif(not hasattr(os, "fchmod"), reason="POSIX file modes only")
def test_private_files_tighten_existing_permissions(env):
    cli.STATE_FILE.write_text("{}")
    cli.AUDIT_FILE.write_text("")
    os.chmod(cli.STATE_FILE, 0o644)
    os.chmod(cli.AUDIT_FILE, 0o644)
    cli.save_state({"changes": {}, "pending": {}})
    cli.audit({"op": "set"})
    assert stat.S_IMODE(cli.STATE_FILE.stat().st_mode) == 0o600
    assert stat.S_IMODE(cli.AUDIT_FILE.stat().st_mode) == 0o600


def test_malformed_state_entries_block_set(env, capsys):
    bad_states = [
        {"changes": {"1:on-2": 123}},
        {"changes": {"1:on-2": {"baseline": True}}},
        {"changes": {"1:on-2": {"baseline": True, "time": "soon"}}},
        {"pending": {"abcd1234": {"command": {"op": "explode"}, "summary": "s", "time": 1}}},
        {"pending": {"abcd1234": {"command": {"op": "set", "did": "1"}, "summary": "s", "time": 1}}},
    ]
    for bad in bad_states:
        cli.STATE_FILE.write_text(json.dumps(bad))
        out = run(["set", "1", "target-temperature", "25"], capsys)
        assert out["error"] == "invalid_state", bad
        assert env.values[(2, 4)] == 26.0
