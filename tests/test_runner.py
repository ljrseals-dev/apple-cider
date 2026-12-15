import json

import pytest

from executor.runner import load_work_order


def _work_order():
    return {
        "wo_id": "wo-city-rig-001",
        "specialist": "character_rigging_specialist",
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
    assert result["specialist"] == "character_rigging_specialist"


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


from executor.runner import _is_allowed, _repository_slug


def test_repository_slug_normalizes_https_and_ssh_remotes():
    https = "https://github.com/ljrseals-dev/The-City-of-the-Eye.git"
    ssh = "git@github.com:ljrseals-dev/The-City-of-the-Eye.git"

    assert _repository_slug(https) == _repository_slug(ssh)


def test_allowed_path_checks_directory_and_glob():
    allowed = ["game/character/", "tests/*.cpp"]

    assert _is_allowed("game/character/CharacterRig.hpp", allowed)
    assert _is_allowed("tests/character_rig_test.cpp", allowed)
    assert not _is_allowed("src/unrelated.cpp", allowed)


from orchestration.registry import get_specialist


def test_character_rigging_specialist_is_registered():
    specialist = get_specialist("character_rigging_specialist")

    assert specialist.specialist_class == "game_character"
    assert "skeleton_hierarchy" in specialist.capabilities


def test_load_work_order_rejects_parent_traversal_scope(tmp_path):
    value = _work_order()
    value["allowed_paths"] = ["../outside/"]
    path = tmp_path / "work-order.json"
    path.write_text(json.dumps(value), encoding="utf-8")

    with pytest.raises(ValueError, match="inside the repository"):
        load_work_order(path)
