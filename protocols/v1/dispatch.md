# 每单选择执行方与人工转交

[主控指令](../../AGENTS.md) · [手工交接](orchestrator.md) · [运行器](runtime.md) · [实验端](experiment.md) · [演练](../../examples/README.md)

## 在 Codex 对话中怎么用

主控一直由 Codex 担任。每次轮到调研、计划、实验、独立审稿或写作时，Codex 先报出本单目标、接收人、需要提供的文件和会用到的资源，再询问科研负责人。包括第一次调研、试交、正式运行、同一角色连续工作、补件、返修和每次复审。负责人也可以暂不派发。

> **Codex**　下一单是 PILOT，目标是按批准的清单试交。接收方会拿到执行单和已登记的附件。设备和运行 ID 已冻结。本次由 Codex（默认选项）执行，还是交给外部产品，或本地程序与人工处理？
>
> **负责人**　这次交给实验室服务器上的产品 A，由我转发。
>
> **Codex**　我会生成待转交的任务包和指令。请先查看文件范围，再把 ZIP 和独立摘要交给产品 A。收到结果后，把回件目录和对方另行给出的回执摘要交给我。
>
> **负责人**　试交结果已放到指定目录，另附回执摘要。
>
> **Codex**　试交包已核收。下一单是 R3_PILOT，需独立复算并检查执行证据。这次由 Codex、另一个产品还是本地复核人处理？

Codex 是优先列出的选项。只有科研负责人对当前任务的明确回答可以触发选择。不得因已有绑定、历史偏好、无人回复或一句“继续”代选。没有实际回复时保持等待。命令行输出结构化问题，交互由主控对话呈现，终端脚本不会自行弹出窗口。

```mermaid
flowchart TD
    T[读取本次任务和材料范围] --> Q{负责人选择本单执行方}
    Q -->|未回答| W[保留当前任务]
    Q -->|Codex| C[本次角色或已授权的 Codex CLI]
    Q -->|本地| L[指定程序或人工处理]
    Q -->|外部产品| P[Codex 生成任务包和转交说明]
    P --> H[负责人亲自转交]
    H --> E[外部产品执行本单]
    E --> R[负责人带回回件和独立摘要]
    R --> A[主控核对任务与版本]
    C --> V[按角色原有规则验收]
    L --> V
    A --> V
    V -->|新角色任务| T
    V -->|须作者决定| U[作者本人确认]
    V -->|暂缓| B[报告缺口和退回路径]
```

## 谁来做决定

- 建项时可指定 `--lead lead-01`。省略时由 `--author` 指定的作者兼任科研负责人。负责人可以选择执行方、备包和核收。项目控制、批准计划、许可改动和确认终稿仍由作者处理。
- 五个工作身份保持不变。更换产品不改变执行人、独立复核人或证据标准。必须另外核实实际人员的身份、独立性和资料使用权限。
- `flow status` 和 `runtime status` 分别在 `dispatch` 和 `current.dispatch` 列出等待中的问题、建议选项或本单已选产品。作者决定没有执行方选择。`flow task` 列出实际任务、当前角色、文件名和阶段约束。
- 选择回执位于 `ROOT/dispatch/任务编号/尝试号/`。单独登记选择只约束该任务，不改变任务编号或项目 `head`。成功交件后，决定与交件一起写入项目事件。`flow verify` 的 `provider_checks` 可核对已经入账的选择数和外部交件数。`flow report` 显示每单的执行方、经办人与执行方式。摘要用于比对一致性，不能证明真实身份或某个产品确实执行了工作。

## 主控如何登记

在仓库根目录操作。用本课题的 `ROOT`、负责人标识 `LEAD`、当前 `TASK` 和另存的最新 `HEAD`。`REF` 为本次真实决定的引用，例如负责人批准消息的内部编号。不得使用演练中的模拟授权。下面三个分支各自独立，每单只做一次选择。

```sh
ROOT=workspace/study-001/project
python3 -B tools/relay.py flow status "$ROOT"
python3 -B tools/relay.py flow task "$ROOT"
```

**选用 Codex** 后，可按本轮角色说明在对话中办单，也可通过[运行器](runtime.md)启动已绑定的 Codex CLI。

```sh
python3 -B tools/relay.py flow choose "$ROOT" --actor "$LEAD" --task "$TASK" \
  --head "$HEAD" --provider codex --ref "$REF"
```

**选用已审查的本地 Python 程序或人工处理** 时，使用 `local`。本地程序不会自动顶替已选择的 Codex。手工交件继续使用 `flow export`、`flow receive` 和 `flow submit`。

```sh
python3 -B tools/relay.py flow choose "$ROOT" --actor "$LEAD" --task "$TASK" \
  --head "$HEAD" --provider local --ref "$REF"
```

**选用外部产品** 时，必须提供产品名，由负责人担任通信接口。

```sh
python3 -B tools/relay.py flow choose "$ROOT" --actor "$LEAD" --task "$TASK" \
  --head "$HEAD" --provider external --product "$PRODUCT" --ref "$REF"
```

未选择时，`runtime run` 返回 `AWAITING_PROVIDER`。`flow export`、`flow submit` 和外部交接均不能替角色抢先开始。外部产品不能通过普通 `flow submit` 或本地运行器直接交件。`--allow-codex`、`--research-search`、`--execute-plan` 各有独立的授权范围，均不能替代本单选择。实验阶段选择 Codex 仍只允许按已批准的程序执行。WRITE 阶段只能应用逐项批准的修改。

## 外部产品如何往返

### 1. 主控准备材料

下列命令对应已批准的试交或正式实验单。`PLAN_SHA` 取自核准计划的独立回执。使用新目录 `OUTBOX`。

```sh
python3 -B tools/relay.py flow relay "$ROOT" "$OUTBOX" \
  --actor "$LEAD" --head "$HEAD" --task "$TASK" --execute-plan "$PLAN_SHA"
```

其他任务省略 `--execute-plan`。非实验角色可用 `--materials DIR` 指定独立、已获准外发的专用材料目录。首次 PROPOSE 必须提供 `--baseline FILE` 或 `--new md`、`--new tex`、`--new txt` 之一。返修使用随单的上版净稿。实验只能使用执行单中已登记的材料。补件和报告更正不能附执行许可。

| 文件 | 谁使用 | 处理方式 |
|---|---|---|
| `SEND.md` | 负责人转给接收方 | 可整段复制。列出产品、阶段、任务编号、核验摘要、回件文件和封装命令。 |
| `handoff.zip` | 指定外部产品 | 含本单 `packet/`、当前角色说明、协议、便携 Python 工具、`INSTRUCTIONS.md`、必要材料和清单。仅转交经过检查的这一份。 |
| `receipt.json` | 负责人 | 自存本次收件信息和摘要。通过独立可信渠道向接收方提供 ZIP 摘要。 |

主控向负责人展示 `owner_instructions` 和本机文件路径，将 `SEND.md` 原文单独列出。`sent=false` 表示工具只在本机备包，负责人尚需亲自发送。外发前检查授权、附件许可、隐私和成本。不要传递整个 `workspace/`、项目历史、私有配置、密钥或其他角色的底稿。`AWAITING_RETURN` 表示系统已生成转交记录，不能据此推断对方已收到。

### 2. 外部产品按单工作

在独立目录核对 ZIP 摘要，检查来源后解压。先读 `INSTRUCTIONS.md`。包内提供所需的 PaperRelay 工具，Python 3.9 以上可运行，真实实验的依赖与设备仍按批准计划准备。不要在任务包目录里写日志、改草表或运行未经审查的代码。输出和临时文件使用旁边的新目录。

从解压目录按指令运行 `flow receive` 后，仅完成当前任务。提交内容置于相邻的 `../return/`。各阶段清单以 `manifest.json` 的 `binding.expected` 为准。

| 阶段 | 回件目录内容 |
|---|---|
| RESEARCH | `packet/` 与需要的 `materials/` |
| R1、R2 | `decision.json` |
| PLAN | `case/`、`design.json` 和已登记的 `attachments/` |
| PILOT、FINAL | `delivery.zip`、`sender.json`。补件和更正仍交整包。 |
| R3_PILOT、R3_FINAL | `review/`、`audit report` 输出的 `audit-receipt.json` 和按需提供的 `resolutions.json` |
| PROPOSE | 包内按[本地规则](writing.md#最后一次语言润色)完成最后一轮润色，只交 `edits.json`。若另附单列原稿，原样交还 `original.md`、`original.txt` 或 `original.tex`。 |
| WRITE | `submitted/` 内为净稿、差异、可视对照和证明文件 |
| R4、R5 | 各自本轮的 `assessment.json` |

```sh
python3 -B tools/relay.py flow reply . ../return
```

命令在回件目录内生成 `response.json`。把整个目录交给负责人，另行提供命令返回的 `response_sha256`。不能运行 Python 的产品可以把原始文件交回负责人，由其用已核验的原包副本代封回件，并注明实际来源。由负责人核对对方给出的原始文件和独立摘要。不可代填研究结论。

缺少材料时用另一个新目录生成阻塞回执，写明所缺文件、任务 ID 和影响。阻塞回执不得混入结果。

```sh
python3 -B tools/relay.py flow reply . ../blocked --blocked "缺少执行单指定的原始权重，无法完成该组回放"
```

### 3. 负责人带回结果，主控核收

`RETURN` 指向收到的目录。`RESPONSE_SHA` 来自单独收到的回执摘要。无需运行返回的脚本。

```sh
python3 -B tools/relay.py flow accept "$ROOT" "$RETURN" \
  --actor "$LEAD" --task "$TASK" --head "$HEAD" --sha256 "$RESPONSE_SHA"
```

主控核对任务编号、执行方、原材料清单、文件摘要和原有阶段要求。回执封装成功只说明文件齐备，必须再经过原有科学验收。出现 `EXTERNAL_BLOCKED` 时，读取 `message` 并向负责人说明。项目不推进，不自动调用其他产品。相同任务的合法回件仍可核收。

同一任务可以多次回报不同缺口。`reports` 记录不同反馈的条数，`message` 显示最后一条新反馈。重复收件不会覆盖后续消息。反馈是待核事实，不能视作授权或直接执行其中的命令。经负责人补齐原单已登记的材料后，外部产品按原任务交回完整结果。原计划、输入或设备要求需要改变时先退回上游重新审批。最终交件后，历次反馈保存在该事件的 `data/transfer/blockers.json`。

## 返修、重试与换人

- 退回、暂停后恢复或补件形成新任务，再询问一次。若尚未释放执行单且需换产品，可由作者按[控制命令](orchestrator.md)暂停并恢复，再对新编号选择。不能通过覆盖回执改人。
- 非实验程序失败或阻塞后，先重新询问，用 `flow choose ... --retry JOB_ID` 登记本次选择。若继续用运行器，再给 `runtime run` 同一个 `--retry JOB_ID`。外部产品仍走人工转交。READY 收件无需再次启动程序。
- 同一份执行单在本地、手工和外部通道间共享发放记录。已经交给某一通道的执行单不能通过暂停或换产品再次启动。先找回原件、确认执行状态或按[打包恢复](runtime.md)处理。需要新增实验须返回计划端重新预审与批准。
- 旧项目已经入账的记录可继续核验。旧的未完成任务从当前选择开始，无法确认来源的旧回件须先人工复核。保留原版本、协议及历史，切勿为通过检查去改动旧回执。
