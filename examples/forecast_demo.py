"""An offline wind-forecasting manuscript plan. All studies and data are fictional. No execution."""
import argparse
import csv
import json
from pathlib import Path

from demo import call, file_sha, save


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def research(root):
    """Two synthetic teaching notes. Do not present the fixtures as real publications."""
    call("research", "init", root / "starter.json", "--mode", "project", "--type", "open",
         "--project", "synthetic-wind", "--study-profile", "wind")
    record = read(root / "starter.json")
    record.update(cutoff="2000-01-01", changes="首次离线演练。", scope="用虚构笔记演示文献并集和表图预算。",
                  constraints="不联网、不训练，不支持真实论文结论。", selection_rule="仅查看本例两份合成笔记。",
                  stop_reason="已核对两份模拟材料。", blind_spots="无真实出版物、权重或实验数据。")
    for i, log in enumerate(record["searches"]):
        log.update(date=record["cutoff"], channel="合成材料", query=["近端误差分解", "近端改善能否外推"][i],
                   outcome="reviewed", notes="仅模拟定位。")
    q = record["questions"][0]
    q.update(question="哪些提前步值得单独检验？", counterexample="近端改善可能伴随远端退步。",
             gap="缺少逐步和跨站验证。", comparison="固定起报与预算，比较整体和每个提前步。",
             minimum_evidence="同一起报、提前步和通道的预测与真值。", recommendation="primary",
             rationale="演示一次训练支持多种输出。", next_step="先展示所有表图和预算。",
             type_reason="本轮只探索误差结构，模型竞争性主张需另立封闭性问题。", links=[])
    s = record["survey"]
    s.update(context="纯合成演练。ToyWind 小时功率，历史 24 h 预测 4 h，只用起报前已知信息。无实际算力分配。",
             scope_note="只有两份虚构材料，未达到真实调研要求。强对手和未来实验仅供演示，不能据此发单。",
             papers=[], checks=[])
    record["sources"] = []
    materials = root / "materials"
    materials.mkdir()
    for n, note in enumerate(("表 1 比较整体误差。图 1 对同一预测逐步拆分。正文另有数据表。",
                              "表 2 比较整体误差，近端与远端方向不同。附表 A1 换站复验，优势未保持。"), 1):
        sid, name = f"S{n}", f"fixture-{n}.md"
        save(materials / name, "虚构实验笔记，仅供软件演练。小时功率，滚动 4 h，统一切分。对照为 Naive，比较原单位 MAE。\n" + note)
        record["sources"].append(dict(id=sid, work_id=f"W{n}", type="paper", title=f"合成笔记 {n}",
            version="演练 v1", locator=name, local_sha256=file_sha(materials / name), access="primary",
            standing="current", decision="include", reason="演练用完整笔记。", evidence=note,
            limitations="无真实出版物。", searches=[f"L{n}"]))
        q["links"].append(dict(source_id=sid, relation="support" if n == 1 else "challenge",
                              position=f"表 {n}", observation=note, applicability="只演示登记和追溯。"))
        s["papers"].append(dict(source_id=sid, publication="模拟原作，未正式发表。",
            data="小时功率，按时间切分，日期未报告。", protocol="滚动 4 h，预算、归一化和种子未报告。",
            metrics="MAE（MW，越低越好），平均绝对误差。", strongest="仅列 Naive，未报告其他模型。",
            comparators=[dict(name="Naive", category="basic", origin="unclear")],
            gains="未报告可配对原值，不复算。", main_tables=[2, 1] if n == 1 else [None, 1],
            appendix_tables=[0, 0] if n == 1 else [1, 1]))

    def check(uid, purpose, evidence):
        s["checks"].append(dict(id=uid, question_id="Q1", purpose=purpose, evidence=[
            dict(source_id=sid, position=pos, design=design, finding=finding, reported=True)
            for sid, pos, design, finding in evidence]))

    check("U1", "整体误差如何变化？", [("S1", "表 1", "固定窗口换模型。", "未给原值。"),
                                    ("S2", "表 2", "固定窗口换模型。", "近远端方向不同。")])
    check("U2", "误差集中在哪些提前步？", [("S1", "图 1", "固定预测拆分提前步。", "未给逐步原值。")])
    check("U3", "换站后是否仍能保持？", [("S2", "附表 A1", "保持模型换站点。", "优势未保持。")])
    check("U4", "模块是否有独立贡献？", [])
    save(root / "record.json", record)
    sent = call("research", "export", root / "record.json", root / "research", "--materials", materials)
    save(root / "sender.json", sent)
    call("research", "verify", root / "research", "--sha256", sent["handoff_sha256"],
         "--materials", materials, "--case", root / "intake", "--ref", "SIMULATED-intake")


def fill(folder):
    d = read(folder / "design.json")
    guide = read(folder / "forecast-guide.json")
    seeds = guide["paired_seeds"]
    d.update(changes="合成演练只编制验证段运行清单，后续测试和消融单独估算。",
             inputs=[dict(path="inputs/config.json", purpose="合成验证协议，无可执行入口。"),
                     dict(path="inputs/paperrelay-windows.csv", purpose="两个合成窗口，验证段可读起报前历史。"),
                     dict(path="inputs/paperrelay-forecast.json", purpose="仅用验证段选择底座的规则。")])
    definitions = {"MAE": "平均绝对误差", "RMSE": "均方误差的平方根", "MSE": "均方误差"}
    leads = {f"MAE_{i}h": f"提前 {i} 小时的平均绝对误差" for i in range(1, 5)}
    d["metrics"] = [dict(id=k, definition=v, direction="lower", unit="MW²" if k == "MSE" else "MW",
                         aggregation="逐窗等权，再按种子等权", na_codes=[], atol="1e-8", rtol="0")
                    for k, v in {**definitions, **leads}.items()]
    rules = dict(data="ToyWind 按时序 70/10/20 切分，标签整窗归段。预处理只拟合训练段。",
                 selection="只比较验证集 MAE，平局看 RMSE 和种子稳定性。", budget="本轮每配置每种子拟合一次，不调参。",
                 test="本轮不读测试。冻结结构、对手和消融并另行预审后，才统一测试。")
    q = d["questions"][0]
    q.update(decision="plan", reason="展示对齐起报和逐提前步误差的计划。")
    e = q["experiments"][0]
    e.update(design="同一窗口比较基线与逐提前步误差。", data_policy=rules["data"],
             selection=dict(mode="fixed", split=None, rule=rules["selection"]), seed_policy="independent",
             pairing="随机方法同种子。确定性仅拟合一次，按起报、提前步和序列配对。",
             analysis="每套数据先汇总种子，逐步与整体均保留。", acceptance="按起报复算，保留不利结果。", groups=[])
    e["target"].update(location="附表 A1、图 1", claim="验证误差随提前步如何变化？")
    e["evidence_checks"][0].update(paths=[f["path"] for f in e["files"]],
                                   verify="复查时间边界，按起报、提前步和通道配对，反归一化后复算。")
    methods = []
    for family, pool in guide["baselines"].items():
        for m in pool:
            basic = family in ("statistical", "machine_learning")
            fixed = family == "statistical" or m in ("Linear", "Ridge", "SVR", "GRNN")
            repeat = ["none"] if fixed else seeds
            methods.append(dict(id=m, name=m, category="basic" if basic else "deep",
                                role="base" if m == "Transformer" else "opponent", detail="统一输入窗口"))
            e["groups"].append(dict(id="G" + str(len(methods)), method=m, dataset="ToyWind", split="validation",
                config="inputs/config.json", seeds=repeat, pilot_seeds=repeat[:1] if m in ("Naive", "Transformer") else [],
                metrics=list(definitions) + list(leads), run_n="*", aggregate_n="seeds"))
    strong = ["DemoStrongA", "DemoStrongB", "DemoStrongC"]
    methods.extend(dict(id=m, name=m, role="opponent", category="strong", detail="模拟外部对照") for m in strong)
    methods += [dict(id="Full", name="完整模型", role="candidate", category="other", detail="待定组合"),
                dict(id="Drop", name="待定变体 i", role="ablation", category="other", detail="移除待定模块 i 后重训")]
    common = dict(kind="train", stage="后续统一评测", horizon="4 h", datasets=["ToyWind"], split="test",
                  seeds=seeds, metrics=list(definitions), folds=1, configs=[1, 1], reuse=0, running=0,
                  basis="仅估算。验证选型后更新，不能据此开跑。")
    rest = ["RNN", "GRU", "LSTM", "TimesNet", "iTransformer"] + strong
    estimates = [dict(common, id="Simple", methods=["Naive", "Ridge"], seeds=["none"]),
                 dict(common, id="Rivals", methods=rest), dict(common, id="Base", methods=["Transformer"]),
                 dict(common, id="Full", methods=["Full"]),
                 dict(common, id="Drop", stage="消融", methods=["Drop"], configs=[1, 3],
                      basis="拟保留 1–3 个可独立移除的模块，分别重训。")]
    d["preview"].update(rules=rules, methods=methods,
        batches=[dict(id="Screen", stage="验证筛选", groups=[g["id"] for g in e["groups"]],
                      horizon="4 h", basis="每组按声明种子拟合，图 1 共用预测。")],
        estimates=estimates, coverage=[
            dict(id="U1", decision="adapt", reason="先验证，后续同任务统一比较。", outputs=["Tab1", "A1"]),
            dict(id="U2", decision="adopt", reason="从同一预测拆分第 1–4 步。", outputs=["Fig1"]),
            dict(id="U3", decision="gap", reason="仅有一站，无法判断跨站泛化。需获准的独立站点。", outputs=[]),
            dict(id="U4", decision="add", reason="逐一移除分支，复用底座和完整模型。", outputs=["Tab2"])],
        outputs=[
            dict(id="Tab1", section="body", kind="main", title="统一测试的预算草案",
                 batches=["Base", "Simple", "Rivals", "Full"], metrics=list(definitions)),
            dict(id="Tab2", section="body", kind="ablation", title="重训消融", batches=["Base", "Drop", "Full"],
                 metrics=list(definitions)),
            dict(id="Fig1", section="body", kind="figure", title="验证段第 1–4 步 MAE", batches=["Screen"], metrics=list(leads)),
            dict(id="A1", section="appendix", kind="table", title="全部基线的验证误差", batches=["Screen"],
                 metrics=list(definitions))])
    save(folder / "filled.json", d)
    (folder / "inputs").mkdir()
    with (folder / "inputs/paperrelay-windows.csv").open("x", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow((folder / "windows.template.csv").read_text(encoding="utf-8").strip().split(","))
        for split, origin, start, end in (("train", "02T00", "01", "08"), ("validation", "07T23", "08", "09")):
            timestamp = f"2000-01-{origin}:00:00Z"
            writer.writerow(["E1", "ToyWind", split, "Turbine1", timestamp, 3600, 24, 4,
                             f"2000-01-{start}T00:00:00Z", f"2000-01-{end}T00:00:00Z",
                             "2000-01-01T00:00:00Z", "2000-01-11T00:00:00Z", timestamp])
    save(folder / "inputs/paperrelay-forecast.json", dict(protocol="1.0", analyses=[
        dict(id="Select", kind="rank", experiment_id="E1", datasets=["ToyWind"], split="validation",
             seeds=seeds, primary="MAE", secondary="RMSE", candidates=guide["baselines"]["transformer"],
             shortlist=guide["transformer_shortlist"])]))
    save(folder / "inputs/config.json", dict(simulated=True, history_hours=24, horizon_hours=4, split="validation",
                                            rules=rules, paired_seeds=seeds))


def build(root):
    root.mkdir(parents=True, exist_ok=False)
    research(root)
    args = [root / "intake", root / "research"]
    materials = ["--materials", root / "materials"]
    folder = root / "design"
    call("planning", "init", *args, folder, "--kind", "train", "--device-policy", "record", *materials)
    fill(folder)
    args.append(folder / "filled.json")
    preview = call("planning", "preview", *args, root / "preview", *materials)
    receipt = call("planning", "build", *args, root / "case", "--inputs", folder / "inputs", *materials)
    checked = call("planning", "verify", *args, root / "case", "--sha256", receipt["plan_sha256"], *materials)
    if checked["preview_sha256"] != preview["preview_sha256"] or receipt["approved"]:
        raise ValueError("expected a reproducible unapproved preview")
    save(root / "plan-sender.json", receipt)
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory")
    print(json.dumps(build(parser.parse_args().output), ensure_ascii=False, indent=2))
