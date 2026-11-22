"""图表质量评判量表：5 个维度逐图打分，把“图好不好”变成可复核的专业判断。

5 个维度（每图每维 0 / 0.5 / 1 分）：
  ① 口径正确   这张图用到的指标，平台核对是否一致
  ② 决策适配   图表类型是否适合这张图要回答的经营问题（趋势 / 排名 / 明细 / 比率 / 达成率 / 层级 / 区域）
  ③ 维度绑定   图表的编码方式是否符合数据结构（饼图要求可加总的部分与整体，折线要求有序时间轴……）
  ④ 视觉可读   类别数量、标签长度与图表类型是否匹配
  ⑤ 支撑判断   能否直接看出结论：有选图理由、预警线 / 异常标红能显示出来、口径错误的图会误导判断
全部是程序规则，不经过大模型；规则原文同时显示给学生和老师。
"""
from __future__ import annotations

from .dashboard import panels
from .prompts import REQS

DIMS = [
    ("formula", "口径正确", "这张图用到的指标与平台标准值一致"),
    ("fit", "决策适配", "图表类型适合这张图要回答的经营问题"),
    ("bind", "维度绑定", "编码方式符合数据结构（时间、部分与整体、层级、地理）"),
    ("read", "视觉可读", "类别数量、标签长度与图表类型匹配"),
    ("judge", "支撑判断", "能直接看出结论：有选图理由、能显示预警线和异常"),
]
# 每张图回答的问题类型、依赖的口径
KIND = {"trend_buy": ("time", "amount"), "trend_ratio": ("time", "ratio"), "dev_table": ("detail", "dev"),
        "top5_sup": ("rank", "amount"), "low_pass": ("rate", "pass"), "sup_pass": ("rate", "pass"),
        "on_avg": ("single", "ontime"), "sup_ontime": ("tree", "ontime"), "prov_amt": ("geo", "amount")}
QUESTION = {"time": "看变化趋势", "detail": "查逐项明细", "rank": "比大小排名", "rate": "比率对比与预警",
            "single": "看单一达成率", "tree": "按省份—供应商分层看", "geo": "看区域分布"}
FIT = {"time": {"line": 1, "bar": .5}, "detail": {"table": 1, "bar": .5, "hbar": .5},
       "rank": {"hbar": 1, "bar": .5, "pie": .5}, "rate": {"bar": 1, "hbar": 1, "table": .5},
       "single": {"liquid": 1, "gauge": 1, "bar": .5, "table": .5}, "tree": {"sunburst": 1, "bar": .5, "hbar": .5, "table": .5},
       "geo": {"map": 1, "bar": .5, "hbar": .5, "table": .5}}
NAMES = {"line": "折线图", "bar": "柱状图", "hbar": "条形图", "pie": "饼图", "table": "表格", "liquid": "水球图", "gauge": "仪表盘",
         "sunburst": "旭日图", "map": "地图", "radar": "雷达图"}
_CHECK = {"amount": lambda n: "采购金额" in n and "比重" not in n, "ratio": lambda n: "比重" in n,
          "dev": lambda n: "偏离" in n, "pass": lambda n: "合格率" in n, "ontime": lambda n: "交付" in n}


def _bind(t: str, kind: str, unit: str, n: int) -> tuple[float, str]:
    if t == "pie":
        if unit == "%":
            return 0, "比率不能加总，饼图的“占比”没有意义"
        if kind == "time":
            return 0, "饼图丢掉了年份的先后顺序"
        return 1, ""
    if t == "line":
        return (1, "") if kind == "time" else (0, "折线表示连续变化，类别之间没有先后顺序")
    if t in ("liquid", "gauge"):
        return (1, "") if kind == "single" else (0, f"{NAMES[t]}只能放一个数，多项数据被平均后看不到差异")
    if t == "sunburst":
        return (1, "") if kind == "tree" else (0, "旭日图需要层级数据，这张图没有层级")
    if t == "map":
        return (1, "") if kind == "geo" else (0, "地图需要地理维度")
    if t == "radar":
        return (.5, "雷达图适合多维能力画像，用来比较同类项目不够准确") if kind == "rate" and n >= 4 else (0, "雷达图需要 4 个以上同量纲的维度")
    return 1, ""


def _read(t: str, labels: list, kind: str) -> tuple[float, str]:
    n = len(labels)
    if t == "pie":
        return (1, "") if n <= 6 else (.5, f"{n} 个扇区太多，小扇区难以分辨")
    if t == "radar":
        return (1, "") if 4 <= n <= 8 else (0, f"{n} 个维度不适合雷达图")
    if t == "bar":
        if n > 10:
            return .5, f"{n} 个类别挤在一张柱状图里，标签只能斜放，横向条形图更易读"
        return 1, ""
    if t == "table":
        return (1, "") if kind == "detail" or n <= 12 else (.5, "行数太多，表格难以一眼看出重点")
    if t == "line":
        return (1, "") if n >= 3 else (.5, "点太少，看不出趋势")
    return 1, ""


def evaluate(v) -> dict:
    """v：store.Version。返回每张图 5 维得分、各维平均（雷达图）和总分。"""
    titles = {k: t for k, t, _ in REQS}
    ok_of = {k: all(c["ok"] for c in v.checks if f(c["name"])) for k, f in _CHECK.items()}
    rows = []
    for p in panels(v.metrics):
        key = p["key"]
        kind, dep = KIND[key]
        t = v.charts.get(key) or "bar"
        notes = []
        f = 1.0 if ok_of[dep] else 0.0
        if not f:
            notes.append("口径与标准值不一致，图上的数是错的")
        fit = FIT[kind].get(t, 0)
        if fit < 1:
            best = max(FIT[kind], key=FIT[kind].get)
            notes.append(f"要回答“{QUESTION[kind]}”，{NAMES[best]}比{NAMES.get(t, t)}更合适")
        b, why = _bind(t, kind, p["unit"], len(p["labels"]))
        if why:
            notes.append(why)
        r, why = _read(t, p["labels"], kind)
        if why:
            notes.append(why)
        warn = bool(p.get("warn"))
        j = 0.0
        if f:
            j += .5 if (v.reasons or {}).get(key) else 0
            if not warn or t in ("bar", "hbar"):
                j += .5
            else:
                notes.append("这张图有预警标准，但所选图表画不出预警线，异常不显眼")
            if not (v.reasons or {}).get(key):
                notes.append("缺少选图理由")
        else:
            notes.append("口径错误的图会误导经营判断")
        rows.append({"key": key, "title": titles[key].replace("2022-2024年", ""), "type": NAMES.get(t, t),
                     "scores": [f, fit, b, r, j], "total": f + fit + b + r + j, "notes": notes})
    n = len(rows) or 1
    avg = [round(sum(x["scores"][i] for x in rows) / n * 100) for i in range(len(DIMS))]
    total = sum(x["total"] for x in rows)
    return {"dims": [{"key": k, "name": nm, "need": need} for k, nm, need in DIMS], "rows": rows, "avg": avg,
            "total": round(total, 1), "full": 5 * len(rows), "pct": round(total / (5 * n) * 100)}
