# 写作端操作

先读[论文表述与改后复审](../../../protocols/v1/prose.md)。可运行 `python3 -B tools/relay.py writing lint 原稿.md` 做只读诊断。提案及改稿均会核对新增表述，净稿交独立审稿人逐项复核。

新稿和 `writing lint` 默认按英文稿检查。中文原稿用 `writing lint 原稿.md --manuscript-language zh`，双语用 `both`。独立提案时在 `writing propose` 指定[稿件语种](../../../protocols/v1/writing.md#稿件语种)。下方 `humanizer --language` 仅选择校读资源。

已定目标期刊时，在写作目录外的私有研究笔记中先用 `writing exemplars` 核对精读，再用 [`writing align`](../../../protocols/v1/sentence-alignment.md) 关联本稿每个复核单元。把写作理由和证据编号带回下面的提案。部分获准时，根据真正生成的净稿另建对照，不把未采用的建议写成成果。运行器或外部执行方只能在本单许可和材料范围内工作。

## 对照润色前后

每轮定稿建议前按[最后一轮语言润色](final-polish.md)读取匹配语种的规则，实际通读和编辑。以下命令不联网、不改稿。第一条核验技能与许可，第二条比较同一语种的两版文字。请将路径换成已有的私有文本。

```sh
python3 -B tools/relay.py writing humanizer --language both
python3 -B tools/relay.py writing humanizer --language en --compare workspace/before.md workspace/after.md
```

- `--language` 可选 `en`、`zh`、`both`，默认两份规则。`HUMANIZER_READY` 表示指定的本地规则和许可文件与登记版本一致。运行器的只读写作人直接按 `request.json` 导航，不代跑命令。
- `--compare` 只比较语言润色前后的拟稿。两份文本须是同一后缀的 UTF-8 `.md`、`.txt` 或 `.tex`。双语各比一次。Word 或多文件工程可在私有工作区按相同范围导出阅读副本，另行核对域、排版和附件。不要把中间稿附进正式回件。
- `POLISH_COMPARED` 返回两份文件摘要、变更提示 `flags` 与表述规则 `prose_rules`，不输出原文。`first_differences` 按出现顺序列出每类首个不一致处的行号。一侧没有对应项时该侧为 `null`。提示涵盖常见数字及单位、引文、限定、引语、公式、代码与交叉引用。
- `NO_MATCH` 返回 0，`REVIEW` 或 `REVISE` 返回 3，输入或技能校验错误返回 2。规则可能漏报主客体对换、复杂公式、隐含的因果增强等变化，也可能提示等义改写。仍须回看实际句子和证据。程序不评定作者身份或润色质量。

## 正式交件

在仓库根目录执行。`PACKET` 指向审稿人交出的 `writing.json`，`WRITING_SHA` 来自单独保存的可信回执，`WRITER` 为该文件指定的写作人。`BASE` 为独立写作目录。各次输出使用新目录。

```sh
python3 -B tools/relay.py writing check "$PACKET" --sha256 "$WRITING_SHA" --writer "$WRITER"
```

核对 `available` 与 `held_targets`。只给可用目标提建议。先准备 UTF-8 原稿 `MANUSCRIPT` 和 `EDITS` 文件。单文件支持 `.md`、`.txt`、`.tex`。下例仅展示合成数据的字段，真实数值和 ID 必须对应交接单。

```json
{
  "edits": [
    {
      "id": "C01",
      "location": "Results, paragraph 1",
      "target_id": "T1",
      "cell_ids": ["FA-Acc", "FB-Acc"],
      "before": "Accuracy was high.",
      "after": "Accuracy was 85% on benchmark A and 90% on benchmark B.",
      "reason": "以两个模拟基准的核算值替代笼统判断，分别写出各自准确率，保留基准与数值的对应关系。"
    }
  ]
}
```

每条建议只关联一个获准目标，列出该句所需的所有单元。原文须唯一出现，各处互不重叠。新稿将下列两条命令的 `--manuscript "$MANUSCRIPT"` 都换成 `--new md`、`--new tex` 或 `--new txt`。各项 `before` 为空字符串，按顺序提交新段落。

```sh
python3 -B tools/relay.py writing propose "$PACKET" "$BASE/request" \
  --sha256 "$WRITING_SHA" --writer "$WRITER" --round-id W01 \
  --manuscript "$MANUSCRIPT" --edits "$EDITS"
```

作者核对 `proposals.md`。复制 `authorization.draft.json`，保留 `binding`，填写真实依据 `author_ref`、UTC 时间 `approved_at` 和全部 ID 的实际决定，取值为 `APPROVED`、`DEFERRED`、`REJECTED`、`UNANSWERED`。使用回复原件和另行确认的摘要。不得用空表代替许可。

```sh
python3 -B tools/relay.py writing revise "$PACKET" "$BASE/round-01" \
  --sha256 "$WRITING_SHA" --writer "$WRITER" --round-id W01 \
  --manuscript "$MANUSCRIPT" --edits "$EDITS" \
  --authorization "$AUTHORIZATION" --authorization-sha256 "$AUTH_SHA"
```

有批准项才生成修改稿。保留 `clean` 同后缀副本、`highlight.html`、`changes.diff`、`proof.json`。实际检查差异后连同本轮原稿、建议及作者记录交给[独立审稿人](../../paper-review-agent/references/operations.md)。下一轮以经核对的上轮净稿为基准，换新编号并重新授权。跨文件、Word、图表与版面处理参见[编辑手册](manuscript.md)。
