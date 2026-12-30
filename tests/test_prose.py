"""Reject rhetorical self-defence without deleting legitimate caveats or moving scientific goalposts."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from test_review_agent import call, file_hash, write
from contract import manuscript, prose, revisions
from contract.common import Invalid, sha
from contract.research_io import encoded
from review_demo import now


class ProseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "draft.md"
        self.source.write_text("We report the results.", encoding="utf-8")
        self.packet = dict(project="study", author="a", reviewer="r", writer="w", reviewed_at="2020-01-01T00:00:00Z",
                           plan_sha256="1"*64, archive_sha256="2"*64, review_sha256="3"*64,
                           targets={"T": dict(cells={"F": {}}, scope="test sample")})
        self.args = SimpleNamespace(new=None, manuscript=self.source, action="propose", sha256="4"*64,
                                    round_id="W01", edits=self.root/"edits.json", authorization=self.root/"auth.json")

    def proposal(self, before, after, reason="Compare measured values on the provided task."):
        write(self.args.edits, dict(edits=[dict(id="C1", location="Results", target_id="T",
              cell_ids=["F"], before=before, after=after, reason=reason)]))
        return revisions.render(self.packet, self.args, propose=True)

    def revise(self, files):
        auth = json.loads(files["authorization.draft.json"])
        auth.update(author_ref="SIMULATED", approved_at=now(), decisions={"C1": "APPROVED"})
        write(self.args.authorization, auth)
        self.args.authorization_sha256 = file_hash(self.args.authorization)
        self.args.action = "revise"
        return revisions.render(self.packet, self.args)

    def assessment(self, proof):
        draft = manuscript.template(proof, "R4")
        draft.update(reviewed_at=now(), decision="PASS")
        draft["checks"] = {key: "SIMULATED · reviewed " + key for key in draft["checks"]}
        return draft

    def test_explicit_rebuttal_and_preemption_rejected_in_both_languages(self):
        for phrase in ("To preempt reviewer concerns, we ran the model.",
                       "In order to avoid criticism from the reviewers, we ran the model.",
                       "To avoid potential reviewer\ncriticism, we ran the model.",
                       "This limitation does not diminish our contribution.",
                       "We thank the reviewer for this suggestion.",
                       "为了避免审稿人的质疑，我们补充了对照。", "上述局限并不影响本文的核心贡献。",
                       "为打消审稿人的潜在疑虑，我们特此声明。"):
            with self.subTest(phrase=phrase), self.assertRaises(Invalid):
                self.proposal("We report the results.", phrase)
        self.assertFalse(self.args.authorization.exists())

    def test_new_draft_cannot_bypass_screening(self):
        self.args.new = "tex"
        with self.assertRaisesRegex(Invalid, "PREEMPT"):
            self.proposal("", "To preempt reviewer objections, we evaluated both models.")

    def test_new_manuscript_defaults_to_english_not_the_language_of_notes(self):
        self.args.new = "md"
        for passage in ("本文比较两个模型。", "# Results\n\n**表 1** 两个模型的误差",
                        "Abstract: We evaluated both models.\n\n本文比较 CNN 和 LSTM 的误差。"):
            with self.subTest(passage=passage), self.assertRaisesRegex(Invalid, "MANUSCRIPT_LANGUAGE"):
                self.proposal("", passage)
        body = "We evaluated both models at 北京 station."
        status, files = self.proposal("", body, "同一站点的同一测试期。")
        self.assertEqual(status["binding"]["manuscript_language"], "en")
        proof, output = self.revise(files)
        self.assertEqual(proof["binding"], status["binding"])
        self.assertEqual(output["clean.md"], body.encode())

    def test_explicit_chinese_bilingual_and_existing_chinese_source(self):
        for language in ("zh", "both"):
            self.args.new = "md"
            self.args.manuscript_language = language
            passage = "本文比较两个模型。" + ("\nWe evaluated both models." if language == "both" else "")
            _, files = self.proposal("", passage)
            proof, _ = self.revise(files)
            self.assertEqual(proof["binding"]["manuscript_language"], language)
        self.args.new = self.args.manuscript_language = None
        self.source.write_text("这是原有的中文稿。", encoding="utf-8")
        _, files = self.proposal("这是原有的中文稿。", "本文比较两个模型。")
        self.assertEqual(self.revise(files)[1]["clean.md"].decode(), "本文比较两个模型。")

    def test_lint_flags_chinese_body_below_english_abstract(self):
        self.source.write_text("Abstract: We evaluated two models.\n\n我们比较了两种模型。", encoding="utf-8")
        code, result = call("writing", "lint", self.source)
        self.assertEqual((code, result["screen"]), (3, "REVISE"))
        hit = result["findings"]["P001"]
        self.assertEqual((hit["rule"], hit["location"]), ("MANUSCRIPT_LANGUAGE", "line 3"))
        self.assertEqual(call("writing", "lint", self.source, "--manuscript-language", "both")[0], 0)

    def test_legacy_authorization_replays_without_adding_new_fields(self):
        self.args.new = "txt"
        self.args.manuscript_language = "zh"
        _, files = self.proposal("", "本文比较两个模型。")
        draft = json.loads(files["authorization.draft.json"])
        del draft["binding"]["manuscript_language"]
        files["authorization.draft.json"] = encoded(draft)
        proof, output = self.revise(files)
        self.assertEqual(proof["binding"], draft["binding"])
        self.assertEqual(proof["prose"], {})
        self.assertEqual(output["clean.txt"].decode(), "本文比较两个模型。")

    def test_caveats_and_negative_results_are_not_automatic_failures(self):
        for passage in ("The study was observational. The association does not establish causality.",
                        "M10 outperformed our model on all five metrics.",
                        "The confidence interval includes zero. Generalization remains untested.",
                        "The model may be sensitive to the choice of seed.",
                        "独立测试集只覆盖两个中心。A 组的差异不显著，跨中心泛化尚未验证。",
                        "We thank the reviewers for their helpful feedback."):
            self.assertEqual(prose.inspect(passage), {}, passage)

    def test_cli_is_read_only_and_distinguishes_soft_hard_and_empty(self):
        for contents, screen, code in (("结果可能在一定程度上或许成立。", "REVIEW", 3),
                                        ("To preempt reviewer concerns, we add a note.", "REVISE", 3),
                                        ("We evaluated two datasets.", "NO_MATCH", 0)):
            self.source.write_text(contents, encoding="utf-8")
            digest = file_hash(self.source)
            result, obj = call("writing", "lint", self.source, "--manuscript-language", "both")
            self.assertEqual((result, obj["screen"]), (code, screen))
            self.assertEqual(file_hash(self.source), digest)
            self.assertTrue(obj["independent_review_required"])

    def test_bilingual_review_signals_are_not_automatic_deletions(self):
        for phrase, code in (("Due to time constraints, we stopped.", "JUSTIFICATION"),
                             ("Our method achieves a new state-of-the-art.", "OVERCLAIM"),
                             ("This is a groundbreaking method.", "OVERCLAIM"),
                             ("It may possibly vary.", "HEDGES"), ("本文并不声称适用于全部患者。", "DISCLAIMER"),
                             ("We do not claim a causal effect.", "DISCLAIMER"),
                             ("We make no claims about other cohorts.", "DISCLAIMER"),
                             ("“为避免审稿人的质疑”是本研究的语言学样例。", "PREEMPT")):
            found = prose.inspect(phrase)["P001"]
            self.assertEqual((found["level"], found["rule"]), ("REVIEW", code))

    def test_detect_numeric_changes_next_to_chinese_text_and_new_estimates(self):
        for old, new in (("覆盖15例，准确率70％。", "覆盖16例，准确率71％。"),
                         ("A 组超过 B 组。", "A 组超过 B 组20%。"),
                         ("准确率为84.1%。", "准确率为84%。")):
            signals = prose.proposed("C1", dict(before=old, after=new))
            self.assertIn("VALUE_CHANGE", {h["rule"] for h in signals.values()})
        self.assertEqual(prose.NUMBERS.findall("方法M10与M20在两个数据集上比较。"), [])

    def test_flags_survive_approval_and_r4_must_decide_each_one(self):
        before = "Only 15 sites were assessed [2]."
        self.source.write_text(before, encoding="utf-8")
        status, files = self.proposal(before, "We evaluated 12 sites.")
        self.assertEqual({h["rule"] for h in status["screening"]["C1"].values()},
                         {"VALUE_CHANGE", "CITATION_CHANGE", "SCOPE_CHANGE"})
        proof, _ = self.revise(files)
        draft = self.assessment(proof)
        with self.assertRaises(Invalid):
            manuscript.assess(proof, encoded(draft), "R4")
        for reply in draft["prose"].values():
            reply.update(action="RETAIN", reason="SIMULATED · checked the eligibility log and revised source table.")
        self.assertEqual(manuscript.assess(proof, encoded(draft), "R4")["decision"], "PASS")
        for field, value in (("reason", "ok"), ("signal", {}), ("action", "CLEAR")):
            invalid = copy.deepcopy(draft)
            invalid["prose"]["P001"][field] = value
            with self.assertRaises(Invalid):
                manuscript.assess(proof, encoded(invalid), "R4")
        draft["prose"].pop("P001")
        with self.assertRaises(Invalid):
            manuscript.assess(proof, encoded(draft), "R4")

    def test_defence_left_elsewhere_in_manuscript_requires_a_writing_issue(self):
        self.source.write_text("We report the results.\n为避免审稿人质疑，补充此处说明。", encoding="utf-8")
        _, files = self.proposal("We report the results.", "We measured the validation loss.")
        proof, _ = self.revise(files)
        form = self.assessment(proof)
        flagged = form["prose"]["P001"]
        self.assertEqual(flagged["signal"]["location"], "line 2")
        flagged.update(action="RETAIN", reason="SIMULATED · keep this sentence unchanged.")
        with self.assertRaisesRegex(Invalid, "defensive text"):
            manuscript.assess(proof, encoded(form), "R4")
        flagged.update(action="REVISE", issue_id="I1")
        with self.assertRaises(Invalid):
            manuscript.assess(proof, encoded(form), "R4")
        issue = dict(id="I1", owner="planning", location="line 2", observed="reviewer address",
                     expected="study design", remedy="give the study rationale", retest="read the revised context")
        form.update(decision="REVISE", issues=[issue])
        with self.assertRaises(Invalid):
            manuscript.assess(proof, encoded(form), "R4")
        issue["owner"] = "writing"
        self.assertEqual(manuscript.assess(proof, encoded(form), "R4")["decision"], "REVISE")
        with self.assertRaisesRegex(Invalid, "R4 has unresolved"):
            r5 = manuscript.template(proof, "R5", sha(encoded(form)))
            manuscript.assess(proof, encoded(r5), "R5", encoded(form))

    def test_no_keyword_hits_cannot_replace_semantic_review(self):
        _, files = self.proposal("We report the results.", "We evaluated the specified sites.")
        proof, _ = self.revise(files)
        valid = self.assessment(proof)
        for key in ("directness", "evidence_boundaries"):
            draft = copy.deepcopy(valid)
            draft["checks"].pop(key)
            with self.assertRaises(Invalid):
                manuscript.assess(proof, encoded(draft), "R4")
        valid["checks"]["directness"] = valid["checks"]["evidence_boundaries"]
        with self.assertRaises(Invalid):
            manuscript.assess(proof, encoded(valid), "R4")
