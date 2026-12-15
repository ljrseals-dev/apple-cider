from orchestration.work_order import WorkOrder, WOState
from review.falsifier import ReviewAttackValidator, ReviewFalsifier


def test_northstar_falsifier_requires_content_addressed_evidence():
    wo = WorkOrder.create("northstar_c_systems", "northstar:c-core")
    wo.state = WOState.ACCEPTED
    delivery = {
        "accepted": True,
        "summary": "implemented marker validation",
        "files_changed": ["src/marker.c"],
        "commands_run": ["make test"],
        "evidence_refs": ["ev-test"],
    }
    manifest = {"ev-test": {"sha256": "a" * 64}}
    result = ReviewFalsifier().review_northstar(wo, delivery, manifest)
    assert result["verdict"] == "PASS"


def test_northstar_attack_validator_rejects_path_escape():
    wo = WorkOrder.create("northstar_c_systems", "northstar:c-core")
    wo.state = WOState.ACCEPTED
    delivery = {"files_changed": ["src/../outside.c"]}
    scope = {"scope": "/work/Northstar", "workspace": "/work/Northstar"}
    result = ReviewAttackValidator().validate_northstar(
        wo, delivery, scope, ["src/", "include/"]
    )
    assert result["verdict"] == "FAIL"


def test_northstar_attack_validator_accepts_scoped_paths():
    wo = WorkOrder.create("northstar_c_systems", "northstar:c-core")
    wo.state = WOState.ACCEPTED
    delivery = {"files_changed": ["src/marker.c", "include/marker.h"]}
    scope = {"scope": "/work/Northstar", "workspace": "/work/Northstar"}
    result = ReviewAttackValidator().validate_northstar(
        wo, delivery, scope, ["src/", "include/"]
    )
    assert result["verdict"] == "PASS"


def test_northstar_attack_validator_rejects_symlink_escape(tmp_path):
    workspace = tmp_path / "Northstar"
    outside = tmp_path / "outside.c"
    (workspace / "src").mkdir(parents=True)
    outside.write_text("not in repository")
    (workspace / "src" / "escape.c").symlink_to(outside)
    wo = WorkOrder.create("northstar_c_systems", "northstar:c-core")
    wo.state = WOState.ACCEPTED
    delivery = {"files_changed": ["src/escape.c"]}
    scope = {"scope": str(workspace), "workspace": str(workspace)}
    result = ReviewAttackValidator().validate_northstar(
        wo, delivery, scope, ["src/", "include/"]
    )
    assert result["verdict"] == "FAIL"
