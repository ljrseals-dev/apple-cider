# Project Cortex → Apple Cider work-order bridge

## Purpose

The orchestration.cortex.stage_cortex_work_order function links already-ingested
Cortex sensory-event evidence to an Apple Cider work order. The specialist and
research stage are resolved from Apple Cider's registry; callers cannot supply
an arbitrary stage.

## Explicit staging only

The function validates that every evidence ID exists in the append-only
EvidenceStore and has artifact type cortex.sensory-event/v1. It registers a
work order in CREATED state and attaches the evidence IDs to WorkOrder.evidence_refs.

It does not:
- dispatch the work order or invoke a specialist;
- read or dereference the sensory payload reference;
- change the evidence envelope or its truth status;
- accept VERIFIED as a sensory truth status;
- alter the ACCEPTED → VERIFIED review transition or its two
  independent falsification gates.

A caller must make a separate, explicit decision to call
conductor.dispatch(work_order.wo_id). Scope and registry checks still apply at
staging and dispatch. This adapter does not create a new approval or review role
and must not be treated as an automatic approval mechanism.

## Example

    from orchestration.cortex import stage_cortex_work_order

    work_order = stage_cortex_work_order(
        conductor,
        specialist="report_writer",
        evidence_ids=[evidence_item.evidence_id],
        issue_reason="prepare a sourced observation summary",
    )
    assert work_order.state.value == "created"

    # Dispatch is a separate operator-controlled step.
    # conductor.dispatch(work_order.wo_id)

## Validation boundary

Unit tests cover evidence existence/type, duplicate references, specialist
registry and scope enforcement, and the invariant that staging leaves the work
order in CREATED. Local execution is not claimed unless performed separately;
CI is the recorded validation source for this PR.
