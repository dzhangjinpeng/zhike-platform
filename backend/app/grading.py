"""答题板：程序判对错；AI 只把错因变成追问；企业导师按岗位标准点评。"""
from __future__ import annotations

from . import llm
from .compute import Metrics
from .mentor import review as mentor_review
from .config import REFERENCE

BLANKS = {
    "y22": "2022 年采购金额（万元）", "y24": "2024 年采购金额（万元）", "r24": "2024 年采购金额占营业收入比重（%）",
    "sel": "反映采购额变化趋势最合适的图表", "minMat": "质量合格率最低的原材料", "minPass": "最低质量合格率（%）",
    "topSup": "采购金额排名第 1 的供应商", "topProv": "采购最集中的省份",
    "devMat": "采购价格高于市场价最多（价格偏离度最高）的原材料", "onAvg": "平均及时交付率（%）",
}
DEFAULT_HINTS = {
    "y22": "回到第 1 张折线图，看看 2022 年那个点的数值。", "y24": "回到第 1 张折线图，看看 2024 年那个点的数值。",
    "r24": "看第 2 张折线图；比重的分子是什么、分母是什么？", "sel": "年份是连续的时间序列，哪种图最能看出增减趋势？",
    "minMat": "看“合格率最低 5 种”柱状图，标红的是哪一种？", "minPass": "同一张柱状图上，标红那根柱子的数值是多少？",
    "topSup": "看“前 5 名供应商”条形图，最长的是哪一家？", "topProv": "看区块地图，颜色最深的是哪个省份？",
    "devMat": "看价格偏离度表，偏离度 = (采购单价 − 市场价格) ÷ 市场价格，正数最大的是哪一种？",
    "onAvg": "看“平均及时交付率”水球图上的数值。",
}



def _n(x) -> str:
    """去掉空格、统一大小写：学生写“pilot导丝”也算对"""
    return "".join(str(x).split()).lower()


def _prov(x) -> str:
    """“江西省”“上海市”“广西壮族自治区”只比较前面的地名，学生写“江西”也算对"""
    x = _n(x)
    for suf in ("壮族自治区", "回族自治区", "维吾尔自治区", "自治区", "特别行政区", "省", "市"):
        if x.endswith(suf):
            return x[: -len(suf)]
    return x

def _num(v):
    try:
        return float(str(v).replace(",", "").replace("%", "").replace("万元", "").strip())
    except ValueError:
        return None


def grade(answers: dict, std: Metrics) -> dict:
    a = std.agg
    last, first = max(a["buy"]), min(a["buy"])
    near = lambda v, t: (x := _num(v)) is not None and abs(x - t) <= 0.05
    ok = {
        "y22": near(answers.get("y22"), a["buy"][first]),
        "y24": near(answers.get("y24"), a["buy"][last]),
        "r24": near(answers.get("r24"), a["ratio"][last]),
        "sel": answers.get("sel") == "折线图",
        "minMat": _n(a["min_pass"]["name"]) in _n(answers.get("minMat", "")),
        "minPass": near(answers.get("minPass"), a["min_pass"]["value"]),
        "topSup": bool(answers.get("topSup")) and str(answers["topSup"]).strip()[:2] in a["top5_sup"][0]["name"],
        "topProv": bool(_n(answers.get("topProv", ""))) and _prov(a["top_prov"]["name"]) in _n(answers.get("topProv", "")),
    }
    max_dev = max(a["items"], key=lambda i: i["dev"])["name"]
    ok["devMat"] = bool(_n(answers.get("devMat", ""))) and _n(max_dev) in _n(answers.get("devMat", ""))
    ok["onAvg"] = near(answers.get("onAvg"), a["on_avg"])
    adv = str(answers.get("adv", "")).strip()
    ok["adv"] = len(adv) >= 20

    yr = lambda t: t.replace("2022", first).replace("2024", last)
    wrong = {k: yr(BLANKS[k]) for k in BLANKS if not ok[k]}
    ai = llm.board_hints(wrong, adv)
    hints = {k: str(ai["hints"].get(k) or yr(DEFAULT_HINTS[k])) for k in wrong}

    return {
        "ok": ok, "all": all(ok.values()), "hints": hints,
        "advice_comment": ai["advice_comment"] or ("建议有数据、有依据。" if ok["adv"] else "请结合具体数据写出至少 20 字的建议。"),
        "mentor": mentor_review(adv),   # 老师没设置企业导师时为 None
    }
