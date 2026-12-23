# Project Format

Read this reference when initializing, migrating, or repairing a review-loop project. The checker is the executable authority for syntax. Schema 6 is the only accepted schema.

## Registry

`TODOs.md` contains the registry marker and one record per unit:

```markdown
# Review Loop Registry

<!-- dev-review-loop:registry schema=6 -->

## Unit: `example`

- State: `active`
- Phase: `execution`
- Deployment mode: `not-applicable`
- Round: `1`
- Current input: `TODOs-example.md`
- Authoritative inputs: `["path:requirements.md"]`
- Input revision: `sha256:<digest>`
- Implementation scope: `["path:src/example", "path:tests/example"]`
- Dependencies: `[]`
- Blocker type: `none`
- Blockers: `none`
- Resume condition: `none`
- Disposition: `none`
- Final review: `pending`
- Final revision: `none`
- Final evidence: `none`
```

Array fields contain JSON string arrays. `Authoritative inputs` accepts `path:<repo-relative-path>` and versioned `external:<identifier>@<version>` entries. `Implementation scope` accepts `path:<repo-relative-path>` and `external:<identifier>` entries. Project-root paths, absolute paths, parent traversal, and duplicate entries are invalid.

Unit state is `pending`, `active`, `paused`, `blocked`, `deferred`, or `complete`. Blocker type is `none`, `unit`, `shared`, `external`, or `decision`. Final review is `pending` or `clean`. Empty values use `none`; empty arrays use `[]`.

Phase is `plan`, `execution`, `verification`, or `iteration`. `pending` requires `plan`; `complete` requires `verification`.

Deployment mode is `source-first` or `not-applicable`. Set it explicitly from the unit's delivery requirements; path names never infer it.

## Initial input

Every registered unit has `TODOs-xxx.md`:

```markdown
# Tasks: example

<!-- dev-review-loop:input unit=example schema=6 -->

| ID | Task | Light check | Status | Evidence | Disposition |
| --- | --- | --- | --- | --- | --- |
| T001 | Required work | Syntax or focused static check | pending | none | none |
```

Task status is `pending`, `in_progress`, `blocked`, `resolved`, or `ignored`. `resolved` requires evidence. `ignored` uses `source=<source>; reason=<reason>; evidence=<evidence>` in `Disposition`. Active, paused, blocked, and complete units require at least one task.

`Light check` is execution-only. Open tasks cannot assign `npm test`, Playwright, E2E, integration, Cypress, or equivalent medium/heavy suites; place those commands in the Checklist.

The marked schema table is the sole task-state source. Additional canonical task tables and Markdown task checkboxes are invalid; preserve historical context as non-authoritative prose or evidence.

## Checklist

Every registered unit has `CHECKLIST-xxx.md`:

```markdown
# Checklist: example

<!-- dev-review-loop:checklist unit=example schema=6 -->

| ID | Source | Criterion | Check | Target | Status | Evidence | Revision | Failures | Disposition |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C001 | T001 | Required behavior | Exact command or observation | implementation | pending | none | none | 0 | none |
```

Checklist status is `pending`, `pass`, `fail`, `blocked`, `not_applicable`, or `waived`. Target is `implementation`, `input`, or `external`. `pass` requires evidence. A passing implementation or input entry requires a `sha256:` revision. A passing external entry uses `none` for revision. `not_applicable` and `waived` require evidence and `source=<source>; reason=<reason>; evidence=<evidence>` in `Disposition`.

`Failures` is a non-negative cumulative count of failed verification batches for the entry. A verification batch contributes at most one failure per entry, including when its check is rerun. At failure 5, set status to `blocked` and add a decision-board row to `TODOs.md`.

The decision board follows the registry entries in `TODOs.md`:

```markdown
## Human Decisions

<!-- dev-review-loop:decisions schema=6 -->
| ID | Unit | Checklist | Failures | Question | Evidence | Status |
| --- | --- | --- | --- | --- | --- | --- |
```

Decision IDs are unique. `Unit` and `Checklist` identify one registered criterion. `Failures` is at least 5. A pending row must match the linked blocked Checklist entry's current failure count. A resolved row's `Evidence` uses `source=<source>; decision=<decision>; evidence=<evidence>` and its failure count is no greater than the current count. Resolved rows remain as history and release the linked criterion; a later failed batch can add a new pending row. Only pending rows count toward the goal gate. Four or more pending rows produce `DRL146` and block global `--check`.

When a decision is resolved, the main session applies it to the acceptance criterion, sets the criterion to `pending` for re-verification or to a justified terminal status, and clears the unit's decision blocker after all of its pending decisions are resolved.

## Review round

Review findings from round n live in `TODOs-xxx-round[n].md`:

```markdown
# Review Findings: example Round 1

<!-- dev-review-loop:round unit=example round=1 schema=6 -->

| ID | Expected | Actual | Scope | Evidence | Checklist | Light check | Status | Resolution evidence | Disposition |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| F001 | Required behavior | Observed defect | `src/example.py` | Reproduction | C002 | Syntax check | pending | none | none |
```

Finding status is `pending`, `in_progress`, `blocked`, `resolved`, or `ignored`. `resolved` requires resolution evidence. `ignored` uses `source=<source>; reason=<reason>; evidence=<evidence>` in `Disposition`. Every finding links to an existing cumulative checklist entry. Round files contain at least one finding and remain contiguous. A clean review creates no round file.

## Revisions

The checker calculates SHA-256 over sorted relative paths, entry types, and file bytes. Git repositories use tracked files and unignored untracked files inside each declared `path:` scope. Other projects walk those scopes while excluding repository metadata and common cache directories. Symlinks contribute their link target.

`Input revision` covers authoritative input entries. `Final revision` covers the implementation scope. A complete unit's final revision and every passing implementation or input checklist revision match the corresponding current digest.

## Managed rules

The project `AGENTS.md` contains one schema 6 managed block delimited by:

```text
<!-- dev-review-loop:rules:start schema=6 -->
<!-- dev-review-loop:rules:end -->
```

Project-specific rules remain outside the block. Initialization refreshes only a schema 6 managed block. Older projects require semantic migration through `$dev-review-loop --migrate <project-path>`.
