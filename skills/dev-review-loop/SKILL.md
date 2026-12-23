---
name: dev-review-loop
description: Initialize, list, start, run, migrate, check, inspect, pause, resume, or orchestrate project work governed by a global TODOs.md and independent TODOs-xxx review loops; the main session owns state while execution, review, and verification agents report scoped results.
license: MIT
metadata:
  author: viggo-pod
  category: workflow-orchestration
  tags: [ReviewLoop, TODO, Schema6, Orchestration]
---

# Dev Review Loop

Apply the nearest project `AGENTS.md` as the authority for state names, document semantics, transitions, and acceptance. This skill supplies the protocol; it does not replace project rules or become a second state store.

Use [usage](usage.md) for agent-session behavior and [CLI](cli.md) for deterministic command behavior.

## Authority

- Keep `TODOs.md` and every unit state document under main-session ownership.
- Treat persisted project files and verified worktree evidence as authoritative.
- Let agents change only their assigned `path:` implementation scopes.
- Convert agent reports into state transitions only after independent verification.
- Accept `ignored` and `waived` only from an explicit user instruction or project rule.
- Keep each unit's scope, round sequence, checklist, findings, revisions, and evidence isolated.

Read [agent contracts](references/agent-contracts.md) before the first dispatch in a run. Read [project format](references/project-format.md) before initialization, migration, or repair.

## Modes

- With no mode flag, do not inspect or modify a project. Summarize the available agent-session modes (`--list-projects`, `--init`, `--start`, `--run`, `--migrate`, `--check`, `--status`, `--pause`, `--resume`, `--archive`, `--handoff-status`, `--handoff-seal`, `--handoff-check`, `--handoff-export`, `--doctor`, `--unit`, `--partial`) and CLI modes from `usage.md` and `cli.md`, explaining path resolution, unit selection, migration, and that `--start`/`--run`/`--migrate` are session-only.

- Resolve the CLI from this skill's own `scripts/dev-review-loop` path. Never resolve it relative to the managed project.
- For `--list-projects`, run the CLI without resolving a project from the current directory. Report every registered absolute path and its currently detected schema. Preserve unavailable entries as `schema=unavailable`.
- For `--start [project-path] [--unit <unit>] [--input <file>]`, resolve the project and read the request or input before writing. Require a concrete task. Apply the semantic intake gate below, then initialize if needed. Derive the identifier only when omitted. Create exactly one registered unit, normalize or create its round 1 task table and Checklist, calculate its input revision, set it active when its gates pass, run the global check, and execute round 1. A bare `--init` never invents a unit.
- For `--run [project-path] [--unit <unit>]`, list eligible `active` units when the identifier is omitted. After selection, reconcile and continue the selected active unit without changing a paused unit.
- For `--check [project-path] [--unit <unit>]`, resolve an explicit path first; otherwise use the nearest managed project root. Run the CLI without editing the project. Treat the unfiltered check as the only structural completion gate.
- For `--init <project-path>`, inspect the target before writing. Use the CLI only for an empty project or a project carrying the schema 6 managed marker. A successful initialization registers the normalized project path and schema in the global project registry. Older and unmanaged projects require migration.
- For `--migrate <project-path>`, preserve current working-tree bytes, back up every replaced loop document under `.dev-review-loop/migrations/schema<old>/` with an `.old.md` name, translate task meaning and evidence into schema 6, initialize all verification failure counts to zero, preserve decision history, replace the managed rules block, and run the global check. Abort on a conflicting backup or ambiguous status mapping. Finish by running CLI `--init` against the migrated schema 6 project so it enters the global project registry.
- For `--status [project-path] [--unit <unit>]`, run the CLI against the explicit path or current project. Report unit metadata and counts for every Task/Finding and Checklist status, including zero counts, without editing state.
- Treat `DRL146` from `--check` as a hard goal gate: stop further dispatch and verification, report the pending decision rows and request human decisions. `--status` may return exit code 1 for this gate but still prints the project state and pending decision count.
- For `--pause [project-path] [--unit <unit>]`, use the explicit eligible unit or list `active` units and wait for a selection. Run the CLI with `--unit <xxx>`, report the persisted `paused` state, and stop that unit's work.
- For `--resume [project-path] [--unit <unit>]`, use the explicit eligible unit or list `paused` units and wait for a selection. Run the CLI with `--unit <xxx>`, reconcile its revisions, dependencies, blockers, and worktree, then continue only that unit.
- Treat `--start`, `--run`, and `--migrate` as session-only modes; never pass them to the CLI.
- For `--handoff-seal`, require an exact `--unit`, a cross-platform safe handoff identifier, and a clean Git worktree outside the handoff files. The main session seals `issued` before dispatch and seals `verified` after writing its external receipt. Store authority anchors outside the project through the platform-specific global state directory. Dispatch implementation agents with a filesystem capability limited to the declared implementation scope and handoff return file; a same-user unrestricted process is outside this authority model.
- For `--handoff-status`, `--handoff-check`, and `--handoff-export`, read handoff schema 3 records from `handoffs/*.json` without dispatching agents or changing loop state. Check or export requires `--unit`. Reject records without a matching out-of-project authority anchor.
- A `verified` handoff requires a separate main-session receipt at `handoffs/verifications/<handoff-id>.json` and a sealed receipt digest; never accept verification embedded in the handoff file. Keep the receipt outside every implementation scope.
- For `--doctor [project-path]`, report package, documentation, compilation, tests, registry, framework-boundary, and handoff defects without repairing them.

- In verification, count at most one failed result per Checklist entry per verification batch. At failure 5, mark the entry `blocked` and add a `pending` human decision row to `TODOs.md`; finish the current batch, then set the unit `blocked` with blocker type `decision`.
- When the user resolves a decision, change its board row to `resolved` and replace its evidence with `source=<source>; decision=<decision>; evidence=<evidence>`. Apply that decision to the criterion, set the Checklist entry to `pending` for re-verification or to a justified terminal status, and clear the unit's decision blocker when no pending decisions remain for that unit. Resume implementation or verification according to the resulting open work. Keep resolved rows as history; a later failed batch may create a new pending decision row.
- More than three pending decisions is a hard goal gate. Stop the current goal's later dispatch and verification work, list the pending rows, and request user decisions. Do not continue because another command returned success.

## Initialize

1. Read the project rules and inspect existing task material.
2. Derive one stable identifier for each independently executable unit.
3. Record schema 6 registry fields, phase, explicit deployment mode, JSON arrays, current input revision, and parseable implementation scopes.
4. Create the initial task table and cumulative checklist for each unit.
5. Set a unit to `active` only when dependencies, revisions, tasks, checks, and blocker fields satisfy the project rules.
6. Run the global structural check. Keep every reported error open before dispatch.
7. Register the project globally only after the structural check passes.

## Resume

1. Reconcile every registry entry with its unit documents and current input and scope digests.
2. Reset stale clean reviews and implementation evidence before further state transitions.
3. Keep conflicting, missing, or unverifiable state open and record the blocker type and resume condition.
4. Select active units whose dependencies are satisfied.
5. Run units concurrently only when their declared `path:` scopes do not overlap.
6. Run the global structural check before dispatch.

## Semantic intake gate

Before creating a unit from either a request or `--input`, identify its observable outcome, implementation scope, excluded work, constraints, dependencies, environment, normal and failure acceptance, and evidence owner. Preserve the original requirement and its source. Normalize wording only when meaning is unchanged. Ask the user only about missing decisions that materially affect implementation or acceptance; do not invent answers. For routine unambiguous tasks, complete this pass without an interview. Use a separate interactive grilling skill only when explicitly requested or when the user accepts a deeper interview.

Write execution actions into the Task table and independently decidable acceptance into the Checklist. An item whose wording says to validate an external behavior remains open until that validation occurs; preparation for an external check is a distinct execution task. Give each criterion an observable expected result, exact check or observation, evidence target, and normal/failure coverage as applicable. Do not use a generic instruction to re-read the TODO as the check. Put new product requirements into authoritative input before execution; start a separate unit when they can be accepted independently. Review findings record observed mismatches against already accepted requirements.

## Run a unit round

1. Round 1 uses `TODOs-xxx.md`; round `r > 1` uses `TODOs-xxx-round[r-1].md`.
2. Build a minimal packet from authoritative inputs, current open items, relevant checklist entries, scope, dependencies, blockers, required checks, and evidence requirements.
3. Set the unit phase to `execution` and dispatch one execution agent for every open item in the current round. Give it only light checks; keep `npm test`, Playwright, E2E, integration suites, full regression, and device acceptance out of the execution packet.
4. Verify reported paths, checks, evidence, and current worktree state. Record only verified results.
5. After every execution item is terminal, set the unit phase to `verification`. Dispatch verification agents to run every Checklist check, including medium/heavy suites. For incremental UI, use source-first deployment during execution and built `dist` only for canary or verification.
6. Dispatch an independent adversarial review against the verified round.
7. Normalize each valid finding into the schema 6 round table and add its linked checklist criterion. Set phase to `iteration` while creating the next round, then return it to `execution`.
8. Advance to the next round when findings remain. Reset final review and final revision.
9. On a clean review, calculate the current implementation digest and apply the completion gate while phase remains `verification`.

## Completion gate

Mark a unit `complete` only when every task and finding is `resolved` or explicitly `ignored`, every checklist entry is terminal, the final review is clean at the current scope digest, dependencies are satisfied, and no blocker remains. Record final evidence in `TODOs.md`, then run the global structural check.

## State-writing discipline

The main session originates and approves every transition. A helper may mechanically persist an authorized update, but it never chooses a state. Agents return reports; they do not edit loop-state documents.
