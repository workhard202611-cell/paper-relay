# Agent Runtime 运行手册

[项目首页](../../README.md) · [调度与人工交接](orchestrator.md) · [阶段和文件约定](README.md) · [命令实现](../../tools/contract/runtime.py) · [离线演练](../../examples/README.md)

运行器解决两个问题。**当前谁能工作，取决于项目最新任务。工作完成后能否继续，取决于调度器对实际文件的验收。** 调度器 `flow` 管理项目，运行器 `runtime` 负责在本机启动程序并收件。只绑定部分角色也可以，遇到手工作业、授权或问题单时会停下。

```mermaid
flowchart TD
    F[Orchestrator 读取当前任务] --> A{是否作者任务}
    A -->|是| H[停下并由指定人交件]
    A -->|否| Q{科研负责人为本单选择执行方}
    Q -->|等待答复| S[保留当前任务]
    Q -->|外部产品| X[负责人转交文件并带回回执]
    X --> V
    Q -->|Codex 或本地程序| R[Runtime 核验绑定和本次许可]
    R -->|资料不全或缺少许可| S[保留当前任务]
    R --> P[生成独立工作目录和任务回执]
    P --> T[调研 / 计划 / 独立审稿 / 写作建议]
    P --> E[实验执行器按单运行]
    P --> W[逐项许可后生成稿件副本]
    T --> C[核验身份和交付物]
    E --> C
    W --> C
    C -->|只预检| D[保留 READY 回执等待 collect]
    C -->|交件| V[按原交付协议验收]
    D -->|核对摘要后收件| V
    H --> V
    V -->|验收后追加记录| F
    V -->|暂缓或退回| S
```

## 1. 先用合成数据试跑

在仓库根目录使用 Python 3.9 或更高版本。无需额外 Python 包、模型账号、网络或 GPU。每次演练选择新目录。

```sh
python3 -B examples/runtime_demo.py workspace/runtime-01
python3 -B tools/relay.py runtime status workspace/runtime-01/project
python3 -B tools/relay.py runtime history workspace/runtime-01/project
```

打开 `workspace/runtime-01/overview.md`。每条已入账记录都有经办人和执行方式。自动交件还显示工作编号前十位，用 `jobs.json` 查完整编号。`runtime-verified.json` 应显示 12 次已核对交件和零个未提交任务。另有 `--scenario shortfall` 和 `--scenario revision` 两种[演练](../../examples/README.md)。

[示例入口](../../examples/runtime_demo.py)创建专用项目，用受限于固定主题和身份的[合成程序](../../examples/runtime_worker.py)交件。只有这个演练脚本生成模拟作者决定。正式项目要使用自己的授权记录、来源、实验代码和独立复核人。

## 2. 建立私有项目

以下命令展示真实项目的不同操作节点。先准备自己有权使用的材料和程序，再执行相应命令。示例使用 POSIX shell。`ROOT` 是私有项目目录。`HEAD` 是刚刚成功创建或变更项目时返回的 `head`，每次变更后更新。可信摘要请存放在独立记录中。

```sh
ROOT=workspace/study-01
PROFILE=workspace/study-01.profile.json
python3 -B tools/relay.py flow init "$ROOT" --project study-01 \
  --topic "比较不同数据集上的模型泛化表现" --author author-01 \
  --researcher research-01 --planner plan-01 --executor exec-01 \
  --reviewer review-01 --writer write-01
python3 -B tools/relay.py flow task "$ROOT"
```

`flow init` 只创建调研任务。五个角色和作者必须各有独立标识。已有项目可以从当前任务开始，无需重建历史。若只打算手工交件，按[调度器手册](orchestrator.md)操作即可。

## 3. 为角色绑定程序和资料

### 只让一个角色试运行

用自有的单文件 Python 程序接管调研。先把经审查的程序放在 `workspace/programs/research.py`，获准交付的来源放在 `workspace/sources/`。没有本地材料时省略相应的 `--materials`。`bind` 只登记程序，不会启动程序。

```sh
python3 -B tools/relay.py runtime bind "$ROOT" "$PROFILE" --head "$HEAD" \
  --python research workspace/programs/research.py \
  --materials research workspace/sources
```

保存返回的 `profile_sha256`，下文记作 `PROFILE_SHA`。配置只适用于这个项目、这套身份、技能、协议、程序和输入文件。它包含绝对路径，存放在项目和材料目录之外。程序、模型 CLI、资料、技能或协议变化后，复核并用新的文件名重新绑定，保留前一版及其摘要。更换配置不会清除已登记的尝试，也不能替代计划修订和作者许可。

### 多个角色协作

下面是另一种配置示例，需要分别准备材料、审稿程序和实验程序。每个角色只选择一个入口。没有准备好的角色可以先省略。

```sh
PROFILE=workspace/study-01.full.json
python3 -B tools/relay.py runtime bind "$ROOT" "$PROFILE" --head "$HEAD" \
  --codex research --materials research workspace/sources \
  --codex planning --materials planning workspace/plan-materials \
  --adapter workspace/trusted/experiment.py \
  --python review workspace/programs/review.py \
  --codex writing --baseline workspace/manuscript.md \
  --timeout 1200 --experiment-timeout 86400
```

| 角色 | 可选绑定 | 准备要求 |
|---|---|---|
| `research` | `--python` 或 `--codex` | 提供可核查的原始材料、出处与使用范围。材料目录按角色整体提供，只放允许读取和后续交接的文件。 |
| `planning` | `--python` 或 `--codex` | 材料目录下的 `inputs/` 放配置和 `paperrelay-execution.json`，`attachments/` 放已经登记的程序和其他随单原件。按[备料说明](../../roles/planning-agent/references/dispatch.md)先完成 `planning prepare`。 |
| `experiment` | 仅 `--adapter` | 指向独立保管的可信 Python 入口。运行时核对入口摘要、计划、阶段、执行人和 `order.zip`。所有实际输入随单交付，不能额外绑定临时材料。 |
| `review` | `--python` 或 `--codex` | 所有审查阶段用该角色。审稿端要有独立核算能力，保留方法和判断依据。不能复算时退回或阻塞，不能照录作者结果。 |
| `writing` | `--python` 或 `--codex` | 第一轮选择 `--baseline` 指定 UTF-8 单文件，或 `--new md`、`--new tex`、`--new txt` 指定新稿。返修使用项目交付的上一版净稿。 |
| 作者 | 手工 | 亲自批准计划、逐项决定是否改稿、确认本地版本。作者身份不能绑定程序。 |

四个文字角色可各用 `--materials ROLE DIR` 追加一个专用材料目录。所有文件非空，路径组件使用英文字母或数字开头，后接字母、数字、点、下划线或短横线，避免大小写重复、隐藏文件和链接。请勿把整个用户目录、仓库或私有项目放入材料目录。`--timeout` 默认每次文字任务 600 秒，`--experiment-timeout` 默认每份执行单 86400 秒，两者均接受 1 至 604800 秒。

## 4. 每单先询问，再运行与收件

运行器配置相当于可用程序清单。请按[执行方选择与人工转交](dispatch.md)先读取 `dispatch.question` 并向科研负责人提问。不接受默认同意。取得本单明确选择后用 `flow choose` 登记。Codex 对应 `codex`，Python 程序或手工执行对应 `local`，外部转交对应 `external`。实验和授权副本均沿用专用工具。登记回执绑定任务和历史摘要，不自动派发。

以下例子仅适用于负责人明确指定本单使用已登记的本地 Python 程序。`LEAD`、`TASK`、`HEAD` 与 `REF` 分别对应负责人、任务编号、最新历史摘要和实际答复的引用。

```sh
python3 -B tools/relay.py flow choose "$ROOT" --actor "$LEAD" --task "$TASK" \
  --head "$HEAD" --provider local --ref "$REF"
```

首次接入建议一次处理一单，先看交回的文件。把 `HEAD` 和 `PROFILE_SHA` 分别设为已保存的项目与配置摘要。

```sh
python3 -B tools/relay.py runtime run "$ROOT" --head "$HEAD" \
  --profile "$PROFILE" --sha256 "$PROFILE_SHA" --no-submit
```

`--no-submit` **会实际启动已获准的程序**，只暂停最后的入账动作。它会用相同验收逻辑在临时目录预检一单。若返回 `READY`，查看 `jobs[0].workspace` 里的 `return/` 和 `jobs[0].receipt_sha256`。核对后将后者记为 `READY_SHA`。收件时不能修改原目录。需要改动时按退回流程换发任务。

```sh
python3 -B tools/relay.py runtime collect "$ROOT" --head "$HEAD" --sha256 "$READY_SHA"
```

`collect` 只收已经生成的结果，再次核对任务、输入、回件和验收条件。交件成功后更新 `HEAD` 为 `current.head`。希望本单通过后直接交件时可省略 `--no-submit`。`--steps` 只限制步数上限，默认 15，范围 1 至 100。即使指定 100 步，遇到下一个尚未选择执行方的任务仍然停下。

```sh
python3 -B tools/relay.py runtime run "$ROOT" --head "$HEAD" \
  --profile "$PROFILE" --sha256 "$PROFILE_SHA" --steps 1
```

### 调用 Codex 的许可

选择 `--codex ROLE` 时，先安装并配置可用的 Codex CLI，可用 `--codex-bin PATH` 指向已审查的可执行文件，`--model ID` 指定同一配置下的模型。运行器采用 [Codex 非交互执行](https://developers.openai.com/codex/noninteractive/)和[命令行选项](https://developers.openai.com/codex/cli/reference/)，用 `exec`、临时会话、只读沙箱、结构化回复和独立的输出文件。先检查本机 `codex exec --help` 能否识别所需选项，尤其 `--no-subagents`、`--ignore-user-config` 和 `--output-schema`。不兼容时保留原任务，改用已审查的程序或手工交接。

- 仅绑定时先停在 `AWAITING_PROVIDER`。本单选定 Codex 后，缺少本次调用许可时会停在 `AWAITING_CODEX`。确认本次角色允许把任务、附件及可能的稿件提供给所选模型服务后，才加 `--allow-codex`。该许可对本次命令遇到的所有 Codex 任务生效。只放行当前角色时加 `--steps 1`。
- 允许调用模型与允许检索网页分开控制。默认关闭网页检索。只有在调研阶段，加上 `--research-search` 才启用检索，且须同时指定 `--allow-codex`。仅使用可公开、已脱敏的检索词。联网权限、凭据和费用由项目负责人管理。
- 只读模式限制写入。目录分离、提示词和哈希校验均无法提供完整的访问隔离。涉及保密材料时，先在独立账户、容器或受控计算环境验证读取范围和网络出口。对于不能外发的资料，使用合规的本地程序或手工处理。

```sh
python3 -B tools/relay.py runtime run "$ROOT" --head "$HEAD" \
  --profile "$PROFILE" --sha256 "$PROFILE_SHA" \
  --allow-codex --steps 1 --no-submit
```

此命令需要真实模型服务。仓库自动测试使用本地替身核对命令、输入和回复，不需要凭据，也无法验证实际服务质量。

## 5. 作者决定与执行许可

当返回 `AWAITING_AUTHOR` 时，`author_task.directory` 指向作者任务包，`author_task.packet_sha256` 用于复核。请先读 `TASK.md` 和 `inputs/` 的材料，再将相应草表复制到工作包外的新路径填写。不要改动任务包。用 `current.actor`、`current.task_id`、`current.head` 分别设置 `ACTOR`、`TASK`、`HEAD`。所有审批保留原有标识、摘要和未修改字段，引用真实决定并填入实际 UTC 时间。

| 阶段 | 草表 | 作者需要核对并填写 |
|---|---|---|
| `APPROVE_PLAN` | `approval.draft.json` | 核对计划和 R2 原件。批准时填 `author_ref`、`approved_at`、`decision=APPROVED`。需要修改则先退回。 |
| `APPROVE_EDITS` | `authorization.draft.json` | 阅读逐项提案，填 `author_ref`、`approved_at` 和每个 ID 的 `decisions`。可选 `APPROVED`、`REJECTED`、`DEFERRED`、`UNANSWERED`。只有明确批准项会进入副本。 |
| `CONFIRM` | `confirmation.draft.json` | 核对本轮净稿、差异、R5 和排除范围。确认时填 `author_ref`、`confirmed_at`、`decision=CONFIRMED`。 |

将作者原件的文件名记为 `DECISION`，原件的 SHA-256 记为 `DECISION_SHA`。摘要与原件分开保管。若由其他人转交，必须核对来自授权人的独立记录。交件示例如下。

```sh
python3 -B tools/relay.py flow submit "$ROOT" --actor "$ACTOR" \
  --task "$TASK" --head "$HEAD" --input "$DECISION" --sha256 "$DECISION_SHA"
```

`flow submit` 成功后使用其顶层 `head` 更新 `HEAD`。批准计划会产生试交执行单。本次是否实际执行另行决定。从计划批准结果的 `last_result.plan_sha256` 核对并保存 `PLAN_SHA`，只授权在当前机器上执行这一份计划。

```sh
python3 -B tools/relay.py runtime run "$ROOT" --head "$HEAD" \
  --profile "$PROFILE" --sha256 "$PROFILE_SHA" \
  --execute-plan "$PLAN_SHA" --steps 1
```

这条命令在 `PILOT` 阶段只执行试交一单。R3 试交独立验收通过后才发正式单。执行 `FINAL` 仍需本次命令带同一个已批准的计划摘要。试交、试交复核、正式执行和正式复核各自询问并登记选择。正式阶段保留已验收的试交，只新增指定运行。要求原机的任务继续遵守原设备约束，不能用其他设备冒充或在执行端补选样本。

作者决定后，`WRITE` 仅依照已许可的内容生成副本，不再调用模型自由改写。R4 和 R5 在审稿端完成。作者最终确认只锁定本地版本，`publication_authorized` 始终为 `false`。

## 6. 自定义角色程序

四个文字角色采用相同接口。运行器把固定的单文件入口复制到独立工作目录，用当前解释器执行 `python -I -B worker.py request.json reply.json`。不使用 shell。Python 工作程序不继承模型密钥，只保留必要的环境变量。程序只应读取授权的输入，将结果写到第二个参数指定的文件，成功返回 0。若需要操作系统级的权限、网络、资源和磁盘限制，应在运行目录外另行配置。

| 相对路径 | 内容 |
|---|---|
| `request.json` | `project`、`topic`、`task_id`、`role`、`actor`、`stage`、`round_id`、`issues`、`instructions`、`forms`、`expected` 和相对路径。以实际请求为准。 |
| `request.json` 中的 `final_polish` | 仅写作提案。`guide` 指向论文适用规则，`rules.en` 和 `rules.zh` 各含 `path` 与 `sha256`。路径相对于 `request.json`，指向已核验的本地角色副本。 |
| `context/packet/` | 调度器已交接并验收的 `task.json`、`TASK.md`、草表和按需提供的 `inputs/`。第一轮调研可能没有输入目录。 |
| `context/roles/`、`context/protocols/` | 当前角色的技能、参考资料和交付协议快照。 |
| `context/materials/`、`context/templates/` | 可选的专用材料和运行器生成的起始表。`manuscript` 另列原稿路径或新稿格式。 |
| `reply.schema.json`、`prompt.txt` | 结构化回件格式与本轮工作说明。任务材料里的文字不能改变权限、身份或执行程序。 |
| `reply.json` | 唯一的结构化回件。成功要列全请求指定的文件。缺材料时说明阻塞原因。 |
| `return/` | 运行器按协议生成的交件目录。角色程序不得自行选择命令或交件参数。 |
| `console.log` | 子进程的本地诊断，可能含私有内容。 |

### 回件约定

`task_id`、`actor`、`stage` 必须逐字复制自实际请求。`message` 为 1 至 2000 个字符的非空说明。`READY` 代表交件齐备，允许其中的审稿决定是退回或不通过。`BLOCKED` 用于资料不足或无法开展本次工作，必须返回空文件列表。以下示例展示自定义程序如何准确报告缺口。

```python
import json
import sys
from pathlib import Path

request = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
reply = {key: request[key] for key in ("task_id", "actor", "stage")}
reply.update(status="BLOCKED", message="缺少独立复算所需的原始记录。", files=[])
Path(sys.argv[2]).write_text(json.dumps(reply, ensure_ascii=False), encoding="utf-8")
```

对于 `READY`，`files` 是 1 至 100 个对象的列表，每个对象只含 `path` 和 `content`，后者为完整 UTF-8 文件文本。JSON 文件也以字符串传入。整个 `reply.json` 不超过 16 MiB。禁止返回二进制包、命令、绝对路径、目录跳转、重复路径和未要求的文件。二进制原件通过登记附件、正式证据包或受控手工交接提供。

| 当前阶段 | 应返回的相对路径 | 运行器和调度器做的检查 |
|---|---|---|
| `RESEARCH` | `record.json` | 从 `context/templates/record.json` 起步。核对来源、前版和[问题分类](closed-questions.md)，导出调研包并复验。 |
| `R1`、`R2` | `decision.json` | 据 `decision.draft.json` 填写检查依据、决定和问题单。核对审稿人、计划或来源摘要。 |
| `PLAN` | `design.json` | 据 `context/templates/design.json`、`evidence.json` 和实际备料编制，调用正式计划生成器，验证矩阵、证据、附件和前版。 |
| `R3_PILOT`、`R3_FINAL` | `review/audit.md`、`review/decision.json`、`review/recomputed.csv`、`review/method/` 下至少一份实际核算方法 | 从 `context/packet/inputs/intake/review/` 和原始 ZIP 独立复算。若有 `resolutions.draft.json`，另交 `resolutions.json`。从原始证据重建报告并复核。 |
| `PROPOSE` | `edits.json` | 只用放行目标。按[写作协议](writing.md)核查证据、原句和理由。交件前读 `final_polish.guide`，按稿件语种应用对应规则，双语分别处理。缺件或无能力校读时报告受阻。 |
| `R4`、`R5` | `assessment.json` | 据 `assessment.draft.json` 核对许可、实际差异、证据、未解决问题和复验依据。 |

`PILOT`、`FINAL` 使用[受控执行程序](../../roles/experiment-agent/references/operations.md)，生成 `delivery.zip` 与包外 `sender.json`。`WRITE` 由写作工具确定性地应用已批准的更改。以上三个阶段均不接受自由文本程序替代。

## 7. 运行中断、补交和返修

先查 `runtime status`、`runtime history` 和 `flow task`，不要删除旧记录、覆盖原始文件或重复运行。`current.mode` 描述项目，`reason` 说明本次命令为何停止。两者需一起看。

| 返回值 | 操作 |
|---|---|
| `AWAITING_PROVIDER` | 主控向负责人提出本单问题，在得到实际回答后登记。 |
| `AWAITING_FORWARD`、`AWAITING_RETURN`、`EXTERNAL_BLOCKED` | 等待备包、负责人带回结果或解决外部反馈的具体问题。主控不代发。 |
| `AWAITING_AUTHOR` | 按第 5 节检查草表，作者交件或退回。 |
| `AWAITING_CODEX`、`AWAITING_EXECUTION`、`AWAITING_SOURCE` | 分别等待模型调用、计划执行或写作原稿。只补齐缺少的一项。 |
| `MANUAL_ROLE`、`MANUAL_CORRECTION` | 未绑定角色可手工交件或另建绑定。补件与报告更正按原问题单人工处理，不自动重跑。 |
| `READY` | 对照独立回执使用 `collect`，避免第二次调用。 |
| `STARTED` | 已有尝试。确认原进程和原始结果状态，禁止并发重复启动。 |
| `BLOCKED`、`FAILED` | 查看工作目录、原因和诊断。修复后仅对非实验任务显式指定 `--retry`。 |
| `STEP_LIMIT` | 已达到本次步数，确认新的任务和摘要后继续。 |
| `HELD`、`PAUSED` | 阅读问题单，按 `return_options` 退回，或由作者恢复暂停任务。 |
| `COMPLETE`、`CLOSED` | 当前项目已完成本地确认或关闭，停止派单。 |
| `COMMITTED_CHECK_HISTORY` | 入账后发生意外。以已提交事件为准，核验历史并保存新摘要。 |

常规停止和成功操作退出码为 `0`。参数或校验出错、程序执行失败返回 `2`。受阻、已登记未完成的尝试、需要人工更正或提交后暂缓通常返回 `3`。状态查询成功不表示研究达标。`flow pause` 阻止后续自动收件，不能终止已经运行的子进程。遇到中断须先核实该进程是否仍在工作。

### 非实验任务重试

从 `history` 取得最近一次失败或受阻的完整 `JOB_ID`。若输入或程序已变更，先绑定新版本并记录其摘要。重试保留旧尝试。先向负责人重新提问，再运行 `flow choose` 并带 `--retry JOB_ID`、新的选择和确认依据。同一次任务只有一个进程可以取得下一次尝试。

```sh
python3 -B tools/relay.py runtime run "$ROOT" --head "$HEAD" \
  --profile "$PROFILE" --sha256 "$PROFILE_SHA" --retry "$JOB_ID" --steps 1
```

### 实验已完成，打包时中断

有当前 `READY` 时直接 `collect`。若打包中断，先确认当前仍是同一份执行单，保存最初实验尝试的 `JOB_ID`。以下命令核对原接收回执、完成标记、尝试和证据，重新生成一份待收件的结果。它不会启动实验程序或自动交件。

```sh
python3 -B tools/relay.py runtime recover "$ROOT" --head "$HEAD" --job "$JOB_ID"
```

检查 `reason=RECOVERED`、`jobs[0].counts.new_attempts=0` 和新回执，按第 4 节收件。没有完成标记、证据变化、任务已换单或原进程仍在执行时禁止自动恢复。对于真正未完成的运行，保留所有尝试和问题，交由计划端与作者核对剩余授权。原件缺失依[补交与退回规则](orchestrator.md)处理。

### 只读核验

```sh
python3 -B tools/relay.py runtime history "$ROOT" --head "$HEAD"
python3 -B tools/relay.py runtime verify "$ROOT" --head "$HEAD"
python3 -B tools/relay.py flow report "$ROOT" workspace/study-01-progress.md --head "$HEAD"
```

- `flow verify` 检查项目事件及入账文件。`runtime history` 还核对已提交的工作编号、任务、回执和项目记录之间的对应关系。
- `runtime verify` 要求提供独立保存的最新摘要，并检查每份已提交工作的任务材料、程序请求与回复、回件目录。`checked_submissions` 是已复核的自动交件数，`uncommitted_jobs` 单列尚未入账的尝试。作者操作留在项目历史中。核验不执行任何实验、模型或核算脚本，也不证明科学结论、真实身份或设备来源。
- 项目目录内 `events/` 为交接历史，`dispatch/` 保存逐单选择和转交回执，`runtime/` 保存运行记录。相邻 `项目名.workers/` 保存各次工作目录、作者任务包与诊断。连同私有配置、原件和独立回执一起受控备份。日志和临时文件不属于正式回件。删除工作副本后仍可核对已入账历史，但完整的运行器核验会失败。
