import json

import pytest

from muse_mijia.policy import DEFAULT_POLICY, load_policy


def test_missing_policy_file_uses_defaults(tmp_path):
    policy = load_policy(tmp_path / "policy.json")
    assert policy == DEFAULT_POLICY
    policy["types"]["light"]["props"]["on"] = "free"
    assert DEFAULT_POLICY["types"]["light"]["props"]["on"] == "once"


def test_custom_policy_merges_over_defaults(tmp_path):
    path = tmp_path / "policy.json"
    path.write_text(json.dumps({
        "reset_minutes": 60,
        "unlisted": "free",
        "types": {
            "light": {"props": {"on": "free"}},
            "curtain": {"props": {"target-position": {"step": 10}}},
        },
    }))
    policy = load_policy(path)
    assert policy["reset_minutes"] == 60
    assert policy["unlisted"] == "free"
    assert policy["types"]["light"]["props"]["on"] == "free"
    assert policy["types"]["light"]["props"]["brightness"] == {"step": 20}
    assert policy["types"]["light"]["actions"]["toggle"] == "once"
    assert policy["types"]["curtain"]["props"]["target-position"] == {"step": 10}
    assert policy["types"]["air-conditioner"]["props"]["target-temperature"] == {"step": 1}
    assert DEFAULT_POLICY["types"]["light"]["props"]["on"] == "once"
    assert "curtain" not in DEFAULT_POLICY["types"]


@pytest.mark.parametrize("custom", [
    [],
    {"type": {}},
    {"reset_minutes": "30"},
    {"reset_minutes": 0},
    {"reset_minutes": -5},
    {"reset_minutes": True},
    {"reset_minutes": float("inf")},
    {"reset_minutes": float("-inf")},
    {"reset_minutes": float("nan")},
    {"unlisted": "freee"},
    {"types": []},
    {"types": {"light": "free"}},
    {"types": {"light": {"prop": {"on": "free"}}}},
    {"types": {"light": {"props": []}}},
    {"types": {"light": {"props": {"on": "oncee"}}}},
    {"types": {"light": {"props": {"brightness": {"step": "20"}}}}},
    {"types": {"light": {"props": {"brightness": {"step": 0}}}}},
    {"types": {"light": {"props": {"brightness": {"step": True}}}}},
    {"types": {"light": {"props": {"brightness": {"step": float("inf")}}}}},
    {"types": {"light": {"props": {"brightness": {"step": float("nan")}}}}},
    {"types": {"light": {"props": {"brightness": {"step": 20, "extra": 1}}}}},
])
def test_invalid_policy_rejected(tmp_path, custom):
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(custom))
    with pytest.raises(ValueError, match="policy.json"):
        load_policy(path)


def test_broken_json_rejected(tmp_path):
    path = tmp_path / "policy.json"
    path.write_text('{"types": ')
    with pytest.raises(ValueError, match="不是合法 JSON"):
        load_policy(path)
