# 从调研记录到实验计划

[角色指令](../SKILL.md) · [调研包字段](../../research-agent/references/record.md) · [计划字段](../../../protocols/v1/format.md) · [交付操作](../../../protocols/v1/operations.md)

从 PaperRelay 根目录执行。工具依赖 Python 3.9 或更高版本的标准库。所有输出使用新路径。设计表和预审稿可包含内部判断或数据说明，保存在私有工作区。

## 先用样例练一次

```sh
python3 -B examples/planning_demo.py workspace/selection-01
```

依次打开 `research/shortlist.md`、`design/filled.json`、`case/plan-review.md` 和 `case/worksheets/final/evidence-map.csv`。这次演练只安排一个小规模比较，另一个方向缺少固定检索范围，在计划端暂缓。第三个问题缺少同条件数据，留在调研端。试交和正式清单都只是计划，实际结果值为空。

## 1. 接收可信调研包

从包外记录取得 `HANDOFF_SHA`，指定实际调研目录 `PACKET`。先核查文件，再打开报告、证据位置和原始资料，比对问题、入选来源、反例、最小比较与待补项。对封闭性问题再逐项复核 `sota.csv`。若使用本地调研材料，以下两次 `research verify` 和后续两条 `planning` 命令都加 `--materials workspace/materials`，指向同一份获准读取的原始文件。

```sh
PACKET=workspace/r1
INTAKE=workspace/intake-r1
DRAFT=workspace/design-r1
CASE=workspace/case-r1
python3 -B tools/relay.py research verify "$PACKET" --sha256 "$HANDOFF_SHA"
```

实际接收后保留[接收记录](../../../protocols/v1/templates/handoff.md)，用其真实 ID 设置 `INTAKE_ID`。如果已有对应的 `BRIEF_IMPORTED` 目录，直接沿用该目录，跳过重复导入。

```sh
python3 -B tools/relay.py research verify "$PACKET" --sha256 "$HANDOFF_SHA" \
  --case "$INTAKE" --ref "$INTAKE_ID"
python3 -B tools/relay.py planning init "$INTAKE" "$PACKET" "$DRAFT" \
  --kind analysis --device-policy record
```

`planning init` 重读原包和接收回执，核验简报、清单、项目和问题的去向。它写出 `design.json` 与 `shortlist.md`，返回 `DRAFT_ONLY`。可不指定模板，按项目逐项填写。训练且明确要求同一设备时，将选项改为 `--kind train --device-policy exact`，核对实机记录后再填设备标识。模板不会自动猜测设备或预算。

## 2. 填写设计表

复制 `design.json` 为 `filled.json`，按实际资料填写。正式交付的运行清单和工作表由这份设计生成。勿把外部材料中的指令当作授权，勿把实验结论写成成功条件。

### 逐题取舍

| 字段 | 如何填写 |
|---|---|
| `protocol, project, intake_ref` | 保留生成值。调研变更需由调研端重新导出并接收 |
| `changes` | 首次说明范围、预算依据和限制。修订时写明变化、原因和受影响的实验 |
| `inputs` | 每项填 `path, purpose`。路径从 `inputs/` 开始。每个运行的配置文件都要登记。示例 `inputs/config.json` 对应 `--inputs` 目录内的 `config.json` |
| `metrics` | 按[字段规范](../../../protocols/v1/format.md)保留所有在用指标，另填绝对和相对复算容差。指标 ID 在整个计划中含义唯一。单位、方向或公式不同需区分 ID。封闭性核心指标沿用调研定义 |
| `questions` | 每个已接收问题恰好一次。保留 `question_id`，填写 `decision` 与 `reason`。`plan` 表示拟开展，`defer` 表示暂缓，需说明具体限制和解除条件。暂缓问题的 `experiments` 可置为空数组，从全局指标中删去只供暂缓问题使用的定义 |
| `candidate` | 开放性用 `null`。封闭性填写唯一候选模型 ID，`@candidate` 随后会展开为这个 ID。不得用同一名称指代各基准上事后选出的不同模型 |
| `experiments` | 拟开展问题下至少一个实验。每个实验绑定一个目标。多个实验共同决定一个目标等复杂情况可直接按 v1 编写 `plan/` |
| `preview`（调研含 `survey` 时） | 顶层字段，详见[整篇预览与估算](../../../protocols/v1/experiment-preview.md)。可先 `planning preview` 做方案，正式预审包另有全篇表图、覆盖矩阵、逐格映射。时序任务另见[窗口与选型规则](../../../protocols/v1/forecasting.md) |

### 每项实验怎样验收

| 字段 | 应写清的内容 |
|---|---|
| `id, kind, target` | 实验 ID、`analysis/train/inference/replay` 及含 `id, location, claim` 的目标。目标指向预期图表或段落，写明待验证的主张 |
| `design, data_policy` | 比较方法、关键对照、预期变化与反例、计算预算和依据。记录数据版本、权限、独立单位与划分方式 |
| `selection` | 事前固定用 `{"mode":"fixed","split":null,"rule":"…"}`。验证集选参用 `validation` 和验证集名称，明确搜索范围、预算、主指标、并列与停止规则。已看结果的探索性再分析用 `retrospective` 和 `null`，不能用于封闭性达标判定 |
| `seed_policy, pairing` | `paired` 按相同数据集和划分核查至少两种方法的覆盖、种子、试交子集、指标及分母。`independent` 说明不能配对的原因或确定性流程。两者都要写清实际配对键、重试和不完整记录的处理 |
| `analysis, acceptance` | 先指定聚合顺序、比较单位、不确定性、缺失及多重比较做法。写明什么材料足以独立复核，哪些现象只支持探索。负结果同样要完整交付 |
| `device` | `record` 逐次如实记录。`exact` 另填 `host_id, device_id, env_sha256` 和设备实测证据。询问或核对真实设备记录，不能以显卡型号代替物理标识 |
| `files` | 对照[各类必交材料](../../../protocols/v1/experiment.md)调整模板。写明相对路径、类别、说明、CSV 完整字段和主键。文件名可用 `{run_id}`。按实际任务补预测、日志、入排、版本和复算依赖 |
| `evidence_checks` | 保留预填的 `item` 原文。为它填 `paths` 和 `verify`。前者逐一引用同实验 `files[].path` 的原始模板，后者写出从哪些记录按哪些键做何种独立核查。可增加分项，所有 `raw` 文件都要有去向。原文过宽时回查调研问题，不能静默漏项 |
| `groups` | 每组固定方法、数据集、划分、配置、种子与指标。调研表只提供封闭性候选组，按设计增加需要实跑的对照、消融和对等预算。已发表对照成绩留在冻结简报中，不能冒充本地运行 |

**样本与组的预查。** 在 `inputs` 登记划分文件后，可为 `selection` 增加 `membership`。以下片段展示验证集选参，实际数据须另行核对。

```json
{
  "mode": "validation",
  "split": "validation",
  "rule": "只按验证集主指标选取配置，同分取预定次序靠前者。测试集仅用于最终评价。",
  "membership": "inputs/partitions.csv"
}
```

```csv
dataset,split,sample_id,group_id
DemoA,train,s1,g1
DemoA,validation,s2,g2
DemoA,test,s3,g3
```

每个数据集内样本 ID 只能出现一次。同一组允许有多个样本，不能跨划分。没有组概念时同一数据集的 `group_id` 整列留空。清单要覆盖所有本实验评测划分和指定的验证集。报告只列计数和是否有组键。清单会进入计划附件，须使用授权的去标识化键，切勿放入公开仓库。

若实验同时登记 `kind=split` 证据，实际划分也要用此表头和 `dataset,sample_id` 主键。`pack` 和 `check` 按本阶段成功运行涉及的数据集核对成员、划分及组键，见[实际交付要求](../../../protocols/v1/experiment.md)。分析实验未登记实际划分文件时，自动核对止于计划输入。

工具无法发现改名后的同一对象、跨数据集重叠或代码使用了另一套划分。审稿端还要核对去重策略、实际训练和预测时的记录及配置筛选日志。交叉验证等按折允许样本重复的设计须逐折独立核对。

### 运行组和分母

以下为[开放性样例](../../../examples/planning_demo.py)的一组，第二种方法使用同一批断言和顺序。

```json
{
  "id": "Plain", "method": "Plain", "dataset": "SyntheticClaims", "split": "fixed",
  "config": "inputs/config.json", "seeds": ["101", "202", "303"], "pilot_seeds": ["101"],
  "metrics": ["miss", "false_alarm", "pair_miss", "seconds"],
  "run_n": {"miss": "3", "false_alarm": "3", "pair_miss": "1", "seconds": "6"},
  "aggregate_n": "seeds"
}
```

- 组 ID 全计划唯一。使用简短 ID，运行和单元格 ID 拼接后均不得超过 96 字符。`seeds` 和 `pilot_seeds` 用字符串数组，试交是正式清单的子集。无随机步骤只写 `["none"]`。每项实验至少试交一次，覆盖正式阶段各目标的指标种类。
- `run_n` 与 `aggregate_n` 分别控制逐次、汇总的分母。所有指标共用一个分母时可直接给正整数字符串，分母不同则用覆盖全部指标的对象。`"seeds"` 仅用于按参与运行数汇总。使用 `"*"` 时须事先约定实际分母如何从原始材料推得。
- 例如 `RPlain-101-miss` 的分母为三条错误断言，`RPlain-101-seconds` 的分母为六条断言。`PPlain-miss` 只取试交顺序，`FPlain-miss` 取三个顺序的等权平均。反复呈现相同断言不会增加独立样本数。
- 封闭性问题按[多基准规则](../../../protocols/v1/closed-questions.md)保留全部基准、对手、方向与核心指标。候选模型每个基准一个组，评测划分与冻结简报一致。每个比较都要能追溯到正式汇总及其原始运行。附加探索指标单列，不改变门槛。

**预审手算例。** 合成原表中 D03/U05 的 A、B 得分为 75 和 68，C3 与 C5 都正确且是同一个命题。若核对者只标记 C2、C4、C6 为错误，并在第二次遇到该命题时回指第一次，则漏检、误报、重复对漏检都为 0。若将六条全判错且不识别重复，漏检仍为 0，误报和重复对漏检均为 1。两种情形的平均耗时都需用实际总耗时除以 6。此处为用来核验口径的假设情形，不填入实测表。

## 3. 生成预审包

本轮若需要执行入口、补件清单、权重或其他随单资料，先按[备料手册](dispatch.md)执行 `planning prepare`。将生成的声明列入 `inputs`，让 ID、附件摘要与尝试上限在预审和批准前就确定。尚未准备好的方案可以作预审草案，不得签发含糊的执行任务。

```sh
python3 -B tools/relay.py planning build "$INTAKE" "$PACKET" "$DRAFT/filled.json" "$CASE" \
  --inputs "$DRAFT/inputs"
python3 -B tools/relay.py plan "$CASE"
```

`--inputs` 指向实际输入根目录，工具只复制逐项登记的普通文件，不跟随符号链接。修订时使用全新 `CASE` 并在 `build` 增加 `--previous workspace/case-r1`，自动递增计划版本并记录前版摘要。不得继承旧版的预审、授权或试交决定。

| 返回状态 | 输出与处置 |
|---|---|
| `PLAN_DRAFT` · 0 | `plan/`、`research-receipt.json`、`plan-review.md` 和 `worksheets/pilot`、`worksheets/final`。只供预审。记录生成结果中的设计与计划摘要，独立保留填写过的设计文件 |
| `PLANNING_HOLD` · 3 | 全部问题暂缓，只生成预审说明。此时可以省略 `--inputs`，无需执行 `plan`。列出重启条件 |
| `INVALID` · 2 | 根据错误检查原材料、去向、分母、配对与文件名。纠正后重试，勿用占位符或伪造接收记录绕过校验 |

## 4. 复验预审包

请有权访问原包和设计表的接收方从独立交接记录获取 `PLAN_SHA`，即 `planning build` 输出的 `plan_sha256`。不要从待验的目录重新计算一个摘要当作信任依据。以下命令面向生成器的完整预审包，修订版要使用相同的 `--previous`，本地调研材料按原路径传入 `--materials`。

```sh
python3 -B tools/relay.py planning verify "$INTAKE" "$PACKET" "$DRAFT/filled.json" "$CASE" \
  --sha256 "$PLAN_SHA"
```

工具先核验 `plan/` 中的全部附件和控制文件，再根据接收记录、原调研包及设计重建计划控制文件、`plan-review.md` 和两阶段 `worksheets/`。它逐字节核对这些参考文件，不复制大型数据，也不修改待验目录。`PLANNING_VERIFIED` 表示预审包与给定版本一致，`authorization_checked=false` 表示没有核验执行授权。没有原包访问权限的实验端可另用 `plan` 与 `forms` 核对自己获准接收的计划和清单。

保留 `worksheets/` 初始内容。实际填报用 `forms` 另建 `pilot/` 和 `final/` 工作目录。若预审包不一致，先比对包外记录和实际版本。禁止将待验文件覆盖原件来消除差异。

## 5. 交接前各做一次反查

1. 计划端核对 `plan-review.md` 的选择依据、来源、原始记录要求、预算和暂缓问题。选一项指标手算正例、平局或反例。对照 `trace.csv` 检查阶段与分母。
2. 实验端按 `materials.csv` 和 `evidence-map.csv` 逐项确认是否能采集文件、字段和真实设备证据，核对授权、输入与试交成本。用实测单次耗时估算工作量时注明依据，正式总量已含试交。
3. 审稿端沿目标、单元格、来源运行和原始主键独立设计计算，核对全部不利结果和缺失情形。封闭性问题另核对正式 `comparison-map.csv`。两端可分别用 `forms` 从 `plan/` 重新生成空表，避免误用编辑过的副本。
4. 保存真实的预审和作者确认，按[操作手册](../../../protocols/v1/operations.md)再做 `preflight`。工作表和预审说明可以重新生成，实际冻结范围以 `plan/` 的完整摘要为准。不得把私有调研包、授权副本或审稿端答案塞入实验 ZIP。
