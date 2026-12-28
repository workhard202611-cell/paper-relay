"""Research-side evidence checks. No search, model calls, or execution of source material."""
import re
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from . import benchmarks, survey
from .common import (
    VERSION, digest, fields, file_hash, ident, index, require, rows, safe, text,
    sha, unique_ids,
)
from .plan import check_brief, info

MODES = ("topic", "project", "update")
PURPOSES = ("discovery", "challenge", "followup", "local", "sota")
OUTCOMES = ("reviewed", "empty", "blocked")
ACCESS = ("primary", "abstract", "metadata", "unavailable")
STANDING = ("current", "uncertain", "superseded", "retracted")
SCREEN = ("include", "lead", "exclude", "duplicate")
RELATIONS = ("support", "challenge", "context", "lead")
TYPES = ("paper", "data", "software", "other")
QUERY_FIELDS = "id date purpose channel query outcome notes"
SOURCE_FIELDS = ("id work_id searches type title version locator local_sha256 access "
                 "standing decision reason evidence limitations")
LEGACY_QUESTION = ("id question counterexample gap comparison minimum_evidence "
                   "recommendation rationale blockers challenge_searches next_step links")
QUESTION_FIELDS = LEGACY_QUESTION + " " + benchmarks.TYPING
APPRAISAL_FIELDS = "closest_sources contribution overlap difference resources risk stop_if"
CONTRIBUTIONS = {"hypothesis": "待检验的新假设", "extension": "已有工作扩展",
                 "replication": "复现或稳健性核查", "unresolved": "贡献尚待核实"}
LINK_FIELDS = "source_id relation position observation applicability"
RECORD_FIELDS = ("protocol project mode revision previous_record_sha256 changes scope "
                 "constraints cutoff selection_rule stop_reason blind_spots searches "
                 "sources questions")


def blank(project, mode, question_type="", assess=False):
    """Empty starter, never silently mark a paper as read or a question as ready."""
    def empty(names):
        return dict.fromkeys(names.split(), "")

    s = empty(SOURCE_FIELDS)
    s.update(id="S1", work_id="W1", searches=["L1"], local_sha256=None)
    q = empty(QUESTION_FIELDS)
    q.update(id="Q1", question_type=question_type,
             benchmarks=[benchmarks.draft(n) for n in (1, 2)] if question_type == "closed" else [],
             blockers=[], challenge_searches=["L2"],
             links=[dict(empty(LINK_FIELDS), source_id="S1")])
    if assess:
        q["appraisal"] = dict(empty(APPRAISAL_FIELDS), closest_sources=[])
    queries = [dict(empty(QUERY_FIELDS), id="L1",
                    purpose="local" if mode == "project" else "discovery"),
               dict(empty(QUERY_FIELDS), id="L2", purpose="challenge")]
    if question_type == "closed":
        queries.extend(dict(empty(QUERY_FIELDS), id=f"L{n}", purpose="sota") for n in (3, 4))
    return dict(protocol=VERSION, project=ident(project, "project"), mode=mode,
                revision=1, previous_record_sha256=None, changes="", scope="", constraints="",
                cutoff="", selection_rule="", stop_reason="", blind_spots="",
                searches=queries, sources=[s], questions=[q])


def revision_draft(project, previous, raw):
    """Carry forward provenance, but require a fresh decision for every old question."""
    fields(previous, record_fields(previous), "previous record")
    require(previous["protocol"] == VERSION and previous["project"] == ident(project, "project"),
            "previous record is for a different project or protocol")
    n = previous["revision"]
    require(type(n) is int and n > 0, "invalid previous revision")
    for q in rows(previous["questions"], "previous questions", optional=True):
        if isinstance(q, dict) and set(q) == set(LEGACY_QUESTION.split()):
            q.update(question_type="", type_reason="", benchmarks=[])
        fields(q, question_fields(q), "previous question")
        if "appraisal" in q:
            fields(q["appraisal"], APPRAISAL_FIELDS, "previous appraisal")
            q["appraisal"].update(contribution="", difference="")
        q.update(recommendation="", rationale="", challenge_searches=[])
    previous.update(mode="update", revision=n + 1, previous_record_sha256=sha(raw),
                    changes="", cutoff="", stop_reason="", blind_spots="")
    return previous


def day(s, key):
    require(isinstance(s, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", s),
            f"{key}: expected YYYY-MM-DD")
    return date.fromisoformat(s)


def one_of(value, choices, field):
    require(value in choices, f"{field}: expected one of {choices}")


def locator_key(source):
    """Deduplicate exact URLs, DOI aliases or identical file bytes, not similar titles."""
    sid = source["id"]
    locator = source["locator"]
    if source["local_sha256"] is not None:
        safe(locator)
        return "file:" + digest(source["local_sha256"], sid)
    value = locator
    if value.lower().startswith("doi:"):
        value = "https://doi.org/" + value[4:]
    p = urlsplit(value)
    require(p.scheme in ("https", "http") and p.hostname and p.username is None
            and p.password is None and "\\" not in value and not any(c.isspace() for c in value),
            f"{sid}: expected a public URL, doi: identifier or hashed local file")
    secret = {"token", "access_token", "api_key", "apikey", "auth", "signature",
              "x-amz-signature", "x-goog-signature", "password", "sig"}
    require(not any(k.casefold() in secret for part in (p.query, p.fragment)
                    for k, _ in parse_qsl(part, keep_blank_values=True)),
            f"{sid}: remove signed or credential-bearing URL")
    if p.hostname in ("doi.org", "dx.doi.org", "www.doi.org"):
        doi = unquote(p.path).strip("/").casefold()
        require(re.fullmatch(r"10\.[0-9]{4,9}/\S+", doi), f"{sid}: malformed DOI")
        return "doi:" + doi
    return p.netloc.lower() + p.path.rstrip("/") + ("?" + p.query if p.query else "")


def searches(data):
    logs = index(rows(data["searches"], "searches"), "id", "searches")
    cutoff = day(data["cutoff"], "cutoff")
    for lid, log in logs.items():
        fields(log, QUERY_FIELDS, lid)
        info(log, "channel query notes", lid)
        one_of(log["purpose"], PURPOSES, lid + ".purpose")
        one_of(log["outcome"], OUTCOMES, lid + ".outcome")
        require(day(log["date"], lid) <= cutoff, f"{lid}: search after cutoff")
    return logs


def screening(data, logs):
    sources = index(rows(data["sources"], "sources", optional=True), "id", "sources")
    linked, primary, locations = set(), {}, {}
    for sid, s in sources.items():
        fields(s, SOURCE_FIELDS, sid)
        info(s, "title version locator reason evidence limitations", sid)
        one_of(s["type"], TYPES, sid + ".type")
        one_of(s["decision"], SCREEN, sid + ".decision")
        one_of(s["access"], ACCESS, sid + ".access")
        one_of(s["standing"], STANDING, sid + ".standing")
        ref = unique_ids(s["searches"], sid)
        require(ref <= logs.keys() and all(logs[l]["outcome"] == "reviewed" for l in ref),
                f"{sid}: unknown search or no retrieved candidates")
        linked.update(ref)
        work = ident(s["work_id"], sid + ".work_id")
        if s["decision"] == "include":
            require(s["access"] == "primary" and s["standing"] == "current",
                    f"{sid}: include requires a checked, current primary source")
        if s["decision"] != "duplicate":
            require(work not in primary, f"{sid}: multiple main entries for {work}")
            primary[work] = sid
        key = locator_key(s)
        require(locations.setdefault(key, work) == work, f"{sid}: same locator or file across work IDs")
    for sid, s in sources.items():
        require(s["work_id"] in primary, f"{sid}: duplicate has no main entry")
    require({k for k, l in logs.items() if l["outcome"] == "reviewed"} == linked,
            "reviewed searches must link to screened sources, including exclusions")
    return sources


def verify_files(sources, root):
    """A local reference is relative to an explicit private material root, never to the ZIP."""
    checked = set()
    for sid, s in sources.items():
        if s["local_sha256"] is None or s["decision"] != "include":
            continue
        require(root is not None and root.is_dir() and not root.is_symlink(),
                f"{sid}: supply --materials for local evidence")
        path = root
        for part in Path(s["locator"]).parts:
            path = path / part
            require(not path.is_symlink(), f"{sid}: linked evidence file")
        require(path.is_file() and path.stat().st_size and
                file_hash(path) == s["local_sha256"], f"{sid}: missing or modified local evidence")
        checked.add(sid)
    return sorted(checked)


def question_fields(q):
    return QUESTION_FIELDS + (" appraisal" if isinstance(q, dict) and "appraisal" in q else "")


def check_appraisal(q, cited):
    if "appraisal" not in q:
        return
    key = q["id"] + ".appraisal"
    a = q["appraisal"]
    fields(a, APPRAISAL_FIELDS, key)
    info(a, "overlap difference resources risk stop_if", key)
    one_of(a["contribution"], CONTRIBUTIONS, key + ".contribution")
    near = unique_ids(a["closest_sources"], key + ".closest_sources",
                      optional=a["contribution"] == "unresolved")
    require(near <= set(cited), f"{key}: closest work needs a checked link with a location")


def evaluate_questions(data, logs, sources):
    questions = index(rows(data["questions"], "questions", optional=True), "id", "questions")
    decisions = {}
    counter_sources = {lid: set() for lid, log in logs.items() if log["purpose"] == "challenge"}
    for sid, source in sources.items():
        if source["decision"] == "include":
            for lid in source["searches"]:
                if lid in counter_sources:
                    counter_sources[lid].add(sid)
    for qid, q in questions.items():
        fields(q, question_fields(q), qid)
        info(q, "question counterexample gap comparison minimum_evidence rationale next_step", qid)
        one_of(q["recommendation"], ("primary", "alternative", "hold"), qid + ".recommendation")
        reasons = [text(reason, qid + ".blockers") for reason in
                   rows(q["blockers"], qid, optional=True)]
        if q["recommendation"] == "hold":
            reasons.append(q["rationale"])
        cited, seen = [], set()
        direct = False
        for link in rows(q["links"], qid + ".links", optional=True):
            fields(link, LINK_FIELDS, qid + ".links")
            info(link, "position observation applicability", qid)
            sid = ident(link["source_id"], qid)
            require(sid in sources, f"{qid}: unknown source {sid}")
            relation = link["relation"]
            one_of(relation, RELATIONS, qid + ".relation")
            key = (sid, relation, link["position"])
            require(key not in seen, f"{qid}: duplicate evidence link")
            seen.add(key)
            if relation == "lead":
                require(sources[sid]["decision"] == "lead", f"{qid}/{sid}: invalid lead")
                continue
            require(sources[sid]["decision"] == "include",
                    f"{qid}/{sid}: only included primary material may support a question")
            if sid not in cited:
                cited.append(sid)
            direct |= relation in ("support", "challenge")
        if not direct:
            reasons.append("缺少直接支持或质疑该问题的已核材料")
        check_appraisal(q, cited)
        checks = unique_ids(q["challenge_searches"], qid + ".challenge_searches", optional=True)
        require(checks <= logs.keys() and all(logs[l]["purpose"] == "challenge" for l in checks),
                f"{qid}: invalid counterevidence search")
        if not any(logs[l]["outcome"] != "blocked" for l in checks):
            reasons.append("反例或替代解释尚未核查")
        omitted = set().union(*(counter_sources[lid] for lid in checks)) - set(cited)
        if omitted:
            reasons.append("反例检索中已纳入但未解释的来源 " + "、".join(sorted(omitted)))
        gaps, extra = benchmarks.validate_question(q, sources, logs)
        reasons.extend(gaps)
        cited.extend(sid for sid in extra if sid not in cited)
        decisions[qid] = dict(state="HOLD" if reasons else "READY",
                              reasons=reasons, sources=cited)
    return questions, decisions


def record_fields(data):
    return RECORD_FIELDS + (" survey" if isinstance(data, dict) and "survey" in data else "")


class Research:
    def __init__(self, data, materials=None):
        fields(data, record_fields(data), "record")
        require(data["protocol"] == VERSION, "wrong research protocol")
        ident(data["project"], "project")
        one_of(data["mode"], MODES, "mode")
        revision = data["revision"]
        require(type(revision) is int and revision > 0, "invalid revision")
        require((data["mode"] == "update") == (revision > 1),
                "updates require a new revision and a previous record digest")
        if revision == 1:
            require(data["previous_record_sha256"] is None, "initial revision has no predecessor")
        else:
            digest(data["previous_record_sha256"], "previous_record_sha256")
        info(data, "scope constraints changes selection_rule stop_reason blind_spots", "record")
        self.data = data
        self.logs = searches(data)
        self.sources = screening(data, self.logs)
        self.materials = verify_files(self.sources, materials)
        self.questions, self.decisions = evaluate_questions(data, self.logs, self.sources)
        self.survey = survey.validate(self) if "survey" in data else None
        self.ready = [key for key, item in self.decisions.items() if item["state"] == "READY"]
        self.held = [key for key, item in self.decisions.items() if item["state"] == "HOLD"]

    def summary(self):
        extra = {}
        if self.survey:
            extra = dict(study_profile=self.survey["profile"], core_papers=len(self.survey["papers"]),
                         study_checks=len(self.survey["checks"]))
        return dict(protocol=VERSION, project=self.data["project"], revision=self.data["revision"],
                    gate="RESEARCH_READY" if self.ready else "RESEARCH_HOLD",
                    searches=len(self.logs), screened=len(self.sources),
                    included=sum(s["decision"] == "include" for s in self.sources.values()),
                    local_checks=self.materials, ready=self.ready,
                    question_types={k: q["question_type"] for k, q in self.questions.items()},
                    held={qid: self.decisions[qid]["reasons"] for qid in self.held}, **extra)

    def local_sources(self):
        cited = {sid for qid in self.ready for sid in self.decisions[qid]["sources"]}
        return {self.sources[sid]["locator"]: self.sources[sid]["local_sha256"]
                for sid in self.materials if sid in cited}

    def brief(self):
        require(self.ready, "no planning-ready questions")
        questions = [dict(id=qid, question=self.questions[qid]["question"],
                          counterexample=self.questions[qid]["counterexample"],
                          sources=self.decisions[qid]["sources"],
                          **benchmarks.freeze(self.questions[qid])) for qid in self.ready]
        cited = {sid for q in questions for sid in q["sources"]}
        sources = [{k: s[k] for k in ("id", "locator", "evidence", "limitations")}
                   for sid, s in self.sources.items() if sid in cited]
        brief = {k: self.data[k] for k in ("protocol", "project", "scope", "constraints")}
        brief.update(sources=sources, questions=questions)
        if self.survey:
            brief["study_profile"] = self.survey["profile"]
        check_brief(brief, self.data["project"])
        return brief
