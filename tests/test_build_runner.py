from __future__ import annotations

import argparse

import pytest

from entrypoints.build_runner import validate_delivery, validate_target


def test_validate_delivery_requires_explicit_acceptance() -> None:
    result = {
        "accepted": True,
        "summary": "Inventory complete",
        "findings": [],
        "limitations": ["No runtime tests executed"],
    }
    assert validate_delivery(result) == result


@pytest.mark.parametrize(
    "value",
    [
        None,
        {},
        {"accepted": False, "summary": "No", "findings": [], "limitations": []},
        {"accepted": True, "summary": "", "findings": [], "limitations": []},
        {"accepted": True, "summary": "ok", "findings": {}, "limitations": []},
    ],
)
def test_validate_delivery_rejects_incomplete_or_unaccepted_payload(value) -> None:
    with pytest.raises(ValueError):
        validate_delivery(value)


def test_validate_target_rejects_wrong_branch(tmp_path, monkeypatch) -> None:
    import entrypoints.build_runner as runner

    values = iter(["main", "abc123", ""])
    monkeypatch.setattr(runner, "git_value", lambda *_args: next(values))
    with pytest.raises(RuntimeError, match="expected"):
        validate_target(tmp_path, "feature", "abc123")


def test_validate_target_rejects_dirty_worktree(tmp_path, monkeypatch) -> None:
    import entrypoints.build_runner as runner

    values = iter(["feature", "abc123", " M tracked.py"])
    monkeypatch.setattr(runner, "git_value", lambda *_args: next(values))
    with pytest.raises(RuntimeError, match="dirty"):
        validate_target(tmp_path, "feature", "abc123")
