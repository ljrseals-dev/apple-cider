import json

import pytest

from executor.runner import load_work_order


def _work_order():
    return {
        "wo_id": "wo-city-rig-001",
        "specialist": "character_rigging",
        "repository": "https://github.com/ljrseals-dev/The-City-of-the-Eye",
        "branch": "apple-cider/city-of-the-eye-autonomous-build",
        "prompt": "Implement the bounded character rigging task.",
        "allowed_paths": ["game/character/", "tests/"],
        "acceptance_criteria": ["C++20", "deterministic", "unit tested"],
    }


def test_load_work_order_accepts_complete_contract(tmp_path):
    path = tmp_path / "work-order.json"
    path.write_text(json.dumps(_work_order()), encoding="utf-8")

    result = load_work_order(path)

    assert result["wo_id"] == "wo-city-rig-001"
    assert result["specialist"] == "character_rigging"


def test_load_work_order_rejects_missing_contract_fields(tmp_path):
    value = _work_order()
    del value["allowed_paths"]
    path = tmp_path / "work-order.json"
    path.write_text(json.dumps(value), encoding="utf-8")

    with pytest.raises(ValueError, match="allowed_paths"):
        load_work_order(path)


def test_load_work_order_rejects_empty_scope(tmp_path):
    value = _work_order()
    value["allowed_paths"] = []
    path = tmp_path / "work-order.json"
    path.write_text(json.dumps(value), encoding="utf-8")

    with pytest.raises(ValueError, match="allowed_paths"):
        load_work_order(path)


def test_load_work_order_rejects_non_object_json(tmp_path):
    path = tmp_path / "work-order.json"
    path.write_text("[]", encoding="utf-8")

    with pytest.raises(ValueError, match="JSON object"):
        load_work_order(path)
