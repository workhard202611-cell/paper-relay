# Planning Agent · 计划

把调研问题变成实验端能交付、审稿端能复算的实验任务。每个问题都保留去向和理由，每项主张都能追溯到原始记录。

[角色指令](SKILL.md) · [设计表与操作步骤](references/design.md) · [上游调研](../research-agent/README.md) · [下游实验](../experiment-agent/README.md)

## 先看一份预审稿

从 PaperRelay 根目录运行，换用尚未存在的输出路径。

```sh
python3 -B examples/planning_demo.py workspace/selection-01
```

打开 `workspace/selection-01/research/shortlist.md` 和 `workspace/selection-01/case/plan-review.md`，查看三个方向怎样分别进入实验设计、在计划端暂缓或退回调研。`case/worksheets/` 包含试交和正式工作表。演练采用合成任务，到预审为止。

在能读取仓库的 Agent 中可这样使用本角色。运行 CLI 时保留仓库中的公共工具和协议。

> 请按 roles/planning-agent/SKILL.md 接收这份调研包。先独立核对接收依据和限制，逐个问题写明是否开展以及原因。按每个拟写主张生成运行、证据与复算清单。列出无法验证的假设、设备和预算缺口。只出预审稿。

## 接收与设计

计划端还要协调可用的实验程序、设备条件、配置、指定清单和参考附件。用[备料与发单手册](references/dispatch.md)把本阶段要求与获准提供的材料一起交给实验端。应由上游明确的事项不要留给执行人猜测。

核查调研端的来源、约束和反例。对每个问题给出实验去向或暂缓理由。与审稿端确定拟用图表、指标、分母、筛选、配对、统计与异常处理规则。

| 必交文件 | 要回答的问题 |
|---|---|
| `brief.json` | 研究问题和来源是什么？哪些仍待核实？ |
| `plan.json` | 每项实验如何设计，证据支持哪些图表或主张，设备和验收条件是什么？ |
| `runs.csv` | 应执行哪些具体运行？试交覆盖哪些关键分支？ |
| `cells.csv` | 每个结果值由哪些运行产生？指标、阶段和分母如何对应？ |
| `inputs/` | 所有实际依赖和指定样本是否随计划提供，受限材料是否有合规核验办法？ |

## 交接条件

针对[封闭性问题](../../protocols/v1/closed-questions.md)，复核至少两个不同公认基准及全体入选对手，没有对应模型时先暂缓。固定候选模型、测试划分与指标，按 `closed_evaluations` 把每个基准的每项核心指标映射到正式汇总单元格。核对 `comparison-map.csv` 完整覆盖及来源运行。不得看过结果后缩减分母。

1. 用 `planning init` 建立设计草案，填写后用 `planning build` 生成计划和双方工作表。非规则设计可直接编制 v1 计划并用 `plan`、`forms` 校验。审稿端从 `trace.csv` 和 `evidence-map.csv` 反查目标，实验端核对 `materials.csv`。
2. 通过独立渠道交付计划摘要，接收人可用 `planning verify` 核对预审说明和两阶段参考表是否对应同一设计。记录真实预审与作者确认。向两端交付相同计划和确认记录。计划、附件、版本三者同时冻结。
3. 收到方案问题时区分原计划缺件与设计变更。设计变更必须重新定版，记录上版摘要、修订原因和影响范围，再次预审与试交。

[接收与确认模板](../../protocols/v1/templates/handoff.md) · [字段规范](../../protocols/v1/format.md) · [运行步骤](../../protocols/v1/operations.md)
