# 从逐篇调研到全篇结果预览

[五角色协议](README.md) · [调研记录](../../roles/research-agent/references/record.md) · [设计表](../../roles/planning-agent/references/design.md) · [时序预测](forecasting.md) · [合成演练](../../examples/README.md#时序预测与全篇结果预览)

这项扩展回答三个问题。原作做过哪些独立检验？哪些检验可以共用一次训练？论文各张表和图需要哪些尚未取得的证据？

## 启用与停止位置

新建课题时，在 `flow init` 加 `--study-profile empirical`。时序预测改用 `wind`、`power`、`atmos` 或 `forecast`。同一份矩阵只统计一个可比较的研究方向。多方向分别汇总，不混合计数。没有选择研究方案的旧项目和无实验任务保持原流程。

```sh
python3 -B tools/relay.py flow init workspace/study-01/project --project study-01 \
  --topic "研究风电预测中各提前步的误差来源" --author author-01 --study-profile wind
python3 -B tools/relay.py flow task workspace/study-01/project
```

建项不派发。按[逐单选择](dispatch.md)等负责人实际选择执行方。运行器自动准备相应草表。手工调研时用相同选项，例如 `research init workspace/study-01/record.json --project study-01 --mode topic --type open --study-profile wind`。模型竞争性主张按[封闭性问题协议](closed-questions.md)另立问题。已有课题在下一次获准调研修订时可用 `--mode update --previous` 并加方案，原有方案更新时继承。不得改账本或用新设置重解释既有结果。

**只要方案时**，先出预览并在对话中展示，到此停止。没有代码、算力或正式授权也能用估算批次做草案。**准备执行时**，计划端把本轮确定的配置落实到真实运行组，建立预审包。主控展示同版预览，独立 R2 预审、作者批准、逐单选择和实际运行许可仍分别有效。任何新复现、筛选、训练、缝合、消融均在相应授权之后。

## 1　调研端逐篇查证

沿用 `record.json` 的检索、来源、反例和问题字段。新增的 `survey` 原样进入调研包。把文章不同版本归到同一 `work_id`。每篇核心原作只能引用已纳入、有可核验全文的 `paper` 来源。用 `sources` 写年份、正式链接或 DOI、地点、代码版本和局限，用 `searches` 留下日期、数据库和查询。能查到原文但无此信息写“未报告”，未能核实写“未核实”。代码与原文不符时分别列出。

| `survey` 字段 | 记录内容 |
|---|---|
| `profile, context, scope_note` | 方向、任务对象、已有进度和资源。说明同场景筛选范围、核心数量差异、尚未覆盖的材料及影响 |
| `papers[].source_id, publication` | 核心原作 ID、发表与核验依据，注明期刊或会议版本、链接及核查位置 |
| `data, protocol` | 数据版本和对象、采样与聚合、输入和目标、可用信息、历史与预测长度、起报间隔、切分、缺失、归一化、损失、调参、早停、重复、消融、效率、显著性和图表依据 |
| `comparators[]` | 每个独立对手一次。填 `name` 全名、`category` 为 `basic/deep/strong/other`、`origin` 为 `rerun/cited/unclear`。本文方法、消融和重复配置另记，不计对手 |
| `strongest, metrics, gains` | 最强可比对手及理由。完整指标、单位、方向、公式和汇总。按同任务同数据同切分同尺度分别对照底座及强对手，写参照值、本文值、变化、原表位置、作者报告或复算、无法配对的原因。保留退步。可比项汇总中位数、范围、样本数 |
| `main_tables, appendix_tables` | 各为 `[全部表数, 结果表数]`。数据、参数说明表只计全部。未核实的数量用 `null`，确认没有才能填 0 |
| `checks[]` | 每个独立问题和对照条件一行，写 `id, question_id, purpose, evidence`。一个大问题 Q 可有多个检验 U。同一问题跨多表合并，一表涉及不同问题就拆行。正文、附录、图和仅有文字的独立检验都要纳入 |
| `checks[].evidence[]` | 每篇相关论文一条，填 `source_id, position, design, finding, reported`。位置列全原表图号和章节，说明改变项、固定条件、对照、指标、发现与限制。证据确实显示采用此检验时才登记。`reported` 用布尔值区分明确报告细节与只能核实采用。仅本项目新增的检验用空数组 |

每篇核心论文须有实验去向，每个检验引用的论文也要在对应研究问题中有已核链接。确无核心原作可留空并说明范围和缺口。补充文献只留在 `sources`，不占核心名额。缺乏直接证据时保留原调研暂缓条件。代码检查引用关系，原文完整性、正式发表和可比性由调研人和 R1 查证。

用 `research export` 生成 `experiment-survey.md`，在对话中先展示逐篇比较和依据。报告、记录一起纳入 `handoff.json` 的摘要核验。按原流程接收简报。调研原件不整包塞进实验输入。

## 2　计划端按实验目的取并集

`planning init` 读取核实后的调研包，自动给 `design.json` 加 `preview`。覆盖表预填所有 U，含调研暂缓项。没有固定的表数、组数或必做图清单。仅有一篇做过的独立检验也要保留。先找能回答同一问题的替代对照，确实无法做则保留缺口。

| `preview` 字段 | 填法 |
|---|---|
| `rules` | `data, selection, budget, test` 分别写数据与切分、验证选型、搜索预算和停止、冻结与独立测试办法 |
| `methods[]` | `id` 与运行中的 `method` 一致，`name` 为全名，`role` 取 `base/opponent/candidate/ablation/other`，`category` 同调研，`detail` 说明版本、设置、实现来源或移除项。同一模型只用一个规范 ID，多个配置用不同运行组。只把同任务可比对照标为 base 或 opponent，纯引用值留在调研表 |
| `batches[]` | 本轮运行按预算分批。填 `id, stage, horizon, basis, groups`。写清阶段、实际预测时长或非时序任务范围、成本依据。列出 `experiments[].groups[].id`，每个运行组恰好一次。共用权重或预测时让多张图表引用同一批 |
| `estimates[]` | 未来筛选、消融、复用和在跑项单列，只作预算，不生成运行或分数。每个批次对应一种时长和训练预算，字段见下例 |
| `extra_metrics[]` | 仅后续估算需要的指标，填 `id, definition, unit, direction, aggregation`。本轮指标仍定义在设计表顶层 `metrics`。同一 ID 的含义和单位全程一致 |
| `coverage[]` | `id` 对应 U，`decision` 取 `adopt/adapt/add/gap`，`reason` 说明沿用、调整的依据或缺口的原因、影响及补齐条件，`outputs` 列出表图 ID。缺口无表图，用空数组。暂缓项只能记缺口 |
| `outputs[]` | `id, title, section, kind, batches, metrics`。按论文顺序写正文 `body` 和附录 `appendix`。类型可用主比较 `main`、消融 `ablation`、普通结果表 `table`、图 `figure`。列出批次和本表指标。多项检验可合表，同一批可出多表或只作图 |

将本轮表号和图号同时写进对应的 `experiments[].target.location`，例如“附表 A1、图 1”。R2 要与预览核对，R3 要按单元格核对。写作端只从正式放行的 `writing.json` 取得目标位置、允许范围和数值，不能凭预览补写尚未放行的结果。

每个已安排的检验要有去向，每个表图都要有检验和批次，全部批次指标要有展示位置。不同方法只在部分表显示时拆成不同批次。图中逐提前步结果需声明逐步指标，不能把整体 MAE 复制成多个点。未知模块在估算的模型名与细节中写“待定模块 i”“待定组合”，说明变体数量依据。不得把未经核实的预期涨幅、排名或显著性写入空表。

### 一个估算批次

```json
{
  "id": "Drop", "stage": "逐模块重训", "horizon": "4 h",
  "kind": "train", "datasets": ["D1", "D2"], "split": "test",
  "methods": ["DropI"], "metrics": ["MAE", "RMSE"],
  "folds": 1, "configs": [1, 3], "seeds": ["2026", "42", "3407"],
  "reuse": 0, "running": 0,
  "basis": "预计有 1–3 个可独立移除的分支。比较已列的完整模型，每个变体独立重训。"
}
```

此例为 2 套数据 × 1 个独立训练时长 × 1 折 × 1 种方法 × 1–3 个配置 × 3 个种子，共 6–18 次拟合。另一个独立训练时长、不同预算或不同重复策略另开批次。确定性单列 `["none"]`。仅评估用 `kind=evaluate`，`reuse` 和 `running` 均为 0。未落定的估算配置按批累计，各批不要重复登记同一配置。

- 本轮一条 `train` 运行计一次拟合，其他类型按仅评估计。含内层多次拟合的搜索须拆开列清单或用估算批次说明，不能以一次程序调用代替实际拟合数。按方法、配置路径、时长去重统计本轮配置。多个种子、试交、多个指标、逐步分析和多张表不重复计配置。
- 总拟合数等于已核实可复用、在跑和尚需启动三项之和。复用和在跑只能抵扣估算中的对应拟合，在 `basis` 给出实际 ID、版本、完整性和状态依据。工具只检查数量关系。复用原结果做分析时，本轮只列实际需要的分析运行。每项共享成本在覆盖矩阵中归到首次出现的检验，后续行标出前项已计的批次。
- 只做预览且尚无程序时，可将各拟开展问题的 `experiments` 和 `preview.batches` 置空，全用 `estimates`。把指标放在 `extra_metrics`，顶层 `metrics` 置空。仍需真实调研接收、逐题取舍和覆盖表。这种草案不能建立可执行计划。

## 3　展示、修订与回填

按[计划手册](../../roles/planning-agent/references/design.md)取得 `INTAKE`、`PACKET`、`DRAFT`、`CASE`。有本地文献时，各条命令都要指定同一个 `--materials`。输出目录用新路径。

```sh
python3 -B tools/relay.py planning preview "$INTAKE" "$PACKET" "$DRAFT/filled.json" workspace/preview-r1
python3 -B tools/relay.py planning build "$INTAKE" "$PACKET" "$DRAFT/filled.json" "$CASE" --inputs "$DRAFT/inputs"
python3 -B tools/relay.py planning verify "$INTAKE" "$PACKET" "$DRAFT/filled.json" "$CASE" --sha256 "$PLAN_SHA"
```

第一条返回 `PREVIEW_DRAFT`。后两条仅在设计就绪且需要预审时运行。`build` 在 `case/worksheets/final/` 生成同样的三份文件，`verify` 从原始调研和设计逐字节重建。运行器角色仍只交指定的 `record.json` 或 `design.json`，主控在收件后展示。外部转交同样由主控向负责人展示。

1. **先报总量。** 主控读取 `flow status` 指明的 `result_preview`，或已验证的 `result-preview.md`。先报论文、检验与缺口、去重对手及类别、配置、拟合及其三部分、仅评估数、正文和附录的表图数。
2. **再展示矩阵与各批预算。** 对照 `coverage.csv` 说明哪些检验共享训练、合表或只出图。把原作的表图和文字位置与本项目编号并列。逐批列出比较对象和指标。按逐篇对手频次表核对名称、版本、遗漏和替换，时序任务还要检查各套数据、划分与预测时长的对手数量。估算和登记数量不能证明已有实测或公平比较。
3. **按顺序逐张展示。** 直接在对话中给出全部 Markdown 结果表及作图系列，列全模型、数据与时长、指标、单位、方向和统计方法。太宽可分面，太长可连续分条。文件链接、表名清单和单张示意表不能代替。仅生成文件不等于已展示。
4. **按同一版本确认。** `brief.json` 的 `study_profile` 要求计划含 `preview_sha256`。作者批准件在原字段外保留同一摘要和实际展示记录的简短引用 `preview_ref`。该引用会随批准件交给实验端，勿写入对话全文或私密链接。程序核对非空和摘要一致，无法证明对话实际展示或批准人身份。作者与 R2 须人工核查。
5. **更新不抹去历史。** 结构确定时，先把入围项展开、改预算和填写 `changes`，用 `--previous` 建新计划。原表号尽量保留，拆表、合表和阻塞均交代去向。不得因成绩不佳撤表。重新展示、预审并批准，旧授权不继承。
6. **正式复核后回填。** `result-map.csv` 记录每项图表指标对应的正式汇总 `cell_id`，后续估算无单元格。按 `trace.csv` 回查运行与原始材料。正式验收生成 `writing.json` 后，`flow report` 按原表图编号列出本版已放行值及分母，保留未放行项和估算位置。派生涨幅、显著性或图形仍须有计划内的独立证据和放行范围。项目概览仅供负责人使用。
