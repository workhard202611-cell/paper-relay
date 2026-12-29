"""A fictitious bilingual paper. No private manuscripts, real experiments, network calls or approvals."""
import argparse
import json
from pathlib import Path

import exemplars_demo as sources
from contract import alignment
from contract.common import file_hash, sha


def readings():
    book, study = sources.sample()
    # The primary article expands its context in sentence two. The writer moves its mechanism earlier.
    intro = [
        ("Transit planners assess whether a timetable shortens passenger journeys.",
         "交代交通规划者的任务", "让读者知道为什么要评价时间变化"),
        ("Commuters increasingly consult journey planners before leaving home.",
         "补充出行工具的普及", "说明服务涉及哪些使用者"),
        ("The choice of reference determines how a time saving is measured.",
         "解释参照的作用", "指出一个足以改变判断的技术选择"),
    ]
    units = [dict(id=f"A-I{i}", type="sentence", pages=[1], paragraph=1, form="original",
                  content=t, role=r, purpose=p) for i, (t, r, p) in enumerate(intro, 1)]
    book["papers"][0]["sections"].insert(1, dict(heading="Introduction", kind="introduction",
        sentences=len(units), text_sha256=sha("\n".join(u["content"] for u in units).encode()),
        equations=[], figures=[], tables=[], algorithms=[]))
    study["papers"][0]["sections"].insert(1, dict(heading="Introduction", units=units))
    return book, study


# Each row contains one checked sentence or one separately identified object.
def example():
    counts = "合成计数表。两条规则都评估相同的 20 个时段，其中 4 个时段有漏水。"
    delta = "合成表 1。常规规则漏报 2 次、误报 1 次，候选规则漏报 1 次、误报 4 次。"
    setup = "合成方法记录。候选规则的报警阈值更低，时段和标签不变。"
    return [
        ("Abstract", "摘要", "abstract", "说明更换报警规则要同时考虑两类错误", [
            ("We compared two leak alarms on the same 20 intervals.",
             "我们在相同的 20 个时段比较两种漏水报警规则。", "比较任务", "交代评价对象和范围", "下一句报告两种后果",
             "A-S2", "把固定比较对象的做法移到摘要。", counts),
            ("Lowering the threshold prevented one miss and added three false alarms.",
             "降低阈值减少了 1 次漏报，同时增加了 3 次误报。", "概括结果", "读者能同时看到收益和代价", "引出哪种规则更适合使用者",
             "A-S3 B-S1", "并列方向相反的两类变化，采用本稿计数。", delta)]),
        ("1 Introduction", "1 引言", "introduction", "让读者从供水巡检的需要理解阈值的作用", [
            ("Water utilities monitor distribution pipes for leaks.",
             "供水单位需要监测配水管道是否漏水。", "领域背景", "说明谁在做何种判断", "由监测任务引出报警机制",
             "A-I1", "借鉴首句的任务定位，用本稿的供水场景。", "合成方案第 1 节，目标为配水管道漏水检测。"),
            ("An alarm threshold determines when a pressure drop triggers an inspection.",
             "报警阈值决定压力下降到什么程度会触发巡检。", "技术机制", "指出可以改变的具体条件", "承接监测对象，下一句解释调整的代价",
             "A-I3", "按示例作者要求把第三句的机制说明前移。范文第二句仍在讲普及，本稿没有相应调查。", setup),
            ("A lower threshold could also send crews to pipes that need no repair.",
             "降低阈值也可能让巡检人员前往无需修理的管道。", "提出风险", "解释为何只看漏报不足以选型", "把误报警的后果带入研究问题",
             "", "巡检负担是本稿问题，独立交代。", "合成方案将无漏水却触发巡检记为误报。"),
            ("How many extra inspections accompany each avoided miss?",
             "每避免一次漏报会带来多少次额外的无效巡检？", "研究问题", "限定需要回答的数量关系", "由取舍转向计数方法",
             "A-S1", "把选择问题写成能由已有计数回答的问句。", delta)]),
        ("2 Methods", "2 方法", "method", "先给计数单位，再定义指标方向", [
            ("We scored both rules on four intervals with leaks and sixteen without.",
             "两条规则都在有漏水的 4 个时段和无漏水的 16 个时段上评分。", "固定输入", "说明两条规则使用同一批时段", "给出公式中漏报数的分母",
             "B-S2 C-S2", "借用分组计数和固定输入的组织方法。", counts),
            ("Δm = misses at baseline − misses at the lower threshold",
             "Δm = 常规阈值下的漏报数 − 较低阈值下的漏报数", "指标定义", "明确正值表示漏报减少", "为结果中的差值提供方向",
             "A-E1", "保留本稿的差值定义和单位，符号方向由本稿决定。", "合成方法第 2 节，计数单位为漏报时段。", "equation")]),
        ("3 Results", "3 结果", "results", "将实际计数、表题和图示联系起来", [
            ("The new rule missed one leak instead of two and raised four false alarms instead of one (Table 1, Fig. 1).",
             "新规则的漏报数从 2 次降至 1 次，误报数从 1 次升至 4 次（表 1、图 1）。", "分别报告两类错误", "读者能核算每项差值",
             "从指标定义进入计数表", "B-S3 C-S3", "同句引向表格精确值和图中变化。", delta),
            ("Table 1. Misses and false alarms by rule over 20 intervals.",
             "表 1　按规则列出 20 个时段中的漏报数与误报数。", "表题", "指明行、列和计数范围", "补全正文没有重复的总量",
             "B-T1", "借鉴表题中说明计数对象的做法。", counts, "table"),
            ("Fig. 1. Changes in error counts relative to the usual threshold.",
             "图 1　相对于常规阈值的两类错误数变化。", "图注", "指明图的参照和纵轴单位", "让读者从绝对次数转到相对变化",
             "C-F1", "沿用交代参照的写法，图的实际单位为次数。", delta, "figure")]),
        ("4 Discussion", "4 讨论", "discussion", "交代从计数到选择还缺少的信息", [
            ("Choosing a rule also requires knowing the relative costs of misses and unnecessary inspections.",
             "选择规则还需知道漏报与无效巡检的相对成本。", "适用边界", "解释为何无法从次数直接推导经济价值",
             "限定下一节的回答", "", "独立说明本稿没有测量成本。", "合成材料只记录事件次数，未记录成本。")]),
        ("5 Conclusion", "5 结论", "conclusion", "按原问题和适用范围作答", [
            ("In these intervals, avoiding one miss required three additional unnecessary inspections.",
             "在这些时段中，每避免一次漏报，需增加 3 次无效巡检。", "回答问题", "让读者知道取舍的大小",
             "回到引言最后一问", "A-S3", "先限定范围，再报告本稿取舍。", delta)]),
        ("Declaration", "声明", "other", "保留已核定的说明", [
            ("This teaching example uses fictional observations.",
             "教学示例使用虚构的观测记录。", "资料性质", "防止把演练当作研究成果", "限定全篇的使用场合",
             "", "保留原说明。", "演练作者提供的合成数据说明。", "declaration")]),
    ]


def main(dest):
    dest.mkdir(parents=True, exist_ok=False)
    book, study = readings()
    sources.save(dest/"inventory.json", book)
    study["inventory_sha256"] = file_hash(dest/"inventory.json")
    sources.save(dest/"study.json", study)
    samples = example()
    for side, filename in enumerate(("reading.txt", "zh.txt")):
        content = ["# " + block[side] + "\n" + "\n".join(row[side] for row in block[4]) for block in samples]
        (dest/filename).write_text("\n\n".join(content) + "\n", encoding="utf-8")
    args = argparse.Namespace(inventory=dest/"inventory.json", study=dest/"study.json", pdf_dir=None,
                              reading=dest/"reading.txt", translation=dest/"zh.txt", source=None,
                              mapping=dest/"mapping.draft.json", init=True, report_dir=None)
    alignment.run(args)
    record = json.loads(args.mapping.read_text(encoding="utf-8"))
    record.update(primary="A", stage="proposal", scope="full",
                  scope_note="微型合成稿从摘要到声明。图表用题注和独立计数演示，图面另查。示范精读与改写，不构成实验。",
                  absences=dict(background="背景并入引言。", supplement="合成稿没有附录。", algorithm="未设置算法框。"))
    for group, (_, _, part, task, sample) in zip(record["groups"], samples):
        group.update(task=task, part=part)
        for u, (_, _, role, purpose, bridge, refs, reason, evidence, *kind) in zip(group["units"], sample):
            action = "adapt" if refs else ("retain" if kind else "original")
            u.update(type=kind[0] if kind else "sentence", role=role, purpose=purpose, bridge=bridge,
                     action=action, refs=refs.split(), reason=reason, evidence=evidence)
    args.mapping = dest/"mapping.json"
    sources.save(args.mapping, record)
    args.init, args.report_dir = False, dest/"report"
    return alignment.run(args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    print(json.dumps(main(parser.parse_args().dest), ensure_ascii=False, indent=2))
