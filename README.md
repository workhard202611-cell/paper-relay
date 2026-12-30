# PaperRelay

PaperRelay 用同一份实验计划连接调研、计划、实验、审稿、写作五个角色。实验前约定每张图表需要哪些证据，交付后由审稿端从原始记录独立复算。

<picture>
  <source media="(max-width: 680px)" srcset="docs/assets/paper-relay-workflow-mobile.png">
  <img src="docs/assets/paper-relay-workflow.png" alt="PaperRelay 从选题到定稿的 15 步。调研和计划分别送审，作者批准后依次试交、复核、正式实验和验收。作者逐项选择写作建议，只落实获准的改动。文字退修回到第 10 步。复审与终检通过后由作者确认定稿。">
</picture>

[放大流程图](docs/assets/paper-relay-workflow.png) · [手机竖版](docs/assets/paper-relay-workflow-mobile.png) · [五个角色的分工与交付](docs/assets/paper-relay-architecture.png) · [逐步查看交付要求](protocols/v1/orchestrator.md#十五个任务怎么交)

下载仓库后，用浏览器打开 [docs/workflow.html](docs/workflow.html)。点选图中的小兔或作者标记，即可离线查阅本步接收的材料、应交文件及验收条件。点击“谁来执行”查看人工转交方式。

**单机 Orchestrator 决定当前任务和验收条件，Agent Runtime 启动指定角色、收回文件并送审。** 可以全程手工交件，也可以逐个角色绑定本地 Python 程序或 Codex CLI。实验端只执行核准计划中的指定程序。作者保留计划批准、逐项改稿许可和本地终稿确认权。项目不自动投稿。

[执行方选择与人工转交](protocols/v1/dispatch.md) · [论文表述与复审](protocols/v1/prose.md) · [运行器手册](protocols/v1/runtime.md) · [调度器手册](protocols/v1/orchestrator.md) · [交付协议总览](protocols/v1/README.md) · [实验端必交材料](protocols/v1/experiment.md) · [审稿端验收标准](protocols/v1/review.md) · [命令与模板](protocols/v1/operations.md)

## 在 Codex 对话里开题

用本机 Codex 打开项目根目录。把下面这段话发给主控，替换课题编号和方向即可。

> 请按 [AGENTS.md](AGENTS.md) 使用 PaperRelay。课题编号 study-001，研究方向为【填写方向】，目录 workspace/study-001/project。先核对项目状态，未建项时再创建。每一单都先让我选执行方。先告诉我本次调研的目标、材料范围和执行方选项，等我回答。

**每次派单前都询问科研负责人。** 默认选项为 Codex，也可选择外部产品或本地程序与人工处理。负责人选择外部产品后，主控生成转发文字和便携 ZIP，由负责人亲自传递并带回原件。该选择只用于当前任务。正常流程有 12 次角色选择和 3 次作者决定。每次返修都重新确认执行方。

**新论文默认英文，给作者的说明和内部审稿意见默认中文。** 仅在作者明确要求时用 `--manuscript-language zh` 或 `--manuscript-language both` 指定中文或中英双语。已有稿件默认保留原语种。[稿件语种和检查范围](protocols/v1/writing.md#稿件语种)

写作建议须避免预答假想审稿意见、重复免责和无依据的自我贬低。保留必要限制和负结果。改后净稿必须由 R4 独立复审并由 R5 核对同一版本。可用 `python3 -B tools/relay.py writing lint 文件路径` 只读筛查，默认按英文稿检查。

## 精读目标期刊，逐句改进论文

[精读同刊论文](protocols/v1/exemplars.md) · [全文写作提示词与复核标准](protocols/v1/sentence-alignment.md) · [双语合成范例](examples/alignment_demo.py)

目标期刊和稿型确定后，写作端精读 **至少三篇同刊同类全文**，选一篇主范文，保留真实句序。先分析每句话、公式和图表的作用与目的，再用本稿自己的证据逐句写作。从摘要到实质附录，每一项都能查到它和上下文的联系、借鉴或保留的理由，以及支撑它的本稿材料。审稿端独立复核实际净稿。

例如作者要求引言首句交代领域任务，次句说明技术机制。示例中主范文第三句才讲机制，写作端将这一作用提前，并记录为什么可以跳过原来的第二句。

```sh
python3 -B examples/exemplars_demo.py workspace/reading-demo
python3 -B tools/relay.py writing exemplars workspace/reading-demo/inventory.json workspace/reading-demo/study.json
python3 -B examples/alignment_demo.py workspace/alignment-demo
```

打开 `workspace/reading-demo/reading.md` 看精读示例。再打开 `workspace/alignment-demo/report/index.html`，搜索 `U0004`，展开范文查看第二句的取舍。`writing align` 还会生成逐句 CSV 和检查记录。真实笔记、稿件和 PDF 留在私有目录。已绑定运行器在升级角色或协议后按[运行器手册](protocols/v1/runtime.md)复核并新建配置。

## 最后一轮语言润色

写作 Agent 在每轮提案前用 [Humanizer](roles/writing-agent/references/humanizer/SKILL.md) 校读英文，用 [Humanizer-zh](roles/writing-agent/references/humanizer-zh/SKILL.md) 校读中文。双语稿逐段核对比较对象、数字、引用和结论强度。规则随写作角色及其外部任务包提供，无需另装插件或上传稿件。

**证据与结构核对 → 语言润色 → 作者逐项许可 → 按批准文字生成净稿 → 独立复审和终检。** 返修重新走这一轮。只有一段需要改时，写作人只处理该段。[查看论文适用规则与中英示例](roles/writing-agent/references/final-polish.md)。

```sh
python3 -B tools/relay.py writing humanizer
```

这条命令离线核验两份技能及许可，列出写作人应读的本地路径。具体改写由写作 Agent 完成。已有两版文字时可用 [`--compare`](roles/writing-agent/references/operations.md#对照润色前后) 只读检查敏感改动。

## 从文献推算实验量，训练前看完整结果表

在新课题中加 `--study-profile` 启用[整篇结果预览](protocols/v1/experiment-preview.md)。调研端逐篇列对手、指标、涨幅和原表图。计划端按研究问题取并集，逐项标出沿用、调整、新增或缺口。主控在对话里先报总量，再展示覆盖矩阵、预算和正文、附录的每张结果表，未测位置统一写“待测”。只做方案可停在这里。

| 方案 | 适用范围 |
|---|---|
| `empirical` | 通用实证研究，只启用文献对照、预算和表图预览 |
| `wind`、`power`、`atmos` | 风电、变压器与负荷、气象与空气质量，分别使用对应起点 |
| `forecast` | 其他时序预测，自定数据、窗口和指标 |

> 请按 PaperRelay 做风电预测的实验方案，使用 `--study-profile wind`。先核对已有进度。按同场景原作归纳实验，列出各项从哪篇论文、哪张表或图而来。把正文与附录所有结果表逐张展示，包括模块未定的消融表。展示后停下，暂不训练。

用下面的[离线演练](examples/README.md#时序预测与全篇结果预览)体验完整的计划交接。先看 `preview/result-preview.md`，再从 `preview/result-map.csv` 找每个指标的正式单元格。演练不训练、不审批。

```sh
python3 -B examples/forecast_demo.py workspace/forecast-01
```

[时序预测操作手册](protocols/v1/forecasting.md)包括 35 种基础方法、强模型两种复现口径、时间窗与预测对齐核查、验证集选底座、双参照涨幅、模块探索和消融。未启用方案的项目沿用原协议。已绑定的运行器在角色文件或协议更新后，需要按[绑定说明](protocols/v1/runtime.md)复核并新建配置。

## 首次运行

在仓库根目录用 Python 3.9 或更高版本执行。以下命令仅使用标准库、CPU 和仓库自带的合成数据。输出目录须为新目录。

```sh
python3 -B examples/runtime_demo.py workspace/runtime-01
python3 -B tools/relay.py runtime status workspace/runtime-01/project
```

先看 `workspace/runtime-01/overview.md` 的交接记录，再看 `outcome/inputs/submitted/clean.md` 的模拟净稿。该例实际启动本地程序，12 次自动交件，12 次角色选择和 3 次作者决定均由演练脚本模拟。运行器本身不能签署作者决定。另有[未达标和返修演练](examples/README.md)。

要看负责人怎样转交两次实验、R4 怎样发现原稿中的辩解并退回修改，可运行这一条离线演练。打开 `workspace/relay-demo/transfers/PILOT/outbox/SEND.md` 查看转交指令，再从 `workspace/relay-demo/overview.md` 对比两轮审稿。外部接收端在本机独立目录模拟，文件不会外发。

```sh
python3 -B examples/runtime_demo.py workspace/relay-demo --scenario revision --external-experiments
```

真实研究请先[创建私有项目并绑定角色](protocols/v1/runtime.md)。未绑定的角色继续手工交接。调用 Codex 和执行实验分别需要本次运行的明确授权。只绑定经过审查的本地程序，工作目录无法代替操作系统隔离。私有配置、原始材料与运行记录请放在 `workspace/` 下，勿公开提交。

## 角色与交接

| 角色 | 核心责任 | 交付给下一方的内容 |
|---|---|---|
| [Research Agent · 调研](roles/research-agent/README.md) | 从相近原作、项目材料与反例提出可验证的问题 | 选题比较、调研报告、筛选与证据表、待补项和可接收的简报 |
| [Planning Agent · 计划](roles/planning-agent/README.md) | 与审稿端反推实验设计，协调可执行程序和指定材料，经确认后发单 | 计划、运行与证据清单、执行要求和获准提供的附件 |
| [Experiment Agent · 实验](roles/experiment-agent/README.md) | 只接收指定任务、执行、自检和打包。先试交，独立复核通过后再跑余项 | 本阶段完整证据 ZIP 和包外回执 |
| [Paper Review Agent · 独立审稿](roles/paper-review-agent/README.md) | 预审计划，独立复算并判断每项证据能支持什么 | 试交回执、正式验收报告、写作交接单、独立审稿及终检决定 |
| [Writing Agent · 写作与润色](roles/writing-agent/README.md) | 依据放行范围起草或修订，逐项征求许可 | 建议清单、净稿、实际差异和逐问题回应 |

## 用 Orchestrator 从研究主题开始

在仓库根目录执行。Python 3.9 或更高版本即可。下面的合成案例只用 CPU，在新目录演练五个角色，模拟全部作者决定。

```sh
python3 -B examples/flow_demo.py workspace/flow-01
python3 -B tools/relay.py flow status workspace/flow-01/project
```

先打开 `workspace/flow-01/overview.md` 查看每次交接和当前证据。作者最终确认的模拟稿件在 `workspace/flow-01/outcome/inputs/submitted/clean.md`。另有[暂缓、补件、返修案例](examples/README.md)。

真实项目从空目录开始，主题可替换。建项后先由负责人对第一份调研任务选择执行方，登记选择后再导出。完整操作和各阶段交件格式见[调度器手册](protocols/v1/orchestrator.md)。

```sh
python3 -B tools/relay.py flow init workspace/study-01 --project study-01 \
  --topic "比较不同数据集上的模型泛化表现" --author author-01
python3 -B tools/relay.py flow task workspace/study-01
```

## 分开运行五个角色

在仓库根目录运行，使用 Python 3.9 或更高版本的标准库和一个新输出目录。无需联网、GPU、模型账号或真实论文。

```sh
python3 -B examples/review_demo.py workspace/review-01
```

打开 `workspace/review-01/audit/final/report/report.md` 看复核决定，再对照 `writing/request/proposals.md` 和 `writing/round-01/highlight.html`。本例只应用一处模拟授权的改动。所有身份、设备和决定均为演练数据，不代表真实作者或评审人。另有[未达标、漏件补交和复验案例](examples/README.md)。

真实项目从[审稿角色入口](roles/paper-review-agent/SKILL.md)查看预审和授权边界。`audit intake`、`audit compare`、`audit report` 依次核对包外回执、逐项数值和审稿人决定。每条主张单独标明可用范围。`audit handoff` 向独立写作人交付可用证据。`writing propose` 出建议，`writing revise` 按作者逐项决定生成副本，再由 `audit manuscript` 核对获准差异、R4 和 R5。见[写作与复审协议](protocols/v1/writing.md)和[审稿端操作手册](roles/paper-review-agent/references/operations.md)。

## 从调研开始

每个问题先分为开放性探索和封闭性模型对照。封闭性问题须调研至少两个不同的公认基准，逐一核实 SOTA 原作、赛道、指标与成绩。**每个基准上，新模型必须对至少 80% 的入选模型，分别严格赢下至少 80% 的核心指标。** 两次向上取整，平局不计胜，所有基准均须达标。[查看判定协议、示例和完整报告要求](protocols/v1/closed-questions.md)

请 Agent 按[角色指令](roles/research-agent/SKILL.md)查阅资料，逐个问题记录支持和相反证据。计划端核对[调研包](roles/research-agent/references/record.md)后接收可验证的问题，暂缓项保留在调研端。校验工具离线工作。使用 Codex 调研时，网页检索需另行允许。

这里有一份[七个开源项目的比较](roles/research-agent/references/open-source.md)及[真实查阅记录](examples/research/open-source.json)。可用下方命令查看交接判断。

```sh
python3 -B tools/relay.py research check examples/research/open-source.json
python3 -B tools/relay.py research compare examples/research/open-source.json workspace/shortlist-01.md
```

## 从选题到预审

在仓库根目录用 Python 3.9 或更高版本运行以下命令。只需标准库，无需网络、GPU 或真实论文。请用尚未存在的输出路径。

```sh
python3 -B examples/planning_demo.py workspace/selection-01
```

演练用公开项目调研提出问题，再用合成材料设计一次小规模比较。先看 `research/shortlist.md` 中三个方向各自的依据和风险，再看 `case/plan-review.md` 中哪些进入本轮、哪些暂缓。拟开展的一项共 6 次运行，其中 2 次用于试交。`case/worksheets/final/` 给出 32 项待核结果与对应的原始证据。演练停在预审，未签发执行授权。

真实项目请按[计划角色指令](roles/planning-agent/SKILL.md)核验原调研包与接收记录。用 `planning init` 建立设计表，填好后通过 `planning build` 生成计划和双方工作表。接收人用独立取得的计划摘要执行 `planning verify`，核对设计表、计划、预审说明和参考工作表是否一致。[字段、命令与示例](roles/planning-agent/references/design.md)

## 从任务包到结果包

[计划端备料与发单](roles/planning-agent/references/dispatch.md) → [实验端执行与打包](roles/experiment-agent/references/operations.md) → [审稿端独立核算](protocols/v1/review.md)

计划端把确定的实验要求、运行 ID、配置和获准使用的附加材料一起发给执行人。执行人不自行补写方案、替换样本、调整参数或批准自己的结果。接收任务包不会自动运行附件。仅 `experiment run` 会显式调用另行核准的已登记程序。

```sh
python3 -B examples/replay_demo.py workspace/replay-01
python3 -B examples/execution_demo.py workspace/execution-01 --scenario shortfall
```

第一例通过 CPU 依次核对 20 个指定的合成参数文件。试交 2 个，正式新增 18 个，保留预设的 1 处差异。第二例展示模型成绩未达到预设标准时的完整交付。每阶段收到 `order.zip`，交回 `delivery.zip` 和独立的 `sender.json`。详见[示例与目录说明](examples/README.md)及[七个开源项目的取舍](roles/experiment-agent/references/open-source.md)。

## 本地演练

如需查看从调研、试交到正式验收的完整流程，使用另一个合成项目。

```sh
python3 -B examples/demo.py --from-research workspace/roundtrip-01
python3 -B -m unittest discover -s tests
```

演练将两个问题交给计划端，另一个因缺少外站材料暂缓。试交与正式交付分别独立核对 5 个和 17 个结果值。可打开 `workspace/roundtrip-01/research/report.md` 和 `workspace/roundtrip-01/case/final-report.json` 查看上下游判断。所有身份、设备和审批记录均为模拟。[查看案例与预期结果](examples/README.md)

## 为自己的项目生成交接清单

可先运行 `python3 -B examples/closed_demo.py workspace/closed-01` 体验双基准交接。再用 `python3 -B examples/closed_demo.py workspace/closed-02 --scenario shortfall` 查看证据复核通过、模型未达标的情形。两例均使用合成数据。每个案例的 `case/comparison.md` 包含简短概述和全部对手明细。

将真实材料保存在私有工作区。可沿用生成器产出的 `plan/`，也可按[字段规范](protocols/v1/format.md)手工编制复杂设计，参照[合成计划](examples/paired/plan/)了解结构。用以下命令检查计划并生成双方空白表格。

```sh
python3 -B tools/relay.py plan workspace/case-r1
python3 -B tools/relay.py forms workspace/case-r1 pilot workspace/case-r1/pilot
```

审稿端核对 `trace.csv` 中每项结果的口径，实验端核对 `materials.csv` 的文件和字段。对含证据要求的计划，两端还应核对 `evidence-map.csv` 中原始材料的核验方式。草表不包含审批或实验结果。请按[完整流程](protocols/v1/operations.md)接收、试交、复验。

## 边界

- 结果与预期不符仍可通过证据验收。封闭性问题另行判定模型有效性，模型未达标或关键证据受阻时暂停相应主张。不得删除未胜出的对手、缩小分母或将达到项目门槛表述为刷新最佳纪录。
- CLI 可以验证文件及记录的一致性，无法证明身份、数据真实性或研究结论。正式放行需要独立复核人与作者的相应决定。
- 根目录的 `workspace/` 默认由 Git 忽略。未公开论文、运行日志、真实数据和作者材料只存放在私有位置，公开仓库前仍须检查文件内容。
