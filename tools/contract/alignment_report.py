"""Offline alignment outputs. Keep exemplar text and source URLs out of the reader."""
import base64
import csv
import hashlib
import io
import json
import tempfile
from collections import defaultdict
from html import escape
from pathlib import Path

from .alignment import ACTIONS, STAGES
from .common import require

CSS = """
*{box-sizing:border-box}body{margin:0;background:#fafaf7;color:#173338;font:16px/1.62 system-ui,sans-serif;
overflow-wrap:anywhere;border-top:5px solid #046654}
main,header,.bar{max-width:1080px;margin:auto;padding:0 24px}header{padding-block:24px 12px}
a,summary,.accent{color:#076453}h1{line-height:1.25;margin:9px 0;font:600 clamp(24px,4vw,36px)/1.25 Georgia,serif}
h2{margin:1.5em 0 .5em}h3{margin:.4em 0}p{margin:.35em 0}small,footer{color:#496568}
small{font-size:14px}nav{display:flex;flex-wrap:wrap;gap:5px 20px;margin:18px 0}
section,article{scroll-margin-top:88px}section{border-top:2px solid #37796d;margin:1.4em 0}
article{background:white;border:1px solid #d5ddda;border-radius:5px;margin:12px 0;padding:16px 20px}
.grid{display:grid;grid-template-columns:1.35fr 1fr;gap:22px}.grid>div{min-width:0}
.lang{font:19px/1.55 Georgia,serif}.other{color:#455e60}.why{border-left:1px solid #cfdad7;padding-left:18px;font-size:15px}
.why strong{color:#145448;margin-right:9px}.note{padding:12px 16px;background:#e6f2ec}
details{margin-top:10px;border-top:1px solid #d5ddda;padding-top:9px}summary{cursor:pointer}
.entry{padding:8px 12px;margin-top:8px;background:#f3f6f4}.flag{background:#fff1d8;color:#76420a;padding:8px}
.toolbar{background:white;border-block:1px solid #d5ddda;position:sticky;top:0;z-index:1}
.bar{padding-block:10px;display:flex;align-items:center;gap:10px;flex-wrap:wrap}
input,button{min-width:0;font:inherit;border-radius:4px;border:1px solid #9eafae;background:white;padding:5px 10px}
input{flex:1;color:inherit}button{background:#076453;color:white;cursor:pointer}footer{margin:28px 0}
@media(max-width:680px){main,header,.bar{padding-inline:14px}.grid{display:block}
.why{padding:8px 0 0;margin-top:12px;border:0;border-top:1px solid #d5ddda}
article{padding:13px}button,input{font-size:14px}.bar{gap:6px}.toolbar{position:static}}
@media print{.toolbar{display:none}article{break-inside:avoid}details>*{display:block}}
"""
SCRIPT = """
const search=document.querySelector('input'), toggle=document.querySelector('button');
const sections=Array.from(document.querySelectorAll('section'));
function filter(){
  const q=search.value.trim().toLowerCase(); let count=0;
  for (const sec of sections){
    let any=false;
    const match=sec.querySelector('h2').textContent.toLowerCase().includes(q);
    for (const card of sec.querySelectorAll('article')){
      card.hidden=!match && !card.textContent.toLowerCase().includes(q);
      if (!card.hidden) {count++; any=true}
    }
    sec.hidden=!any;
  }
  document.querySelector('output').textContent=count+' 项';
}
search.addEventListener('input',filter);
toggle.onclick=()=>{
  let open=toggle.getAttribute('aria-expanded')!=='true';
  document.querySelectorAll('details').forEach(x=>x.open=open);
  toggle.setAttribute('aria-expanded',String(open));
  toggle.textContent=open?'收起范文':'展开范文';
};
document.querySelector('nav').onclick=()=>{search.value='';filter()};
filter();
"""


def spreadsheet(value):
    # User-controlled prose is literal text, including leading formula operators.
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


def source_entry(ref, anchors):
    a = anchors[ref]
    return (ref, a["location"], a["unit"]["role"], a["unit"]["purpose"])


def render(book, doc, anchors, result):
    data = io.StringIO(newline="")
    sheet = csv.writer(data)
    sheet.writerow(["编号", "本稿节", "对应译稿节", "段", "段落任务", "原行", "本稿", "译文行", "译文", "类型",
                    "句子作用", "目的", "衔接", "处理", "理由", "本稿依据", "范文编号", "原页定位", "范文作用",
                    "范文目的", "待核提示"])
    digest = base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()
    kind = "合成演练" if book["mode"] == "synthetic" else "私有笔记"
    scope = "全文范围申报" if doc["scope"] == "full" else "选段"
    coverage = result["wording_coverage"]
    wording = (f'措辞需核对 {len(set(f["id"] for f in result["overlap_flags"]))} 项'
               if coverage["can_compare"] else "缺少可比文本，未做措辞比对")
    numeric = (f'双语数字需核对 {len(result["quantity_flags"])} 项'
               if doc["binding"]["translation_sha256"] else "未提供译文")
    out = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
           f'style-src \'unsafe-inline\'; script-src \'sha256-{digest}\'; base-uri \'none\'; form-action \'none\'">',
           '<title>逐句对照与写作依据</title>', f'<style>{CSS}</style>',
           f'<body><header><strong class="accent">{kind}　/　{STAGES[doc["stage"]]}　/　{scope}</strong>',
           '<h1>逐句对照与写作依据</h1>',
           f'<p>{escape(book["journal"])} · 主范文 {escape(doc["primary"])} · '
           f'{result["paragraphs"]} 段 · {result["units"]} 个复核单元</p>',
           f'<p class="note">{escape(doc["scope_note"])}</p>',
           f'<p>{wording} · {numeric}</p>',
           '<small>检查限于登记的文本和编号。实际全文覆盖、写作依据及作者许可须另行核实。</small>',
           '</header><div class="toolbar"><div class="bar">',
           '<input type="search" aria-label="全文检索" placeholder="查章节、编号、术语或证据">',
           '<button aria-expanded="false">展开范文</button><output aria-live="polite"></output></div></div>',
           '<main><nav aria-label="章节">']
    for i, group in enumerate(doc["groups"]):
        if group["paragraph"] == 1:
            out.append(f'<a href="#g{i}">{escape(group["heading"])}</a>')
    out.append('<a href="#sources">取样与范围</a></nav>')
    warnings = defaultdict(list)
    for flag in result["overlap_flags"]:
        side = "本稿" if flag["field"] == "text" else "译文"
        warnings[flag["id"]].append(side + "与 " + "、".join(flag["refs"]) + " 有相同措辞，请回看原页")
    for uid in result["quantity_flags"]:
        warnings[uid].append("双语数字写法有差异，请核对正负号、精度、数值和百分号")
    for i, group in enumerate(doc["groups"]):
        heading = group["heading"]
        if group.get("translated_heading") and group["translated_heading"] != heading:
            heading += " · " + group["translated_heading"]
        out.append(f'<section id="g{i}"><h2>{escape(heading)} · 第 {group["paragraph"]} 段</h2>'
                   f'<p class="accent">{escape(group["task"])}</p>')
        for u in group["units"]:
            uid = u["id"]
            refs = [source_entry(r, anchors) for r in u["refs"]]
            by_column = [" / ".join(parts) for parts in zip(*refs)] if refs else [""] * 4
            warn = "。".join(warnings[uid])
            action = ACTIONS[u["action"]]
            values = [uid, group["heading"], group.get("translated_heading", ""), group["paragraph"],
                      group["task"], u["line"], u["text"], u.get("translation_line", ""), u.get("translation", ""),
                      u["type"], u["role"], u["purpose"], u["bridge"], action, u["reason"], u["evidence"],
                      *by_column, warn]
            sheet.writerow([spreadsheet(str(v)) for v in values])
            out.append(f'<article id="{uid}"><small><a href="#{uid}">{uid}</a>　{escape(u["role"])}'
                       f'　·　{action}　·　第 {u["line"]} 行</small><div class="grid">'
                       f'<div><p class="lang">{escape(u["text"])}</p>')
            if "translation" in u:
                out.append(f'<p class="other">{escape(u["translation"])}</p>')
            out.append('</div><div class="why">')
            for label, key in (("目的", "purpose"), ("衔接", "bridge"), ("取舍", "reason"), ("依据", "evidence")):
                out.append(f'<p><strong>{label}</strong>{escape(u[key])}</p>')
            out.append('</div></div>')
            if warn:
                out.append(f'<p class="flag">{escape(warn)}</p>')
            if refs:
                out.append(f'<details><summary>查看范文作用　{escape(by_column[0])}</summary>')
                for ref, where, role, why in refs:
                    out.append(f'<div class="entry"><strong>{escape(ref)}</strong> · {escape(where)}'
                               f'<p>作用　{escape(role)}</p><p>目的　{escape(why)}</p></div>')
                out.append('</details>')
            out.append('</article>')
        out.append('</section>')
    out.append('<footer id="sources"><h2>取样与范围</h2>')
    for paper in book["papers"]:
        out.append(f'<p>{escape(paper["id"])}　{escape(paper["title"])} · {paper["year"]} · '
                   f'{escape(paper["doi"])}</p>')
    for k, note in doc["absences"].items():
        out.append(f'<p>{escape(k)}　{escape(note)}</p>')
    out.append(f'<p>范文中有 {coverage["sentences"]} 句，登记原文 {coverage["originals"]} 句，另有 '
               f'{coverage["captions"]} 条题注。其中 {coverage["comparable_samples"]} 条达到措辞比对的最小长度。'
               '释义、公式与未收录的资料不在措辞比对范围内。未命中不能证明原创。</p>'
               '<p>双语数字提示只看小数、带符号的数、科学计数和百分数等写法。普通整数、指标、单位、分母、'
               '变化方向和语义需要逐项核实。</p></footer></main>')
    out.append(f'<script>{SCRIPT}</script></body></html>\n')
    return {"index.html": "\n".join(out).encode("utf-8"), "alignment.csv": data.getvalue().encode("utf-8-sig"),
            "checks.json": (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode()}


def write(dest, book, doc, anchors, result):
    require(not dest.exists() and not dest.is_symlink(), "use a new private report directory")
    files = render(book, doc, anchors, result)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".alignment-") as tmp:
        out = Path(tmp) / "report"
        out.mkdir(mode=0o700)
        for name, data in files.items():
            (out / name).write_bytes(data)
            require((out / name).read_bytes() == data, "alignment report read-back mismatch")
        require(not dest.exists() and not dest.is_symlink(), "report directory already exists")
        out.rename(dest)
