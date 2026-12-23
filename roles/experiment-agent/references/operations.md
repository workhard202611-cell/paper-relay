# 实验端执行手册

[角色入口](../SKILL.md) · [任务包由计划端准备](../../planning-agent/references/dispatch.md) · [材料规范](../../../protocols/v1/experiment.md)

以下命令从 PaperRelay 根目录执行。每次使用全新接收目录和交付目录。接收方保管自己的工作区，不让外部人员改写已接收文件或回执。

## 1. 接单

从真实交接记录设置 `ORDER_SHA` 与 `EXECUTOR`。前者为发送方另行提供的任务包 SHA-256，后者为本次执行人或执行实例的标识。确认授权是真实的，独立审稿人须与执行人不同。不能用对待验文件自行取出的摘要建立信任。

```sh
WORK=workspace/received-pilot-01
python3 -B tools/relay.py experiment receive workspace/inbox/order.zip "$WORK" \
  --sha256 "$ORDER_SHA" --executor "$EXECUTOR"
python3 -B tools/relay.py experiment inspect "$WORK"
```

接收时校验 ZIP、清单、计划、审批、附件、运行范围及适用的试交回执。只读检查不会执行程序。`ORDER_RECEIVED` 和 `ORDER_CHECKED` 都不表示实际设备或实验效果已通过验证。

接单时会把核验过的执行人、计划与批准摘要及适用的试交回执摘要预填到交付草表。交付编号、实际时间和观测值留给执行过程记录。

| 接收目录 | 打开后核对什么 |
|---|---|
| `order/TASK.md`、`order/to-run.csv` | 本次指定任务、执行人和阶段。试交属于总清单，正式阶段只新增尚未试交的 ID |
| `order/plan/` | 运行矩阵、结果单元、配置、设备策略和交付字段。`plan/inputs/` 中的材料将随正式证据包一起交回 |
| `order/attachments/` | 本单确需的附件。没有声明时目录可不存在。只有交付清单明确要求的内容才能另行作为证据交回 |
| `order/prior/pilot.zip` | 仅正式阶段出现。保存已确认的试交原始记录，不能重新挑选 |
| `worksheets/` | 逐结果的 `trace.csv`、逐文件的 `materials.csv`、适用的 `evidence-map.csv` 和 `comparison-map.csv`，以及人工执行可用的 `payload/` 草表 |
| `receipt.json` | 本机接收记录。与真实交接记录一起保存，勿放入结果包 |

核对实际设备、访问权限、磁盘空间、依赖与输入可读性。`exact` 要核对匿名主机、物理设备及环境锁摘要，型号相同不足以替代。不能从本地编辑任务说明、工作表或执行代码改变已确认任务。

## 2. 按指定方式执行

### 任务包已登记自动入口

计划端已提供适配好的项目程序。把可信代码版本的独立核验摘要设为 `ADAPTER_SHA`。`INPUT_REF` 是实际接收记录编号，`DELIVERY_ID` 是本阶段的新交付编号。执行入口须已通过来源和权限审核，在获准且具备所需隔离的机器上运行。代码摘要只能证明内容匹配，不能证明程序行为安全。不要直接信任任务包内自报的摘要。

```sh
python3 -B tools/relay.py experiment run "$WORK" \
  --adapter-sha256 "$ADAPTER_SHA" --input-ref "$INPUT_REF" --delivery-id "$DELIVERY_ID"
```

命令显式启动计划指定的 Python 程序，按 `probe → run → collect` 依次探测、逐次执行和汇总。没有 shell 命令拼接。程序以当前用户权限运行，Python 的 `-I` 不能提供操作系统沙箱。工作机隔离、网络限制和数据访问授权须由实际环境保障。程序、驱动或权限缺失时不自行安装或换方案。

- 首先核对设备和环境，再按固定顺序执行每个新增 ID。运行程序需报告实际设备，提交尝试日志并写出原始观测。正式阶段的环境锁须与试交一致。
- 默认每个 ID 只尝试一次。仅计划预先允许多次、程序返回临时失败码 `75` 且有合规的设备与日志记录时可以再次尝试。成绩不好、结果为零或有反例均不能触发重试。
- 每次启动前在 `started/` 另存启动登记，原始记录留在 `runs/`。汇总中断后，可在原工作区用相同参数重发 `run`。核对执行身份、环境及既有成功项的文件摘要后，执行器复用完好的原始记录。`execution.lock` 存在、启动登记与记录不符、证据变动或进程状态未知时，先停止并核查，禁止直接删锁重跑。当前支持批次级恢复，不能保证训练从中间迭代等价恢复。完整保留工作目录，禁止清空后当作新单重跑。
- `EVIDENCE_ASSEMBLED` 表示 `result/payload/` 已组装。完整性以随后的打包与复读检查为准。`EXECUTION_BLOCKED` 时返回失败 ID，已记录结果保存在 `runs/`。原始控制台输出仅供授权排查，不默认转交。

### 任务单指定人工步骤

没有登记自动入口时，按上游已确认的操作步骤和现有程序执行。在 `worksheets/payload/` 内依照[交付模板](../../../protocols/v1/templates/delivery.md)补全实际原始材料、日志、尝试记录、结果值和说明。禁止为通过检查而补造文件或身份。没有明确可执行步骤时，请计划端补齐，不自行编写新实现。

## 3. 打包交回

```sh
python3 -B tools/relay.py experiment finish "$WORK" workspace/outgoing-pilot-01
```

命令重新核对入单材料和结果目录，使用 v1 `pack`、`check` 校验后写入新目录。每阶段交付以下两项。

- `delivery.zip` 包含完整 `plan/`、`payload/` 和逐文件清单。正式包合入试交记录，不能只发后续新增部分。
- `sender.json` 记录结果 ZIP 的字节数、摘要、执行统计和未完成 ID。作为包外回执独立交给接收方。未经用户授权不代为对外发送。

`DELIVERY_PREPARED` 只代表交付包已通过一致性检查，独立审稿端另行验收。`INCOMPLETE_DELIVERY` 代表按协议记录了未完成运行，退出码为 3，须明确报告。缺少本应存在的原始证据、文件被改动或已核验的试交被替换时，打包失败，不能作为合格交付。修订或补交必须保留原件及替换关系，见[复验流程](../../../protocols/v1/review.md)。

## 4. 缺件或阻塞怎样回报

已接收的任务可随时查看进度。省略 `--out` 只输出 JSON。指定 `--out` 时须选择工作目录外的新 Markdown 文件，报告不会进入交付包。

```sh
python3 -B tools/relay.py experiment inspect "$WORK" --out workspace/pilot-progress-01.md
```

| 状态 | 含义 |
|---|---|
| `RETAINED` | 正式单中已验收的试交 ID，不重复执行 |
| `SUCCEEDED`、`FAILED` | 本机最近一次可核验的尝试成功或失败，报告同时列出尝试次数与最后退出码 |
| `UNRESOLVED` | 启动与完成记录对不上、缺失或内容已改变，需核查 |
| `NO_RECORD` | 本机没有对应记录，不能由此推断其他位置从未执行 |
| `MANUAL` | 人工步骤由操作者核实，工具不从空白工作表推断进度 |

`LOCK_PRESENT` 表明工作目录还留有执行锁。`CHECK_RESULT` 表明已组装的结果目录不完整或已改变。失败、状态待核、锁存在或结果异常时，`inspect` 会返回 `EXECUTION_BLOCKED` 和退出码 3。无法验证原始订单时直接拒绝检查。`new_attempts=0` 表示查看进度这一步没有启动任务。

优先写明确切事实，避免让执行人自行设计替代方案。记录订单摘要、计划版本、阶段、涉及的运行或实验 ID、缺失路径、实际错误、已完成内容和继续所需材料。不要附带密钥、原始设备序列号或未脱敏日志。

例如，指定映射中 R20 需要的权重无法按摘要核对，就报告 R20 对应的源 ID、文件名和预期摘要。不能挪用 R19 的权重、改用随机参数或把 R20 从总数中删去。未通过接收的任务包必须由计划端重新完整发出。

## 5. 处理审稿端的漏件单

传输损坏按原回执重发同一包。若审稿端已出具 `MISSING_EVIDENCE`，按[补件与复验命令](../../paper-review-agent/references/operations.md)核验问题单和被退回的原包。仅当本机已保存原件与原清单逐字节一致时，使用 `experiment resupply` 生成带新交付号和替换关系的完整包，附独立回执。不得执行新任务或修改其他内容。其他错误交相应责任方核查。
