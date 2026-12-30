# 合成演练 · 开放性探索与封闭性模型对照

[协议总览](../protocols/v1/README.md) · [完整计划](paired/plan/plan.json) · [计划运行](paired/plan/runs.csv) · [结果值清单](paired/plan/cells.csv)

演练只演示交接。选题案例以真实开源项目调研为起点，实验任务均为合成。开放性复算案例使用 14 对人为构造的数字。封闭性案例使用两个模拟基准。所有模拟审批、日志和设备记录都不构成科研结论或真实项目的授权。

## 语言润色前后的复核

运行以下命令核对[最后一次语言润色](../roles/writing-agent/references/final-polish.md)的合成示例。第一条列出英文和中文技能。下一条比较两份预写的英文稿。最后一条演示如果把未测量的吞吐量写成已有结果，并误改延迟单位，程序会提示什么。

```sh
python3 -B tools/relay.py writing humanizer
python3 -B tools/relay.py writing humanizer --language en --compare examples/polish/draft.md examples/polish/revised.md
python3 -B tools/relay.py writing humanizer --language zh --compare examples/polish/draft-zh.md examples/polish/drift-zh.md
```

英文示例应返回 `NO_MATCH`，中文反例应返回 `REVIEW` 和退出码 3。对照程序只读文件，实际编辑和语义判断由写作人与独立审稿人完成。使用[运行器返修演练](#混合产品交接和改后再审)还可核对两轮 PROPOSE 中的 `request.json`，两轮都会携带 `final_polish`。

## 时序预测与全篇结果预览

```sh
python3 -B examples/forecast_demo.py workspace/forecast-01
```

[脚本](forecast_demo.py)使用两份虚构笔记和两个合成窗口，调用真实的 `research export/verify` 和 `planning init/preview/build/verify`，止于未批准的计划。以下数字只用于验算软件。

1. 看 `research/experiment-survey.md`。两份笔记各有两组实验，共同的问题合并为一行。仅见于附表的换站检验保留为缺口，另加一项消融。合计四组，拟覆盖三组。
2. 看 `preview/result-preview.md`。本轮 35 个基础方法中，11 个按一次、24 个按三次拟合，共 83 次，含两次试交。附表 A1 与逐提前步图 1 共用预测。后续统一比较估算 32 次，消融复用底座与完整模型，另需 3–9 次。总量 118–124 次，运行清单只有本轮的 83 次。
3. 对照 `preview/coverage.csv`、`preview/result-map.csv` 和 `case/plan/cells.csv`。后续估算的 `cell_id` 为空。完整候选预览与单独生成的预览一致，`case/worksheets/pilot/approval.draft.json` 的展示依据和批准信息仍留空。
4. 打开 `record.json`、`design/filled.json` 和 `design/inputs/` 查看[预览字段](../protocols/v1/experiment-preview.md)及[时序配置](../protocols/v1/forecasting.md)。真实课题需另行核实模型确定性、公开发表状态和算力，不能沿用演练身份、来源或接收记录。

## 用本地运行器实际启动角色程序

```sh
python3 -B examples/runtime_demo.py workspace/runtime-01
python3 -B examples/runtime_demo.py workspace/runtime-02 --scenario shortfall
python3 -B examples/runtime_demo.py workspace/runtime-03 --scenario revision
```

| 场景 | 自动交件 | 总事件数 | 应观察到的结果 |
|---|---:|---:|---|
| `met` | 12 | 16 | 两个模拟基准分别满足 8/10。经三次模拟作者决定，生成核对后的本地副本。 |
| `shortfall` | 8 | 10 | 第二个基准仅 7/10。材料验收和研究主张分开判断，T1 暂缓，写作人未启动。 |
| `revision` | 15 | 21 | R4 提出问题。模拟作者退回写作，W02 重新提案、取得逐项许可、复审和终检。 |

每例先试交一项，验收后新增一项并保留试交记录。看 `overview.md` 的研究结论和交接记录、`jobs.json` 的程序与工作目录、`verified.json` 的项目校验和 `runtime-verified.json` 的逐单校验。未提交的尝试单列。`COMPLETE` 只表示本地完成。

[演练脚本](runtime_demo.py)只在自己的新目录内创建模拟作者记录。[合成工作程序](runtime_worker.py)只处理固定主题和身份。不要将它们绑定到真实研究。自定义程序的输入、输出、授权与中断恢复见[运行器手册](../protocols/v1/runtime.md)。

## 混合产品交接和改后再审

```sh
python3 -B examples/runtime_demo.py workspace/handoff-01 --scenario revision --external-experiments
```

这是本机模拟，不联网。主控为每个任务等待并接收演练脚本的独立选择。试交和正式实验分别生成 `transfers/PILOT` 与 `transfers/FINAL`。每份均可查看 `outbox/SEND.md`、`outbox/handoff.zip` 和 `lab/return/response.json`。外部一侧只用解压目录中的工具接单并返回。两份实验包各自接受审稿复算。第一版净稿保留了原稿中的防御性表达，R4 退回 I01。W02 重新提案、许可、复审和终检。预期记录 15 次角色选择、2 次外部交件、13 次本地运行器交件、21 条项目事件。

## 从主题运行五角色调度器

```sh
python3 -B examples/flow_demo.py workspace/flow-01
python3 -B examples/flow_demo.py workspace/flow-02 --scenario shortfall
python3 -B examples/flow_demo.py workspace/flow-03 --scenario revision
python3 -B examples/flow_demo.py workspace/flow-04 --scenario resupply
```

每个示例都通过 [Orchestrator](../protocols/v1/orchestrator.md) 逐份导出、验包并提交。模拟人审和作者决定只适用于本仓库的固定用例。两次实验任务各新增一次 CPU 运行。打开各目录的 `overview.md` 查看交接和证据。

| 情形 | 预期 | 关键核对 |
|---|---|---|
| `met` | `COMPLETE`，16 条记录 | C01 获准，C02 暂缓。写作人只收到已放行的结果与本轮稿源。 |
| `shortfall` | `HELD`，10 条记录 | 第二个基准只达到 7/10，正式证据可核实，T1 暂缓。未派写作任务。 |
| `revision` | `COMPLETE`，21 条记录 | R4 退回 I01，作者选择返修。W02 使用 W01 核实的净稿，重新许可 C02，再次复审。 |
| `resupply` | `COMPLETE`，17 条记录 | 正式 ZIP 故意漏交 `raw.csv`。按退回单从原件恢复，补件新增运行次数为 0。 |

在 `project/events/` 保留审计记录，`roles/` 模拟各自的隔离收件目录，`outcome/` 为作者收到的结果。不要在真实项目中使用示例的审批记录。

## 从调研到审稿与逐项授权

```sh
python3 -B examples/review_demo.py workspace/review-01
python3 -B examples/review_demo.py workspace/review-02 --scenario shortfall
python3 -B examples/review_demo.py workspace/review-03 --scenario replay
```

| 示例 | 预期行为 | 首先打开 |
|---|---|---|
| `met` | 从合成调研包导入和设计复验开始。试交 1 项，正式新增 1 项。两个基准分别对 8/10 个对手满足条件。C01 模拟批准，C02 暂缓 | `audit/final/report/report.md`、`writing/request/proposals.md`、`writing/round-01/clean.md`、`writing/round-01/highlight.html` |
| `shortfall` | 同一流程，第二个基准只胜过 7/10 个对手。材料验收通过，目标 T1 暂缓，保留所有对照，不生成修改稿 | `audit/final/report/claims.csv`、`audit/final/report/benchmarks.md` |
| `replay` | 从预定回放计划开始。试交 2 个，正式新增 18 个。演练故意漏装 R20 原始文件，凭原件补交，新增执行 0 次。正式验收核对 21 个结果单元，60 个输出中保留 1 处差异，T1 暂缓 | `audit/rejection/missing.csv`、`audit/retest/retest.json`、`audit/final/report/report.md` |

第一例覆盖五个角色，从独立写作交接到 R4、R5 均有记录。第二例在写作前暂缓。第三例专测接收退回，`simulation/` 内的文件只用来构造漏件情形。各例的 `audit/阶段/intake` 保留接收时的空表，`case/阶段/review` 是模拟复核人独立填写的记录。`audit/阶段/report-receipt.json` 保存报告索引摘要，随后 `audit verify` 从原始审核材料独立重建并逐文件核对报告。脚本只对固定合成输入生成模拟审批。预期的暂缓由演练脚本核实，演练本身成功退出不表示论文主张通过。

[复核与补件操作](../roles/paper-review-agent/references/operations.md) · [独立写作](../roles/writing-agent/references/operations.md) · [审稿和终检](../roles/paper-review-agent/references/manuscript.md)

## 按执行单交付，验证任务没有被替换

```sh
python3 -B examples/replay_demo.py workspace/replay-01
python3 -B examples/execution_demo.py workspace/execution-01
python3 -B examples/execution_demo.py workspace/execution-02 --scenario shortfall
```

这些演练只使用随仓库提供的已知代码和合成输入。试交与正式阶段分别模拟计划端发单、实验端执行、审稿端独立复算，署名和审批不得用于其他任务。审稿端从自己保留的计划、参考材料和原始结果开始核算，执行端没有批准权限。

| 相对路径 | 作用 |
|---|---|
| `dispatch/pilot/order.zip`、`dispatch/pilot/sender.json` | 计划端发给执行端的任务包与独立记录 |
| `executor/pilot/order/TASK.md`、`executor/pilot/order/to-run.csv` | 试交要求与需要新运行的 ID |
| `executor/final/runs/` | 正式阶段新增运行的尝试记录，已验收的试交任务不再启动 |
| `executor/final/result/payload/` | 由本阶段执行记录与原试交证据组装的交付内容 |
| `case/final/delivery.zip`、`case/final/sender.json` | 实验端交回的完整 ZIP 与包外回执。示例为便于复核，直接写到独立案例目录 |
| `case/final-report.json` | 审稿端对本轮完整证据及主张的独立判断 |

[回放演练](replay_demo.py)准备 20 组固定整数参数、原始预测和一份 `reload.csv`。给定三个输入 −1、0、1，执行端按指定 ID 逐组计算。试交 2 组、正式新增 18 组，得到 60 个逐项记录、20 个运行级结果和 1 个汇总。人为把 Source20 的 U2 参照值增加 1。[独立复核](replay/audit.py)从原参数重新推导，确认该处差异被如实交付，证据判 `PASS`，全部一致的主张为 `HOLD`。这只检验 CPU 合成案例，不代表完成了 GPU 回放。

[双基准执行单](execution_demo.py)采用下文的两组对照，指定的模拟程序只从随单合成表读取当前场景与当前 ID 的记录。正式阶段只执行 B，试交的 A 原样保留。`shortfall` 案例用于验证执行人不会因差距很小而增加尝试次数或删掉对手。

## 从选题比较到预审，停在授权前

```sh
python3 -B examples/planning_demo.py workspace/selection-01
```

[演练脚本](planning_demo.py)先导出[公开调研记录](research/open-source.json)，模拟接收，再用 `planning init` 和 `planning build` 生成计划。选题方向来自七个开源项目的原始资料。合成任务以同一份断言比较两种交接格式，不能用来给七个项目排名。

| 文件 | 要检查的细节 |
|---|---|
| `research/shortlist.md` | Q1 优先，Q2 备选，Q3 因缺同条件资料留在调研端 |
| `design/design.json`、`design/filled.json` | 接收时已有的事实和后来选择的实验条件。Q1 进入设计，Q2 因缺固定资料池和预算在计划端暂缓 |
| `plan-sender.json` | 模拟包外计划摘要。脚本执行 `planning verify`，核对预审稿和工作表与设计一致。正式项目须通过独立渠道取得摘要 |
| `case/plan-review.md` | 两种简报 × 三个固定顺序，共 6 次计划运行。首个顺序两组试交。合成材料中 3 条错误，3 条正确，C3 与 C5 为同一命题的改写 |
| `case/worksheets/pilot/trace.csv` | 两次运行各 4 项指标，两个组各 4 项试交汇总，共 16 项 |
| `case/worksheets/final/trace.csv` | 六次运行各 4 项指标，两组各 4 项正式汇总，共 32 项。漏检、误报、重复对漏检和耗时的单次分母分别为 3、3、1、6 |
| `case/worksheets/final/evidence-map.csv` | 回查实际呈现的简报、逐条判断和耗时、展示及复算代码。工作表中的数值和审批均未填写 |

这份计划只比较合并展示行键与筛选理由的效果，无法单独归因给其中一项。同一批断言换顺序呈现不会产生独立的新样本。

## 封闭性问题的两组对照

从项目根目录运行，输出到两个尚不存在的目录。

```sh
python3 -B examples/closed_demo.py workspace/closed-01
python3 -B examples/closed_demo.py workspace/closed-02 --scenario shortfall
```

两个情形都使用[同一份模拟调研记录](closed/record.json)及两张原表。每个基准有 10 个模拟对手、3 项越高越好及 2 项越低越好的指标。只有在每个基准上都对至少 8 个对手分别严格赢下至少 4 项才满足[项目条件](../protocols/v1/closed-questions.md)。所有数据、角色、来源、时间与审批均为模拟。

| 情形 | A | B | 验收与模型判定 |
|---|---|---|---|
| `met` | 8/10 | 8/10 | `PASS + MET`，仍有对手 M10 在五项上都更好 |
| `shortfall` | 8/10 | 7/10 | `PASS + NOT_MET`，对 B 上的 M08 只赢 3/5 项，模型有效性主张转为 `HOLD` |

第二个情形将 B 的扰动子集准确率设为 83，恰与 M08 同分。另有一项峰值内存也同分，两项都不计胜。演练脚本把预期的未达标作为正确测试结果，内部 `review` 命令退出码为 3。

查看 `research/sota.csv` 和 `worksheets/comparison-map.csv` 中 100 个逐对照比较，分别核查调研分数与对应的 10 个候选模型正式汇总值。`case/comparison.md` 保留两张对照表，`case/final-report.json` 包含每个模型的胜、平、负和每个指标的结果。两次复核均包含 10 个试交单元和 20 个正式单元。

这两例同样通过计划生成器编制。可对照 `design/filled.json`、`case/plan-review.md` 与 `case/worksheets/final/comparison-map.csv`，脚本还会从计划独立再生成一次比较表，验证内容完全一致。后续签认仅在合成演练中模拟。

## 开放性探索从调研跑到审稿

在仓库根目录运行 `python3 -B examples/demo.py --from-research workspace/roundtrip-01`。从[合成调研记录](research/record.json)开始，目录下 `research/` 保存调研报告、来源、证据与简报，`sender.json` 模拟独立发送的清单摘要。Q1、Q2 进入 `case/plan/brief.json`，与原简报逐字节比对。Q3 的跨站点推广缺少原表，保留在调研报告中。下面的试交和正式流程都在 `case/` 内运行。

另有[开源项目比较记录](research/open-source.json)，对应[查阅报告](../roles/research-agent/references/open-source.md)，用于演示公开软件资料的核查。两份调研记录各属不同项目，问题 ID 仅在各自项目内使用。

## 从现成计划运行

在仓库根目录运行。选一个尚不存在的输出路径。

```sh
python3 -B examples/demo.py workspace/paired-demo-01
```

预期输出如下。

```text
pilot PASS {'SUCCEEDED': 2} 5 cells
final PASS {'SUCCEEDED': 8} 17 cells
```

| 步骤 | 在演练目录中查看 | 可以核对什么 |
|---|---|---|
| 计划 | `plan/` | 问题 Q1、Q2，实验 E01、E02，目标 T1、T2，试交运行 R00、R01 |
| 试交 | `pilot/delivery.zip`、`pilot/sender.json` | 2 个运行、5 个结果值。试交确认不放行论文结论 |
| 试交复核 | `pilot/review/`、`pilot-pass.json` | 两个实验均有独立计算与记录。正式包须引用这份回执的实际摘要 |
| 正式交付 | `final/delivery.zip`、`final/sender.json` | 8 个运行已经包括试交的 2 个，另有 6 个新运行 |
| 正式复核 | `final/review/`、`final-report.json` | 8 个逐次均差、全任务均差、全任务首位和 7 个留一首位，共 17 个独立复核值 |

## 为什么要比对原始成员

7 个数据集各有 2 个任务。完整集合上，B 减 A 的分数差总和为 −4，均差约为 −0.285714 个百分点，A 领先。移除 D02 的两项后，剩余差值总和为 1，均差约为 +0.083333 个百分点，B 领先。若错误地只删一项，会剩下 13 项。若删错对象，也可能恰好剩下 12 项。

- [实验端](paired/select_pairs.py)根据运行清单选择记录，再[计算各对的差后求均值](paired/summarize.py)。
- [审稿端](paired/independent.py)从冻结表重建应保留的任务集合，与包内配对记录逐项比较，使用有理数分别求两列的均值再相减。它不导入实验端算法，也不读取提交的最终分数。
- 测试 `test_wrong_group_membership_needs_independent_check` 在保持行数和主键唯一的情况下换错一个对象。结构检查仍可完成，独立计算则拒绝该折。这是必须保留人工或领域复核的原因。

## 只看一对空表

```sh
python3 -B tools/relay.py forms examples/paired final workspace/blank-final-01
```

打开输出目录下的 `trace.csv` 和 `materials.csv` 查看双方约定。`payload/values.csv` 与 `review/recomputed.csv` 应只有相同的结果 ID，其余列均为空。接收方自行从原始记录计算，禁止照抄实验端数值。

## 测试

```sh
python3 -B -m unittest discover -s tests -v
```

测试只修改临时合成副本，覆盖错误分母、遗漏附件、错误设备、重试、变更试交、非有限值、缺失结果、回执过期、局部阻塞、错误放行和包内文件变化等情况。

## 期刊逐句精读

运行 `python3 -B examples/exemplars_demo.py workspace/reading-demo` 后查看 `reading.md`。源清单与标注分开保存。合成例 A 演示公式，B 演示表与脚注，C 演示曲线与图注。试着在一份临时副本中删除图或修改正文首引，再运行 [writing exemplars](../protocols/v1/exemplars.md) 检查。真实全文不能作为公开测试材料。

## 从三篇精读到双语逐句对照

```sh
python3 -B examples/alignment_demo.py workspace/alignment-demo
d=workspace/alignment-demo
python3 -B tools/relay.py writing align "$d/inventory.json" "$d/study.json" "$d/reading.txt" "$d/mapping.json" --translation "$d/zh.txt"
```

这个独立演练给合成例 A 补充了三句引言。打开 `workspace/alignment-demo/report/index.html`，搜索 `A-I3`。检查本稿为什么把机制说明放在第二句，再搜索“巡检”，沿研究问题读到结论。对照 `report/alignment.csv` 和 `mapping.draft.json`，可看到所有保留句、独立表述和借鉴位置。在临时副本中试删一条记录或替换译文，按 [writing align 手册](../protocols/v1/sentence-alignment.md)检查失配。演练不访问网络，不生成作者许可或正式交件。
