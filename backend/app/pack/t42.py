"""任务 4.2 销售分析。

数据：课程实训平台大数据平台数据源「康佳医疗销售分析数据」9 张表，原样读取，金额单位万元。
任务书要点：建数据抽取模型（产品表按“产品名称”、省份表按“省/自治区”关联实际与预计），
做 12 张图 + 标题的销售分析大屏，其中要新增“计划完成度”计算列；答题板完成销售业务分析。
计划完成度 = 实际营业收入 ÷ 预计营业收入；产品行业、地区的预计数由所属产品、省份的预计数汇总。
"""
from __future__ import annotations

import functools

import numpy as np
import pandas as pd

from . import fin
from .base import Blank, Field, PackData, PackMetrics, Req, check_row, ev, r2
from .spec import Task

FILE = "康佳医疗销售分析数据.xlsx"
V = ["营业收入", "营业收入预计", "营业收入合计"]


class DataMissing(fin.DataMissing):
    pass


@functools.lru_cache(maxsize=1)
def load_sales() -> dict:
    p = fin.data_dir() / FILE
    if not p.exists():
        raise DataMissing(f"服务器上缺少本任务的数据文件：{FILE}（应放在 {fin.data_dir()}）")
    x = pd.ExcelFile(p)
    return {sh: x.parse(sh) for sh in x.sheet_names}


def _yr(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["年份"] = df["年份"].astype(str).str[:4]
    return df.set_index("年份")


class T42(Task):
    no = "4.2"
    name = "销售分析"
    fields = [
        Field("plan", "计划完成度", "[营业收入] / [营业收入预计]", V, "%", ("营业收入计划完成度", "计划完成率"),
              "实际 ÷ 预计，低于 100% 表示没有完成计划"),
        Field("share", "营业收入占比", "[营业收入] / [营业收入合计]", V, "%", ("收入占比", "销售收入占比"),
              "某一项的营业收入 ÷ 同口径营业收入合计"),
    ]
    order = ["plan", "share"]
    var_words = {
        "营业收入预计数": "营业收入预计", "预计营业收入": "营业收入预计", "营业收入预计": "营业收入预计", "计划营业收入": "营业收入预计",
        "营业收入计划": "营业收入预计", "计划收入": "营业收入预计", "预计收入": "营业收入预计", "预计数": "营业收入预计", "计划数": "营业收入预计",
        "营业收入合计": "营业收入合计", "营业收入总额": "营业收入合计", "营业收入总计": "营业收入合计", "收入合计": "营业收入合计", "总收入": "营业收入合计",
        "实际营业收入": "营业收入", "实际收入": "营业收入", "实际数": "营业收入", "营业收入": "营业收入", "营收": "营业收入", "销售收入": "营业收入",
    }
    reqs = [
        Req("total", "各年份营业收入变化趋势", "line", r"各年份|营业收入变化趋势|年度营业收入"),
        Req("reg_t", "各地区2022-2024年营业收入变化趋势", "line", r"各地区[^，。；]{0,12}趋势"),
        Req("ind_t", "各产品行业2022-2024年营业收入变化趋势", "line", r"产品行业[^，。；]{0,12}趋势"),
        Req("prod_t", "各产品2022-2024年年份营业收入变化趋势", "line", r"各产品[^，。；行]{0,12}趋势"),
        Req("ind_s", "2024年各产品行业营业收入占比", "pie", r"产品行业[^，。；]{0,8}占比"),
        Req("ind_p", "2024年各产品行业营业收入计划完成度", "bar", r"产品行业[^，。；]{0,8}完成度"),
        Req("prod_s", "2024年各产品营业收入占比", "rose", r"各产品[^，。；行]{0,8}占比"),
        Req("prod_p", "2024年各产品营业收入计划完成度", "bar", r"各产品[^，。；行]{0,8}完成度"),
        Req("reg_v", "2024年各地区营业收入总额", "treemap", r"各地区[^，。；]{0,8}总额"),
        Req("reg_p", "2024年各地区营业收入计划完成度", "hbar", r"各地区[^，。；]{0,8}完成度"),
        Req("prov_v", "2024年各省份营业收入总额", "map", r"各省份?[^，。；]{0,8}总额|省份[^，。；]{0,4}地图"),
        Req("prov_s", "2024年各省份营业收入占比", "pie", r"各省份?[^，。；]{0,8}占比"),
    ]
    blanks = [
        Blank("tot24", "2024 年康佳医疗营业收入总额", "num", "万元", hint="看“各年份营业收入变化趋势”折线图 2024 年那个点。"),
        Blank("g24", "2024 年营业收入较 2023 年的增长率", "num", "%", hint="增长率 = (本年 − 上年) ÷ 上年，两个数都在第 1 张折线图上。"),
        Blank("sel", "呈现各年份营业收入变化趋势最合适的图表", "select", opts=("折线图", "饼图", "玫瑰图", "树状图"),
              hint="年份是连续的时间序列，哪种图最能看出增减？"),
        Blank("topInd", "2024 年营业收入占比最高的产品行业", "text", hint="看“2024 年各产品行业营业收入占比”饼图，最大的扇区。"),
        Blank("topIndShare", "该产品行业 2024 年营业收入占比", "num", "%", hint="同一张饼图上这个扇区的百分比。"),
        Blank("prodMax", "2024 年计划完成度最高的产品", "text", hint="看“2024 年各产品营业收入计划完成度”柱状图，最高的那根。"),
        Blank("prodMaxV", "该产品 2024 年计划完成度", "num", "%", hint="同一张柱状图上最高那根柱子的数值。"),
        Blank("prodUnder", "2024 年没有完成计划（完成度低于 100%）的产品个数", "num", "个", hint="数一数产品计划完成度柱状图里低于 100% 预警线的柱子。"),
        Blank("topReg", "2024 年营业收入最高的地区", "text", hint="看“2024 年各地区营业收入总额”树状图，面积最大的块。"),
        Blank("regMin", "2024 年计划完成度最低的地区", "text", hint="看“2024 年各地区营业收入计划完成度”条形图，最短的那条。"),
        Blank("topProv", "2024 年营业收入最高的省份", "text", hint="看地图上颜色最深的省份，或省份占比饼图里最大的扇区。"),
    ]
    dims = [
        ("scale", "收入规模与增长", ("营业收入总额", "增长", "规模", "总额", "趋势"), "营业收入总额与增长率"),
        ("product", "产品与行业贡献", ("产品", "行业", "占比", "贡献", "医疗器械"), "占比最高的产品行业、产品"),
        ("plan", "计划完成度", ("计划", "完成度", "预计", "目标"), "计划完成度最高、最低的产品或地区"),
        ("region", "区域与客户分布", ("地区", "省", "区域", "华东", "客户", "市场"), "营业收入最高的地区、省份"),
        ("risk", "短板与风险", ("未完成", "下降", "短板", "风险", "依赖", "集中", "低于"), "没有完成计划或收入下降的项目"),
        ("advice", "结论与建议", ("建议", "应当", "应该", "需要", "措施", "改进", "加强", "优化", "开拓"), "有针对性、可执行的改进措施"),
    ]
    rules = [
        ("数据源", "选择数据源与数据连接", 10, "调用资源中心的 9 张销售数据表 10"),
        ("趋势", "营业收入趋势分析", 15, "答题板 2024 年营业收入总额 5、增长率 5、趋势图表选型 5"),
        ("贡献", "营业收入贡献分析", 15, "大屏核对营业收入占比口径 5（自己写明并首次就一致得满分，订正后或始终未写明得八成）；答题板占比最高的产品行业 5、占比 5"),
        ("客户维度", "营业收入客户维度分析", 15, "答题板营业收入最高的地区 5、计划完成度最低的地区 5、营业收入最高的省份 5"),
        ("计划完成度", "营业收入计划完成度", 15, "大屏核对计划完成度口径 5；答题板完成度最高的产品 4、完成度 3、未完成计划的产品个数 3"),
        ("大屏", "营业收入分析可视化综合大屏呈现", 15, "提示词规范 5（5 要素各 1，取各版最高）；12 张图表类型符合任务书要求 5（按比例）；最终版大屏核对全部通过 5"),
        ("分析", "康佳医疗营业收入分析", 15, "整体分析结论 6 个维度各 1.5（有数据支撑才得满分）；答题板管理建议 6；与 AI 回复高度相似扣 5"),
    ]

    def load(self):
        t = load_sales()
        files = [{"name": sh, "rows": int(len(df)), "cols": int(df.shape[1]), "kind": "康佳医疗销售分析数据"} for sh, df in t.items()]
        log = [
            {"step": "读取数据源", "detail": f"「{FILE}」共 {len(t)} 张表：营业收入总额、各产品行业 / 各地区 / 各省份 / 各产品营业收入，以及产品、省份的实际与预计数",
             "effect": f"{len(t)} 张表"},
            {"step": "建立关系", "detail": "各产品营业收入数据 ↔ 各产品营业收入预计数据，按「产品名称」关联；各省份营业收入数据 ↔ 各省份营业收入预计数据，按「省/自治区」关联",
             "effect": "2 组关系"},
            {"step": "地理字段", "detail": "「省/自治区」设为地理位置（省/直辖市），用于中国地图", "effect": "34 个省级区域"},
            {"step": "统一年份", "detail": "「年份」由文本（如“2024年”）转为数值年份", "effect": "程序处理"},
            {"step": "汇总预计数", "detail": "产品行业的预计数 = 所属产品预计数之和；地区的预计数 = 所属省份预计数之和（用于计划完成度）", "effect": "程序汇总"},
            {"step": "如实保留", "detail": "原始数据不做修改；个别省份某年预计数明显偏离（如澳门特别行政区 2023 年预计 90000 万元），照原样保留，分析时注意说明",
             "effect": "不改数"},
        ]
        return PackData(task=self.no, company=self.company, files=files, log=log)

    def compute(self, formulas=None):
        f = self.full(formulas)
        t = load_sales()
        tot = _yr(t["2022-2024年营业收入总额"])["营业收入"]
        reg = _yr(t["2022-2024年各地区营业收入数据"])
        ind = _yr(t["2022-2024年各产品行业营业收入数据"])
        prod = _yr(t["2022-2024年各产品营业收入数据"])
        pa, pp = t["各产品营业收入数据"], t["各产品营业收入预计数据"]
        sa, sp = t["各省份营业收入数据"], t["各省份营业收入预计数据"]
        ys = self.years
        # 产品：实际 + 预计（按产品名称关联）
        P = pa.merge(pp[["产品名称", "2024年营业收入预计"]], on="产品名称")
        P = pd.DataFrame({"名称": P["产品名称"], "行业": P["产品所属行业"], "营业收入": P["2024年营业收入"], "营业收入预计": P["2024年营业收入预计"]})
        # 省份：实际 + 预计（按省/自治区关联）
        S = sa.merge(sp[["省/自治区", "2024年营业收入预计"]], on="省/自治区")
        S = pd.DataFrame({"名称": S["省/自治区"], "地区": S["地区"], "营业收入": S["2024年营业收入"], "营业收入预计": S["2024年营业收入预计"]})
        # 产品行业、地区：实际取各自的表，预计由产品、省份汇总
        I = pd.DataFrame({"名称": list(ind.columns), "营业收入": [ind.loc["2024", c] for c in ind.columns]})
        I["营业收入预计"] = I["名称"].map(P.groupby("行业")["营业收入预计"].sum())
        R = pd.DataFrame({"名称": list(reg.columns), "营业收入": [reg.loc["2024", c] for c in reg.columns]})
        R["营业收入预计"] = R["名称"].map(S.groupby("地区")["营业收入预计"].sum())
        fp, fs = self.field("plan"), self.field("share")
        for d in (P, S, I, R):
            d["营业收入合计"] = d["营业收入"].sum()
            d["plan"] = ev(f["plan"], d, fp)
            d["share"] = ev(f["share"], d, fs)
        rows = lambda d: [{"name": r["名称"], "rev": r2(r["营业收入"]), "plan_amt": r2(r["营业收入预计"]), "plan": r2(r["plan"]), "share": r2(r["share"])}
                          for _, r in d.iterrows()]
        agg = {
            "company": self.company, "years": ys,
            "total": {y: r2(tot[y]) for y in ys},
            "reg_t": {c: {y: r2(reg.loc[y, c]) for y in ys} for c in reg.columns},
            "ind_t": {c: {y: r2(ind.loc[y, c]) for y in ys} for c in ind.columns},
            "prod_t": {c: {y: r2(prod.loc[y, c]) for y in ys} for c in prod.columns},
            "ind": rows(I), "prod": rows(P), "reg": rows(R), "prov": rows(S),
        }
        return PackMetrics(formulas=dict(f), agg=agg)

    def panels(self, m):
        a, ys = m.agg, self.years
        L = [f"{y}年" for y in ys]
        multi = lambda src: [{"name": k, "data": [v[y] for y in ys]} for k, v in src.items()]
        one = lambda rows, k, nm: {"cats": [x["name"] for x in rows], "series": [{"name": nm, "data": [x[k] for x in rows]}]}
        prov = sorted(a["prov"], key=lambda x: -(x["rev"] or 0))
        return [
            {"key": "total", "cats": L, "series": [{"name": "营业收入", "data": [a["total"][y] for y in ys]}], "unit": "万元"},
            {"key": "reg_t", "cats": L, "series": multi(a["reg_t"]), "unit": "万元"},
            {"key": "ind_t", "cats": L, "series": multi(a["ind_t"]), "unit": "万元"},
            {"key": "prod_t", "cats": L, "series": multi(a["prod_t"]), "unit": "万元"},
            {"key": "ind_s", **one(a["ind"], "share", "营业收入占比"), "unit": "%", "pct": True},
            {"key": "ind_p", **one(a["ind"], "plan", "计划完成度"), "unit": "%", "warn": 100},
            {"key": "prod_s", **one(a["prod"], "share", "营业收入占比"), "unit": "%", "pct": True},
            {"key": "prod_p", **one(a["prod"], "plan", "计划完成度"), "unit": "%", "warn": 100},
            {"key": "reg_v", **one(a["reg"], "rev", "2024年营业收入"), "unit": "万元"},
            {"key": "reg_p", **one(a["reg"], "plan", "计划完成度"), "unit": "%", "warn": 100},
            {"key": "prov_v", **one(prov, "rev", "2024年营业收入"), "unit": "万元", "geo": True},
            {"key": "prov_s", **one(prov, "share", "营业收入占比"), "unit": "%", "pct": True},
        ]

    def _top(self, rows, k, low=False):
        ok = [x for x in rows if x[k] is not None]
        return (min if low else max)(ok, key=lambda x: x[k]) if ok else {"name": "—", k: None}

    def insights(self, m):
        a, ys = m.agg, self.years
        g = (a["total"][ys[-1]] - a["total"][ys[-2]]) / a["total"][ys[-2]] * 100
        ti, tp, tr, pv = self._top(a["ind"], "share"), self._top(a["prod"], "share"), self._top(a["reg"], "rev"), self._top(a["prov"], "rev")
        pmax, pmin = self._top(a["prod"], "plan"), self._top(a["prod"], "plan", True)
        rmin, imin = self._top(a["reg"], "plan", True), self._top(a["ind"], "plan", True)
        under = sum(1 for x in a["prod"] if x["plan"] is not None and x["plan"] < 100)
        fall = [k for k, v in a["reg_t"].items() if v[ys[-1]] < v[ys[-2]]]
        pfall = [k for k, v in a["prod_t"].items() if v[ys[-1]] < v[ys[-2]]]
        f = lambda v: "—" if v is None else f"{v:.2f}%"
        return {
            "total": f"{ys[-1]} 年 {a['total'][ys[-1]]:,.2f} 万元，较上年增长 {g:.2f}%",
            "reg_t": f"{ys[-1]} 年较上年下降的地区：{'、'.join(fall)}" if fall else "各地区收入均较上年增长",
            "ind_t": f"{ti['name']}收入规模遥遥领先",
            "prod_t": f"较上年下降的产品：{'、'.join(pfall)}" if pfall else "各产品收入均较上年增长",
            "ind_s": f"{ti['name']}占 {f(ti['share'])}",
            "ind_p": f"完成度最低：{imin['name']} {f(imin['plan'])}",
            "prod_s": f"占比最高：{tp['name']} {f(tp['share'])}",
            "prod_p": f"最高 {pmax['name']} {f(pmax['plan'])}，最低 {pmin['name']} {f(pmin['plan'])}；{under} 个产品低于 100%",
            "reg_v": f"{tr['name']} {tr['rev']:,.2f} 万元最高",
            "reg_p": f"完成度最低：{rmin['name']} {f(rmin['plan'])}",
            "prov_v": f"{pv['name']} {pv['rev']:,.2f} 万元最高",
            "prov_s": f"{pv['name']}占 {f(pv['share'])}，单省占比都不高，区域分布较分散",
        }

    def kpis(self, m):
        a, ys = m.agg, self.years
        g = (a["total"][ys[-1]] - a["total"][ys[-2]]) / a["total"][ys[-2]] * 100
        tot_plan = sum(x["plan_amt"] for x in a["prod"])
        ti = self._top(a["ind"], "share")
        tr = self._top(a["reg"], "rev")
        return [[f"{ys[-1]} 年营业收入", f"{a['total'][ys[-1]]:,.2f}", "万元"], ["较上年增长", f"{g:.2f}", "%"],
                ["整体计划完成度", f"{a['total'][ys[-1]] / tot_plan * 100:.2f}", "%"],
                [f"{ti['name']}占比", "—" if ti["share"] is None else f"{ti['share']:.2f}", "%"],
                [f"{tr['name']}收入", f"{tr['rev']:,.2f}", "万元"], ["产品数 / 省份数", f"{len(a['prod'])} / {len(a['prov'])}", ""]]

    def _pick(self, std):
        a = std.agg
        return {"ind": self._top(a["ind"], "share")["name"], "reg": self._top(a["reg"], "rev")["name"],
                "prod": self._top(a["prod"], "plan", True)["name"], "prodS": self._top(a["prod"], "share")["name"],
                "prov": self._top(a["prov"], "rev")["name"]}

    def checks(self, stu, std):
        pk = self._pick(std)
        get = lambda m, grp, name, k: next((x[k] for x in m.agg[grp] if x["name"] == name), None)
        rows = [("ind", pk["ind"], "plan", "产品行业"), ("reg", pk["reg"], "plan", "地区"), ("prod", pk["prod"], "plan", "产品"),
                ("ind", pk["ind"], "share", "产品行业"), ("prod", pk["prodS"], "share", "产品"), ("prov", pk["prov"], "share", "省份")]
        nm = {"plan": "营业收入计划完成度", "share": "营业收入占比"}
        return [check_row(f"2024 年{name}{nm[k]}", get(stu, g, name, k), get(std, g, name, k), "%", k) for g, name, k, _ in rows]

    def answers(self, std):
        a, ys = std.agg, self.years
        ti, pm, rmin = self._top(a["ind"], "share"), self._top(a["prod"], "plan"), self._top(a["reg"], "plan", True)
        return {"tot24": a["total"][ys[-1]], "g24": r2((a["total"][ys[-1]] - a["total"][ys[-2]]) / a["total"][ys[-2]] * 100), "sel": "折线图",
                "topInd": ti["name"], "topIndShare": ti["share"], "prodMax": pm["name"], "prodMaxV": pm["plan"],
                "prodUnder": float(sum(1 for x in a["prod"] if x["plan"] < 100)), "topReg": self._top(a["reg"], "rev")["name"],
                "regMin": rmin["name"], "topProv": self._top(a["prov"], "rev")["name"]}

    def risks(self, m):
        a, ys = m.agg, self.years
        out = []
        if any((x["share"] or 0) > 100 for x in a["ind"] + a["prod"]):
            out.append("口径风险：按你写的公式，有占比超过 100%，占比的分母应是同口径营业收入合计，请到第 3 步平台核对。")
        under = [x for x in a["prod"] if x["plan"] is not None and x["plan"] < 100]
        if under:
            out.append(f"计划风险：有 {len(under)} 个产品没有完成 2024 年计划（柱状图低于 100% 预警线），请自己找出并分析原因。")
        fall = [k for k, v in a["reg_t"].items() if v[ys[-1]] < v[ys[-2]]]
        if fall:
            out.append(f"区域风险：有 {len(fall)} 个地区 2024 年收入低于上年，请在地区趋势折线图中定位。")
        return out

    def facts(self, m):
        a, ys = m.agg, self.years
        f2 = lambda v: "—" if v is None else f"{v:.2f}"
        ans = self.answers(m)
        under = [f"{x['name']}（{x['plan']:.2f}%）" for x in a["prod"] if x["plan"] is not None and x["plan"] < 100]
        return {
            "公司": a["company"], "年份": f"{ys[0]}–{ys[-1]}",
            "营业收入总额（万元）": {y: f"{a['total'][y]:,.2f}" for y in ys},
            f"{ys[-1]} 年营业收入增长率（%）": f2(ans["g24"]),
            "2024年各产品行业营业收入占比（%）": {x["name"]: f2(x["share"]) for x in a["ind"]},
            "2024年各产品行业计划完成度（%）": {x["name"]: f2(x["plan"]) for x in a["ind"]},
            "2024年各产品营业收入占比（%）": {x["name"]: f2(x["share"]) for x in a["prod"]},
            "2024年各产品计划完成度（%）": {x["name"]: f2(x["plan"]) for x in a["prod"]},
            "未完成计划的产品": under,
            "2024年各地区营业收入（万元）": {x["name"]: f"{x['rev']:,.2f}" for x in a["reg"]},
            "2024年各地区计划完成度（%）": {x["name"]: f2(x["plan"]) for x in a["reg"]},
            "2024年营业收入最高的省份": f"{ans['topProv']}",
            "2024年较上年下降的地区": [k for k, v in a["reg_t"].items() if v[ys[-1]] < v[ys[-2]]],
        }

    def rule_report(self, fx):
        ys = self.years
        tot = fx["营业收入总额（万元）"]
        ind, iplan = fx["2024年各产品行业营业收入占比（%）"], fx["2024年各产品行业计划完成度（%）"]
        top_i = max(ind, key=lambda k: float(ind[k]))
        reg = fx["2024年各地区营业收入（万元）"]
        top_r = max(reg, key=lambda k: float(reg[k].replace(",", "")))
        rplan = fx["2024年各地区计划完成度（%）"]
        low_r = min(rplan, key=lambda k: float(rplan[k]))
        pplan = fx["2024年各产品计划完成度（%）"]
        hi_p = max(pplan, key=lambda k: float(pplan[k]))
        g = fx[f"{ys[-1]} 年营业收入增长率（%）"]
        under = fx["未完成计划的产品"]
        fall = fx["2024年较上年下降的地区"]
        return [
            {"key": "scale", "title": "收入规模与增长",
             "text": f"{fx['年份']} 年营业收入由 {tot[ys[0]]} 万元增至 {tot[ys[-1]]} 万元，{ys[-1]} 年较上年增长 {g}%，整体保持增长，但增速需要持续关注。"},
            {"key": "product", "title": "产品与行业贡献",
             "text": f"{ys[-1]} 年{top_i}营业收入占比 {ind[top_i]}%，是收入的绝对主体；药品与医疗服务业务占比较小，收入结构高度依赖医疗器械。"},
            {"key": "plan", "title": "计划完成度",
             "text": f"产品中{hi_p}计划完成度最高（{pplan[hi_p]}%）；产品行业中完成度最低的是 {min(iplan, key=lambda k: float(iplan[k]))}"
                     f"（{min(iplan.values(), key=float)}%）。" + (f"未完成计划的产品有：{'、'.join(under)}。" if under else "")},
            {"key": "region", "title": "区域与客户分布",
             "text": f"{top_r}营业收入 {reg[top_r]} 万元，居各地区之首；营业收入最高的省份是 {fx['2024年营业收入最高的省份']}。"
                     f"地区中计划完成度最低的是 {low_r}（{rplan[low_r]}%）。"},
            {"key": "risk", "title": "短板与风险",
             "text": ("2024 年收入低于上年的地区有：" + "、".join(fall) + "；" if fall else "") + "核心产品没有完成计划，主力产品增长放缓会直接拖累整体收入。"},
            {"key": "advice", "title": "结论与建议",
             "text": "整体看，收入稳步增长但结构集中、主力产品未完成计划。建议：分析核心产品未达成计划的原因，调整销售策略；"
                     "加大药品和医疗服务等高增长业务投入；对收入下降、完成度低的地区制定专项开拓计划，并按季度跟踪计划完成度。"},
        ]

    def score(self, s, x):
        b = (s.board or {}).get("ok", {})
        hit = lambda k, p: p if b.get(k) else 0
        from .. import config, promptcheck
        pp = promptcheck.best(s.versions)
        last = s.versions[-1] if s.versions else None
        ov = (s.overall or {}).get("score", 0)
        return [
            10 if s.clean else 0,
            hit("tot24", 5) + hit("g24", 5) + hit("sel", 5),
            round(5 * self.credit(s, "share") + hit("topInd", 5) + hit("topIndShare", 5), 1),
            hit("topReg", 5) + hit("regMin", 5) + hit("topProv", 5),
            round(5 * self.credit(s, "plan") + hit("prodMax", 4) + hit("prodMaxV", 3) + hit("prodUnder", 3), 1),
            round(((5 if pp is None else pp) if s.versions else 0) + 5 * self.chart_credit(s, self) + (5 if last and last.ok else 0), 1),
            round(max(0, ov * 1.5 + hit("adv", 6) - (5 if x["copy"] or (s.overall or {}).get("sim", 0) >= config.COPY_THRESHOLD else 0)), 1),
        ]

    def prompts(self, std):
        return [
            {"id": "p1", "title": "① 标准一键生成销售大屏", "tag": "课中主用",
             "text": "【任务与数据来源】请基于平台已读取的康佳医疗销售分析数据（9 张表，产品表按产品名称、省份表按省/自治区关联实际与预计数），"
                     "生成「康佳医疗销售分析可视化综合大屏」。【指标口径】计划完成度 = 营业收入 ÷ 营业收入预计 × 100%；营业收入占比 = 营业收入 ÷ 营业收入合计 × 100%。"
                     "【图表要求】各年份、各地区、各产品行业、各产品的收入趋势用折线图；产品行业占比和省份占比用饼图，产品占比用玫瑰图；"
                     "计划完成度用柱状图（地区用条形图）；地区收入总额用树状图，省份收入总额用地图。"
                     "【数据约束】所有数值以平台计算结果为准，不得编造、删改或美化数据。【输出与核对】金额单位万元、保留两位小数，计划完成度标出 100% 参考线，并说明选图理由。"},
            {"id": "p2", "title": "② 核对不一致后的精准订正", "tag": "核对排错",
             "text": "平台核对提示「计划完成度」与标准值不一致。请按订正后的口径重新生成：计划完成度 = 营业收入（实际）÷ 营业收入预计 × 100%，其他口径保持不变。"},
            {"id": "p3", "title": "③ 追问选图依据", "tag": "选图诊断",
             "text": "为什么各年份营业收入趋势用折线图而不用饼图？为什么产品占比可以用玫瑰图？请逐一说明，不要出现具体数值。"},
            {"id": "p5", "title": "⑤ 按汇报对象调整呈现", "tag": "个性化呈现",
             "text": "这份大屏要在年度工作会议上向销售总监汇报，请整体改为浅色商务风格，重点突出各产品计划完成度，其他图表保持任务书要求的类型。"},
            {"id": "p4", "title": "④ 销售管理建议框架", "tag": "决策分析",
             "text": "请基于平台核对通过的指标，从产品结构、计划完成、区域布局三方面各提一个引导我思考的问题，帮助我写出自己的销售管理建议，不要直接给结论。"},
        ]

    RIGHT = "请生成康佳医疗销售分析大屏，计划完成度 = 营业收入 ÷ 营业收入预计 × 100%，营业收入占比 = 营业收入 ÷ 营业收入合计 × 100%，数值以平台计算为准，不得编造"
    WRONG = "请生成康佳医疗销售分析大屏，计划完成度 = 营业收入预计 ÷ 营业收入 × 100%，营业收入占比 = 营业收入 ÷ 营业收入合计 × 100%"
    WRONG2 = "重新生成一版，计划完成度改成「预计营业收入 ÷ 实际营业收入」。"
    FIX = "我发现计划完成度写反了，计划完成度 = 营业收入 ÷ 营业收入预计 × 100%，重新生成。"
    ASK = "计划完成度低于 100% 说明什么？"
    LOOKS = ["整体用深色科技风格", "整体用浅色商务风格", "整体用财报简洁风格", "", "重点突出各产品计划完成度", "重点突出各地区营业收入总额",
             "各产品营业收入占比用饼图", "各地区营业收入计划完成度用柱状图", "各省份营业收入占比用玫瑰图", ""]

    def bot_slips(self, std):
        a = self.answers(std)
        ys = self.years
        t = std.agg["total"]
        return [("g24", f"{(t[ys[-1]] - t[ys[-2]]) / t[ys[-1]] * 100:.2f}"), ("sel", "饼图"), ("topIndShare", f"{round(a['topIndShare']):.0f}"),
                ("prodUnder", str(int(a["prodUnder"]) - 1)), ("regMin", self._top(std.agg["reg"], "plan")["name"]), ("prodMaxV", f"{10000 / a['prodMaxV']:.2f}")]

    def bot_advice(self, std, rnd):
        """班级数据的管理建议：开头 + 产品类一句 + 区域/管理类一句（顺序随机）+ 结尾，措辞彼此不同，数字都取自程序计算"""
        a = self.answers(std)
        opens = [f"{a['topInd']}占营业收入 {a['topIndShare']:.2f}%，", f"2024 年营业收入增长 {a['g24']:.2f}%，但结构不均衡，",
                 f"有 {int(a['prodUnder'])} 个产品没有完成计划，", f"{a['regMin']}计划完成度只有 {self._top(std.agg['reg'], 'plan', True)['plan']:.2f}%，",
                 f"从大屏看{a['topProv']}贡献的收入最多，", f"{a['prodMax']}完成度达到 {a['prodMaxV']:.2f}%，"]
        prod = ["建议逐个分析未完成计划产品的原因，调整定价和渠道", "应把资源向完成度高、增长快的业务倾斜",
                "可以复盘计划编制方法，避免计划脱离市场实际", f"要培育{a['prodMax']}这类新增长点，降低对单一行业的依赖",
                "核心产品要加快新品注册和医院准入", "对连续未达标的产品线要考虑收缩或转型"]
        reg = [f"对{a['regMin']}制定专项开拓方案，增派区域经理", "区域销售团队应按潜力重新配置人手",
               "建议按月跟踪各地区完成度，偏差超过一成就预警", "可在收入下降的省份加强经销商管理和终端回访",
               f"巩固{a['topProv']}等优势市场的同时开发空白省份", "把计划完成度纳入区域负责人季度考核"]
        ends = ["同时确保销售数据真实、可追溯。", "此外关注客户集中带来的回款风险。", "最后每季度复盘一次销售结构。",
                "并定期把计划和实际差异向管理层汇报。", "还要防止为冲业绩提前确认收入。", "另外加强销售费用投入产出分析。"]
        parts = [rnd.choice(prod), rnd.choice(reg)]
        rnd.shuffle(parts)
        return rnd.choice(opens) + "；".join(parts) + "。" + rnd.choice(ends)

    def bot_overall(self, std, rnd):
        a = self.answers(std)
        parts = [f"2024 年营业收入总额 {a['tot24']:,.2f} 万元，较上年增长 {a['g24']:.2f}%。",
                 f"{a['topInd']}占比 {a['topIndShare']:.2f}%，是收入的主要来源。",
                 f"{a['prodMax']}计划完成度最高，为 {a['prodMaxV']:.2f}%，有 {int(a['prodUnder'])} 个产品没有完成计划。",
                 f"{a['topReg']}收入最高，{a['regMin']}计划完成度最低。",
                 f"营业收入最高的省份是{a['topProv']}。",
                 "建议调整核心产品销售策略，培育新业务，并对完成度低的地区专项开拓。"]
        n = rnd.choice([6, 6, 4, 3])
        txt = "".join(parts[:n - 1] + [parts[-1]])
        if len(txt) < 80:
            txt += "整体来看销售稳步增长，但结构集中、计划完成不均衡，需要持续改进。"
        return txt
