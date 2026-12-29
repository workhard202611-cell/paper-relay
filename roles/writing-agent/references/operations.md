# 写作端操作

先读[论文表述与改后复审](../../../protocols/v1/prose.md)。可运行 `python3 -B tools/relay.py writing lint 原稿.md` 做只读诊断。提案及改稿均会核对新增表述，净稿交独立审稿人逐项复核。

已定目标期刊时，在写作目录外的私有研究笔记中先用 `writing exemplars` 核对精读，再用 [`writing align`](../../../protocols/v1/sentence-alignment.md) 关联本稿每个复核单元。把写作理由和证据编号带回下面的提案。部分获准时，根据真正生成的净稿另建对照，不把未采用的建议写成成果。运行器或外部执行方只能在本单许可和材料范围内工作。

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
      "reason": "用合成样例的独立核算值替代笼统判断。"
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
