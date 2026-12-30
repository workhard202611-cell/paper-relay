# Writing Agent · 写作与润色

[角色指令](SKILL.md) · [交接协议](../../protocols/v1/writing.md) · [命令与示例](references/operations.md) · [写作与图表](references/manuscript.md) · [设计参考](references/open-source.md)

[精读至少三篇同刊全文](../../protocols/v1/exemplars.md) → [把句子作用和衔接落实到本稿](../../protocols/v1/sentence-alignment.md) → [最后一轮语言润色](references/final-polish.md) → [逐项许可与改后复审](../../protocols/v1/writing.md)

每次提案前，写作人用 [Humanizer](references/humanizer/SKILL.md) 校读英文，用 [Humanizer-zh](references/humanizer-zh/SKILL.md) 校读中文。双语逐项对读。通稿、选段和退修同样适用。两份规则随角色提供，可离线使用。原文已清楚时保留原句。作者确认后只按批准文字生成副本。

打开[合成演练](../../examples/alignment_demo.py)，可看到主范文的第 3 句如何改为本稿第 2 句。每次移位都能追到原页、本稿理由和实际依据。覆盖摘要到结论、图表说明与附录，支持双语复核。已准确的技术定义和作者声明可以保留。

写作端从独立审稿人取得已核准的证据范围，为作者准备英文初稿或对照建议。审稿人可退回越界表述。作者决定每条建议是否落稿。

| 步骤 | 写作端交付 | 下一位负责人 |
|---|---|---|
| 确认材料 | 列出可用、暂缓和待核内容，核对限制及反例 | 作者确认范围 |
| 新写或修订 | 按语种润色后的逐段提议、依据、修改理由和空白决定表 | 作者逐项答复 |
| 落实许可 | 新目录中的净稿、差异、高亮和来源证明，另附获准图表与引用材料 | 审稿人核对实际版本 |
| 返修 | 对应原问题编号的答复及下一轮建议 | 作者重新授权，审稿人复验 |

在仓库根目录运行 `python3 -B examples/review_demo.py workspace/writing-01`。对照 `audit/release/writing.json`、`writing/request/proposals.md`、`writing/round-01/changes.diff` 与 `audit/R4.json` 可看到两条提议中仅一条落稿。合成例子不授权任何真实修改。

只需按角色调用时，可将以下说明和本轮素材交给写作人。

> 按写作交接单为获准的目标起草结果段，同时说明最强对手和适用范围。每段列出证据、英文拟稿与中文理由。先交我逐项决定，保留原稿。
