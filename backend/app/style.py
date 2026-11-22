"""从学生提示词里读出“怎么画”：每张图用什么图表、整体风格、突出哪张图。

全部是程序规则，不经过大模型。目的：学生写什么，大屏就跟着变；写错（如比率用饼图）
由图表质量量表指出，而不是悄悄替学生改成标准答案。
"""
from __future__ import annotations

import re

# 图表叫法 → 类型。顺序：长词在前，避免“条形”被“柱形”之类吃掉
CHART_WORDS = [
    (r"横向条形|条形图|条形|横向柱", "hbar"),
    (r"柱状图|柱形图|柱状|柱形|柱图", "bar"),
    (r"折线图|折线|趋势线|曲线", "line"),
    (r"环形图|饼图|饼状|环图|圆饼", "pie"),
    (r"明细表|数据表|表格|列表", "table"),
    (r"水球图|水球", "liquid"),
    (r"仪表盘|仪表图|仪表", "gauge"),
    (r"旭日图|旭日", "sunburst"),
    (r"区块地图|地图|热力地图", "map"),
    (r"雷达图|雷达", "radar"),
]

# 面板叫法 → 面板 key。顺序：更具体的在前（“供应商合格率”先于“合格率”）
PANEL_WORDS = [
    (r"供应商[^，,。；;]{0,4}合格率", ["sup_pass"]),
    (r"(各|每家)?供应商[^，,。；;]{0,6}交付率", ["sup_ontime"]),
    (r"平均[^，,。；;]{0,4}交付率|交付率均值|整体交付率", ["on_avg"]),
    (r"营收占比|占营业收入|收入比重|占比趋势|比重", ["trend_ratio"]),
    (r"偏离度|价格偏离", ["dev_table"]),
    (r"前\s*5|前五|供应商排名|供应商采购金额|top\s*5", ["top5_sup"]),
    (r"原材料[^，,。；;]{0,4}合格率|最低\s*5|最低五|合格率", ["low_pass"]),
    (r"交付率", ["on_avg"]),
    (r"省份|各省|区域|地区|省", ["prov_amt"]),
    (r"采购金额|采购规模|年度采购", ["trend_buy"]),        # 弱匹配：同一句已点名别的图（如“各省采购金额”）时不算
    (r"时间趋势|年度趋势", ["trend_buy", "trend_ratio"]),
    (r"比率对比|比率类", ["low_pass", "sup_pass"]),
]

THEMES = {
    "dark": (r"深色|暗色|科技|夜间|黑色背景|蓝色科技", "深色科技"),
    "light": (r"浅色|商务|白底|明亮|清新", "浅色商务"),
    "report": (r"财报|报告风|打印|黑白|极简|简洁", "财报简洁"),
}
THEME_NAMES = {k: v[1] for k, v in THEMES.items()}

_HERO = r"突出|重点展示|放大|主图|核心图|最重要|最想突出|放在最前|置顶|C\s*位"
_NEG = re.compile(r"不要|不用|别|不必|不需要|无需")


def _clauses(text: str) -> list[str]:
    return [c for c in re.split(r"[。；;\n，,]", text) if c.strip()]


def _panels_in(clause: str) -> list[str]:
    """一个分句里提到了哪些面板（已匹配的片段挖掉，避免“供应商合格率”又算一次“合格率”）"""
    got, rest = [], clause
    for pat, keys in PANEL_WORDS:
        if re.search(pat, rest, re.I):
            if keys == ["trend_buy"] and got:
                continue
            got += [k for k in keys if k not in got]
            rest = re.sub(pat, "※", rest, flags=re.I)
    return got


def parse_charts(text: str) -> dict:
    """{面板 key: 图表类型}，只收学生在同一分句里同时点名了面板和图表的项"""
    out = {}
    for c in _clauses(text):
        if _NEG.search(c):          # “不要用饼图”这类否定句不算指定
            continue
        types = [t for pat, t in CHART_WORDS if re.search(pat, c)]
        if len(types) != 1:         # 一句里出现多种图表（如列举可选项）不猜
            continue
        for k in _panels_in(c):
            out[k] = types[0]
    return out


def parse_style(text: str) -> dict:
    """{theme, hero}：只收写得明确的。主题同时出现多种（如照抄“深色 / 浅色 / 财报”选项）视为没选。"""
    out = {}
    hit = [k for k, (pat, _) in THEMES.items() if re.search(pat, text)]
    if len(hit) == 1:
        out["theme"] = hit[0]
    for c in _clauses(text):
        if re.search(_HERO, c, re.I) and not _NEG.search(c):
            ps = _panels_in(c)
            if len(ps) == 1:
                out["hero"] = ps[0]
    return out


def describe(charts_changed: dict, style: dict, names: dict) -> str:
    """给学生的一句话回执：这次按你的要求改了什么"""
    from .chartqa import NAMES as TYPE_NAMES
    bits = [f"{names[k]}用{TYPE_NAMES.get(t, t)}" for k, t in charts_changed.items() if k in names]
    if style.get("theme"):
        bits.append(f"整体采用{THEME_NAMES[style['theme']]}风格")
    if style.get("hero"):
        bits.append(f"放大突出「{names.get(style['hero'], style['hero'])}」")
    return "按你的要求：" + "；".join(bits) + "。" if bits else ""
