# 审稿工具调研与设计取舍

2026-12-22 查阅七个公开项目的一手文档或实现。前五项关注审稿组织，后两项提供科学主张核验、数值复算的参考。未运行这些平台，也没有将本地材料发往外部服务。这里比较工作方式，不评价模型准确率或项目许可的适用性。

| 项目与核对位置 | 能确认的做法 | PaperRelay 的取舍 |
|---|---|---|
| [UNU Agentic Paper Review](https://github.com/ngstcf/agentic-paper-review/blob/main/README.md#L18-L32) | 按评审标准逐项提取证据，汇总意见并识别分歧。 | 把评审意见落到具体位置和证据。存在冲突时保留理由，交人判断，不用加权总分决定结论。 |
| [The AI Scientist 的审稿模块](https://github.com/SakanaAI/AI-Scientist/blob/main/ai_scientist/perform_review.py#L43-L57) | 以结构化字段记录优缺点、疑问、严谨性和贡献，并实现[多份意见汇总](https://github.com/SakanaAI/AI-Scientist/blob/main/ai_scientist/perform_review.py#L151-L175)。 | 模拟外审分别看新颖性、方法与表达。先保留原始意见，再给带依据的综合意见，不把生成分数当录用概率。 |
| [OpenReviewer](https://github.com/maxidl/openreviewer/blob/main/README.md#L15-L22) | 按不同会议的评审模板组织模型输出。 | 审稿维度取自已核实的目标刊会。没有目标时明确使用通用实证审稿框架。 |
| [AgentReview](https://github.com/Ahren09/AgentReview/blob/main/README.md#L123-L131) | 把初审、答辩、审稿人讨论和综合判断区分为不同阶段。 | 保存初审意见和每轮作者回复，区分独立审阅与同一人的多角度自查。 |
| [paper-reviewer](https://github.com/sohan-shingade/paper-reviewer/blob/main/README.md#L13-L18) | 跨轮保留问题编号、严重性和处理状态。 | 补件和复验沿用问题 ID，保留旧包和修订依据。解决一个漏件不能自动放行整篇论文。 |
| [SciFact](https://github.com/allenai/scifact/blob/master/README.md#L59-L74) | 把证据片段选择与主张标签预测分开评测。 | 把定位原始证据和判断可支持的主张分开。文献核验仍要看原文、页段和语境。 |
| [statcheck](https://github.com/MicheleNuijten/statcheck/blob/master/README.md#L19-L28) | 从 APA 格式的显著性检验报告中提取统计量，复算并标记 p 值差异。 | 把数值复算与研究解释分开。先检查检验类型、统计单位、分母、精度和适用假设，不用一个通用公式覆盖所有分析。 |

[联合国大学的项目说明](https://c3.unu.edu/blog/agentic-paper-review-release)还强调人的最终判断与对新颖性主张的查证。涉及“首个”“全面超过”等表述时，回查最接近的原作和未胜出的对手。[NeurIPS 的论文核查指南](https://neurips.cc/public/guides/PaperChecklist)展示了如何把可复现性、透明性和责任问题纳入投稿检查。它只作为示例，不能替代具体目标刊会、当届和稿型的官方要求。

## 如何检验这些选择

- 在独立结果产生前，不把实验端的汇总数填进复算表。检查软件的一致性判断要能追溯到实际观测与独立记录。
- 用漏交原始文件、复算数值不同、如实报告反例和模型未达标四种情况检验处理路径。前两项需要解决证据问题，后两项优先处理可表述的范围。
- 逐项保留被暂缓的主张及依据，作者只看到有证据支持的修改建议和未解决问题。未许可时不创建修改稿。

## 来源定位

上表链接跟随上游分支，行号会变动。下列标识是本次核对的 Git 文件对象标识，不能当作仓库提交号。实现使用项目自身的标准库工具，未搬用外部实现、模型、评审文本或训练数据。

| 项目 | 本次查阅的文件对象 |
|---|---|
| UNU Agentic Paper Review | `da4ed7aaa0b7e84ea2912e0f631ea0c60fe9cc3d` |
| The AI Scientist 的审稿模块 | `4a6b9ae91f8d257e891df5a143f00bb84cf033d0` |
| OpenReviewer | `bd69697fdcc5bd7c23033272036ee3c1c3a302e1` |
| AgentReview | `06f7903662abb8d633b73cc002a48db880166730` |
| paper-reviewer | `5f19fafbd13c7eebb0d613a90f00aad04d23b873` |
| SciFact | `b483bc1102536ce1e58b4a4794a567abb66d78f1` |
| statcheck | `3d99aebcacaa74ecbef2c9823da46032c2703811` |

## 独立评审与稿件版本

[PeerRead](https://github.com/allenai/PeerRead/blob/master/README.md#L2-L8) 将稿件、评语和决定关联，可用于理解如何保留各轮关系。[OpenReview 的 Notes 说明](https://docs.openreview.net/getting-started/objects-in-openreview/introduction-to-notes)介绍投稿、评审、回复和读者范围。本项目将净稿、R4、R5 作为三份记录，R5 引用 R4 原件。给写作人单独的交接文件。文件级分发仍由项目负责人控制，工具不提供账户权限系统。
