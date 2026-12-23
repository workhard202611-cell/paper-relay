# Experiment Agent · 实验执行

**只接单、执行和交付。** 研究目标、方法、配置、指定样本、运行程序和验收条件由上游在发单前确定。实验端不负责编写新方法、选择更有利的样本、换设备或判定论文结论。

[角色指令](SKILL.md) · [执行手册](references/operations.md) · [上游怎样备料](../planning-agent/references/dispatch.md) · [七个开源项目调研](references/open-source.md)

## 一次接收，一次交回

| 实验端收到 | 实验端负责 | 实验端交回 |
|---|---|---|
| `order.zip`，包含任务说明、计划、获准使用的执行入口和附件。正式阶段还含试交原件与独立回执 | 核对可信摘要与授权，按 `to-run.csv` 逐行执行，保留负结果、失败、原始证据与实际环境 | 本阶段一份 `delivery.zip`，另附 `sender.json`，说明数量、摘要、失败和待补项 |

不要求执行人自行搜集附件、补写实验方法或在若干选样方案中作决定。缺材料时明确写出缺什么、影响哪些运行、已完成哪些、补齐后怎样继续。受限材料依合法访问条件处理。

## 交给实验端的一句话

> 请按 roles/experiment-agent/SKILL.md 核对这份任务包和独立交接记录，只运行本阶段指定的 ID。保留原始证据和所有失败记录。按约定交回结果 ZIP 和包外回执。缺少必要材料时报告具体缺口，不自行替代或改动。

## 合成演练

从仓库根目录执行。Python 3.9 或更高版本即可，默认无需网络或 GPU。使用全新的输出目录。

```sh
python3 -B examples/replay_demo.py workspace/replay-01
python3 -B examples/execution_demo.py workspace/execution-01 --scenario shortfall
```

第一个案例预先指定 20 个合成 CPU 回放任务，试交 2 个，正式新增 18 个。有意放入一条与参照不一致的输出。第二个案例展示封闭性模型比较，即使模型未达到门槛，证据也须完整交付。两个脚本均在合成案例内模拟计划端、执行端和独立审稿端，执行角色本身没有审批或审稿权限。

[实验交付协议](../../protocols/v1/experiment.md) · [审稿验收标准](../../protocols/v1/review.md) · [完整示例](../../examples/README.md)
