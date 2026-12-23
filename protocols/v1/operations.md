# 五角色交接操作

以下命令可单独使用。由 PaperRelay 主控协调真实课题时，先完成[每单选择与转交](dispatch.md)。需要按任务编号派单、保存历史、逐项许可和返修复验时，请从[调度器手册](orchestrator.md)开始。需要实际启动已绑定的程序或按单自动收件时，请参阅[运行器手册](runtime.md)。

[协议总览](README.md) · [字段规范](format.md) · [可直接运行的合成演练](../../examples/README.md)

已有独立 `sender.json` 的项目可以按[审稿端操作手册](../../roles/paper-review-agent/references/operations.md)使用 `audit intake`、`audit compare`、`audit report`。原有 `check` 与 `review` 命令继续适用。退回原清单内缺失的实物可以走 `experiment resupply` 和 `audit retest`。先由 `audit handoff` 交付[写作人](../../roles/writing-agent/references/operations.md)，逐项授权的文本修改用 `writing propose` 与 `writing revise`。

使用 Python 3.9 或更高版本的标准库。以下命令从仓库根目录运行。示例路径代表一个真实项目的私有工作区，演练请用单独的目录。本页命令按交接顺序列出，中间各角色必须实际完成记录、检查和独立复算。

## 调研接收

从新选题、已有材料或上轮疑问开始时，请先按[调研步骤](../../roles/research-agent/references/record.md)执行 `research init`、`check`、`export` 和接收方的 `verify`。所有调研子命令均以 `tools/relay.py research` 开头。接收方通过校验并作出接收决定后，再用 `verify --case ... --ref ...` 新建下方案例的 `plan/brief.json`。历史未分类包的 `ARCHIVE_CHECKED` 仅代表归档材料核对通过。已冻结的计划可继续按原协议核验。

## 1. 计划端生成双方工作表

封闭性问题交接前先按[多基准要求](closed-questions.md)核对 `sota.csv` 和 `brief.json`。`forms ... final` 同时生成 `comparison-map.csv`，核对所有入选模型与正式结果值的映射。

已接收分类调研包时，可按[计划设计步骤](../../roles/planning-agent/references/design.md)执行 `planning init`。核对选题、填写逐题设计和证据要求后，用 `planning build` 输出至新案例目录。`PLAN_DRAFT` 只生成候选计划、预审说明和 `worksheets/pilot`、`worksheets/final` 两套参考表格，不产生执行授权。

也可在 `workspace/case-r1/plan/` 按[样例结构](../../examples/paired/plan/)手工编制较复杂的计划。不要复制演示的结论、审批、身份、设备或记录。以下命令从候选计划生成两端正式使用的空表，适用于两种编制方式。

```sh
CASE=workspace/case-r1
python3 -B tools/relay.py plan "$CASE"
python3 -B tools/relay.py forms "$CASE" pilot "$CASE/pilot"
python3 -B tools/relay.py forms "$CASE" final "$CASE/final"
```

`forms` 从同一份计划生成下列文件，输出目录必须是新目录。它不批准计划，不执行实验，也不预填任何实测值。

| 文件 | 用途 |
|---|---|
| `trace.csv` | 审稿端逐列核对问题、目标、来源运行、分母、单位、指标、方向和容差 |
| `evidence-map.csv` | 实验有 `evidence_checks` 时生成。按问题、实验、目标追溯到证据要求、相对路径模板、主键、字段和独立核对方法。`{run_id}` 展开后的实际清单见 `materials.csv` |
| `comparison-map.csv` | 仅封闭性问题正式阶段生成。核对每个基准、对手、核心指标与候选模型汇总单元格的对应 |
| `materials.csv` | 实验端核对计划声明的专用材料、路径、主键和字段。公共文件与尝试日志另按[清单](experiment.md)提交 |
| `approval.draft.json` | 只在试交目录生成。真实预审及作者确认后，由记录保管方填好并另存为 `CASE/approval.json` |
| `payload/` | 实验端的 `delivery.json`、`attempts.csv`、`values.csv` 草表 |
| `review/` | 审稿端的 `decision.json`、`recomputed.csv` 草表。交付和复算表具有相同的预期结果编号，数值均空白 |

工作表是副本，不能通过更改草表重定义计划。不同机器上的接收人可以从各自保存的同一计划独立生成表格。`trace.csv`、`materials.csv`、`evidence-map.csv` 与 `comparison-map.csv` 只用于核对，不放入 ZIP。使用表格软件时将 ID、种子、长数字及外来文本作为文本导入，避免改写值。

对生成器输出的完整预审包，保留 `worksheets/` 不动。接收方可用 `planning verify` 和独立取得的计划摘要复验原设计、预审说明和参考表，具体命令见[设计与复验](../../roles/planning-agent/references/design.md)。`PLANNING_VERIFIED` 仅说明文件匹配。正式执行前仍须按下一步检查授权。

## 2. 试交前核对记录

**阶段任务包方式。** 上游在批准前按[发单手册](../../roles/planning-agent/references/dispatch.md)用 `planning prepare` 预先登记附件，批准后用 `planning dispatch` 发出 `order.zip` 和独立摘要。接收人按[实验端手册](../../roles/experiment-agent/references/operations.md)使用 `experiment receive` 和 `experiment inspect`。在有可信自动入口时显式执行 `experiment run`，否则只按给定人工步骤操作。`experiment finish` 调用同一套打包与复读检查，输出 `delivery.zip` 和 `sender.json`，无需再次打包。审稿端仍按下文 `check` 和 `review` 独立核验。后续命令也适用于旧版目录交接。

预审和接收记录参见[交接模板](templates/handoff.md)。实际确认后，计划端保留原始依据，分别向审稿端和实验端交付冻结的 `plan/` 及同字节的 `approval.json`。不能仅把文件中的 `DRAFT` 替换为 `APPROVED` 就视为有效确认。

```sh
EXECUTOR=lab-experiment
python3 -B tools/relay.py preflight "$CASE" pilot "$EXECUTOR"
```

`EXECUTOR` 填本项目实际执行人或实例的标识。核对 `RECORDS_CHECKED` 输出，将各摘要与接收记录写入 `pilot/payload/delivery.json`。手工核验设备、材料和授权。实验端仅执行获准的试交任务。

## 3. 交付与独立验收试跑

实验端按[实验交付记录](templates/delivery.md)补齐所有文件。记录所有尝试，缺失结果的处理遵循[字段规范](format.md)。接收方自己持有的 `review/` 不能放进 `payload/`。

```sh
python3 -B tools/relay.py pack "$CASE" pilot "$CASE/pilot/payload" "$CASE/pilot.zip"
```

实验端将 ZIP 和包外发送回执分别交付。审稿端先核对实际大小和自己的计划摘要，将从独立渠道取得的整包摘要设为 `PILOT_SHA`。不要使用从待验包中取出的摘要代替发送回执。

```sh
python3 -B tools/relay.py check "$CASE" pilot "$CASE/pilot.zip" --sha256 "$PILOT_SHA"
```

`READY_FOR_REVIEW` 仅表示可以开始独立复核。复核人先完成[七项核查](review.md)，在 `pilot/review/` 保存 `audit.md`、`method/`、`recomputed.csv` 和 `decision.json`。随后核验其决定。

```sh
python3 -B tools/relay.py review "$CASE" pilot "$CASE/pilot.zip" \
  "$CASE/pilot/review" --sha256 "$PILOT_SHA" --out "$CASE/pilot/receipt.json"
```

只有收到 `decision=PASS`，核对真实审稿记录且确认仍有效，审稿端才可传递这份回执。各方在可信目录保存字节完全相同的 `CASE/pilot-pass.json`。也可以对已通过的试交直接指定 `--out "$CASE/pilot-pass.json"`，该专用路径拒绝未通过的决定。

## 4. 正式交付

```sh
python3 -B tools/relay.py preflight "$CASE" final "$EXECUTOR"
```

确认真实试交通过决定与输出的 `pilot_pass_sha256` 一致。实验端补齐正式草表，先保留已验试交运行、日志、原始数据、代码和逐次值，再追加正式运行。正式阶段另出完整汇总，不能把试交汇总混入正式结果。仅在执行和自检结束后打包。

```sh
python3 -B tools/relay.py pack "$CASE" final "$CASE/final/payload" "$CASE/final.zip"
```

接收方从正式回执取得 `FINAL_SHA`，先执行 `check`，完成独立复核后才执行 `review`。必须核对实际收到的那份 ZIP。

```sh
python3 -B tools/relay.py check "$CASE" final "$CASE/final.zip" --sha256 "$FINAL_SHA"
python3 -B tools/relay.py review "$CASE" final "$CASE/final.zip" \
  "$CASE/final/review" --sha256 "$FINAL_SHA" --out "$CASE/final/report.json"
```

审稿端单独归档报告。`review` 从各实验判断推导整包状态，核对目标放行范围，并附独立复算数量、差异和退回单。未填的草表不能通过。需要退回时参见[问题记录模板](templates/audit.md)。

## 如何理解命令结果

对封闭性问题，可在同一次正式 `review` 调用末尾追加 `--sota-report "$CASE/final/comparison.md"`，使用全新输出路径，放在复核目录和计划目录之外。工具按冻结名单输出概述和完整附表。试交只显示 `PENDING`。正式复核回执同时报告 `decision` 和 `closed_gate`，按问题查看 `closed_results`。判定依据见[分类与门槛](closed-questions.md)。

| 退出码 | 含义与下一步 |
|---|---|
| `0` | 所请求步骤完成。仅 `review` 的 `REVIEWED + PASS` 代表独立复核记录通过一致性校验，其余阶段均不能替代验收 |
| `2` | 调用错误或 `INVALID`。保留错误输出，记录问题、处理人和复验条件，修复后重新检查 |
| `3` | 调研 `RESEARCH_HOLD` 表示没有可交问题。计划 `PLANNING_HOLD` 表示接收的问题全部暂缓，只输出理由。独立复核返回 `PARTIAL`、`FAIL` 或 `BLOCKED` 时按判定处理。正式 `closed_gate` 为 `NOT_MET` 或 `BLOCKED` 时也返回 3，即使实验材料的 `decision` 为 `PASS` 仍暂缓相应的模型主张 |

工具不修改输入计划或旧包。`forms` 创建新目录，`pack` 使用支持硬链接的本地文件系统在同目录写入新 ZIP，`review --out` 新建报告。请为补交或复验使用新路径。报告和打包目标均放在输入目录外。

任务包方式下 `EXECUTION_BLOCKED` 或 `INCOMPLETE_DELIVERY` 同样返回 3。前者表示执行中止，后者表示生成了如实记录未完成项的交付包。`DELIVERY_PREPARED` 和 `READY_FOR_REVIEW` 表示文件可以交给独立审稿端，不能据此认定研究结论成立。

`audit` 的接收拒绝、存在复算缺口及任何暂缓的正式目标也返回 3。有效的问题单或限制性报告仍会保存。`audit report` 对 `HOLD` 的处理比兼容命令 `review` 严格。两个命令依据同一份逐目标判定。

### 工具边界

接收、检查、打包和审稿命令不会执行外来程序。仅 `experiment run` 在明确调用且摘要匹配时启动指定 Python 入口，程序可能访问数据、载入模型或使用计算设备，须先独立核验代码与权限并提供适当的隔离。工具不批准实验、不替作者决定或投稿。仅 `writing revise` 在核对权限记录后按逐项决定生成新文本副本，原稿保持不变。真实身份、授权、观测来源、硬件真实性、试跑代表性、未声明的额外运行、研究设计与结论边界仍需审稿端核实。不要在公开仓库中保存真实项目材料。
