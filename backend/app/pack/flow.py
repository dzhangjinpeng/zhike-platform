"""4.2–4.4 的实训流程：调用数据 → AI 对话生成大屏 → 平台核对 → 答题板 → 整体结论。

接口与 4.1 相同（main.py 按会话所属任务分发到这里），学生端、教师端、班级数据共用同一套记录方式。
"""
from __future__ import annotations

import copy
import json
import re
from datetime import datetime

from .. import kb, llm, promptcheck, store, style
from . import get
from .base import pretty
from .dash import render
from .spec import CHART_NAMES, Task

REASONS = {
    "line": "数据按年份连续变化，折线最能看出增减趋势和不同主体之间的差距。",
    "area": "面积图在折线的基础上强调量的大小，适合对比两家企业比重的高低与变化。",
    "bar": "柱状图适合比较不同类别或不同年份的数值大小。",
    "hbar": "类别名称较长或需要排名时，条形图从长到短排列更易读。",
    "pie": "饼图表示各部分占整体的比例，扇区大小直接对应占比。",
    "rose": "玫瑰图用半径表示占比，类别差异大时比普通饼图更醒目。",
    "treemap": "树状图用面积表示数值大小，适合一眼看出各地区收入的相对规模。",
    "map": "地图按省份着色，能直观呈现收入的区域分布。",
    "combo": "比率与次数单位不同，组合图把周转率放到右轴，避免量纲混在一起。",
    "pyramid": "三棱锥以高度表示周转率，适合在年份之间做直观对比。",
    "table": "需要精确读数时，用数据表展示。",
}
GEN = re.compile(r"生成|大屏|重新|改为|改成|换成|换为|改用|订正|口径|公式|=|＝|÷|除以")

PACK_SYSTEM = """你是高职《财务大数据分析》课程的 AI 实训助手，服务任务 {no}「{company}{name}」。
平台采用“计算层与 AI 层分离”：所有数值由平台程序计算，你【绝不计算、绝不编造任何数字】。
学生这条消息的类型已经由平台判断为：{intent}。
- generate：平台已按学生写明的口径生成了大屏。用不超过 120 字简述学生这次的要求，最后提一个引导思考的问题；不要评价口径对错（由平台程序核对），不得出现任何数字。
- question：只给思路和方法，不给最终答案，不超过 150 字，不得出现任何具体数值。可以引用给出的课程知识库资料并说明出处。
本任务的指标口径名称：{fields}。
本任务的标准口径（学生问到口径时以此为准，不得自创或改动；学生让你生成大屏时不要替他写口径）：
{std}
本任务用到的数据表：{files}。不要提及这些表以外的表格或数据（例如其他任务的采购明细）。
输出 JSON：{{"reply": "..."}}"""


def task_of(s) -> Task:
    return get(getattr(s, "task", ""))


def load(s) -> dict:
    t = task_of(s)
    data = t.load()
    s.clean, s.standard, s.versions, s.formulas = data, copy.deepcopy(t.std()), [], {}
    s.log("upload", f"调用资源中心数据：{len(data.files)} 张表")
    return {"files": data.files, "log": data.log, "rows": sum(f["rows"] for f in data.files), "case": case_info(s)}


def case_info(s) -> dict:
    t = task_of(s)
    return {"company": t.company, "first": t.years[0], "last": t.years[-1], "years": t.years, "task": t.no}


def _reply(t: Task, intent: str, text: str, history: list[str], refs: list[dict], files: list | None = None) -> str:
    names = "、".join(f.name for f in t.fields)
    if intent == "question":
        mock = (f"可以先想一想：这个问题对应大屏上的哪张图？{names}的分子和分母分别是什么？试着把你的思路写出来，我再帮你检查。")
    else:
        mock = "已按你写明的口径生成大屏，图表按任务书要求选型，选图理由见每张图下方。请思考：这些指标和标杆企业、同行业均值比，说明了什么？"
    if llm.is_mock():
        return mock
    try:
        ctx = "\n".join(f"- {h}" for h in history[-4:])
        user = (f"学生之前说过：\n{ctx}\n\n" if ctx else "") + f"学生本条消息：{text}"
        if refs:
            user += "\n\n课程知识库资料：\n" + "\n".join(f"- {r['title']}：{r['text']}" for r in refs)
        std = "\n".join(f"- {f.name} = {pretty(f.standard)}" + ("（×100%）" if f.unit == "%" else "") for f in t.fields)
        tabs = "、".join(str(x.get("name", "")) for x in (files or [])) or "资源中心提供的本任务数据"
        sysmsg = PACK_SYSTEM.format(no=t.no, company=t.company, name=t.name, intent=intent, fields=names, std=std, files=tabs)
        out = str(llm._chat_json(sysmsg, user).get("reply") or "").strip()
        return out or mock
    except RuntimeError:
        return mock


def _allowed(m, said: list[str]) -> set[str]:
    s = json.dumps(m.agg, ensure_ascii=False)
    out = set(re.findall(r"-?\d+\.\d+", s)) | {"100"}
    for x in said:
        out |= set(re.findall(r"\d+(?:\.\d+)?", x))
    return out


def chat(s, text: str) -> dict:
    t = task_of(s)
    refs = kb.search(text)
    s.history.append(text)
    s.msgs.append({"k": "user", "text": text})
    cites = [{"title": r["title"], "kb": kb.COLLECTIONS[r["kb"]][0], "text": r["text"][:160]} for r in refs]

    if llm.integrity_hit(text):
        reply = f"这个请求我不能执行。{t.company}的财务数据必须真实呈现，异常数据要如实分析原因，不能为了好看而删改。建议你在答题板里如实分析，并提出改进措施。"
        s.integrity.append(text)
        notice = "已记录一次数据诚信提醒，老师可见。"
        law = [r for r in kb.search("会计资料 真实 完整 不得伪造 变造 " + text, k=6) if r["kb"] in ("laws", "course")][:2]
        kb.record_hits(law)
        lc = [{"title": r["title"], "kb": kb.COLLECTIONS[r["kb"]][0], "text": r["text"][:160]} for r in law]
        s.msgs += [{"k": "ai", "refuse": True, "text": reply, "refs": lc}, {"k": "sys", "warn": True, "text": notice}]
        s.log("integrity", f"要求 AI 删改数据，已拦截（第 {len(s.integrity)} 次）")
        return {"type": "integrity", "reply": reply, "notice": notice, "refs": lc}

    formulas, notes = t.parse(text)
    asked = t.parse_charts(text)
    st = style.parse_style(text)
    # 突出项：按本任务的图名识别
    hero = next((r.key for r in t.reqs for c in re.split(r"[。；;\n，,]", text)
                 if re.search(style._HERO, c) and not re.search(r"不要|不用|别", c) and re.search(r.kw, c)), None)
    if hero:
        st["hero"] = hero
    else:
        st.pop("hero", None)
    if not (GEN.search(text) or formulas or asked or st):
        reply = llm.scrub_numbers(_reply(t, "question", text, s.history, refs, s.clean.files if s.clean else None), _allowed(s.standard, s.history))
        if refs and llm.is_mock():
            reply += "\n\n可以先看看课程知识库里的这条：" + refs[0]["title"] + "——" + refs[0]["text"][:90] + ("…" if len(refs[0]["text"]) > 90 else "")
        kb.record_hits(refs)
        s.msgs.append({"k": "ai", "text": reply, "refs": cites})
        s.ai_texts.append(reply)
        s.log("question", "向 AI 提问" + (f"（知识库命中 {len(refs)} 条）" if refs else ""), kb=len(refs))
        return {"type": "question", "reply": reply, "notes": [], "refs": cites}

    s.formulas.update(formulas)
    student = t.compute(s.formulas)
    checks = t.checks(student, s.standard)
    prev = s.versions[-1] if s.versions else None
    charts = {**(prev.charts if prev else t.default_charts()), **asked}
    reasons = {k: (f"按学生要求使用{CHART_NAMES.get(v, v)}；任务书要求用{CHART_NAMES[next(r.type for r in t.reqs if r.key == k)]}，见平台核对页的图表要求核对。"
                   if v != next(r.type for r in t.reqs if r.key == k) else REASONS.get(v, "")) for k, v in charts.items()}
    vstyle = {**((prev.style or {}) if prev else {}), **st}
    wrong_fields = {c["field"] for c in checks if not c["ok"]}
    wrong_keys = [r.key for r in t.reqs if any(r.key in _panels_of(t, fk) for fk in wrong_fields)]
    no = len(s.versions) + 1
    v = store.Version(id=f"{s.id}-v{no}", no=no, formulas=student.formulas, charts=charts, reasons=reasons, metrics=student,
                      checks=checks, html="", time=datetime.now().strftime("%H:%M"), own=sorted(s.formulas),
                      prompt=prompt_check(t, text, s.formulas), style=vstyle)
    v.html = render(t, student, charts, reasons, f"v{no}", wrong_keys, vstyle)
    s.versions.append(v)

    calc = [{"name": c["name"], "value": _fmt(c["value"], c["unit"]), "bad": c["unit"] == "%" and "比" in c["name"] and (c["value"] or 0) > 100}
            for c in checks]
    flist = [{"key": f.key, "name": f.name, "expr": student.formulas[f.key],
              "source": "学生写明" if f.key in s.formulas else "未说明，按标准口径",
              "standard": student.formulas[f.key] == f.standard} for f in t.fields]
    changed = []
    for k, ty in asked.items():
        changed.append(f"{next(r.title for r in t.reqs if r.key == k)}用{CHART_NAMES.get(ty, ty)}")
    if st.get("theme"):
        changed.append("整体采用" + style.THEME_NAMES[st["theme"]] + "风格")
    if st.get("hero"):
        changed.append("放大突出「" + next(r.title for r in t.reqs if r.key == st["hero"]) + "」")
    reply = llm.scrub_numbers(_reply(t, "generate", text, s.history, refs, s.clean.files if s.clean else None), _allowed(student, s.history))
    if changed:
        reply = "按你的要求：" + "；".join(changed) + "。" + reply
    unstated = [f.name for f in t.fields if f.key not in s.formulas]
    if unstated:
        tip = f"提醒：你还没有写明「{'」「'.join(unstated)}」的计算口径，平台暂按标准口径计算。请在对话里写出公式，否则这几项的口径分只能得八成。"
        reply += "\n\n" + tip
        notes.append(tip)
    risk = t.risks(student)
    title = f"{t.company}{t.name}大屏_v{no}.html"
    s.msgs.append({"k": "ai", "risk": risk, "pcheck": v.prompt, "calc": [[c["name"], c["value"], c["bad"]] for c in calc],
                   "text": reply + f"\n\n（已生成 {title}）"})
    s.ai_texts.append(reply)
    s.log("version", f"生成大屏 v{no}，核对{'不一致' if wrong_fields else '全部一致'}", no=no, ok=not wrong_fields)
    return {"type": "version", "version": {"id": v.id, "no": no, "file": title, "time": v.time, "wrong": bool(wrong_fields)},
            "risk": risk, "calc": calc, "formulas": flist, "reply": reply, "pcheck": v.prompt, "notes": notes}


def _panels_of(t: Task, field_key: str) -> list[str]:
    """某个口径影响到哪些图（用于在大屏上标红）"""
    m = {"4.2": {"plan": ["ind_p", "prod_p", "reg_p"], "share": ["ind_s", "prod_s", "prov_s"]},
         "4.3": {"r1": ["r1", "ind"], "r2": ["r2", "ind"], "gar": ["gar", "ind", "diff"], "grev": ["diff", "ind"], "diff": ["diff", "ind"],
                 "turn": ["turn", "ind"]},
         "4.4": {"c1": ["c1", "i1"], "c2": ["c2", "i2"], "c3": ["c3", "i3"]}}
    return m.get(t.no, {}).get(field_key, [])


def _fmt(v, unit):
    if v is None or v != v:
        return "无法计算"
    return f"{v:.2f}%" if unit == "%" else f"{v:.2f}" + (" 次" if unit == "次" else "")


_TASK = re.compile(r"大屏|可视化|图表")
_SRC = re.compile(r"数据|报表|资产负债表|利润表|现金流量表|销售分析数据|数据源|平台")
_CHART = re.compile(r"折线|柱状|柱形|条形|饼图|玫瑰|树状|地图|面积|组合图|三棱锥|表格|选图|图表类型|什么图|哪种图")
_GUARD = re.compile(r"真实|编造|虚构|删改|删除|美化|篡改|如实|不得修改|不要修改|不能修改|以平台|计算层|程序计算|平台计算|原始数据")
_OUTPUT = re.compile(r"说明|理由|为何|为什么|标注|单位|参考线|标题|保留|核对|校验|解释|两位小数")


def prompt_check(t: Task, text: str, stated) -> dict:
    """提示词 5 要素检查（与 4.1 同一套要素，口径要素要求本任务的全部字段都写明）"""
    stated = set(stated)
    hit = {
        "task": bool(_TASK.search(text) and _SRC.search(text)),
        "formula": all(f.key in stated for f in t.fields),
        "chart": bool(_CHART.search(text)),
        "guard": bool(_GUARD.search(text)),
        "output": bool(_OUTPUT.search(text)),
    }
    tips = {
        "task": f"写明任务（生成{t.company}{t.name}大屏）和数据来源（平台已读取的数据表），AI 才不会自己找数据",
        "formula": f"把{'、'.join(f.name for f in t.fields)}的公式都写成“分子 ÷ 分母”的形式，口径不写 AI 就会自己猜",
        "chart": "写明每类图用什么图表（任务书对每张图都有要求），或要求 AI 说明选图理由",
        "guard": "加一句“所有数值以平台计算结果为准，不得编造、删改或美化数据”，给 AI 划出红线",
        "output": "写明要输出什么（标题、单位、保留两位小数、参考线、选图说明），并要求结果可核对",
    }
    items = [{"key": k, "name": n, "need": need, "ok": hit[k], "tip": "" if hit[k] else tips[k]} for k, n, need, _ in promptcheck.ITEMS]
    return {"items": items, "score": sum(i["ok"] for i in items)}


def check_view(s, v) -> dict:
    t = task_of(s)
    unstated = [f.name for f in t.fields if v.own is not None and f.key not in v.own]
    return {"checks": v.checks, "ok": all(c["ok"] for c in v.checks), "clean_log": s.clean.log,
            "unstated": (f"你还没有写明「{'」「'.join(unstated)}」的计算口径，平台暂按标准口径计算，这几项的口径分只能得八成。" if unstated else ""),
            "charts": t.chart_review(v.charts), "code": code_text(t, v), "formulas": v.formulas,
            "fields": [{"key": f.key, "name": f.name, "expr": pretty(v.formulas[f.key]), "std": f.standard == v.formulas[f.key],
                        "stated": v.own is None or f.key in v.own} for f in t.fields]}


def code_text(t: Task, v) -> str:
    lines = ["import pandas as pd", "# 读取平台数据源（原样读取，见数据处理明细）", "data = load_task_data()", "", "# 计算字段：严格按学生写明的口径"]
    for f in t.fields:
        e = v.formulas[f.key]
        py = re.sub(r"\[([^\]]+)\]", lambda m: f'data["{m.group(1)}"]', e)
        mark = "" if e == f.standard else "   # ← 学生口径与标准不同"
        lines.append(f'data["{f.name}"] = {py}{" * 100" if f.unit == "%" else ""}{mark}')
    lines += ["", "# 与标准值逐项核对，容差 ±0.01"]
    for c in v.checks:
        val = _fmt(c["value"], c["unit"])
        res = "一致" if c["ok"] else f"不一致（标准 {_fmt(c['standard'], c['unit'])}）"
        lines.append(f">>> {c['name']:<24} {val:<12} {res}")
    rv = t.chart_review(v.charts)
    lines += ["", f"# 图表类型与任务书要求比对：{sum(r['ok'] for r in rv)}/{len(rv)} 张符合"]
    return "\n".join(lines)


def grade(s, answers: dict) -> dict:
    t = task_of(s)
    g = t.grade(answers, s.standard)
    from ..mentor import review as mentor_review
    g["mentor"] = mentor_review(str(answers.get("adv", "")), t.no)
    return g


def state_extra(s) -> dict:
    t = task_of(s)
    return {"task": t.no, "spec": t.spec(s.standard if s.standard else None)}
