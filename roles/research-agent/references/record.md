# 调研记录与交接命令

[调研操作](../SKILL.md) · [本地合成记录](../../../examples/research/record.json) · [公开项目调研记录](../../../examples/research/open-source.json) · [v1.0 字段规范](../../../protocols/v1/format.md)

从 PaperRelay 根目录执行。需要 Python 3.9 以上版本，含 3.9。以下工具离线运行，不会主动检索、下载原文、调用模型或验证网站。调研者负责如实记录阅读过程。真实项目只写入私有工作区。给接收者的记录要提前脱敏，导出时保留原始记录字节。

## 快速试用

完整模拟调研到审稿的过程可用一条命令。

```sh
python3 -B examples/demo.py --from-research workspace/roundtrip-01
```

输出目录须不存在。`research/` 是调研包，`sender.json` 是模拟包外摘要，`case/` 是接收后的演练。Q1 和 Q2 可进入计划，Q3 缺外部数据而暂缓。程序校对导入简报与原案例完全相同后，才会继续模拟试交和正式复核。模拟身份、签认与结果仅供演示。

只检查已有样例时，无须创建目录。

```sh
python3 -B tools/relay.py research check examples/research/record.json --materials examples/paired/plan
python3 -B tools/relay.py research check examples/research/open-source.json
python3 -B tools/relay.py research check examples/closed/record.json --materials examples/closed/materials
```

## 正式调研

### 1. 选择入口并建立草案

下列命令按实际情况选择一条，替换项目和路径。`study-01` 为稳定项目 ID。正式用例由调研者填写，草案带空字段，不能自动通过。

```sh
python3 -B tools/relay.py research init workspace/r1.json --project study-01 --mode topic --type open --assess
python3 -B tools/relay.py research init workspace/model-r1.json --project study-02 --mode topic --type closed
python3 -B tools/relay.py research init workspace/local-r1.json --project study-01 --mode project --type open
python3 -B tools/relay.py research init workspace/r2.json --project study-01 --mode update --previous workspace/r1/record.json
```

更新前先核对旧包和包外摘要。`update` 继承检索、候选和问题，按旧文件字节写入前版摘要，修订号加一。重新填写截止日、变动、盲区和停止理由。旧的优先级、理由和反例核查引用被清空，须重新判断。重新查看有变动的原始材料和受影响的引用。修正版本关系、定位和阻塞项。记录没有变动的依据，禁止把历史检索冒充本轮新查询。

`--type` 指定初始问题类别，留空时在记录里手动填写。封闭性草案预留两个基准及两条 SOTA 查询的位置。旧记录不含分类字段时，`verify` 只核对归档完整性和本地材料，返回 `ARCHIVE_CHECKED`，不可直接导入新研究。用 `--mode update --previous` 建立新版，逐项填写类别与理由，不能把历史问题默认升级成已核实的开放性或封闭性问题。

### 2. 填写记录

文件为 UTF-8 JSON。字段严格匹配，不加自定义字段。除明确允许空数组或 `null` 处，字段都要填有效值。ID 按 v1.0 使用英文、数字、下划线、点和短横线，以字母或数字开头。日期用 `YYYY-MM-DD`，摘要为 64 位小写 SHA-256。示例包含所有字段。

**根对象**

| 字段 | 内容 |
|---|---|
| `protocol, project, mode` | 字符串 `"1.0"`、项目 ID、`topic` 或 `project` 或 `update` |
| `revision, previous_record_sha256, changes` | 首版为整数 1、`null`、首次范围说明。后续为 `update`、递增的修订号、前版记录摘要和变动说明。接收人用保存的旧记录比对 |
| `scope, constraints` | 要决定的事项、研究对象、比较边界、语言、时间、预算、设备、许可与数据条件。规划时不可遗漏的限制写入这两项 |
| `cutoff, selection_rule, stop_reason, blind_spots` | 检索截止日、筛选规则、实际停止理由、尚未覆盖的证据或风险 |
| `searches, sources, questions` | 检索或本地核查日志、候选来源、研究问题。没有候选或没有可定义的问题时，后两项可为空数组，仍交付检索记录和受阻原因 |
| `survey`（按需） | `research init --study-profile` 启用[逐篇实验对照与检验并集](../../../protocols/v1/experiment-preview.md)，导出时附 `experiment-survey.md`。旧版没有此字段时保持原格式 |

**每次检索或核查 `searches[]`**

| 字段 | 内容 |
|---|---|
| `id, date, channel, query, notes` | 稳定 ID、实际日期、数据库或材料范围、实际查询式或本地检查动作、访问与筛选情况。日期不得晚于截止日 |
| `purpose` | `discovery` 发现，`challenge` 反例或竞争解释，`followup` 追查，`local` 本地盘点，`sota` 指定基准下的前沿对照检索。反向核查本地材料同样用 `challenge` |
| `outcome` | `reviewed` 有候选并完成登记，至少关联一次筛选。`empty` 已检查但没有命中。`blocked` 无权访问、失败或未能完成。后两者不关联候选 |

**每条来源 `sources[]`**

| 字段 | 内容 |
|---|---|
| `id, work_id, searches` | 来源 ID、同一研究的归组 ID、产生此条记录的检索 ID 数组。每组只有一个非重复条目。预印本与正式版是否同源须人工判断 |
| `type, title, version` | 类别可取 `paper`、`data`、`software`、`other`。填可辨认的标题及作者年份、版本、修订日或文件标识。若只有题录就明确说明 |
| `locator, local_sha256` | 公开 URL 或 `doi:10.…` 配 `null`。本地用相对 `--materials` 的路径和实际文件摘要，路径分段遵循 v1.0。链接不得含密钥、登录信息或临时授权。不要写个人绝对路径 |
| `access` | `primary` 已直接阅读相应原始材料并核实所述内容。`abstract` 仅摘要，`metadata` 仅题录，`unavailable` 无法获取。代码或数据本身可作为其内容的一手材料，未运行不能宣称性能 |
| `standing` | `current` 已核对所用版本及状态，`uncertain` 不确定，`superseded` 已被取代，`retracted` 已撤回。需核对更正和替代版本。历史快照须明确实际研究对象 |
| `decision, reason` | `include` 纳入，要求 `primary` 与 `current`。`lead` 待核线索，`exclude` 依据标准排除，`duplicate` 同组重复。每条都给具体理由 |
| `evidence, limitations` | 概括可复核的观察及其边界。若将进入简报，写明关键定位、版本和限制。未读材料要写实际能确认的部分，无法确认数值就明说 |

工具只自动识别同一 DOI 的标准写法、规范化后相同的 URL 和相同文件内容。相似题名、替代链接、修正及研究群体重叠仍需人工处理。记录中有本地纳入项时，两端均需获准读取相同字节。可用以下命令取文件摘要。

```sh
python3 -B -c 'from pathlib import Path; from tools.contract.common import file_hash; print(file_hash(Path("workspace/materials/inputs/observations.csv")))'
```

**每个问题 `questions[]`**

| 字段 | 内容 |
|---|---|
| `id, question, counterexample` | 稳定问题 ID、可检验问题、会推翻或收窄判断的观察。三项随可交问题进入简报 |
| `question_type, type_reason, benchmarks` | `open` 或 `closed`、分类依据、基准数组。开放性用空数组，封闭性按[完整字段](../../../protocols/v1/closed-questions.md)登记多基准、核心指标、入选模型与 SOTA 成绩 |
| `gap, comparison, minimum_evidence` | 已有工作及剩余缺口、最小可区分的比较、所需原始证据和相应可用条件 |
| `recommendation, rationale` | `primary` 优先、`alternative` 备选、`hold` 暂缓及其理由。优先级不表示作者已批准 |
| `blockers, next_step` | 当前不能开始规划的原因数组，可为空。下一步写明责任方、材料及何时可解除限制 |
| `challenge_searches` | 本问题的反例核查日志 ID 数组。至少有一次 `challenge` 的 `reviewed` 或 `empty` 才能交接。共用检索时，每个问题都要解释该检索纳入的来源。无依据时填空数组并暂缓 |
| `links` | 逐项定位的证据数组。尚无可用线索可留空数组。只有背景或线索时不能通过 |

每个 `links[]` 填 `source_id, relation, position, observation, applicability`。依次为来源、关系、精确位置、该处观察和适用性。`support` 支持和 `challenge` 质疑均可直接支撑一个值得检验的问题。`context` 说明为什么相关或不可直接比较。这三种关系只能使用 `include`。`lead` 只能指向同名筛选状态的线索。不得把未核线索改名为支持。对于反向查询，若筛到的材料不适用，在筛选时说明理由，或在该问题下按背景解释。

### 比较选题时填写 `questions[].appraisal`

`research init --assess` 在新建记录时预留本对象。已有记录可逐题添加。没有本对象时比较表会标出尚未评估的部分。执行 `update` 时，原有评估的贡献类型和差异说明会清空，须复查后重填。参考[真实项目调研](../../../examples/research/open-source.json)。

| 字段 | 内容 |
|---|---|
| `closest_sources` | 最接近的已核原作 ID 数组，不重复，必须在本题 `links` 中有实际定位，只能引用纳入项。仅 `unresolved` 可留空数组 |
| `contribution` | `hypothesis` 待检验的新假设、`extension` 已有工作扩展、`replication` 复现或稳健性核查、`unresolved` 尚待核实 |
| `overlap, difference` | 既有方法已解决什么，拟比较的条件、观测或问题有什么差异。未核清时指明缺什么依据 |
| `resources, risk, stop_if` | 合法可用的材料与资源、主要风险和会让本方向暂停或转向的条件。区分已测时间、估算依据与未知量 |

此项记录调研者的判断。若不确定性阻止设计比较，须同时在 `blockers` 或 `recommendation` 标记暂缓。工具会核对来源关联，无法仅凭文字判断贡献是否新颖。比较表可单独输出，正式交接仍须导出整个调研包。

### 3. 自查与发出

```sh
python3 -B tools/relay.py research check workspace/r1.json
python3 -B tools/relay.py research compare workspace/r1.json workspace/shortlist-r1.md
python3 -B tools/relay.py research export workspace/r1.json workspace/r1
```

使用本地材料时在 `check`、`compare`、`export` 和 `verify` 后均加 `--materials workspace/materials`。材料根目录不随包拷贝。原表改变后须重新核实。不要为了通过校验只更新摘要。不得把整份调研包、未公开原文或作者资料放入实验交付 ZIP。

| 导出文件 | 接收用途 |
|---|---|
| `record.json` | 调研记录原始字节，保留检索历史和待核内容。发送前检查全文件是否可共享 |
| `report.md` | 阅读候选问题、取舍、原始证据、反例及待补条件 |
| `shortlist.md` | 至少一个问题填了 `appraisal` 时随包导出，按优先、备选、暂缓比较候选方向。`compare` 也可单独写到新文件 |
| `screening.csv` | 核对归组、筛选、版本、排除理由。用文本方式导入 CSV |
| `evidence.csv` | 以问题 ID 追溯证据位置、具体观察与边界 |
| `sota.csv` | 有封闭性问题时生成。逐基准、逐入选模型、逐核心指标核对方向、单位、成绩、版本与原文依据。缺分项留空，相关问题暂缓交接 |
| `brief.json` | 仅有可交问题时生成。包含其分类依据、固定判定条件、对照成绩与纳入来源。完整定位与筛选判断留在报告和证据表 |
| `handoff.json` | 文件摘要和问题状态。把命令返回的 `handoff_sha256` 通过独立可信记录转交，避免从待验目录自行取信 |

`RESEARCH_READY` 表示至少有一项可以交给计划端，仍须检查 `held`。`RESEARCH_HOLD` 表示没有问题可以交接，仍能导出待补包。正常为退出码 0，全部暂缓为 3，结构错误、校验失败或非法导入为 2。工具不会代替人工判断，也不检查是否真的读过原作、找全了文献或满足授权。

### 4. 计划端独立接收

将 `HANDOFF_SHA` 和 `INTAKE_ID` 分别设为真实的包外摘要和接收记录 ID。先验证目录，复查报告、证据位置、遗漏风险和资源。接收人填写[接收记录](../../../protocols/v1/templates/handoff.md)，有实质疑问可退回补查。确认接收后再执行第二条命令。

```sh
python3 -B tools/relay.py research verify workspace/r1 --sha256 "$HANDOFF_SHA"
python3 -B tools/relay.py research verify workspace/r1 --sha256 "$HANDOFF_SHA" \
  --case workspace/intake-r1 --ref "$INTAKE_ID"
```

首次校验不写入。导入要求目标目录全新且位于调研包外，输出 `BRIEF_IMPORTED`，只写 `plan/brief.json` 和 `research-receipt.json`。前者按原字节纳入冻结输入，后者由接收人单独保存。填 `plan.json` 时原样使用返回的 `intake_ref`，形如 `research-v1/<简报摘要>/<交接清单摘要>/<接收记录 ID>`。工具校对简报摘要及本地留存的回执。接收记录真实性和旧版摘要连续性由接收人核实。

`research-receipt.json` 的 `local_sources` 只记录简报引用的本地来源相对路径和摘要。若计划在 `inputs/` 下沿用同一相对路径，接收端会核对原始字节。不同路径、格式转换、派生数据的对应关系及转换过程须另行人工核实。原表无须为了通过检验而改名或复制到不获准访问的位置。

保留原包和接收目录，按[计划端设计步骤](../../planning-agent/references/design.md)逐题安排实验或登记暂缓。调研暂缓的问题保留在原包及预审提示中，不写入计划的实验清单。变更已接收的简报须回调研端修订。导入不生成正式计划、预审决定或作者批准。
