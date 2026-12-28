"""Three miniature, fictitious texts for local format practice. No model calls or PDF downloads."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from contract import exemplars
from contract.common import file_hash, sha

JOURNAL = "Synthetic Methods Journal"
TYPE = "Example article"
TITLES = ["Do rankings change with the reference?", "A closer look at individual groups", "When does a fast method help?"]
SOURCE = {
    "A": ["We ask whether a reference changes the ranking.", "We compare the same estimate with two references.",
          "Only the second comparison favors the candidate."],
    "B": ["An average can hide opposing errors.", "We count misses in each group.",
          "The smaller group accounts for all misses (Table 1)."],
    "C": ["We study the cost of repeated calls.", "We held the batch size fixed.",
          "The gap narrows after warm-up (Fig. 1)."],
}


def sections(pid):
    def unit(code, content, role, purpose, paragraph=1, kind="sentence", **kw):
        return dict(id=pid+"-"+code, type=kind, pages=[1], paragraph=paragraph,
                    form="original" if kind == "sentence" else "transcription",
                    content=content, role=role, purpose=purpose, **kw)

    if pid == "A":
        intro = unit("S1", "We ask whether a reference changes the ranking.", "将参照选择设为变量", "让排名反转成为可检验的问题")
        method = [unit("S2", "We compare the same estimate with two references.", "说明不变的估计值和两种参照", "排除换了待评估对象的解释"),
                  unit("E1", "d = x − r", "给出差值的符号约定", "让正负号能直接对应领先和落后", kind="equation",
                       label="(1)", symbols="x 为估计，r 为参照，d 为差值，均无量纲", context="沿用 S2 的同一估计，两次只替换 r。")]
        result = [unit("S3", "Only the second comparison favors the candidate.", "并列差值的两种方向", "限定该候选领先的条件")]
    elif pid == "B":
        intro = unit("S1", "An average can hide opposing errors.", "提出汇总方式的风险", "给分组检查提供动机")
        method = [unit("S2", "We count misses in each group.", "指定按组统计漏检", "让读者能核对表格的分母")]
        result = [unit("S3", "The smaller group accounts for all misses (Table 1).", "指出错误集中在哪一组", "提示总分不能代替分组评价"),
                  unit("T1", "两行列出小组与大组，列为样本数与漏检数，越少漏检越好。", "展示各组的计数依据", "区分错误数和错误比例",
                       kind="table", label="Table 1", caption="Misses by group", caption_style="指标在前，分组变量在后。",
                       note="Counts refer to one pass.", first_call="B-S3")]
    else:
        intro = unit("S1", "We study the cost of repeated calls.", "把成本限定为重复调用", "提示单次延迟与累积耗时可能有不同答案")
        method = [unit("S2", "We held the batch size fixed.", "固定批量大小", "使各次计时可比")]
        result = [unit("S3", "The gap narrows after warm-up (Fig. 1).", "指出曲线差距收窄的位置", "防止将冷启动差距外推到稳定阶段"),
                  unit("F1", "横轴为调用序号，纵轴为毫秒，实线与虚线区分两种方法。", "呈现预热前后的差异", "帮助判断计时是否包括首次调用",
                       kind="figure", label="Fig. 1", caption="Latency over calls", caption_style="点明响应指标及随调用次数变化的方向。",
                       note="未给误差带。", first_call="C-S3")]
    return [dict(heading=title, units=units) for title, units in
            zip(("Abstract", "1 Methods", "2 Results"), ([intro], method, result))]


def sample():
    inventory = dict(mode="synthetic", journal=JOURNAL, article_type=TYPE, papers=[])
    analyses = []
    for i, pid in enumerate("ABC"):
        plan = []
        for j, (heading, part) in enumerate(zip(("Abstract", "1 Methods", "2 Results"), ("abstract", "method", "results"))):
            plan.append(dict(heading=heading, kind=part, sentences=1, algorithms=[],
                             text_sha256=sha(SOURCE[pid][j].encode("utf-8")),
                             equations=["(1)"] if pid == "A" and j == 1 else [],
                             figures=["Fig. 1"] if pid == "C" and j == 2 else [],
                             tables=["Table 1"] if pid == "B" and j == 2 else []))
        inventory["papers"].append(dict(id=pid, title=TITLES[i], journal=JOURNAL, article_type=TYPE,
            authors="Simulated author " + pid, year=2025, doi="10.0000/example-" + pid,
            source=f"https://example.invalid/{pid}", edition="Synthetic teaching excerpt",
            rights="Original synthetic example", why=("说明对照的切换", "对照分组错误", "比较计时条件")[i],
            pages=1, sha256=sha(("no pdf " + pid).encode()), exclusions="合成微型范例，仅有三个小节。", sections=plan))
        analyses.append(dict(id=pid, sections=sections(pid)))
    lessons = [dict(move="把决定可比性的条件放在结果前面", refs=["A-S2", "B-S2", "C-S2"],
                    limit="一次计时和分组漏检不适用同一种分母。", target="合成稿方法段",
                    adaptation="说明比较中固定的输入和变化的参数。", evidence="用本稿参数记录，不能迁移范例数值。")]
    return inventory, dict(papers=analyses, lessons=lessons)


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")


def main(dest):
    dest.mkdir(parents=True, exist_ok=False)
    book, study = sample()
    inventory = dest/"inventory.json"
    save(inventory, book)
    study["inventory_sha256"] = file_hash(inventory)
    save(dest/"study.json", study)
    result = exemplars.run(argparse.Namespace(inventory=inventory, study=dest/"study.json",
                                               pdf_dir=None, report=dest/"reading.md"))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    main(parser.parse_args().dest)
