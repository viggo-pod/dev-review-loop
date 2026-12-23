# Dev Review Loop

## Loop

Development runs as a global task registry with independent review loops. `TODOs.md` tracks the units and the human decision board; each `xxx` unit initializes from `TODOs-xxx.md`, accumulates acceptance criteria in `CHECKLIST-xxx.md`, and iterates through `TODOs-xxx-round[n].md`.

## Constraint Rules

### State

Unit state is `pending`, `active`, `paused`, `blocked`, `deferred`, or `complete`. Task and finding status is `pending`, `in_progress`, `blocked`, `resolved`, or `ignored`. Checklist status is `pending`, `pass`, `fail`, `blocked`, `not_applicable`, or `waived`. Review status is `pending` or `clean`.

Unit phase is `plan`, `execution`, `verification`, or `iteration`. The main session advances phases in that order. `pending` units remain in `plan`; `complete` units remain in `verification`. A review with findings enters `iteration` only long enough to register the next round, then returns to `execution`.

Deployment mode is `source-first` or `not-applicable`. The registry records it explicitly for each unit. Incremental UI work uses `source-first`; path names do not determine deployment mode.

`paused` records an explicit user stop. `blocked` records an unmet condition and its resume condition. `deferred`, `ignored`, `waived`, and `not_applicable` record `source`, `reason`, and `evidence` in their disposition. Each state fact has one authority: the global registry owns unit routing and disposition; unit documents own tasks, checks, findings, and task evidence.

Each Checklist entry records cumulative verification failures. Count one failure per entry per verification batch, regardless of command reruns within that batch. At the fifth failed batch, set that Checklist entry to `blocked` and add one unresolved decision to the `TODOs.md` human decision board. Finish every other check in the current batch, then set the unit to `blocked` with blocker type `decision`. A resolved decision records `source`, `decision`, and `evidence`; it releases the linked Checklist entry for re-verification or a justified terminal status. Clear the unit's decision blocker when no pending decisions remain for that unit. Keep resolved rows as history. A later failed batch may create a new pending decision row. When more than three decisions remain unresolved, stop the current goal's subsequent dispatch and verification work and request human decisions.

An archived complete unit retains its completion revisions as historical evidence. Validate the stored revision format and evidence, but do not compare the archived completion digest with later project changes.

A `pending` unit has only `pending` tasks and findings. A validation task remains open until its stated validation is performed; preparation for a validation is a separate execution task.

### Ownership

Project rules define the state model and its invariants. The workflow skill applies the protocol without holding independent state. The main session supervises `TODOs.md`, originates every state transition, and is the sole writer of loop-state documents. Execution agents modify their assigned implementation scope and return completion reports. Review and verification agents return findings and check results. The main session verifies each report before recording a state transition.

### Initialize

Register each unit in `TODOs.md`. Record its phase, deployment mode, authoritative inputs, input revision, implementation scope, dependencies, blocker fields, round, current input, final review, and final evidence. Write round 1 tasks and light execution checks into `TODOs-xxx.md`; write all acceptance and medium/heavy test suites into `CHECKLIST-xxx.md`. Set a unit to `active` in `execution` only when its plan, dependencies, revisions, task table, checklist, and blocker fields are valid.

Each Checklist criterion states an observable result, an executable check or observation, and the evidence target. A generic instruction to reread the Task table is not an acceptance check. New requirements update authoritative input before execution; independent outcomes use independent units. Review findings record mismatches against accepted requirements.

### Round body

The main session packages every open item in the current round for one execution agent. The execution packet contains only light checks such as syntax, type, static, focused contract, or source inspection. `npm test`, Playwright, E2E, integration suites, full regression suites, device acceptance, and equivalent medium/heavy checks belong exclusively to `verification` and must not be executed or used as task evidence during `execution`.

The execution agent completes all assigned items before the main session enters `verification`. For incremental UI work, execution uses source-first deployment or a development server; a built `dist` is reserved for canary or verification deployment. The verification agent then runs the cumulative Checklist independently. Separate review agents inspect the verified work. Findings from round n enter `TODOs-xxx-round[n].md`; each finding links to a cumulative checklist entry and the unit enters `iteration` before the next execution round.

### Acceptance predicate

A unit is `complete` only when every task and finding is `resolved` or `ignored`, every checklist entry is `pass`, `not_applicable`, or `waived`, the final review is `clean`, the final implementation revision matches the current implementation scope, all dependencies are satisfied, and no blocker remains. `ignored` and `waived` require explicit decision evidence. `not_applicable` requires applicability evidence. The global loop is complete when every unit is `complete` or `deferred` and every deferred unit has a recorded disposition.

### Transition

Round 1 executes `TODOs-xxx.md`; its findings form `TODOs-xxx-round1.md`. Round n + 1 executes `TODOs-xxx-round[n].md`; its findings form `TODOs-xxx-round[n+1].md`. Phase transitions are `plan -> execution -> verification -> iteration -> execution`; a clean verification and review may complete the unit without entering `iteration`. A review with findings advances the unit, resets final review to `pending`, and makes the new round document current. Authoritative-input changes invalidate the recorded input revision. Implementation changes invalidate a clean final review and its final revision.

### Concurrency

Run active units concurrently only when their `path:` implementation scopes do not overlap. Treat equal paths and ancestor-descendant paths as overlapping. Keep each unit's round number, checklist, findings, and completion state isolated. Classify blockers as `unit`, `shared`, `external`, or `decision`. Stop only affected units. Resolve shared dependencies in `TODOs.md` before advancing an affected unit.

### Structural conformance

Keep the registry, unit inputs, cumulative checklists, review rounds, dependency graph, revisions, and active scopes structurally valid under `dev-review-loop --check <project-root>`. Run the global check after loop-state changes and before recording unit or global completion. A unit-filtered check is diagnostic only. Structural conformance does not replace implementation tests, review, verification, or acceptance.

## Documents

### TODOs.md

- Contains one registry entry per unit.
- Stores routing, revisions, scopes, dependencies, blockers, disposition, final review, and final evidence.
- Keeps task details and acceptance criteria in the unit documents.
- Contains a decision board with one row per unresolved or resolved human decision.

### TODOs-xxx.md

- Contains the schema marker and round 1 task table.
- Records each task's light execution check, status, evidence, and disposition.
- Keeps `resolved` and `ignored` items as the initial baseline.

### CHECKLIST-xxx.md

- Contains one cumulative entry per criterion.
- Records each criterion's source, check, evidence target, status, evidence, revision, and disposition.
- Records cumulative failed verification batches in `Failures`.
- Adds one criterion for every review finding.
- Owns all formal verification, including medium/heavy automated suites and device acceptance.

### TODOs-xxx-round[n].md

- Contains findings produced by review round n and executed in round n + 1.
- Records each finding's expected behavior, actual behavior, scope, evidence, checklist link, light execution check, status, resolution evidence, and disposition.
- Contains only findings produced by its preceding review.
