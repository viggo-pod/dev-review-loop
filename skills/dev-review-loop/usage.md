# Dev Review Loop Usage

## Agent Session

```text
$dev-review-loop
$dev-review-loop --list-projects
$dev-review-loop --init /absolute/path/to/project
$dev-review-loop --start /absolute/path/to/project --unit <unit>
$dev-review-loop --start /absolute/path/to/project --unit <unit> --input /absolute/path/to/input.md
$dev-review-loop --run [path] [--unit <unit>]
$dev-review-loop --migrate /absolute/path/to/project
$dev-review-loop --check [path] [--unit <unit>]
$dev-review-loop --status [path] [--unit <unit>]
$dev-review-loop --pause [path] [--unit <unit>]
$dev-review-loop --resume [path] [--unit <unit>]
$dev-review-loop --archive <path> --unit <unit> [--partial]
$dev-review-loop --handoff-status [path]
$dev-review-loop --handoff-seal [path] --unit <unit>
$dev-review-loop --handoff-check [path] --unit <unit>
$dev-review-loop --handoff-export [path] --unit <unit>
$dev-review-loop --doctor [path]
```

空调用只显示帮助，不解析当前项目。除空调用、`--list-projects`、`--init`、`--migrate`、`--archive` 和无路径的 `--doctor` 外，会话可以从当前目录解析最近的 schema 6 项目；显式路径优先。

`--start`、`--run` 和 `--migrate` 是会话专用模式，不传给 CLI。`--start` 一次只创建一个单元；`--run` 只继续 active 单元；迁移会先备份被替换的循环文档，再转换为 schema 6。

## Lifecycle

1. 语义接入：记录可观察结果、实现范围、排除项、约束、依赖、环境、正常与失败验收和证据归属。
2. `execution`：执行当前轮开放任务，只运行轻量检查。
3. `verification`：执行累计 Checklist，并对已验证实现进行独立对抗审查。
4. `iteration`：将有效发现写入下一轮，再返回 `execution`。
5. 完成：任务与 Checklist 全部终结，当前实现摘要上的最终审查为 clean，依赖满足且没有 blocker。

主会话是 `TODOs.md`、单元文档和 Checklist 的唯一状态写入者。执行 Agent 只修改获准的 `path:` 范围；验证与审查 Agent 只返回报告。

## Human Decisions

Checklist 条目第五次验证失败后，主会话将条目标记为 `blocked`，在 `TODOs.md` 登记待人工决策，并完成当前批次的其他检查；批次结束后，将所属单元标记为 decision-blocked。人工决策结束后，主会话将记录转为 `resolved`，在 Evidence 填写 `source=<source>; decision=<decision>; evidence=<evidence>`，将 Checklist 条目设为待复验或有证据支持的终态，并在该单元没有其他未决决策后清除阻塞状态。

项目存在 4 条或更多未决决策时，`--check` 返回 `DRL146`，`--status` 输出当前状态和未决数量但返回非零。Skill 主会话停止当前 goal 后续派发和验证，将所有待决条目交给用户决定。

## Selection

- `--run` 省略 `--unit` 时列出 active 单元并等待选择。
- `--pause` 省略 `--unit` 时列出 active 单元。
- `--resume` 省略 `--unit` 时列出 paused 单元。
- `--check` 不带 `--unit` 是项目级结构门禁；带 `--unit` 只做局部诊断。

## Handoff

handoff 使用项目内 `handoffs/*.json` 与项目外 authority anchor。派发前由主会话执行 `--handoff-seal` 封存 issued authority；最终验证后写入独立回执并再次封存。`--handoff-status`、`--handoff-check` 和 `--handoff-export` 不派发 Agent，也不修改循环状态。

跨进程派发必须把实现 Agent 的文件能力限制到声明的实现范围和 handoff 返回文件；同用户、无限制文件系统进程不满足该 authority 模型。

## Input Safety

`--input` 的原始要求作为来源保留。迁移替换文档前，在 `.dev-review-loop/migrations/schema<old>/` 创建 `.old.md` 备份；备份冲突或状态映射不明确时停止。`ignored`、`waived` 和 `not_applicable` 必须有明确来源、理由和证据。

