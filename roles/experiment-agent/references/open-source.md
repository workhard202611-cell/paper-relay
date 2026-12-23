# 实验执行与交付工具调研

查阅日期为 2026-12-22。针对已确定方案、随单输入、逐次运行、恢复、留痕和独立验收，定向核对七个开源项目的一手文档及两个工作流规范。比较对象的职责不同，本次不做性能排名。没有安装这些平台、运行其模型或测试跨平台互操作性。

## 七个项目能借鉴什么

| 项目与核对位置 | 原始资料能确认的机制 | PaperRelay 的取舍 |
|---|---|---|
| [ClearML Agent](https://github.com/clearml/clearml-agent/blob/master/README.md#L113-L130) · 任务入队和领取 | 已入队的作业由监听队列的 Agent 领取，准备环境并执行 | 把任务定义与执行人分开。首版直接传递完整任务包，不引入常驻服务和自动安装 |
| [Snakemake](https://snakemake.readthedocs.io/en/stable/executing/cli.html) · 命令行 dry-run | 可以在实际计算前检查工作流定义及预估计算规模 | 接收后先查看新增运行清单和应交结果数。文件检查不能证明模型一定跑得通 |
| [Nextflow](https://docs.seqera.io/nextflow/cache-and-resume) · Task hash、Work directory | 恢复依赖任务标识、有效退出状态和仍在的输出 | 记录订单、设备环境、每次尝试和产物摘要。遇到记录冲突、状态未知或原始证据损坏时停止，避免重复计数 |
| [MLflow Tracking](https://mlflow.org/docs/latest/ml/tracking/) · Runs | 一次运行可以同时关联参数、指标、时间和文件产物 | 固定运行 ID 与各次尝试，用原始文件、配置、设备、日志和未舍入值支持复核。首版采用本地文件 |
| [AiiDA CalcJob](https://aiida.readthedocs.io/projects/aiida-core/en/stable/topics/calculations/usage.html) · Define | 计算任务可预先定义输入和输出 | 先确定要用的资料与要交的字段，再选择获准的项目入口。缺列由上游补足采集能力 |
| [OpenAI MLE-bench](https://github.com/openai/mle-bench/blob/main/README.md#L176-L189) · 结果提交和评分 | 有规定格式的 CSV 提交件及单独的评分命令 | 实验端只准备提交件。审稿端持有自己的核算程序和决定。样本、分母、失败和不利结果保留在交付链中 |
| [The AI Scientist-v2](https://github.com/SakanaAI/AI-Scientist-v2/blob/main/README.md#L18-L23) · 自动研究流程 | 项目覆盖假设生成、实验、分析和写作 | 用来识别角色重叠。实验端不自主选题、拓展实验、筛选最佳结果或撰稿 |

另核对两个规范。[CWL CommandLineTool](https://www.commonwl.org/v1.2/CommandLineTool.html) 通过声明描述命令行程序的输入输出。PaperRelay 采用固定调用参数和一个已核准的项目入口，执行单正文不会被拼成命令。[Workflow Run RO-Crate](https://www.researchobject.org/workflow-run-crate/profiles/workflow_run_crate/) 区分工作流设计与实际执行的来源记录。PaperRelay 分别保存计划材料、实际尝试和交付证据。这些选择没有实现上述交换格式的完整兼容。

## 从以往交付问题推到具体检查

| 以前容易卡住的地方 | 计划端在发单前做什么 | 实验端如何处理 |
|---|---|---|
| 退回说明引用了缺失附件 | 将获准的报告、指定核对表和原始参照逐件登记，打包前核实大小和摘要 | 缺件报具体路径，保留问题编号，禁止根据文字猜测应选的样本 |
| 约定回放 20 个运行，只有数量没有 ID | 提供实际 ID 映射、配置、权重及原预测，固定来源 ID 和文件摘要 | 只按指定 ID 执行。对应关系不符就退回，不能换成另外 20 个 |
| 需要同一物理设备 | 预先描述设备策略、标识和环境锁 | 探测与实跑分别核对。原机不可用时保留受阻记录，不改用同型号设备 |
| 运行中断或有方法少跑几个种子 | 预定运行矩阵和尝试上限 | 保留每次记录，仅恢复未完成的获准任务，不补造空缺或缩小分母 |
| 有平均值却缺原始证据 | 给出完整结果单元、原始列和主键、复算办法 | 按正式布局试交，审稿回执通过后才执行余项 |
| 执行需要的资料比回传资料多 | 区分随单资料和审稿所需输入，事先审核传播范围 | 不回传整个任务包或私有工作目录，逐件按获准清单交付 |

## 查阅边界

GitHub README 的跳转链接跟随上游分支。查阅时 ClearML Agent、MLE-bench、AI Scientist-v2 对应的 Git 文件对象标识依次为 `3563218971c0a9579d2a032a299cf568b43cbd22`、`b00b53510a7d38a21d6dcc14f53fc87111709742`、`3bb62d43ab4632b3bbffc2642f12beafe869d3a4`。它们是文件对象标识，不能当作仓库提交号。其他链接为上游文档页，内容可能随版本变化。仅参考公开设计，未引入外部源码、运行依赖、账号或在线服务。
