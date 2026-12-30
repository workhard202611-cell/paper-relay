# Orchestrator 使用手册

[五角色协议](README.md) · [独立审查](review.md) · [写作与复审](writing.md) · [合成演练](../../examples/README.md) · [CLI 入口](../../tools/contract/orchestrator.py)

要让任务在本机自动交给指定程序，参阅 [Agent Runtime 运行手册](runtime.md)。`flow` 命令本身不启动模型或训练。自动收件也使用同一套任务、校验、权限和退回规则。

**执行方按单选择。** 每个非作者节点都由主控先[询问科研负责人](dispatch.md)，明确选定 Codex、指定外部产品或本地程序与人工处理后再工作。图中每次进入角色节点均适用，即使前后由同一角色负责也须再问。每次 WRITE 后强制进入 R4 复审本轮净稿和[防御性写作问题](prose.md)，再由 R5 复验同版。

## 谁负责什么

项目负责人保管单机私有项目，导出本轮任务交给指定人或 Agent。角色在独立目录完成工作，交还原件。调度器调用现有校验器，按真实交付生成下一份任务和所需材料。它只做调度和核验，不担任第六个科研角色。只有真实授权人能作出作者决定。

```mermaid
flowchart TD
  Topic[研究主题] --> Research[调研]
  Research --> R1[审稿 R1 · 研究方向]
  R1 --> Plan[计划 · 设计与附件]
  Plan --> R2[审稿 R2 · 计划预审]
  R2 --> A1{作者确认计划}
  A1 -->|同意| Pilot[实验 · 试交]
  Pilot --> R3P[审稿 R3 · 试交复算]
  R3P -->|完整通过| Final[实验 · 保留试交并执行余项]
  Final --> R3F[审稿 R3 · 正式复算与逐项放行]
  R3F -->|有可用目标| Propose[写作 · 逐项提议]
  R3F -->|无可用目标| Hold[暂缓 · 留存全部结果]
  Propose --> A2{作者逐项决定}
  A2 -->|有批准项| Write[写作 · 净稿与实际差异]
  A2 -->|无批准项| Hold
  Write --> R4[审稿 R4 · 核对实际稿件]
  R4 -->|通过| R5[审稿 R5 · 同版终检]
  R5 -->|通过| A3{作者确认本地版本}
  A3 -->|确认| Done[结束 · 无对外发送]
  R4 -->|要求改稿| Return[暂缓 · 作者选择退回]
  R5 -->|要求改稿| Return
  Return -->|沿用问题 ID| Propose
```

上图展示正常路径和文字返修。研究前提、设计、运行、证据或访问权限有问题时，按实际原因退回。每次只派发一个当前任务。审批、实验和审稿均不能跳过。

## 先走通一轮

在仓库根目录运行以下命令。只使用 Python 3.9 以上的标准库和固定合成数据，使用新目录。演练脚本扮演不同的收发方，显式启动仓库内固定的合成 CPU 程序。真实项目不会自动产生任何评审或作者许可。

```sh
python3 -B examples/flow_demo.py workspace/run-01
python3 -B tools/relay.py flow history workspace/run-01/project
python3 -B tools/relay.py flow verify workspace/run-01/project
```

- `overview.md` 是负责人查看的进度页，链接到本轮材料和每条记录。
- `roles/` 展示各角色各自收到的任务和返回的成果。查看 `demo-writer/10-PROPOSE/task/inputs/` 可以看到写作人只收到 `writing.json`。
- `project/events/` 是私有账本。`receipt.json` 和 `history.json` 是演练保留的末次回执及交接清单。`outcome/` 是作者收到的结果。
- `COMPLETE` 表示作者确认本地版本。演练中的任何结论、签名、检查记录或设备信息都不能移用于真实研究。

## 启动真实项目

给五个角色及作者使用互异标识，大小写变体视作相同。省略五个 Agent 的标识时分别使用 `researcher`、`planner`、`executor`、`reviewer`、`writer`。项目 ID 须与调研包和计划一致。单个项目只有一个私有根目录，材料收发目录放在其外。

```sh
ROOT=workspace/study-01
python3 -B tools/relay.py flow init "$ROOT" --project study-01 \
  --topic "比较不同数据集上的模型泛化表现" \
  --researcher survey-01 --planner plan-01 --executor lab-01 \
  --reviewer review-01 --writer write-01 --author author-01
python3 -B tools/relay.py flow status "$ROOT"
python3 -B tools/relay.py flow task "$ROOT"
```

`status` 给出当前 `stage`、`mode`、`actor`、`task_id`、`head`、未决问题、可退回阶段和上次结果。`task` 给出角色指令文件、须交材料、输入摘要、空表名称及当前提交参数。`TASK.md` 提供可读说明。每次提交、暂停、恢复或退回都会换发任务 ID。

### 登记本单决定

科研负责人默认为作者，建项时可另指定 `--lead`。从 `flow status` 的 `dispatch.question` 向负责人提问，未获确认先停下。`LEAD` 为负责人，`REF` 引用本单实际答复。本例假定收到选用 Codex 的明确决定。

```sh
python3 -B tools/relay.py flow choose "$ROOT" --actor "$LEAD" --task "$TASK_ID" \
  --head "$HEAD" --provider codex --ref "$REF"
```

选用外部产品时走 [relay、reply、accept](dispatch.md)。下面的手工交接供已选定的 Codex、本地程序或人工处理使用。每轮新任务重新选择。作者本人的任务不使用 `choose`。

### 发单、收件、交回

1. 项目负责人将当前 `actor`、`task_id` 和独立保存的 `head` 赋给下列变量。新建输出路径，核实材料已获准共享。`export` 不消耗任务。
2. 把任务目录及项目代码交给指定角色。通过独立可信渠道分别交付 `task_id` 与 `export` 回执中的 `packet_sha256`。角色无需取得项目账本。`receive` 仅核对收件人、任务版本、清单和字节。应从当前调度记录再确认任务仍有效。
3. 收件人按仓库中的对应 `SKILL.md` 和任务单工作，在新目录完成交付。提交由负责人在持有账本的机器上执行。每次提交的 `--input` 和其他参数按下表填写。

```sh
python3 -B tools/relay.py flow export "$ROOT" "$PACKET" \
  --actor "$ACTOR" --task "$TASK_ID" --head "$HEAD"
python3 -B tools/relay.py flow receive "$PACKET" \
  --actor "$ACTOR" --task "$TASK_ID" --sha256 "$PACKET_SHA"
```

第一轮调研交件可用下列命令。`RESEARCH_SHA` 为 `research export` 回执中的 `handoff_sha256`。涉及本地文献时加 `--materials "$MATERIALS"`，只复制已登记并核实的材料。后续阶段沿用相同的任务编号核对机制，使用本轮新值。

```sh
python3 -B tools/relay.py flow submit "$ROOT" --head "$HEAD" \
  --actor "$ACTOR" --task "$TASK_ID" --input "$RESEARCH_PACKET" \
  --sha256 "$RESEARCH_SHA" --ref intake-01
```

`--head` 可选，建议始终核对另存的可信摘要。外部材料和项目历史分开存放。不得把草表直接当作决定，也不能在 `events/` 内填写空表、另存文件或解压附件。

## 十五个任务怎么交

下表的 `--sha256` 针对本阶段指定对象。`flow receive` 使用的是整份任务包的摘要，两者不能混用。文件型决定须使用真实记录的原始字节，避免重新排版 JSON 后摘要不一致。

| 顺序与阶段 | 指定角色 | `flow submit` 的输入和额外参数 | 必须满足的条件 |
|---|---|---|---|
| 1 · `RESEARCH` | 调研 | `--input` 调研导出目录，`--sha256` 交接摘要，`--ref` 接收编号，按需 `--materials` | [调研复验](../../roles/research-agent/references/record.md)重建报告和对照，不可交时暂缓。补查须指向前版记录。 |
| 2 · `R1` | 审稿 | `--input` 填妥的方向决定，`--sha256` 决定摘要 | 绑定任务、调研包、审稿人，逐项检查来源、创新、反例、可行性和基准。 |
| 3 · `PLAN` | 计划 | `--input` 候选 case，`--design` 设计稿，`--sha256` 计划摘要，按需 `--attachments` | [计划复验](../../roles/planning-agent/references/design.md)从调研记录和设计稿重建计划及工作表，只归档已登记附件。不能夹带审批。 |
| 4 · `R2` | 审稿 | `--input` 预审决定，`--sha256` 决定摘要 | 检查数据隔离、种子、设备、资源、证据和复算条件，保留审查依据。 |
| 5 · `APPROVE_PLAN` | 作者 | `--input approval.json --sha256` 作者原件摘要 | 必须与 R2 的计划、审稿人、审查时间及依据一致。通过后自动生成[试交执行单](../../roles/planning-agent/references/dispatch.md)和回执。 |
| 6 · `PILOT` | 实验 | `--input delivery.zip --sender sender.json` | [接收执行单](../../roles/experiment-agent/references/operations.md)，仅做指定试交。必须持有包外独立回执。 |
| 7 · `R3_PILOT` | 审稿 | `--input` 独立复核目录，`--sha256` 审稿回执的 `index_sha256` | 对照独立报告重建全部结果。只有试交完整 `PASS` 才生成 `pilot-pass.json` 和正式单。 |
| 8 · `FINAL` | 实验 | `--input delivery.zip --sender sender.json` | 正式单已带原试交 ZIP，仅执行 `to-run.csv` 中的余项，完整交付两阶段证据。 |
| 9 · `R3_FINAL` | 审稿 | 同 R3 试交，使用正式批次实物 | 逐项核对 `AVAILABLE`、`HOLD` 和[封闭性问题门槛](closed-questions.md)，仅按获准内容生成 `writing.json`。 |
| 10 · `PROPOSE` | 写作 | `--input edits.json`，首次加 `--baseline` 原稿或 `--new md`、`--new txt`、`--new tex` | 返修使用上轮核实净稿。完成[最后一轮语言润色](writing.md#最后一次语言润色)后，将[逐项建议](../../roles/writing-agent/references/operations.md)绑定证据和底稿，生成空白授权表。 |
| 11 · `APPROVE_EDITS` | 作者 | `--input` 逐条许可，`--sha256` 作者原件摘要 | 决定为 `APPROVED`、`REJECTED`、`DEFERRED` 或 `UNANSWERED`。无批准项时保留原稿并暂缓。 |
| 12 · `WRITE` | 写作 | `--input` 本轮 `writing revise` 返回的目录 | 仅交净稿、`changes.diff`、`highlight.html`、`proof.json`。调度器从正式证据重建许可范围并逐字节比对。 |
| 13 · `R4` | 审稿 | `--input` 稿件决定，`--sha256` 决定摘要 | 检查贡献、方法、证据、引用、图表、局限和可读性。不得修改稿件。 |
| 14 · `R5` | 审稿 | `--input` 终检决定，`--sha256` 决定摘要 | 前一关必须通过，绑定 R4 决定原件和同一稿件，另核实际渲染、刊会和投稿资料。 |
| 15 · `CONFIRM` | 作者 | `--input` 最终确认，`--sha256` 原件摘要 | 只接受本任务的 `CONFIRMED`，确认净稿、R5、获准与排除范围。`publication_authorized` 始终为 `false`。 |

R1、R2、R4、R5 在表格副本中逐项给出核查依据，使用 UTC 时间，决定为 `PASS`、`REVISE` 或 `BLOCKED`。有问题就列出 `id`、`owner`、`location`、`expected`、`observed`、`remedy`、`retest`。旧问题在同一关逐 ID 复验，用 `resolved` 记录解决依据，尚未解决时继续保留该问题。

R3 在导出的 `inputs/intake/review/` 副本内独立复算，补齐 `method/`、`audit.md`、`recomputed.csv`、`decision.json`。按[审稿端操作手册](../../roles/paper-review-agent/references/operations.md)完成 `audit compare` 与 `audit report`。下列命令由审稿人运行，`BATCH` 为 `pilot` 或 `final`。把独立复核目录交回，并单独发送报告回执的 `index_sha256`。调度器从原始 ZIP 重建并比对报告。复验旧问题时另交 `--resolutions`，内容为已解决 ID 到复验说明的 JSON 对象，未解决项保留在独立复核目录的决定中。

```sh
SRC="$PACKET/inputs"
python3 -B tools/relay.py audit report "$SRC/case" "$BATCH" \
  "$SRC/delivery.zip" "$REPORT" --sender "$SRC/sender.json" --review-dir "$REVIEW"
```

## 退回和暂缓

- `ACTIVE` 表示已有指定任务。`PAUSED` 只能由作者恢复。`HELD` 需要依据具体问题退回或关闭，不接受 `resume`。`CLOSED` 保留未完成结果，`COMPLETE` 保留本地确认。两者均停止派单。
- 当前项目关闭前，作者可用 `return` 指定 `status.return_options` 中的目的地。调度器保留旧材料，撤销该阶段起的当前引用，换发任务。调研问题回 `RESEARCH`。计划问题回 `PLAN`，以导出的 `inputs/previous` 作为 `planning build --previous` 的输入，递增计划版本，重走 R2、作者许可、试交和正式验收。重新批准前不能执行。
- 发生传输错误时退回原包重发。清单漏件只接收用原始材料和 `ticket.json` 生成的 `experiment resupply`，重新核验 `replaces`、交付号、问题 ID 和未改动内容。两者都不会重跑。无法取得原件时保留阻塞。报告更正只在审稿人已登记实验端问题后开放，换交付号并指向前版，冻结尝试、证据和日志，只能修订交付说明、自检和结果表。其他变化需重新制订和批准计划。
- 试交未全过时不发正式单。正式包 `FAIL`、`BLOCKED` 暂停写作。`PARTIAL` 只放行所有依赖都通过的独立目标，受阻实验保留在 `excluded_issues`，复审时恢复原问题。门槛未达标导致全部目标暂缓时不能直接重跑。若有多个独立可写目标和暂缓项并存，必须逐个核对范围。
- 稿件问题回 `PROPOSE`，自动增加轮号，使用上一轮核实的净稿。重走逐项授权、写作、R4 和 R5。审稿人不能用新结论覆盖旧问题。授权缺失时可暂停、退回或关闭，不能替作者填写。


下面的控制命令各自独立。每次操作后重新读取任务 ID 和历史摘要。请在已确认的权限范围内决定是否退回或关闭，关闭后不能在同一项目继续。

```sh
python3 -B tools/relay.py flow pause "$ROOT" --actor "$AUTHOR" --task "$TASK_ID" --reason "等待材料"
python3 -B tools/relay.py flow resume "$ROOT" --actor "$AUTHOR" --task "$TASK_ID"
python3 -B tools/relay.py flow return "$ROOT" --actor "$AUTHOR" --task "$TASK_ID" \
  --to PROPOSE --reason "按 R4 问题 I01 修订适用范围"
python3 -B tools/relay.py flow close "$ROOT" --actor "$AUTHOR" --task "$TASK_ID" --reason "保留现有结果并停止"
```

## 历史、恢复与限制

```sh
python3 -B tools/relay.py flow status "$ROOT"
python3 -B tools/relay.py flow history "$ROOT"
python3 -B tools/relay.py flow verify "$ROOT" --head "$HEAD"
python3 -B tools/relay.py flow report "$ROOT" workspace/进度-01.md --head "$HEAD"
```

每次成功处理都追加一个编号目录，例如 `events/000001/`。`event.json` 保留经办人、前序摘要、操作、任务、当前引用和文件清单。`data/` 存本次材料，`task/` 存下一份任务。先在私有临时目录准备，成功后整体改名。中断后只读取已提交的编号目录。重启程序直接查看 `status`，不要重复执行已经完成的训练或重复提交旧任务。两个进程竞争同一任务时，只有一个能提交。请使用支持本机目录原子改名的文件系统。

`status`、`task` 和 `history` 核对历史及任务文件。`verify`、`export`、`report` 和状态变更还会核对所有已归档材料，超大 ZIP 需要相应的磁盘空间和读取时间。请另存可信 `head`，本地摘要本身不能识别整段历史被替换或末尾被截去的情况。出现不一致时停止派单，从可信备份恢复。不得在私有账本中修补文件。

| 返回码 | 含义 |
|---|---|
| `0` | 操作完成。查询时同时阅读 `mode`，查询成功不代表证据通过。 |
| `2` | 参数、材料、身份标识、版本或检查不通过，不追加交付。 |
| `3` | 本次 `flow submit` 已留存暂缓或退回单。读取新编号和决定，勿重试旧命令。 |

单机调度器通过文件分发，不会自动唤醒外部模型、申请算力、执行附件、推送仓库或投稿。它没有远程账户、强制访问控制或签名服务。项目负责人须核实身份、独立性和可信来源，使用单独权限的目录及传输渠道。不要把整个项目根目录发给协作者。旧的导出副本无法远程撤回，实际执行前重新核对当前任务及授权。

文本自动核对限于单一 UTF-8 Markdown、纯文本或 TeX 源文件。图表、引文原件、渲染 PDF、Word 和多文件工程须单独按权限交接及人工核实。没有真实内容审查、设备来源证明、作者许可或目标刊会资料时不得作相应声明。
