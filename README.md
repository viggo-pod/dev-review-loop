<div align="center">

# 🔁 dev-review-loop

Schema 6 project orchestrator governed by a global `TODOs.md` registry and independent `TODOs-<unit>` review loops.

[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE)
[![CI](https://github.com/cycliclab/dev-review-loop/actions/workflows/ci.yml/badge.svg)](https://github.com/cycliclab/dev-review-loop/actions/workflows/ci.yml)
[![Skills](https://skills.sh/b/cycliclab/dev-review-loop)](https://www.skills.sh/cycliclab/dev-review-loop/dev-review-loop)
[![Python 3](https://img.shields.io/badge/python-3.9%2B-blue.svg)](skills/dev-review-loop/scripts/dev-review-loop)

**[English](README.md) · [简体中文](README-zh.md)**

</div>

`dev-review-loop` manages a global task registry (`TODOs.md`) alongside independent self-iterating unit loops (`TODOs-<unit>.md`). Project-level `AGENTS.md` defines schema 6 phases, states, and completion criteria; the skill handles semantic orchestration while the CLI executes deterministic structural checks and state transitions.

## Highlights

- **Main-session state ownership**: Only the main session writes `TODOs.md` and unit state files; execution, review, and verification subagents return scoped results.
- **Independent review loops**: Run multiple units in parallel or sequentially without cross-contaminating review states.
- **Deterministic CLI**: Initialize, list, check, inspect, pause, resume, archive (`--partial`), manage handoffs (`--handoff-*`), and diagnose (`--doctor`) schema 6 projects via `skills/dev-review-loop/scripts/dev-review-loop` (`--start`, `--run`, and `--migrate` are session-only modes).

## Requirements

- Python 3.9+
- An agent runtime supporting `SKILL.md` directories (Antigravity CLI, Codex, Claude Code, Gemini CLI)

## Installation

```bash
# Via skills CLI
npx skills add cycliclab/dev-review-loop

# Or copy manually
cp -r skills/dev-review-loop ~/.agents/skills/
```

## Usage

```text
$dev-review-loop --list-projects
$dev-review-loop --init /absolute/path/to/project
$dev-review-loop --start /absolute/path/to/project --unit <unit>
$dev-review-loop --run --unit <unit>
$dev-review-loop --check [path] [--unit <unit>]
$dev-review-loop --status [path] [--unit <unit>]
```

See `skills/dev-review-loop/usage.md`, `skills/dev-review-loop/cli.md`, and `skills/dev-review-loop/references/project-format.md` for complete options (including `--archive`, `--partial`, `--handoff-*`, `--doctor`) and schema 6 invariants (`--start`/`--run`/`--migrate` are session-only).

## Repository Structure

```text
dev-review-loop/
├── README.md
├── README-zh.md
├── LICENSE
├── .gitignore
├── skills/
│   └── dev-review-loop/
│       ├── SKILL.md
│       ├── README.md
│       ├── usage.md
│       ├── cli.md
│       ├── agents/
│       ├── docs/
│       ├── references/
│       └── scripts/
│           ├── dev-review-loop
│           ├── dev-review-loop.cmd
│           ├── handoff_contract.py
│           └── tests/
└── evals/
    ├── trigger-eval-set.json
    └── run_self_test.sh
```

## Quality Evidence

```bash
bash evals/run_self_test.sh
```

## License

[MIT](LICENSE)
