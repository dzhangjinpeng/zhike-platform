"""整体分析结论：学生先写，再看 AI 的参考结论，两份对照。

教学设计
- 答题板 11 空是分维度的结论；这里要求把各维度串起来，回答“采购整体怎么样、主要风险在哪、该怎么改”。
- 学生的初稿一旦提交就锁定，之后才放出 AI 参考结论，避免先看后抄。
- 所有数字由程序算好交给 AI，AI 只负责组织语言；AI 文本里出现计算层以外的数字会被剔除。
- 覆盖维度的判断是程序规则（关键词 + 是否引用数据），AI 只写点评，评分不依赖大模型。
"""
from __future__ import annotations

import difflib
import json
import re
import time

from . import llm
from .compute import Metrics

MIN_LEN = 80
# (key, 维度名, 识别关键词, 写到该维度时应引用的事实说明)
DIMS = [
    ("scale", "采购规模与成本", ("采购金额", "采购额", "规模", "营业收入", "营收", "占比", "比重", "成本"), "采购金额变化与占营业收入比重"),
    ("price", "价格", ("价格", "偏离", "单价", "市场价", "议价"), "价格偏离度均值与偏离最高的原材料"),
    ("quality", "质量", ("合格率", "质量", "抽检", "不合格"), "合格率最低的原材料及数值"),
    ("delivery", "交付", ("交付", "及时", "延迟", "准时", "供货周期"), "平均及时交付率与交付最差的供应商"),
    ("concentration", "供应商与区域集中度", ("集中", "供应商", "省", "区域", "断供", "依赖"), "第一大供应商与采购最集中省份的占比"),
    ("advice", "结论与建议", ("建议", "应当", "应该", "需要", "措施", "改进", "加强", "优化", "开发"), "有针对性、可执行的改进措施"),
]


def _f(v: float) -> str:
    return f"{v:,.2f}"


def facts(m: Metrics) -> dict:
    """把整体分析要用到的数字全部算好（AI 不做任何计算）。"""
    a = m.agg
    yrs = sorted(a["buy"])
    first, last = yrs[0], yrs[-1]
    growth = (a["buy"][last] - a["buy"][first]) / a["buy"][first] * 100
    total = a["detail_amt_sum"] or 1
    top_sup = a["top5_sup"][0]
    above = [i for i in a["items"] if i["dev"] > 0]
    max_dev = max(a["items"], key=lambda i: i["dev"])
    min_dev = min(a["items"], key=lambda i: i["dev"])
    low = [i for i in a["items"] if i["pass"] < 99.6]
    slow = [x for x in a["suppliers"] if x["ontime"] < 96]
    return {
        "公司": a["company"],
        "年份": f"{first}–{last}",
        "采购金额（万元）": {y: _f(a["buy"][y]) for y in yrs},
        "营业收入（万元）": {y: _f(a["rev"][y]) for y in yrs},
        "采购金额占营业收入比重（%）": {y: f"{a['ratio'][y]:.2f}" for y in yrs},
        f"{first}–{last} 年采购金额增长率（%）": f"{growth:.2f}",
        "价格偏离度均值（%）": f"{a['dev_avg']:.2f}",
        "采购价高于市场价的原材料数": len(above),
        "原材料种数": len(a["items"]),
        "价格偏离度最高的原材料": f"{max_dev['name']}（{max_dev['dev']:.2f}%）",
        "价格偏离度最低的原材料": f"{min_dev['name']}（{min_dev['dev']:.2f}%）",
        "合格率最低的原材料": f"{a['min_pass']['name']}（{a['min_pass']['value']:.2f}%）",
        "合格率低于 99.6% 预警线的原材料": [f"{i['name']}（{i['pass']:.2f}%）" for i in low],
        "平均及时交付率（%）": f"{a['on_avg']:.2f}",
        "及时交付率最低的供应商": f"{a['min_on_sup']['name']}（{a['min_on_sup']['value']:.2f}%）",
        "及时交付率低于 96% 的供应商数": len(slow),
        "供应商家数": len(a["suppliers"]),
        "第一大供应商": f"{top_sup['name']}（{_f(top_sup['amt'])} 万元，占 {top_sup['amt'] / total * 100:.2f}%）",
        "前五大供应商合计占比（%）": f"{sum(x['amt'] for x in a['top5_sup']) / total * 100:.2f}",
        "采购最集中省份": f"{a['top_prov']['name']}（占 {a['top_prov']['share']:.2f}%）",
    }


def _numbers(obj) -> set[str]:
    """事实表里出现过的全部数字（AI 只能用这些）。"""
    s = json.dumps(obj, ensure_ascii=False)
    out = set()
    for tok in re.findall(r"\d[\d,]*\.?\d*", s):
        out |= {tok, tok.replace(",", "")}
    return out


def scrub(text: str, allowed: set[str]) -> str:
    def sub(mt):
        tok = mt.group(0)
        core = tok.rstrip("%")
        return tok if core in allowed or core.replace(",", "") in allowed else "（见计算层）"
    # 年份、序号这类不带小数的整数不检查；只检查小数、百分数和带千分位的金额
    return re.sub(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|\d+\.\d+%?|\d+%", sub, text)


def coverage(text: str, dims: list | None = None) -> list[dict]:
    """程序判断学生写到了哪些维度：关键词命中算写到，该句里带数字算“有数据”。"""
    sents = [x for x in re.split(r"[。；;！!？?\n]", text) if x.strip()]
    out = []
    for key, name, words, need in dims or DIMS:
        hit = [x for x in sents if any(w in x for w in words)]
        out.append({"key": key, "name": name, "need": need, "hit": bool(hit),
                    "data": any(re.search(r"\d", x) for x in hit)})
    return out


def score(cov: list[dict]) -> float:
    """6 个维度各 1 分：写到且有数据 1 分；只写到没数据 0.5 分（建议维度不要求数据）。"""
    pts = 0.0
    for c in cov:
        if c["hit"]:
            pts += 1 if (c["data"] or c["key"] == "advice") else 0.5
    return pts


def _rule_report(fx: dict) -> dict:
    """没有大模型时的参考结论（全部由程序拼句，数字来自 facts）。"""
    yrs = list(fx["采购金额（万元）"])
    first, last = yrs[0], yrs[-1]
    g = next(v for k, v in fx.items() if "增长率" in k)
    ratio = fx["采购金额占营业收入比重（%）"]
    low = fx["合格率低于 99.6% 预警线的原材料"]
    return {"sections": [
        {"key": "scale", "title": "采购规模与成本",
         "text": f"{fx['年份']} 年原材料采购金额由 {fx['采购金额（万元）'][first]} 万元变为 {fx['采购金额（万元）'][last]} 万元，增长 {g}%；"
                 f"采购金额占营业收入比重由 {ratio[first]}% 变为 {ratio[last]}%，采购是主要成本项，需要持续控制。"},
        {"key": "price", "title": "价格",
         "text": f"价格偏离度均值为 {fx['价格偏离度均值（%）']}%，{fx['原材料种数']} 种原材料中有 {fx['采购价高于市场价的原材料数']} 种采购价高于市场价，"
                 f"其中{fx['价格偏离度最高的原材料']}偏离最高，是议价的重点。"},
        {"key": "quality", "title": "质量",
         "text": f"{fx['合格率最低的原材料']}合格率最低" + (f"，低于 99.6% 预警线的还有：{'、'.join(low)}" if len(low) > 1 else "")
                 + "。医用耗材质量直接关系患者安全，必须如实披露并跟踪整改。"},
        {"key": "delivery", "title": "交付",
         "text": f"平均及时交付率为 {fx['平均及时交付率（%）']}%，{fx['及时交付率最低的供应商']}最低，"
                 f"有 {fx['及时交付率低于 96% 的供应商数']} 家供应商低于 96%，存在影响生产排期的风险。"},
        {"key": "concentration", "title": "供应商与区域集中度",
         "text": f"第一大供应商为 {fx['第一大供应商']}，前五大供应商合计占 {fx['前五大供应商合计占比（%）']}%；"
                 f"采购最集中的省份是 {fx['采购最集中省份']}，区域过于集中会放大断供风险。"},
        {"key": "advice", "title": "结论与建议",
         "text": "整体看，采购价格控制较好，但质量和区域集中度是主要风险。建议：对合格率最低的原材料加严到货抽检并约谈供应商；"
                 "对偏离度最高的原材料重新议价或比价；在采购最集中省份以外开发备选供应商，降低断供风险。"},
    ], "comment": ""}


def generate(m: Metrics, student: str, cov: list[dict], t=None) -> dict:
    fx = t.facts(m) if t else facts(m)
    base = {"sections": t.rule_report(fx), "comment": ""} if t else _rule_report(fx)
    dims = t.dims if t else DIMS
    if llm.is_mock():
        base["comment"] = _rule_comment(cov)
        base["source"] = "rule"
        return base
    try:
        from .prompts import OVERALL_SYSTEM
        system = OVERALL_SYSTEM if not t else _pack_system(t)
        missed = [c["name"] for c in cov if not c["hit"]]
        nodata = [c["name"] for c in cov if c["hit"] and not c["data"] and c["key"] != "advice"]
        raw = llm._chat_json(system, json.dumps(
            {"计算层事实": fx, "学生初稿": student, "程序判断_未写到的维度": missed, "程序判断_写到但没引用数据的维度": nodata},
            ensure_ascii=False))
        allowed = _numbers(fx)
        keys = {d[0]: d[1] for d in dims}
        secs = []
        for x in raw.get("sections") or []:
            k = x.get("key")
            if k in keys and str(x.get("text") or "").strip():
                secs.append({"key": k, "title": keys[k], "text": scrub(str(x["text"]).strip(), allowed)})
        if len(secs) < 4:
            raise RuntimeError("AI 参考结论维度不全")
        return {"sections": secs, "comment": scrub(str(raw.get("comment") or "").strip(), allowed) or _rule_comment(cov),
                "source": "ai"}
    except RuntimeError:
        base["comment"] = _rule_comment(cov)
        base["source"] = "rule"
        return base


def _pack_system(t) -> str:
    dims = "、".join(f"{d[0]} {d[1]}" for d in t.dims)
    return f"""你是财务大数据实训 AI 助手。学生已经独立写完了「{t.company}{t.name}」整体分析结论的初稿（已锁定）。
平台程序算好了全部指标（计算层事实），并判断了学生初稿漏写或没引用数据的维度。
你的任务：
1. 写一份参考结论，按 6 个维度各一段：{dims}。
   - 每段 60–120 字，先给判断，再用计算层事实里的数字支撑；数字必须原样照抄计算层事实，不得自己计算、换算或四舍五入。
   - 行业均值是算术平均，容易受极端值影响，引用时结合中位数说明。
   - advice 段先用一句话给出整体判断，再给 2–3 条可执行措施。
2. comment：对学生初稿的点评（不超过 120 字），先肯定写得好的地方，再指出漏掉的维度和缺少数据支撑之处，提醒学生用自己的话修改。
输出 JSON：{{"sections": [{{"key": "...", "text": "..."}}, ...], "comment": "..."}}"""


def _rule_comment(cov: list[dict]) -> str:
    missed = [c["name"] for c in cov if not c["hit"]]
    nodata = [c["name"] for c in cov if c["hit"] and not c["data"] and c["key"] != "advice"]
    parts = []
    if missed:
        parts.append(f"还没有写到：{'、'.join(missed)}")
    if nodata:
        parts.append(f"写到了但没有引用数据：{'、'.join(nodata)}")
    return ("；".join(parts) + "。对照参考结论补齐思路，用自己的话重写。") if parts else "六个维度都写到了且有数据支撑，结构完整。"


def submit(s, text: str) -> dict:
    """提交初稿（只能一次）→ 程序判覆盖 → 生成 AI 参考结论。"""
    text = (text or "").strip()
    if s.overall:
        raise ValueError("整体分析结论已经提交，初稿不能再修改")
    from . import pack
    t = pack.get(getattr(s, "task", ""))
    if len(text) < MIN_LEN:
        why = "把各个维度串起来下结论" if t else "把价格、质量、交付、集中度串起来下结论"
        raise ValueError(f"请至少写 {MIN_LEN} 字（现在 {len(text)} 字），{why}")
    cov = coverage(text, t.dims if t else None)
    ai = generate(s.standard, text, cov, t)
    sim = max((difflib.SequenceMatcher(None, text, t).ratio() for t in s.ai_texts if t), default=0.0)
    s.overall = {"text": text, "cov": cov, "score": score(cov), "ai": ai, "sim": round(sim, 3), "ts": time.time()}
    s.ai_texts.append("".join(x["text"] for x in ai["sections"]))
    s.log("overall", f"提交整体分析结论（{len(text)} 字，覆盖 {sum(c['hit'] for c in cov)}/{len(cov)} 个维度）")
    return s.overall
