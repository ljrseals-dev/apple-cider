# Agent verification milestone

## Purpose

Implement the master prompt as a fail-closed orchestration system. The manifest
is authoritative for declared roles, but is not proof that any component is
installed, callable, secure, or integrated.

## Pinned manifest

The ten entries are declared in `orchestration/stack_manifest.py`. Each entry
records its repository identity where known, declared capabilities, and safety
constraints. Silica Toolkit has no confirmed repository identity in the evidence
available to this implementation and therefore cannot be registered or dispatched.
Hermes Agent is an external Nous Research dependency, not a ljrseals-dev project.

## Registry boundary

`SpecialistRegistry` only dispatches to explicitly registered adapters. It
rejects unknown agents, undeclared capabilities, missing adapters, mismatched
agent identities, unpinned adapter versions, contract mismatches, and deliveries
without artifact hashes. The current implementation provides the interface and
policy checks; it does not supply live adapters for the ten agents.

## Required verification sequence

1. Pin each repository to a reviewed commit or release.
2. Inspect source, dependency manifests, CI workflows, security boundaries, and
   runtime configuration for each component.
3. Register an adapter only after its interface and security contract are reviewed.
4. Dispatch a narrowly scoped work order and collect SHA-256-addressed artifacts.
5. Run the falsifier and blind replay validators independently.
6. Run StackAlign against observed evidence, not manifest declarations.
7. Emit a report. Any absent source, missing adapter, failed check, or missing
   evidence remains UNVERIFIED.

## Important current limitations

- No live specialist adapters are implemented by this milestone.
- No gate service or signing identity is wired into the registry.
- No append-only evidence backend is wired into the registry.
- No StackAlign CLI adapter or Watchtower observer adapter is wired in.
- Pinecone Neural is not deployed by this code.
- Hermes Agent is not installed or configured by this code.
- The Silica Toolkit repository identity is unresolved.
- No tests are claimed as run. CI must execute the test suite before this code is
  treated as validated.

## Security and repository boundaries

No credentials are embedded. No telemetry is introduced. No code in
`redesigned-fiesta` is modified; its manifest entry is registry-only. Repository
changes remain isolated to apple-cider until a separate contract authorizes
another repository write session.

## Gate authentication limitation

The current `GateAttestation` value object validates reviewer labels and
evidence-hash syntax, but it does not authenticate the caller or cryptographically
verify a gate signature. The `actor_role` argument is a policy-level guard, not
an identity proof. Consequently, this implementation must not be used as a
security boundary or to issue a production VERIFIED verdict. Before enabling
real verdict transitions, add independently provisioned gate identities,
signature verification, replay protection, and a trusted append-only evidence
backend. Until then, gate execution and authenticity remain UNVERIFIED.
