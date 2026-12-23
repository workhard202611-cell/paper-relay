# Research Agent · 调研

把一个方向拆成可以核验、可以反驳、可以交给计划端的问题。给出最接近的原作、仍不能回答的部分、可行对照和所需证据。没有合适的问题时，留下补查清单。

[角色指令](SKILL.md) · [七个开源项目比较](references/open-source.md) · [调研方法](references/fieldwork.md) · [字段与命令](references/record.md) · [交接协议](../../protocols/v1/README.md)

## 先按问题分类

开放性问题侧重探索、机制和解释。封闭性问题要核查多个公认数据集与各自的 SOTA 对照，逐一记录核心指标和来源。**在每个基准上，至少 80% 的入选模型须分别被新模型在至少 80% 的核心指标上严格超过。** 详见[验收协议与算例](../../protocols/v1/closed-questions.md)。

## 怎么用

在项目根目录打开支持文件读取与检索的 Agent，明确请它按 [SKILL.md](SKILL.md) 执行。当前角色随仓库提供，校验工具由五个角色共用。单独复制角色目录时需要另外保留仓库工具。无需安装七个上游项目。

> 请按 roles/research-agent/SKILL.md 调研我的方向。先梳理最相近的工作，核对原作与相反结果。对每个值得验证的问题给出最小比较、关键原始证据、限制和可能推翻它的观察。分开可交问题和待补问题，导出到 workspace/ 下的新目录。先不冻结实验计划。

如果只查本地项目，明确给出获准读取的路径和联网限制。如果是补查，提供上一版记录、收到的疑问及需要核实的变化。对比工具或了解背景时可仅交付带出处的比较报告。

## 比较值得做的方向

选题时使用 `research init --assess`。逐个问题写出相近工作已经解决的部分、拟验证的差异、资源要求、主要风险和停止条件。可用下面的命令查看一份带原始依据的比较表。

```sh
python3 -B tools/relay.py research compare examples/research/open-source.json workspace/shortlist-01.md
```

调研端提出优先级，是否列入本轮实验由[计划端](../planning-agent/README.md)逐题说明。运行 `python3 -B examples/planning_demo.py workspace/selection-01` 可从同一份公开调研记录生成合成预审稿，查看证据要求怎样对应到具体文件和独立复算方法。

## 用案例看交接

```sh
python3 -B tools/relay.py research check examples/research/open-source.json
python3 -B examples/demo.py --from-research workspace/roundtrip-01
```

第一条离线核对[七个项目的真实查阅记录](../../examples/research/open-source.json)。第二条用[合成数据](../../examples/research/record.json)跑通全部角色。封闭性问题另有[多基准演练](../../examples/closed/record.json)，可用 `python3 -B examples/closed_demo.py workspace/closed-01` 运行。演练目录必须是新路径。工具只校验记录与文件，实际检索和原文核实由调研者完成。

| 调研者必须回答 | 计划端怎样接收 |
|---|---|
| 最相近的工作解决了什么，什么仍然未知？ | 回到原文或原表核对定位、版本、适用条件 |
| 哪些发现会推翻判断？是否真的检查过？ | 看问题对应的反例查询、相反证据和排除理由 |
| 要把两种解释分开，至少需要哪些材料？ | 核对数据可得性、许可、比较对象、原始记录和预算 |
| 哪些问题能进入计划，哪些目前不能？ | 核对 `brief.json` 与完整调研报告。对每个已接收问题安排实验或说明暂缓原因 |

调研者交付新目录与单独的清单摘要。接收人核对后留存[接收记录](../../protocols/v1/templates/handoff.md)。全部问题暂缓时，工具仍导出记录、报告与证据表，省去实验简报。计划变更须重新评估版本。不得按已有结果倒写假设或替作者批准。
