# Agent Contracts

## Handoff contract

The main session writes one `handoffs/<handoff-id>.json` record before implementation and seals it into the project-external authority store before dispatch. A handoff ID contains only ASCII letters, digits, `.`, `_`, and `-`, starts with a letter or digit, does not end in `.`, is at most 128 characters, and is not a Windows reserved device name. The orchestrator excludes the global authority store from every implementation-agent filesystem capability. JSON is the canonical YAML 1.2-compatible encoding. An implementation session reads the record without changing loop state and returns evidence under its `return` field.

```json
{
  "handoff_schema": 3,
  "handoff_id": "H-EXAMPLE-01",
  "framework": "dev-review-loop",
  "project_path": "/absolute/path/to/project",
  "implementation_path": "/absolute/path/to/project",
  "task_id": "unit-name",
  "delivery_id": "none",
  "stage_id": "round-1",
  "task_state": "active",
  "phase": "execution",
  "test_tier": "light",
  "deployment_mode": "source-first",
  "priority": "none",
  "input_revision": {"authoritative_inputs": "sha256:<digest>"},
  "implementation_scope": ["path:exact/scope"],
  "dependencies": [],
  "blockers": [],
  "required_checks": ["exact command"],
  "acceptance_criteria": ["exact criterion"],
  "verification_checks": ["npm test"],
  "base_commit": "0123456789abcdef0123456789abcdef01234567",
  "handoff_state": "issued",
  "issued_by": "main-session",
  "issued_at": "2026-10-28T00:00:00Z",
  "issued_digest": "sha256:<canonical-issued-envelope-digest>",
  "state_history": [{"state": "issued", "actor": "main-session", "at": "2026-10-28T00:00:00Z"}]
}
```

The implementation return contains `handoff_id`, `handoff_state`, the issued digest, implementation commit, scope digest, exact Git range file set, every required check with exit code/output digest/revision, findings, and summary. Return acceptance requires a clean project worktree outside the exact handoff and verification-receipt paths. The handoff file cannot attest its own verification. The main session writes `handoffs/verifications/<handoff-id>.json` outside the implementation scope with the handoff ID, issued digest, project path, task ID, `verified_by`, `verified_at`, canonical return digest, evidence digest, and every `verification_checks` command with exit code, output digest, and implementation revision, then seals the receipt digest into the project-external authority store.

Allowed transitions are `issued -> accepted -> working -> returned -> verified`, `issued -> expired`, `accepted -> conflict`, and `working -> blocked`. The main session alone creates `issued`, records `expired`, and records `verified`. Implementation sessions report `accepted`, `working`, `returned`, `conflict`, or `blocked`; those reports do not change unit state. Revision, scope, dependency, or acceptance drift makes the handoff expired. A task has at most one handoff in `issued`, `accepted`, or `working`. `conflict`, `expired`, and `blocked` handoffs cannot support completion.

Load this reference before dispatching the first unit agent, reviewer, or verifier in a run.

## Execution packet

Assign one execution agent to the unit's current round. The agent executes every assigned item and may self-correct only with the assigned light checks before returning its terminal report. Medium/heavy suites are verification work and are never copied into `required_checks`.

Provide:

- unit identifier and round;
- exact task identifiers;
- authoritative inputs and their precedence;
- current input and relevant acceptance criteria;
- implementation scope and allowed write paths;
- required checks;
- fixed `phase=execution` and `test_tier=light`;
- `deployment_mode=source-first` for incremental UI work, otherwise `not-applicable`;
- verification checks withheld from execution and reserved for the verification packet;
- known dependencies and blockers;
- required completion-report fields.

Require this report:

```text
Role: execution
Unit: <xxx>
Round: <n>
Tasks: <ids>
Result: completed | partial | blocked | failed
Changed paths: <paths>
Checks: <command or check -> result>
Evidence: <artifacts or observations>
Scope revision: <sha256 digest after the reported changes>
Decision source: <user instruction or project rule for ignored items, otherwise none>
Open items: <items>
Blockers: <items>
```

Execution checks may include syntax, type, lint, focused static analysis, source inspection, or a narrow contract that does not launch the application stack. They exclude `npm test`, Playwright, E2E, integration/Cypress suites, full regression, real-device acceptance, and equivalent medium/heavy suites. Incremental UI execution deploys source or uses a development server; `dist` is built and deployed only for canary or formal verification.

## Review packet

Provide the unit scope, round input, authoritative acceptance criteria, reported changes, and relevant evidence. Grant read-only access unless a separate repair task is explicitly assigned.

Require this report:

```text
Role: review
Unit: <xxx>
Round: <n>
Result: clean | findings
Scope revision: <sha256 digest reviewed>
Finding: <stable id>
Expected: <required behavior>
Actual: <observed behavior>
Scope: <affected paths or behavior>
Evidence: <reproduction or source>
Acceptance criterion: <binary check>
Disposition: <decision source and reason for ignored findings, otherwise none>
```

Return one complete finding record per defect. A clean result states the inspected scope and checks.

## Verification packet

Enter `verification` only after every assigned execution item has terminal evidence. Provide the exact checklist entries and implementation state to verify. This packet owns `npm test`, Playwright, E2E, integration suites, full regression, built-`dist` canary deployment, and device acceptance. Grant read-only access unless the check itself requires an explicitly authorized mutation.

Require this report:

```text
Role: verification
Unit: <xxx>
Round: <n>
Check: <checklist id>
Result: pass | fail | blocked
Target: implementation | input | external
Revision: <sha256 digest for implementation/input, otherwise none>
Evidence: <command, output, artifact, or observation>
Coverage: <requirement scope covered>
Gap: <unverified scope>
```

## Report handling

- Match every report to its dispatched role, unit, round, and task or check identifiers.
- Verify changed paths remain inside the assigned scope.
- Treat unsupported completion claims as open work.
- Treat partial coverage as incomplete verification.
- Accept `ignored` and `waived` only with an explicit user instruction or project-rule source.
- Accept `not_applicable` only with applicability evidence.
- Convert review findings into state only in the main session.
- Preserve raw evidence references when recording summarized state.
