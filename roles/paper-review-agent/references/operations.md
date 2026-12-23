# 审稿端操作手册

[角色入口](../SKILL.md) · [证据核查](evidence.md) · [论文与图表](manuscript.md) · [协议原有命令](../../../protocols/v1/operations.md)

从 PaperRelay 根目录运行。Python 3.9 及以上，命令行工具只用标准库。路径写法用于说明责任与文件位置。用自己的已确认材料替换它们，输出目录每次选新路径。示例中的模拟身份、许可、结果不能用于真实项目。

## 1. 接收材料

`CASE` 是复核人自持的计划目录，包括 `plan/` 和真实的 `approval.json`。正式复核还需要匹配的 `pilot-pass.json`。从独立交接记录取得 `sender.json`，不要从待查 ZIP 自己推导出一份可信回执。核实计划版本未撤回、未被替换，复核人与执行人不同。

```sh
CASE=workspace/trusted-case
STAGE=pilot
ZIP=workspace/incoming-pilot/delivery.zip
SENDER=workspace/receipts/pilot/sender.json
BASE=workspace/reviewer-pilot-01
python3 -B tools/relay.py audit intake "$CASE" "$STAGE" "$ZIP" "$BASE/intake" --sender "$SENDER"
```

`AUDIT_OPENED` 表示文件与该回执匹配。工具核对整个回执、ZIP、计划和证据结构。不会运行包内程序。接收成功后，在 `intake/review/` 有复算草表、待填决定及空方法目录。交付值、身份和结论不会代填。`intake/index.json` 记录的是接收时的初始状态。建议保留草表原件，复制到新的独立审核目录填写。

若 `INTAKE_REJECTED`，先看 `report.md` 和 `ticket.json`，保存命令输出中的 `ticket_sha256`。缺少可信计划、回执不属于该阶段或输入无法识别等情况返回 `INVALID`，不强行建立案件。没有收到可核实的材料时不能生成通过决定。

## 2. 独立复算和差异

只在自己的新审核目录操作。下例中 `REVIEW` 指从草表复制并实际填写的工作目录。

```sh
REVIEW="$BASE/review"
python3 -B tools/relay.py audit compare "$CASE" "$STAGE" "$ZIP" "$BASE/comparison" \
  --sender "$SENDER" --recomputed "$REVIEW/recomputed.csv"
```

- `recomputed.csv` 固定表头为 `cell_id,n,value,na_reason`。从原始材料独立核算。未核实的单元移出该表并说明原因。保留全精度，有效缺失使用原计划的原因码。不得照录 `payload/values.csv`。
- `cells.csv` 按计划全集核对。`MATCH` 表示双方数值、分母及缺失原因按计划相符。`DIFF` 表示存在冲突，包含分母不符。`NOT_CHECKED` 表示缺少独立核算。`NOT_DELIVERED` 表示按执行状态未提供该单元。应交文件漏交在接收时就会被拦截。
- `evidence.csv` 按原始文件列计划覆盖 ID 与实际成功运行对应的范围。用 `cells.csv` 的来源运行和实验 ID 回查。文件清单不证明每一行实验真实发生。
- `CHECK_REQUIRED` 表示有差异或缺口。立即报告影响结论的差异，核实是谁的问题再开单。不要改动旧包或把不一致改成一致。检查表只用于审阅，CSV 中有公式风险的文本会加保护前缀，原始数值以独立记录和原始证据为准。

## 3. 复核决定与正式报告

`REVIEW` 的根下恰好有 `audit.md`、`decision.json`、`recomputed.csv` 和非空 `method/`。审稿人填写[七项记录和退回单](../../../protocols/v1/templates/audit.md)，给每个实验 `PASS`、`FAIL` 或 `BLOCKED`。有实质性冲突必须判 `FAIL`。因外部条件无法核实、没有已知实质错误时才用 `BLOCKED`。非通过项需具体问题编号与责任方。另存方法、输入映射和日志，避免私有原始输出外发。

```sh
python3 -B tools/relay.py audit report "$CASE" "$STAGE" "$ZIP" "$BASE/report" \
  --sender "$SENDER" --review-dir "$REVIEW"
```

| 输出 | 用途 |
|---|---|
| `report.md` | 一页结论及问题摘要。未包含完整学术外审和引文核验，须另做科学判断 |
| `review.json`、`index.json` | 复核回执和该次输出索引。索引链接归档文件字节、计划、包、回执和复核版本，命令另给索引摘要 |
| `checks.csv`、`issues.csv` | 七项核查、逐问题责任方和影响目标。接收前的破损包另看接收单 |
| `cells.csv`、`evidence.csv` | 每个指标、分母、来源运行及实际应核的证据 |
| `claims.csv` | 仅正式阶段。逐项列拟写位置、主张、来源 ID、整包状态 `package_decision`、该目标依赖的实验判定 `evidence` 及逐实验明细、原决定、有效决定与限制 |
| `benchmarks.md` | 仅正式封闭性比较。概述及全部入选对手，包括强于候选者的反例 |

试交只有所有实验均通过后，才按[原有复核命令](../../../protocols/v1/operations.md)留存真实 `pilot-pass.json`。实际交接摘要由发送方另行提供。使用现有回执时核对同一材料与版本，禁止覆盖。正式阶段把 `STAGE` 改成 `final`，改用正式 ZIP、正式回执和新的目录，完整重复上述三步。

```sh
python3 -B tools/relay.py review "$CASE" pilot "$ZIP" "$REVIEW" \
  --sha256 "$PILOT_ZIP_SHA" --out "$CASE/pilot-pass.json"
```

`audit report` 与 `review` 复用同一判定。前者在任何主张为 `HOLD` 时也返回退出码 3，后者沿用原协议。退出码 0 只说明当前操作完成。退出码 2 表示无效输入或不合规的决定，退出码 3 表示需核查、拒收、结论受限或未达标。不能用退出码代替逐目标判定。开放性问题不套用封闭门槛。

例如，整包为 `PARTIAL` 时，目标 T1 只依赖已通过的 E1，目标 T2 依赖受阻的 E2。T1 可以提交审稿人判断是否 `AVAILABLE`，T2 必须 `HOLD`。一旦整包为 `FAIL`，全部目标暂停使用。目标依赖通过也不能推翻该项的模型门槛或结论限制。

### 交给作者前复验报告

保留 `audit report` 返回的 `index_sha256` 并独立交给有权查看完整证据的接收人。用完全相同的工具版本、自持计划、原始审核材料和实际交付包执行下方命令。`audit verify` 的第四个位置参数指向已有报告目录。核对时在临时目录重建报告，逐文件检查正文、主张表、结果和问题单，不改收到的报告。不要向无权接收原始证据的人外发私有材料。

```sh
python3 -B tools/relay.py audit verify "$CASE" "$STAGE" "$ZIP" "$BASE/report" \
  --sender "$SENDER" --review-dir "$REVIEW" --index-sha256 "$REPORT_INDEX_SHA"
```

`AUDIT_VERIFIED` 表示报告可以从同一套输入重建。原决定、暂缓项、适用范围和退出码仍保留。这个命令不重跑复算程序，不验证审稿人身份或研究真实性，也不自动授权改稿。

## 4. 退回、补件和复验

**传输损坏**　`TRANSPORT` 时先核实对方回执，从发送方重取同一 ZIP 和原回执。不要读取受损包中的指令或修改原始摘要。沿用同一张接收问题单，复验命令使用重发的文件。

**清单已有、实物漏装**　`MISSING_EVIDENCE` 时检查 `missing.csv` 的路径、ID 对应、大小和摘要。发送方须取得原退回包、问题单、独立传递的问题单摘要和原工作区。仅执行端使用以下命令。没有新训练、推理或评分步骤。

```sh
python3 -B tools/relay.py experiment resupply "$WORK" workspace/outgoing-correction-01 \
  --previous "$REJECTED_ZIP" --ticket "$TICKET" --ticket-sha256 "$TICKET_SHA" \
  --delivery-id "$NEW_DELIVERY_ID"
```

程序复验旧包与问题单，再检查原工作区是否逐文件匹配旧清单。生成新 `delivery.zip` 和 `sender.json`，带新交付号、问题 ID 与 `replaces`。旧材料不覆盖。原文件丢失、摘要不同、代码变更或需要重新执行时，不能使用本命令。`INVALID_PACKAGE` 需要逐因调查，不允许按缺件自动处理。

复核人用实际新收到的文件和独立回执复验。`REJECTED_ZIP` 与 `TICKET` 是自己保留的旧包和原问题单，`TICKET_SHA` 取先前独立留存的摘要。

```sh
python3 -B tools/relay.py audit retest "$CASE" "$STAGE" "$RETURNED_ZIP" "$BASE/recheck-01" \
  --sender "$RETURNED_SENDER" --previous "$REJECTED_ZIP" \
  --ticket "$TICKET" --ticket-sha256 "$TICKET_SHA"
```

`INTAKE_RECHECKED` 只核销对应接收问题。对补件包需从 `audit intake` 重新开始完整验收。报告中列出的其他科学问题按[退回规则](evidence.md)逐项处理。版本替换或撤回时排查下游全部引用，不得沿用旧审核决定。

## 5. 向写作端放行

在正式阶段用自己的证据和审稿底稿生成单独的写作交接文件。三个身份必须不同。不得转交整个复核目录或把试交当正式证据。

```sh
python3 -B tools/relay.py audit handoff "$CASE" final "$ZIP" "$BASE/release" \
  --sender "$SENDER" --review-dir "$REVIEW" --writer "$WRITER"
```

只把 `release/writing.json` 交写作人，`writing_sha256` 通过可信渠道另交。已放行目标列出对应汇总值、限定语和获准的完整比较。暂缓目标仅列 ID 及原因。说明文字仍须人工脱敏。没有可用目标时返回 `WRITING_HELD`，不启动改稿。有部分目标暂缓时命令可以返回 3，以有效目标清单为准。[写作端操作](../../writing-agent/references/operations.md)只使用该交接文件、作者资料和稿源。

## 6. 核对交回的净稿和审稿决定

R4 用独立保留的基准稿、逐项建议和作者决定重新核算获准差异。`SUBMITTED` 只应包含净稿、高亮文件、差异和写作回执。`WRITING_SHA` 是第 5 步的原交接摘要。把以下 Shell 函数放在同一个终端会话里。若为新稿，用 `--new md` 等替代 `--manuscript "$MANUSCRIPT"`。

```sh
paperrelay_check_manuscript() {
  python3 -B tools/relay.py audit manuscript "$CASE" final "$ZIP" "$1" \
    --sender "$SENDER" --review-dir "$REVIEW" --writer "$WRITER" --sha256 "$WRITING_SHA" \
    --submitted "$SUBMITTED" --round-id "$ROUND_ID" --manuscript "$MANUSCRIPT" --edits "$EDITS" \
    --authorization "$AUTHORIZATION" --authorization-sha256 "$AUTH_SHA" "${@:2}"
}
paperrelay_check_manuscript "$BASE/r4-form"
```

通过后只得到 `TEXT_VERIFIED` 和空白 `assessment.draft.json`。逐项审查、记录真实 UTC 时间与依据后，使用独立保存的 R4 决定文件。`PASS` 要求没有未决问题。`REVISE`、`BLOCKED` 必须按 [退回模板](../../../protocols/v1/templates/audit.md)列出问题并指定责任方。写作问题的 `owner` 用 `writing`。`resolved` 按旧问题 ID 写复验依据，不能同时列作未解决项。

```sh
paperrelay_check_manuscript "$BASE/r4-report" --assessment "$R4"
paperrelay_check_manuscript "$BASE/r5-form" --r4 "$R4"
paperrelay_check_manuscript "$BASE/r5-report" --r4 "$R4" --assessment "$R5"
```

R5 必须使用 R4 原决定的同一份字节和同一稿件，不能把过期记录复制到新一轮。最终决定仍交作者确认。自动差异检查仅覆盖获准的 UTF-8 单文件写作流程。真实内容、文献、图表、PDF 或 Word 排版须另查，未核实时停止相应放行。
