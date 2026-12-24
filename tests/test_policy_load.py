import json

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
