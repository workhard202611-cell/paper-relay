# 计划端怎样发出一份可以直接执行的任务包

[实验设计](design.md) · [执行端手册](../../experiment-agent/references/operations.md) · [协议](../../../protocols/v1/experiment.md) · [20 个指定回放任务演练](../../../examples/replay_demo.py)

## 先分清两种材料

| 类别 | 保存位置 | 转交范围 |
|---|---|---|
| 计划本身和必须供审稿核验的冻结输入 | `plan/inputs/`，逐项写入计划的 `inputs` | 任务包、试交及正式证据包均含原件 |
| 只在执行机上使用的资料 | 独立备料目录，逐件登记为 `attachments/` | 任务包包含原件。返回包只保留登记信息。需要交付的代码、数据或权重须另在 `experiments[].files` 明确约定 |
| 独立审批与试交回执 | 计划端持有的 `approval.json`、`pilot-pass.json` | 任务包用于核实授权，结果 ZIP 不包含这两份原件 |
| 审稿方工作底稿、独立答案、私密消息、凭据 | 对应责任方的受控位置 | 不能当作附件打包。受限资料按获准的访问办法和版本记录处理 |

已确认的要求、配置、合法可分发的依赖和用于执行的附件须完整交给实验端。不可让执行人猜测哪份表才是指定清单。原始路径名、说明、用途、映射和摘要会留在计划内，登记前先脱敏。返回时按清单逐文件核验，打包工具无法推断某个合法路径下是否混入了敏感内容。

## 1. 在批准前备料

由计划端协调研究者、项目维护者或已有项目提供可执行程序和所需环境。需要开发新方法、修正数据处理或增加采集字段时，先在上游解决。实验角色只执行确定的版本。无额外附件且已有明确操作步骤的旧计划可走人工执行，不需要补造执行程序。

以下命令从 PaperRelay 根目录运行。路径是示例。`DRAFT/inputs` 与 `MATERIALS` 应分开，均由上游负责。

```sh
DRAFT=workspace/design-r1
MATERIALS=workspace/job-materials
python3 -B tools/relay.py planning prepare "$DRAFT/inputs/paperrelay-execution.json" \
  --instructions '按既定配置和预选映射回放。逐项保留原输出、回放值和差异。' \
  --attachments "$MATERIALS" --adapter worker.py \
  --include score.py '从原始记录复算的独立入口' \
  --replay E1 reload.csv --max-attempts 1
```

`--include 相对文件 用途` 可多次指定。只有明确登记的文件和回放映射直接引用的文件会被纳入。可增加获准的补件说明、参照表、模型文件、处理脚本等。附件根目录中的其他文件不自动发送。没有指定回放的实验省略 `--replay`。人工执行时省略 `--adapter`，把现有步骤及命令准确写清并登记所需文件。

在 `filled.json` 的 `inputs` 数组中增加以下登记项。不要把 `attachments/` 目录整体复制到 `plan/inputs/`。

```json
{
  "path": "inputs/paperrelay-execution.json",
  "purpose": "执行要求、指定入口、随单附件摘要、回放映射及尝试上限"
}
```

`planning prepare` 写出这个声明文件，`planning build` 将其纳入计划摘要。需要变更声明时先修订计划。不得在批准后改指令、增加候选、替换选样、放宽尝试次数或添加未经确认的实验程序。原件没有改变而传输不完整时，可按同一计划重发。

### 指定回放的必填清单

每项 `kind=replay` 的任务包应提供一份 `--replay 实验ID 文件`。映射 CSV 以 UTF-8 保存，按下面顺序放置五列。

```csv
run_id,source_run_id,config,weights,predictions
R01,Source01,inputs/config.json,weights/Source01.json,original/Source01.json
R02,Source02,inputs/config.json,weights/Source02.json,original/Source02.json
```

- `run_id` 恰好覆盖本实验批准的全部运行 ID，`source_run_id` 在本实验中不重复。各行 `config` 必须与运行矩阵完全一致。
- 权重和原预测路径相对于材料根目录。工具把原始映射、被引用文件及其摘要纳入登记。只有数量或文字选样原则时，先由上游确定映射。禁止发给执行人自行挑选。
- 按当前模板，`comparison.csv` 含 `run_id,source_run_id,weights_sha256,predictions_sha256,item_id,expected,actual`。执行程序应从实际加载的文件计算摘要。工具会逐行核对来源 ID 及两个摘要。独立复核还需检查真实加载过程、样本键、变换和差异计算。
- 一份任务包采用一个获准的 Python 入口，可在内部调用项目已审查的组件。材料或执行环境受限时按原协议组织受控访问。不能用空文件冒充已取到的权重或预测。

## 2. 确认计划，再发单

按[计划预审流程](design.md)确认可执行性、指标、配对、预算、设备和交付证据。用真实记录形成 `approval.json`。任务包的接收身份必须与独立审稿人不同。

```sh
CASE=workspace/case-r1
python3 -B tools/relay.py planning dispatch "$CASE" pilot "$EXECUTOR" \
  workspace/send-pilot/order.zip --attachments "$MATERIALS"
```

成功时返回 `ORDER_PREPARED`，包含 `order_sha256`、`plan_sha256`、执行人、材料数量、阶段总量与新增量。将标准输出作为发送记录单独保存。交给执行端的是一份 `order.zip` 和可信的包外交接记录。不要把审批消息原件、凭据或个人资料转发给无权查阅者。

```text
order.zip
├── order.json                  阶段、执行人、计划与审批摘要、文件清单
├── TASK.md                     任务说明和注意事项
├── to-run.csv                  本阶段需新执行的运行
├── plan/                       原计划、完整运行表、结果单元和冻结输入
├── approval.json               已有的计划确认记录
├── attachments/                已登记附件，按实际需要出现
├── pilot-pass.json             仅正式阶段
└── prior/pilot.zip             仅正式阶段，原样保留已通过的试交包
```

试交完成后，独立审稿端用自己留存的计划和包外回执复核，按[验收规则](../../../protocols/v1/review.md)形成真实的 `pilot-pass.json`。计划端保留该回执与原始试交 ZIP，再发正式单。

```sh
python3 -B tools/relay.py planning dispatch "$CASE" final "$EXECUTOR" \
  workspace/send-final/order.zip --attachments "$MATERIALS" \
  --pilot-zip workspace/returned-pilot/delivery.zip
```

正式阶段的运行数已含试交。`to-run.csv` 只列尚需执行的 ID。无执行专用附件时省略 `--attachments`。任务包与结果包都使用新路径。单包与成员的限制见[字段规范](../../../protocols/v1/format.md)。大型权重及受限材料应先在计划中确认能否交付。超过限制时不要私自省略材料。

## 3. 自动执行入口的接口

本节面向上游项目维护者。以[合成回放程序](../../../examples/replay/worker.py)为最小完整示例。自动入口是已登记的普通 Python 文件。其余库、数据和硬件由运行环境或已声明的依赖提供。运行前，执行人须有对实际代码、依赖和数据访问范围的可信核验记录。核对摘要不能替代审查。

程序由当前解释器用 `-I -B` 和参数数组启动。`ORDER` 为只读使用的已接收材料根目录，`STAGE` 为 `pilot` 或 `final`，`OUT` 是独立的空输出目录。入口不得修改计划、改动先前尝试、签发回执或自行启动其他计划任务。附加程序、模型和输入须另外核验可信来源。

| 调用参数 | 必须生成的内容 |
|---|---|
| `probe ORDER STAGE OUT` | `devices.json` 按本阶段新增任务的实验 ID 给出 `host_id,device_id`。`environment.lock` 为实际环境锁。仅探测，不启动计划计算 |
| `run ORDER STAGE OUT RUN_ID ATTEMPT` | 只执行指定运行，写 `device.json`、脱敏的 `attempt.log` 和非空 `observations/`。实际设备须与探测一致。退出 0 才可登记成功。临时失败码 75 仅在预定次数内重试，其余失败暂停 |
| `collect ORDER STAGE OUT SELECTED_JSON` | `SELECTED_JSON` 将成功的新增 ID 指向本地原始观测目录。正式阶段另从 `ORDER/prior/pilot.zip` 合入已验收试交材料。只生成 `README.md, provenance.md, selfcheck.md, values.csv, evidence/`，所有必交字段按计划填写 |

执行器生成真实的尝试表、日志、环境锁和交付元数据，保留每次尝试的原始输出及状态。控制台原文留在本地。默认只向程序传递路径、语言、设备可见性和部分线程设置，明确的项目依赖应在批准前就绪。单机按固定顺序执行，当前不负责分布式调度、自动装包、训练中间状态恢复或自动修改程序。

同一订单执行前后逐次核对摘要。`exact` 还检查获得的主机、物理设备项目 ID 与环境锁摘要。工具只能检查已提供记录之间的一致性，设备实测和代码行为仍需人工或运行平台的独立证据。没有已审查入口时，可以按批准的人工步骤交付。
