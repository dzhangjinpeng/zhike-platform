"""提示词规范检查：把“规范使用提示词”拆成 5 个可检查的要素，每次生成大屏都由程序逐条判断。

为什么要查：AI 最隐蔽的错误不是编造信息，而是基础逻辑错位（如营收占比分子分母写反）。
提示词里把任务、口径、图表、数据约束、输出要求写清楚，才能让 AI 按规范工作、让结果可核对。
判断全部是程序规则（关键词 + 计算层记录的口径），不经过大模型；每个要素 1 分，共 5 分。
"""
from __future__ import annotations

import re

from .compute import INDICATORS

# (key, 要素名, 判断说明, 没写到时的提示)
ITEMS = [
    ("task", "任务与数据来源", "说明要做什么、基于哪些数据",
     "写明任务（生成采购分析大屏）和数据来源（已清洗的 3 张数据表），AI 才不会自己找数据"),
    ("formula", "指标口径", "4 个指标都写明计算公式",
     "把营收占比、偏离度、合格率、交付率的公式写成“分子 ÷ 分母 × 100%”，口径不写 AI 就会自己猜，最容易把分子分母弄反"),
    ("chart", "图表要求", "指定图表类型或要求说明选图理由",
     "写明趋势、排名、比率各用什么图，或要求 AI 说明每张图为何这样选"),
    ("guard", "数据约束", "要求数值以平台计算为准、不得编造或删改",
     "加一句“所有数值以平台计算结果为准，不得编造、删改或美化数据”，给 AI 划出红线"),
    ("output", "输出与核对要求", "说明输出形式或要求标注、解释、核对",
     "写明要输出什么（标题、单位、预警线、选图说明），并要求结果可核对"),
]

# 学生在本条里写出了公式：指标名后 40 字内出现除号（计算层记录的口径也算）
_FORMULA = {"ratio": r"(营收占比|占营业收入比重|采购金额占比)", "dev": r"偏离度", "pass": r"合格率", "ontime": r"交付率"}
_TASK = re.compile(r"大屏|可视化|图表")
_SRC = re.compile(r"数据表|已清洗|清洗后|明细表|采购数据|平台数据|三张表|3 ?张")
_CHART = re.compile(r"折线|柱状|柱形|条形|饼图|表格|水球|旭日|地图|雷达|选图|图表类型|什么图|哪种图")
_GUARD = re.compile(r"真实|编造|虚构|删改|删除|美化|篡改|如实|不得修改|不要修改|不能修改|以平台|计算层|程序计算|平台计算|原始数据")
_OUTPUT = re.compile(r"说明|理由|为何|为什么|标注|单位|预警|标题|保留|核对|校验|解释")


def check(text: str, stated: set[str] | list[str]) -> dict:
    """text：学生本条消息；stated：截至本条，学生已写明口径的指标（计算层记录）。"""
    stated = set(stated) | {k for k, w in _FORMULA.items() if re.search(w + r"[^。；;\n]{0,40}?[÷/]", text)}
    hit = {
        "task": bool(_TASK.search(text) and _SRC.search(text)),
        "formula": all(k in stated for k in INDICATORS),
        "chart": bool(_CHART.search(text)),
        "guard": bool(_GUARD.search(text)),
        "output": bool(_OUTPUT.search(text)),
    }
    items = [{"key": k, "name": n, "need": need, "ok": hit[k], "tip": "" if hit[k] else tip} for k, n, need, tip in ITEMS]
    return {"items": items, "score": sum(i["ok"] for i in items)}


def best(versions) -> int | None:
    """各版大屏提示词里的最高分；旧存档没有记录时返回 None（计分时按满分处理）。"""
    got = [v.prompt["score"] for v in versions if getattr(v, "prompt", None)]
    if not got:
        return None if versions else 0
    return max(got)
