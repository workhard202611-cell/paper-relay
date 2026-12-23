# 写作工作流的设计参考

以下资料分别用于提纲、证据、编辑、比较和渲染。项目无需安装这些工具，表中“落实”是 PaperRelay 的设计选择。链接指向公开项目，行号可能随更新移动。末列记录所读文件的 Git 对象摘要前 12 位。

| 资料 | 可借鉴的工作方式 | 本项目的落实 | 版本 |
|---|---|---|---|
| [STORM](https://github.com/stanford-oval/storm/blob/main/README.md#L44-L49) | 将证据整理和提纲放在成文之前。 | 先提交按研究问题整理的提纲、来源与反例。 | `e0dba464b54f` |
| [PaperQA](https://github.com/Future-House/paper-qa/blob/main/README.md#L228-L243) | 区分收集证据与生成回答。 | 写作时只引用交接单中的获准结果。补充文献留原始出处和页段。 | `af05b404aacd` |
| [AI Scientist](https://github.com/SakanaAI/AI-Scientist/blob/main/ai_scientist/perform_writeup.py#L66-L80) | 关注章节间的重复和前后衔接。 | 逐段检查摘要、正文、附录的重复、术语和冲突，修改仍需作者逐项确认。 | `51f6153421ab` |
| [latexdiff](https://github.com/ftilmann/latexdiff/blob/master/README.md#L12-L20) | 对照两个 LaTeX 源版本，显示增删。 | 同时交付机器可读的源差异与方便阅读的高亮。源码对照不替代实际编译。 | `ebadcfdee842` |
| [Quarto](https://github.com/quarto-dev/quarto-cli/blob/main/README.md#L10-L19) | 渲染包含交叉引用、图表的项目。 | 保留图表脚本、数据来源和渲染版本，检查最终显示的编号和引用。 | `26cae88d5bbe` |

合成演练检验了证据交接、获准差异和只读回查。稿件的科学判断、引用语义和排版仍需逐项核实。
