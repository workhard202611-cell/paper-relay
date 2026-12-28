# v1.0 字段规范

[协议总览](README.md) · [示例计划](../../examples/paired/plan/) · [操作说明](operations.md) · [参考实现](../../tools/contract/)

这是当前离线校验工具支持的交换格式。字段名和枚举为区分大小写的英文。除明确说明的情况，所列字段都必须存在。JSON 不接受未定义字段、重复键和浮点字面量。普通文本不能为空、仅含空白或待填占位符。文件内容、研究合理性与签认来源还须按[验收规范](review.md)人工复核。

## 通用约定

- 文本为 UTF-8，无 BOM。CSV 使用英文逗号和一行固定列名，按下列顺序书写，不在值两端填空格。项目样例采用 LF 换行。冻结后换行或空格改变也会改变摘要。
- ID 与路径分段采用 `[A-Za-z0-9][A-Za-z0-9_.-]{0,95}`，避免占位符。路径最长 240 字符，仅限相对路径和正斜线。禁止大小写冲突、末尾点号、设备保留名、链接、空文件和未登记项。
- 时间统一为 UTC，格式 `YYYY-MM-DDTHH:MM:SSZ`。数值结果、容差使用十进制字符串，允许科学计数法，禁止 NaN、无穷大和千分位。计数使用不带前导零的非负整数。摘要为 64 位小写十六进制 SHA-256。
- 所有版本字段 `protocol` 固定为字符串 `"1.0"`。`project` 是稳定项目 ID。不同计划修订使用新目录。`revision` 为正整数。除运行尝试序号外，问题、实验、运行、指标、目标和单元格 ID 在各自类别内唯一。改变含义时使用新 ID。
- 文件摘要按实际字节计算。目录摘要先构造 `相对路径 → {"bytes":整数,"sha256":摘要}` 映射，按键排序后以 UTF-8 JSON 紧凑序列化，再对结果计算 SHA-256。Python 规则为 `json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")`。目录摘要不含目录本身及时间戳。
- 校验器默认限制单个控制文件 64 MiB、ZIP 文件及解压总量各 100 GiB、成员数 100000。逐行读取证据 CSV，单字段受本机 Python CSV 读取上限约束。大数据应在预审中先验证容量或约定受控访问，不能跳过核验。

## 接收方可信目录

```text
CASE/
├── plan/                 冻结输入，打包时原样镜像
├── approval.json         计划确认记录，试交前必须
└── pilot-pass.json       接收端出具的试交通过回执，正式执行前必须
```

三者由接收人独立持有，不能从待验 ZIP 自行提取作为信任依据。计划摘要仅覆盖 `plan/`，审批和试交回执各自按文件原始字节绑定，避免循环引用。发送方口头承诺和文件哈希不能证明实际授权。

### 1. 调研交接

启用[整篇预览](experiment-preview.md)时，调研记录增加 `survey`，简报根对象增加 `study_profile`，设计表增加 `preview`，计划根对象增加 `preview_sha256`。审批根对象同时增加同一 `preview_sha256` 和非空 `preview_ref`。未启用时不加这些字段。时序方案的两个可选输入 `inputs/paperrelay-windows.csv` 与 `inputs/paperrelay-forecast.json` 按[时序手册](forecasting.md)登记。

[brief.json 样例](../../examples/paired/plan/brief.json)

| 位置 | 完整字段及要求 |
|---|---|
| 根对象 | `protocol, project, scope, constraints, sources, questions`。项目与计划一致，写清范围和资源约束 |
| `sources[]` | `id, locator, evidence, limitations`。注明来源与页段、数据或代码版本、实际发现和局限 |
| `questions[]` | `id, question, counterexample, sources, question_type, type_reason, rule, benchmarks`。`sources` 为至少一项的来源 ID 数组。开放性 `open` 的 `rule` 为 `null`、`benchmarks` 为空数组。封闭性 `closed` 携带[固定规则与全体对照](closed-questions.md)，简报中的基准条目省去 `sota_searches` 和 `exclusions`，两项留在调研包中 |

新调研记录必须明确分类，简报的 `rule` 由工具产生。封闭性问题固定为 `{"metric_win_percent":80,"model_win_percent":80,"all_benchmarks":true,"comparison":"strict"}`。未扩展的历史简报仍可核实原有实验交付，问题标为 `unclassified`，不产生封闭性模型有效性结论。不得用旧格式规避新课题分类或混用两套问题字段。

使用[调研工具](../../roles/research-agent/references/record.md)时，接收人经 `research verify` 确认并导入简报，单独保留 `CASE/research-receipt.json`。在计划内原样使用返回的 `intake_ref`，保留前缀 `research-v1/` 及简报摘要、交接清单摘要和接收记录 ID。计划检查将核实简报字节，并在本地有回执时比对接收记录与可交问题。后续实验端和审稿端无需接收私有调研记录。旧式人工接收记录 ID 不使用上述前缀。

回执包含 `project, intake_ref, ready, held, local_sources`。后者为简报引用的本地来源相对路径到 SHA-256 的映射。计划端如果在 `inputs/` 下沿用其中的同一路径，须保持字节一致。改名、派生和转换后的输入由接收者另核对来源与转换方法。

### 2. 计划交接

[plan.json 样例](../../examples/paired/plan/plan.json) · [运行清单](../../examples/paired/plan/runs.csv) · [结果值清单](../../examples/paired/plan/cells.csv)

[计划生成器](../../roles/planning-agent/references/design.md)读取已接收的简报与原调研包，根据独立的 `design.json` 草案填写设计，再导出以下格式。`design.json`、`plan-review.md` 和 `worksheets/` 保存在冻结的 `plan/` 以外。原始设计、预审与确认记录由各方另行保存。

| 位置 | 完整字段及要求 |
|---|---|
| 根对象 | `protocol, project, revision, supersedes, changes, intake_ref, inputs, deferred, experiments, targets, metrics`。首次 `supersedes` 为 JSON 的 `null`，以后填上版计划摘要。`intake_ref` 指向调研接收记录 |
| `design_sha256` | 生成器在根对象写入填写后的设计文件字节摘要，约束逐题理由和其他设计选择。手工或旧版计划可省略。`planning verify` 复验需同一份设计文件，文件本身由获准访问的相关方独立保存 |
| `inputs[]` | `path, purpose`。必须列出 `inputs/` 下所有文件，逐个纳入摘要，包括配置与实际依赖的附件 |
| `closed_evaluations[]` | 有已安排的封闭性问题时必须逐项登记 `question_id, candidate, cells`。`cells` 按基准 ID、核心指标 ID 两层映射到正式汇总单元格。见[完整范例](closed-questions.md)。无此类问题时可省略 |
| `deferred[]` | `question_id, reason`。未安排的问题逐项列出，可为空数组。每个问题只能在暂缓或已安排中出现 |
| `experiments[]` | `id, questions, kind, design, data_policy, selection, pairing, analysis, acceptance, device, files`。问题数组引用调研 ID。说明比较与基线、数据划分、选择预算、对照配对、统计方法、异常和验收边界。`kind` 取 `analysis/train/inference/replay` 之一 |
| `device` | 记录模式为 `{"policy":"record"}`。严格模式为 `{"policy":"exact","host_id":"…","device_id":"…","env_sha256":"…"}`。后者须登记 telemetry 设备实测材料，绑定设备及环境锁摘要 |
| `files[]` | `path, kind, description, columns, key`。相对于 `payload/evidence/<实验ID>/`。路径中可有一个 `{run_id}`，按成功运行展开。类别见[材料表](experiment.md)。可额外登记 `table, figure, statistics, access, extra` |
| `experiments[].evidence_checks[]` | 生成器必填，旧计划可省略。每条含 `item, paths, verify`，对应一项证据要求、本实验非空不重复的 `files[].path` 模板及独立核对方法。所有 `raw` 文件须在映射中出现。生成器同时检查调研的 `minimum_evidence` 原文在本实验核对表中保留 |
| `experiments[].partition_check` | 可选，含 `path, selection_split`。前者是已登记的 `inputs/` 划分文件。后者为专用选参集名称，无选参集时用 `null`。有选参集时须与评测划分名称不同，禁用 `test` 和 `testing` |
| `targets[]` | `id, question_id, location, claim, requires`。`requires` 为非空实验 ID 数组，每项实验必须关联同一问题。所有实验和问题的配对都要有去向 |
| `metrics[]` | `id, definition, unit, direction, aggregation, na_codes, atol, rtol`。`direction` 取 `higher/lower/report`。缺失原因编码数组可为空，空表示禁止缺失。绝对容差非负，相对容差在 0 到 1 之间且不含 1 |

证据 CSV 的 `columns` 为完整表头数组，`key` 为非空主键列数组。必须按主键元组的字符串字典序严格递增写入。例如 `R02` 排在 `R10` 前。不得有空主键、重复主键或表头以外的字段。若有 `run_id` 列，它必须在主键中，且实际覆盖集合必须恰好对应成功运行。非 CSV 的两个数组均填 `[]`。`raw`、`predictions`、`checkpoint` 必须有运行级关联，使用 `{run_id}` 路径或带 `run_id` 的 CSV 主键。索引表必须链接到可核对的实际内容。

固定划分文件的表头为 `dataset,split,sample_id,group_id`。按数据集检查样本 ID 唯一、同一组不能跨划分、实验评测集和指定选参集均存在。同一数据集内组键应全部填写或全部留空。此文件记录计划划分，实际执行时仍需交付和核对真实划分。工具不能推断不同 ID 是否对应同一真实对象。

当一个实验同时声明 `partition_check` 和 `kind=split` 证据时，实际划分文件必须使用相同四列表头，主键为 `dataset,sample_id`，按字符串顺序递增。共享文件覆盖本阶段成功运行涉及的数据集，逐运行文件只覆盖对应数据集。每个涉及的数据集须提交整套冻结划分，包含验证等相关成员。`pack` 和 `check` 会核对成员、分组和划分归属，防止行数相同但样本被替换。没有声明实际划分文件的分析实验只检查计划输入。

```csv
experiment_id,run_id,method,dataset,split,seed,config,pilot
```

`runs.csv` 每行是一个计划运行。`config` 指向已登记的输入文件。`pilot` 为 `1` 或 `0`，正式清单包含所有试交运行。每个实验至少有一个试交运行。无随机步骤时种子用 `none`。实验、方法、数据、划分、种子和配置的组合不能重复。失败重试另记尝试序号。

```csv
stage,experiment_id,cell_id,target_id,metric_id,run_id,source_runs,expected_n
```

`cells.csv` 每行定义一个待复算数值。`expected_n` 是该值的实际统计分母，未必等于运行数。仅当分母要从观测推得时才允许填 `*`，须预先明确算法，复核时独立比较实际分母。

- 逐次值填写 `run_id`，`target_id` 和 `source_runs` 留空。同一运行和指标仅一行。试交运行的逐次值用 `both`，其余用 `final`。
- 汇总值填写 `target_id`，`run_id` 留空。`source_runs` 填实际依赖的运行 ID，以 `|` 分隔，或用 `*` 引用当前阶段本实验所有运行。`pilot` 与 `final` 分设不同单元格 ID，防止将试交汇总当作正式汇总。
- 试交与正式阶段的逐运行指标种类、各实验各目标的汇总指标种类必须一致。每个实验与目标的依赖关系在两个阶段都要有对应单元格，每个运行都要关联逐次值和至少一项汇总。跨实验主张分别登记各实验的证据，再由审稿端共同判断。未完成实验不允许用成功子集顶替预定汇总。

### 任务包扩展

在 `plan/inputs/paperrelay-execution.json` 声明执行需求时，该文件也必须列入 `plan.json` 的 `inputs`。原协议下未用此保留文件名的计划仍可按原流程核验。

| 字段 | 要求 |
|---|---|
| `protocol, instructions` | `"1.0"` 和具体执行要求。文本不会直接用作命令 |
| `adapter, max_attempts` | 附件根目录内登记的 Python 入口相对路径，人工方式为 `null`。每个运行的尝试上限为正整数，含第一次，默认 1 |
| `attachments[]` | 每项为 `path, purpose, bytes, sha256`。执行专用附件不自动复制到结果 ZIP |
| `replay[]` | 每个回放实验恰好一项 `experiment_id, path, assignments`。内嵌映射各行含 `run_id, source_run_id, config, weights, predictions`，与随单 CSV 逐项核对 |

任务包根目录的 `order.json` 记录协议、项目、阶段、执行人、计划与审批摘要、适用的试交回执摘要、本阶段总量、新增量、结果和附件数量、回放映射数、可选程序摘要及逐文件清单。`order_sha256` 从独立渠道提供，核验后才接收。完整目录及程序调用契约见[发单手册](../../roles/planning-agent/references/dispatch.md)。

### 3. 审批与交付元数据

| 文件 | 完整字段及要求 |
|---|---|
| `approval.json` | `protocol, plan_sha256, reviewer, review_ref, reviewed_at, author, author_ref, approved_at, decision`。仅接受 `APPROVED`。两项引用必须能定位真实的预审与作者决定原件。预审时间不晚于确认时间 |
| `payload/delivery.json` | `protocol, stage, delivery_id, executor, input_ref, created_at, plan_sha256, approval_sha256, pilot_pass_sha256, replaces, changes`。阶段为 `pilot` 或 `final`。首交 `replaces` 为 `null`，补交填前包摘要。`input_ref` 为实验接收记录。试交时 `pilot_pass_sha256` 为 `null`，正式包填对应回执摘要 |
| `manifest.json` | 从 ZIP 根开始的相对路径映射，每个记录仅有 `bytes, sha256`。覆盖除自身之外的所有文件。仅接受普通文件、不加密、存储或 Deflate 压缩，不含显式目录项 |

### 4. 实验结果

```csv
run_id,attempt,method,dataset,split,seed,config_sha256,status,started_at,ended_at,host_id,device_id,env_sha256,reason
```

`payload/attempts.csv` 按实际尝试填写。每个运行从 1 连续编号，只有 `FAILED` 后可重试。必须提供对应的 `logs/<run_id>/<attempt>.log`。实际方法、数据、划分、种子、配置摘要须与计划一致。

| `status` | 字段约定 |
|---|---|
| `SUCCEEDED` | 须有实测设备标识和 `environment.lock` 摘要，`reason` 为空，运行终止 |
| `FAILED` | 同上，但填写原因。若为末次尝试，对应实验不得通过 |
| `BLOCKED` | 未执行，写检查时间和外部阻塞原因，设备与环境三列留空。设备探测事实另存日志 |
| `SKIPPED` | 已列入计划却未执行，写原因和登记时间，设备与环境三列留空。不得以跳过规避验收 |

```csv
cell_id,n,value,na_reason
```

`payload/values.csv` 和独立的 `recomputed.csv` 同格式，按 ID 连接。数值必须有限、分母大于零、`na_reason` 为空。不可定义时 `value` 填 `NA`，另填已批准的原因编码。阻塞、失败和跳过不填虚拟成绩。交付表须保留每个成功运行的全部逐次值，并且仅在对应实验的全部运行成功时交付该实验汇总。复算表缺少的值不能列为已验证。

### 5. 审稿端独立记录

`review/` 内必须有 `method/` 下的独立代码或可重做的计算步骤、`audit.md`、`recomputed.csv`、`decision.json`。复核目录摘要覆盖上述全部文件。回执写到目录外。不得把实验端自检复制为独立审稿意见。

| 位置 | 完整字段及要求 |
|---|---|
| `decision.json` | `protocol, stage, reviewer, archive_sha256, reviewed_at, assessments, targets`。审核时间不早于本次交付时间，审稿人符合预审指定身份且不同于执行人 |
| `assessments[]` | `experiment_id, status, checks, issues`。覆盖每个实验一次。`status` 取 `PASS/FAIL/BLOCKED`，整体判定由工具按规则推得 |
| `checks` | `inputs, execution, raw_data, scoring, statistics, reproduction, scope`，每项写证据位置和核查结论 |
| `issues[]` | `id, owner, location, expected, observed, remedy, retest`。通过时必须为空，其他情况至少一条，责任人和处置见[退回规范](review.md#退回和复验) |
| `targets[]` | `target_id, use, scope`。试交为空数组，正式阶段逐一覆盖。`use` 取 `AVAILABLE` 或 `HOLD`。说明允许或暂缓的表述范围 |

工具输出的 `pilot-pass.json` 和正式复核报告均包含计划、确认、交付、试交证据及复核目录的摘要、各实验状态、目标范围、未决项和差异。`pilot-pass.json` 由审稿端保管。正式包重新核对试交运行的尝试与日志、逐次值、按运行关联的证据以及执行、复算和恢复代码。共享非逐次文件仍需按语义比对。
