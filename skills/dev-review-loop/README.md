# Dev Review Loop

`dev-review-loop` 管理一个全局任务注册表和多个独立自迭代单元。项目级 `AGENTS.md` 定义 schema 6 阶段、部署模式、状态与完成规则；Skill 负责语义编排和迁移；CLI 负责确定性结构检查与有限状态操作。

## Agent 会话调用

```text
$dev-review-loop
$dev-review-loop --list-projects
$dev-review-loop --init /absolute/path/to/project
$dev-review-loop --start /absolute/path/to/project --unit <unit>
$dev-review-loop --start /absolute/path/to/project --unit <unit> --input /absolute/path/to/input.md
$dev-review-loop --run --unit <unit>
$dev-review-loop --migrate /absolute/path/to/project
$dev-review-loop --check
$dev-review-loop --check /absolute/path/to/project
$dev-review-loop --check /absolute/path/to/project --unit <unit>
$dev-review-loop --status
$dev-review-loop --status --unit <unit>
$dev-review-loop --pause
$dev-review-loop --resume
$dev-review-loop --archive /absolute/path/to/project --unit <unit> [--partial]
$dev-review-loop --handoff-status [path]
$dev-review-loop --handoff-seal [path] --unit <unit>
$dev-review-loop --handoff-check [path] --unit <unit>
$dev-review-loop --handoff-export [path] --unit <unit>
$dev-review-loop --doctor [path]
```

省略路径时，Skill 使用当前目录所属的 Review Loop 项目。`--start`、`--run` 和 `--migrate` 是 session-only 会话编排模式，不是 CLI 参数；`--pause` 和 `--resume` 先列出合格单元，等待用户选择后再修改状态。

空调用会分别显示 Agent 会话模式和直接 CLI 模式，并说明路径、迁移、交互选择和 `--unit` 的差异。

## CLI 调用

```bash
scripts/dev-review-loop --init /absolute/path/to/project
scripts/dev-review-loop --list-projects
scripts/dev-review-loop --check /absolute/path/to/project
scripts/dev-review-loop --check /absolute/path/to/project --unit <unit>
scripts/dev-review-loop --status /absolute/path/to/project
scripts/dev-review-loop --status /absolute/path/to/project --unit <unit>
scripts/dev-review-loop --pause /absolute/path/to/project
scripts/dev-review-loop --pause /absolute/path/to/project --unit <unit>
scripts/dev-review-loop --resume /absolute/path/to/project
scripts/dev-review-loop --resume /absolute/path/to/project --unit <unit>
scripts/dev-review-loop --archive /absolute/path/to/project --unit <unit>
scripts/dev-review-loop --archive /absolute/path/to/project --unit <unit> --partial
scripts/dev-review-loop --handoff-status /absolute/path/to/project
scripts/dev-review-loop --handoff-seal /absolute/path/to/project --unit <unit>
scripts/dev-review-loop --handoff-check /absolute/path/to/project --unit <unit>
scripts/dev-review-loop --handoff-export /absolute/path/to/project --unit <unit>
scripts/dev-review-loop --doctor [/absolute/path/to/project]
```

除 `--list-projects` 和不带路径的 `--doctor` 外，CLI 必须显式提供项目路径。默认 `--check` 是项目级全局结构门；带 `--unit` 的检查只用于局部诊断，不能证明项目整体通过。CLI 不创建或运行单元，不执行实现测试，不进行 schema 语义迁移，也不交互选择单元。

`--archive` 只处理 `complete` 单元。默认模式要求全局检查通过且单元文档齐全；`--partial` 可在检查失败或文档缺失时归档现有文档，并在 `archive/<unit>/ARCHIVE.md` 记录已移动文件、缺失文件和检查错误数。归档保留注册表条目；局部归档遇到写入错误时会尝试回滚已移动文件。

Checklist 项第五次验证失败后，主会话将其标记为 `blocked` 并登记待人工决策；完成当前验证批次后，将单元设为 `blocked` 且 blocker type 为 `decision`。人工决策完成时，决策行转为 `resolved`，Evidence 记录 `source=<source>; decision=<decision>; evidence=<evidence>`，再将 Checklist 项恢复为待复验或记录有证据的终态；该单元所有决策均已解决后，清除 decision blocker 并按开放工作恢复。四条及以上未决决策触发 `DRL146`：全局 `--check` 失败，`--status` 仍输出待决项数量；Skill 主会话停止当前 goal 后续派发和验证并提醒用户。

`--list-projects` 不接收项目路径，可以从任意目录执行。`--doctor` 也允许省略路径；省略时检查所有已登记项目。

`handoffs/*.json` 使用 handoff schema 3。主会话在派发前及写入最终验证回执后执行 `--handoff-seal`，将签发摘要或验证回执摘要写入项目目录外的全局 authority store。状态、检查和导出模式只读；未封存、封存内容漂移或工作树存在 handoff 基础设施之外的未提交修改时校验失败。`--doctor` 检查 Skill 包、CLI/文档一致性、测试、全部已登记项目、框架边界及 handoff 漂移，不执行修复。

Windows PowerShell 直接调用 `scripts\dev-review-loop.cmd`；项目注册表与 WSL 侧相互独立。

## 已部署项目

成功执行 `--init` 后，CLI 将规范化绝对路径和 schema 写入（优先 `DEV_REVIEW_LOOP_STATE_DIR` 或 `CODEX_HOME`，未设置时回退到 `skills/` 所在上级目录）：

```text
<state_root>/state/dev-review-loop/projects.json
```

从任意目录查看：

```text
$dev-review-loop --list-projects
```

或直接调用 CLI：

```bash
~/.agents/skills/dev-review-loop/scripts/dev-review-loop --list-projects
```

列表按路径排序，并读取项目当前 marker 显示 schema。路径已经不存在时保留注册记录并显示 `schema=unavailable`。迁移完成后，Skill 会再次执行 `--init`，将迁移后的项目登记或刷新为当前 schema。

## 从零开始

只有初始化项目结构：

```text
$dev-review-loop --init /absolute/path/to/project
```

`--init` 不会在没有任务输入时虚构第一个单元。

带着明确任务直接创建并执行第一个单元：

```text
使用 $dev-review-loop --start /absolute/path/to/project --unit notification-center。
目标：用 React NotificationView 替代现有通知中心。
验收：Mock、D-Bus 和 Surface headed 检查全部通过。
实现范围：react-ui、相关 tests。
```

Skill 会在需要时初始化项目，创建 `TODOs-notification-center.md`、`CHECKLIST-notification-center.md` 和注册表记录，然后执行 round 1。一次 `--start` 只创建一个自迭代单元。

已有首轮输入文件时：

```text
$dev-review-loop --start /absolute/path/to/project --unit notification-center --input /absolute/path/to/TODOs-notification-center.md
```

Skill 会保留任务语义，将输入规范化为 schema 6，生成或补齐 Checklist，注册该单元并执行 round 1。若输入文件将被替换，先保存 `.old.md` 备份。

两种 `--start` 入口都会先由会话核对可观察目标、实施范围、排除项、约束、依赖、环境、正常与失败验收及证据归属。清晰任务直接建单；只有缺失决定会影响实现或验收时才向用户提问。原始要求保留为来源，LLM 不自行补造需求。深度 `grilling` 访谈仅在明确要求或用户接受时使用；CLI 不执行 LLM 核对。

Task 表只记录执行工作；尚未完成的外部验收保留在 Checklist。Checklist 的每条检查应写明具体操作或观察与预期证据，不使用“复核 TODOs”作为检查。新产品要求先更新权威输入；可独立验收的结果另建单元，审查轮次只记录既有要求的实际偏差。

## 继续、中断与恢复

继续 active 单元：

```text
$dev-review-loop --run --unit notification-center
```

省略 `--unit` 时，Skill 列出全部 `active` 单元并等待选择。

中断 active 单元：

```text
$dev-review-loop --pause --unit notification-center
```

恢复 paused 单元并继续执行：

```text
$dev-review-loop --resume --unit notification-center
```

省略 `--unit` 时，`--pause` 列出 `active` 单元，`--resume` 列出 `paused` 单元并等待选择。`--run` 不恢复 paused 单元；`--resume` 不用于普通 active 单元。

## 查看状态

查看全部单元：

```text
$dev-review-loop --status
```

查看指定单元：

```text
$dev-review-loop --status --unit notification-center
```

每个单元固定回显 Unit 状态、轮次、当前输入和摘要，并完整显示以下计数，包括值为 0 的状态。TODO 计数累计 `TODOs-<unit>.md` 的初始 Task 和全部历史轮次文件的 Finding；Checklist 计数覆盖累计 Checklist：

```text
TODO: pending=0, in_progress=0, blocked=0, resolved=0, ignored=0
CHECKLIST: pending=0, pass=0, fail=0, blocked=0, not_applicable=0, waived=0
```

## 状态模型

- Unit：`pending`、`active`、`paused`、`blocked`、`deferred`、`complete`。
- Task/Finding：`pending`、`in_progress`、`blocked`、`resolved`、`ignored`。
- Checklist：`pending`、`pass`、`fail`、`blocked`、`not_applicable`、`waived`。
- Review：`pending`、`clean`。

`ignored`、`waived` 和 `not_applicable` 的 `Disposition` 使用 `source=<来源>; reason=<理由>; evidence=<证据>`。Unit 不使用 `ignored`。

## 项目模型

```text
TODOs.md
├── TODOs-<unit>.md
├── CHECKLIST-<unit>.md
└── TODOs-<unit>-round[n].md
```

- `TODOs.md` 保存全局路由、输入摘要、实现范围、依赖、阻塞和最终审查摘要。
- `TODOs-<unit>.md` 保存结构化初始任务、状态和证据。
- `CHECKLIST-<unit>.md` 保存累计验收标准、证据目标、状态和版本。
- `TODOs-<unit>-round[n].md` 保存第 n 轮审查发现及下一轮执行状态。

Checklist 的 `Target` 为 `implementation`、`input` 或 `external`。实现和输入证据使用 SHA-256 摘要；实体设备或人工观察使用 external 证据。

## 调用生命周期

项目级 `AGENTS.md` 在目录作用域内持续生效。每个需要初始化、创建、继续、迁移、检查、暂停、恢复或完整编排的新请求都显式调用 Skill。普通开发请求不会自动启动完整 Review Loop。

主会话是所有循环状态文档的唯一写入者。执行 Agent 只修改获准的 `path:` 范围；审查与验证 Agent 只返回报告。主会话核验报告、工作树和摘要后更新状态。

## 文件

- [`SKILL.md`](SKILL.md)：模式路由与执行协议。
- [`usage.md`](usage.md)：Agent 会话模式与生命周期。
- [`cli.md`](cli.md)：CLI 参数、行为与退出码。
- [`references/project-format.md`](references/project-format.md)：schema 6 公开格式。
- [`references/agent-contracts.md`](references/agent-contracts.md)：Agent 报告契约。
- [`scripts/dev-review-loop`](scripts/dev-review-loop)：确定性 CLI。
- [`scripts/dev-review-loop.cmd`](scripts/dev-review-loop.cmd)：Windows PowerShell / CMD CLI 入口。
- [`scripts/handoff_contract.py`](scripts/handoff_contract.py)：handoff schema 3、状态链、签发摘要与返回证据校验。
- [`scripts/tests/test_dev_review_loop.py`](scripts/tests/test_dev_review_loop.py)：CLI 与状态机单元测试。
- [`agents/openai.yaml`](agents/openai.yaml)：Agent 界面元数据。
- [`docs/AGENTS-REVIEW-LOOP.md`](docs/AGENTS-REVIEW-LOOP.md)：项目规则部署模板。

schema 1–5 项目需要迁移（仅 accept schema 6）。只有主会话签发交接时才创建 `handoffs/`；没有 handoff 的项目继续按阶段流程运行。
