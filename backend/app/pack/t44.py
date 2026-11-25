"""任务 4.4 货币资金质量分析。

任务书要点：用医药制造业合并资产负债表、利润表制作“康佳医疗货币资金质量分析数据集”，新增
货币资金占流动资产比率、现金比率、现金到期债务比 3 个字段；大屏 6 张图 + 标题；答题板完成分析。
现金到期债务比 = 经营活动现金流量净额 ÷ 本期到期的债务（短期借款 + 应付票据），经营现金流取自同一数据源的现金流量表。
标杆企业沿用 4.3：同行业 2024 年营业收入第 1 名。
"""
from __future__ import annotations

from . import fin
from .base import Blank, Field, Req, check_row
from .spec import Task

V = ["货币资金", "交易性金融资产", "流动资产合计", "流动负债合计", "短期借款", "应付票据", "经营活动产生的现金流量净额"]


class T44(Task):
    no = "4.4"
    name = "货币资金质量分析"
    fields = [
        Field("c1", "货币资金占流动资产比率", "[货币资金] / [流动资产合计]", V, "%", ("货币资金占流动资产比重", "货币资金占流动资产的比率"),
              "反映流动资产中可以直接支付的部分"),
        Field("c2", "现金比率", "([货币资金] + [交易性金融资产]) / [流动负债合计]", V, "%", (),
              "分子包括货币资金和交易性金融资产，分母是流动负债"),
        Field("c3", "现金到期债务比", "[经营活动产生的现金流量净额] / ([短期借款] + [应付票据])", V, "", ("现金到期债务比率",),
              "本期到期的债务 = 短期借款 + 应付票据；结果为倍数"),
    ]
    order = ["c1", "c2", "c3"]
    var_words = {
        "货币资金": "货币资金", "现金及现金等价物": "货币资金",
        "交易性金融资产": "交易性金融资产", "流动资产合计": "流动资产合计", "流动资产总额": "流动资产合计", "流动资产": "流动资产合计",
        "流动负债合计": "流动负债合计", "流动负债总额": "流动负债合计", "流动负债": "流动负债合计",
        "短期借款": "短期借款", "应付票据": "应付票据",
        "经营活动产生的现金流量净额": "经营活动产生的现金流量净额", "经营活动现金流量净额": "经营活动产生的现金流量净额",
        "经营现金净流量": "经营活动产生的现金流量净额", "经营现金净流入": "经营活动产生的现金流量净额",
        "经营活动现金净流量": "经营活动产生的现金流量净额", "经营性现金流净额": "经营活动产生的现金流量净额",
    }
    reqs = [
        Req("c1", "康佳医疗和标杆企业各年货币资金占流动资产比率", "line", r"(?<!行业)(?<!同行业各年)货币资金占流动资产(?![^，。；]{0,6}均值)"),
        Req("c2", "康佳医疗和标杆企业各年现金比率", "area", r"(?<!各年)现金比率(?![^，。；]{0,4}均值)"),
        Req("c3", "康佳医疗和标杆企业各年现金到期债务比", "line", r"现金到期债务比(?![^，。；]{0,4}均值)"),
        Req("i1", "同行业各年货币资金占流动资产比率均值", "bar", r"货币资金占流动资产[^，。；]{0,6}均值"),
        Req("i2", "同行业各年现金比率均值", "hbar", r"现金比率[^，。；]{0,4}均值"),
        Req("i3", "同行业各年现金到期债务比均值", "bar", r"现金到期债务比[^，。；]{0,4}均值"),
    ]
    blanks = [
        Blank("bench", "本任务的标杆企业（同行业 2024 年营业收入第 1 名）", "text", hint="和任务 4.3 一样，按 2024 年营业收入排序取第 1 名。"),
        Blank("c1", "2024 年康佳医疗货币资金占流动资产比率", "num", "%", hint="看第 1 张折线图上康佳医疗 2024 年的点。"),
        Blank("c2", "2024 年康佳医疗现金比率", "num", "%", hint="现金比率的分子包括货币资金和交易性金融资产，看面积图。"),
        Blank("c3", "2024 年康佳医疗现金到期债务比", "num", "", hint="分子是经营活动现金流量净额，分母是短期借款 + 应付票据。"),
        Blank("c2Bm", "2024 年标杆企业现金比率", "num", "%", hint="同一张面积图上标杆企业 2024 年的值。"),
        Blank("c3Bm", "2024 年标杆企业现金到期债务比", "num", "", hint="看现金到期债务比折线图上标杆企业 2024 年的值。"),
        Blank("i1", "2024 年同行业货币资金占流动资产比率均值", "num", "%", hint="看“同行业各年货币资金占流动资产比率均值”柱状图。"),
        Blank("i2", "2024 年同行业现金比率均值", "num", "%", hint="看“同行业各年现金比率均值”条形图。"),
        Blank("cmp", "与同行业均值相比，2024 年康佳医疗现金比率", "select", opts=("高于行业均值", "低于行业均值"),
              hint="把康佳医疗 2024 年现金比率和行业均值条形图比一比。"),
        Blank("trend", "2022–2024 年康佳医疗货币资金占流动资产比率的变化", "select", opts=("逐年上升", "逐年下降", "先升后降", "先降后升"),
              hint="看第 1 张折线图上康佳医疗三年的走势。"),
    ]
    dims = [
        ("scale", "货币资金规模", ("货币资金占流动资产", "占流动资产", "规模", "存量"), "货币资金占流动资产比率"),
        ("pay", "短期支付能力", ("现金比率", "支付", "偿债", "流动负债"), "现金比率"),
        ("debt", "到期债务保障", ("到期债务", "经营现金", "现金流", "短期借款", "应付票据"), "现金到期债务比"),
        ("bench", "与标杆企业对比", ("标杆", "白云山", "龙头", "第一名", "第1名"), "与标杆企业的差距"),
        ("industry", "与行业均值对比", ("行业均值", "行业平均", "同行业", "行业"), "与同行业均值的比较"),
        ("advice", "结论与建议", ("建议", "应当", "应该", "需要", "措施", "改进", "加强", "优化", "闲置"), "有针对性、可执行的改进措施"),
    ]
    rules = [
        ("数据源", "选择数据源与数据连接", 10, "调用资源中心的 4 张报表数据 10"),
        ("计算字段", "添加计算字段并进行数据预处理", 10, "3 个字段的口径核对，每个字段：自己写明并首次就一致得满分，订正后或始终未写明得八成"),
        ("数据集", "制作数据集", 10, "最终版大屏 6 项核对全部通过 10，否则按通过比例"),
        ("标题", "仪表板标题设置", 10, "提示词规范 5 要素各 2（任务与数据来源、指标口径、图表要求、数据约束、输出与核对要求，取各版最高）"),
        ("仪表板", "货币资金质量指标仪表板设计", 40, "6 张图表类型符合任务书要求 22（按比例）；答题板康佳医疗 2024 年 3 项指标各 6"),
        ("分析", "康佳医疗货币资金质量分析", 10, "整体分析结论 6 个维度各 1（有数据支撑才得满分）；答题板管理建议 4；与 AI 回复高度相似扣 5"),
        ("行业对比", "行业对比分析", 10, "答题板标杆企业、标杆现金比率与现金到期债务比、行业均值 2 空、与行业比较、比率变化趋势 7 空，按比例"),
    ]

    def load(self):
        return fin.make_data(self.no, V, "cash")

    def compute(self, formulas=None):
        f = self.full(formulas)
        df, _ = fin.load_all()
        d = fin.compute_fields(df, self.fields, f, self.order)
        top5 = fin.bench(df)
        bm = top5[0]["name"]
        co = self.company
        raw = lambda n: {k: fin.series(d, n, k, scale=1e4) for k in V}
        agg = {
            "company": co, "bench": bm, "years": self.years, "top5": top5, "kj": raw(co), "bm": raw(bm),
            "kjv": {k: fin.series(d, co, k) for k in self.order},
            "bmv": {k: fin.series(d, bm, k) for k in self.order},
            "ind": {k: fin.ind_mean(d, k) for k in self.order},
            "med": {k: fin.ind_mean(d, k, how="median") for k in self.order},
            "n": {k: fin.ind_count(d, k) for k in self.order},
        }
        return fin.metrics(f, agg)

    def unit(self, key):
        return "%" if self.field(key).unit == "%" else ""

    def panels(self, m):
        a, ys = m.agg, self.years
        L = [f"{y}年" for y in ys]
        two = lambda k: [{"name": a["company"], "data": [a["kjv"][k][y] for y in ys]}, {"name": f"{a['bench']}（标杆）", "data": [a["bmv"][k][y] for y in ys]}]
        one = lambda k: [{"name": "行业均值", "data": [a["ind"][k][y] for y in ys]}]
        return [
            {"key": "c1", "cats": L, "series": two("c1"), "unit": "%"},
            {"key": "c2", "cats": L, "series": two("c2"), "unit": "%"},
            {"key": "c3", "cats": L, "series": two("c3"), "unit": "", "zero": True},
            {"key": "i1", "cats": L, "series": one("c1"), "unit": "%"},
            {"key": "i2", "cats": L, "series": one("c2"), "unit": "%"},
            {"key": "i3", "cats": L, "series": one("c3"), "unit": "", "zero": True},
        ]

    def insights(self, m):
        a, y = m.agg, self.years[-1]
        k, b, i = a["kjv"], a["bmv"], a["ind"]
        f = lambda v, u="%": "—" if v is None else (f"{v:.2f}%" if u == "%" else f"{v:.2f}")
        cmp = lambda x, z: "—" if x is None or z is None else ("高于" if x > z else "低于")
        return {
            "c1": f"{y} 年康佳医疗 {f(k['c1'][y])}，标杆 {f(b['c1'][y])}",
            "c2": f"{y} 年康佳医疗 {f(k['c2'][y])}，{cmp(k['c2'][y], i['c2'][y])}行业均值 {f(i['c2'][y])}",
            "c3": f"{y} 年康佳医疗 {f(k['c3'][y], '')}，标杆 {f(b['c3'][y], '')}",
            "i1": f"{y} 年行业均值 {f(i['c1'][y])}（中位数 {f(a['med']['c1'][y])}）",
            "i2": f"{y} 年行业均值 {f(i['c2'][y])}，中位数 {f(a['med']['c2'][y])}，均值被少数现金充裕的公司拉高",
            "i3": f"{y} 年行业均值 {f(i['c3'][y], '')}，中位数 {f(a['med']['c3'][y], '')}；均值受极端值影响很大",
        }

    def kpis(self, m):
        a, y = m.agg, self.years[-1]
        out = []
        for key in self.order:
            v = a["kjv"][key][y]
            out.append([f"康佳 {self.field(key).name}", "—" if v is None else f"{v:.2f}", self.unit(key)])
        for key in ("c2", "c3"):
            v = a["bmv"][key][y]
            out.append([f"标杆 {self.field(key).name}", "—" if v is None else f"{v:.2f}", self.unit(key)])
        v = a["ind"]["c1"][y]
        out.append(["行业均值 货币资金占比", "—" if v is None else f"{v:.2f}", "%"])
        return out

    def checks(self, stu, std):
        y = self.years[-1]
        rows = [check_row(f"康佳医疗 {y} 年{self.field(k).name}", stu.agg["kjv"][k][y], std.agg["kjv"][k][y], self.unit(k), k)
                for k in self.order]
        rows += [check_row(f"同行业 {y} 年{self.field(k).name}均值", stu.agg["ind"][k][y], std.agg["ind"][k][y], self.unit(k), k)
                 for k in self.order]
        return rows

    def answers(self, std):
        a, y = std.agg, self.years[-1]
        c1 = [a["kjv"]["c1"][x] for x in self.years]
        up1, up2 = c1[1] > c1[0], c1[2] > c1[1]
        return {"bench": a["bench"], "c1": a["kjv"]["c1"][y], "c2": a["kjv"]["c2"][y], "c3": a["kjv"]["c3"][y],
                "c2Bm": a["bmv"]["c2"][y], "c3Bm": a["bmv"]["c3"][y], "i1": a["ind"]["c1"][y], "i2": a["ind"]["c2"][y],
                "cmp": "高于行业均值" if a["kjv"]["c2"][y] > a["ind"]["c2"][y] else "低于行业均值",
                "trend": {(True, True): "逐年上升", (False, False): "逐年下降", (True, False): "先升后降", (False, True): "先降后升"}[(up1, up2)]}

    def risks(self, m):
        a, y = m.agg, self.years[-1]
        out = []
        if (a["kjv"]["c1"][y] or 0) > 100:
            out.append("口径风险：货币资金占流动资产比率超过 100%，货币资金是流动资产的一部分，请检查分子分母。")
        if (a["kjv"]["c3"][y] or 0) < 1:
            out.append("偿债风险：现金到期债务比低于 1，说明当年经营现金净流量不足以偿还到期债务，请在折线图中找出年份。")
        out.append("同行业均值是 322 家上市公司的算术平均，现金比率、现金到期债务比的均值会被极端值拉高或拉低，比较时请结合中位数。")
        return out

    def facts(self, m):
        a, ys = m.agg, self.years
        f2 = lambda v: "—" if v is None else f"{v:.2f}"
        d = {"公司": a["company"], "标杆企业": a["bench"], "年份": f"{ys[0]}–{ys[-1]}",
             "康佳医疗货币资金（万元）": {y: f"{a['kj']['货币资金'][y]:,.2f}" for y in ys},
             "康佳医疗流动负债合计（万元）": {y: f"{a['kj']['流动负债合计'][y]:,.2f}" for y in ys},
             "康佳医疗经营活动现金流量净额（万元）": {y: f"{a['kj']['经营活动产生的现金流量净额'][y]:,.2f}" for y in ys}}
        for k in self.order:
            n, u = self.field(k).name, ("%" if self.field(k).unit == "%" else "倍")
            d[f"康佳医疗{n}（{u}）"] = {y: f2(a["kjv"][k][y]) for y in ys}
            d[f"标杆企业{n}（{u}）"] = {y: f2(a["bmv"][k][y]) for y in ys}
            d[f"同行业{n}均值（{u}）"] = {y: f2(a["ind"][k][y]) for y in ys}
            d[f"同行业{n}中位数（{u}）"] = {y: f2(a["med"][k][y]) for y in ys}
        return d

    def rule_report(self, fx):
        y0, y = self.years[0], self.years[-1]
        K = lambda n: fx[f"康佳医疗{n}"]
        B = lambda n: fx[f"标杆企业{n}"]
        return [
            {"key": "scale", "title": "货币资金规模",
             "text": f"康佳医疗货币资金占流动资产比率 {y0} 年 {K('货币资金占流动资产比率（%）')[y0]}%，{y} 年 {K('货币资金占流动资产比率（%）')[y]}%，"
                     f"{y} 年货币资金 {fx['康佳医疗货币资金（万元）'][y]} 万元，存量充足，但也要关注资金是否闲置。"},
            {"key": "pay", "title": "短期支付能力",
             "text": f"{y} 年现金比率 {K('现金比率（%）')[y]}%，货币资金与交易性金融资产对流动负债的覆盖程度较高，短期支付能力有保障。"},
            {"key": "debt", "title": "到期债务保障",
             "text": f"{y} 年现金到期债务比 {K('现金到期债务比（倍）')[y]}，{y0} 年为 {K('现金到期债务比（倍）')[y0]}，经营活动产生的现金对到期债务的保障能力需要结合短期借款和应付票据的变化来看。"},
            {"key": "bench", "title": "与标杆企业对比",
             "text": f"标杆企业{fx['标杆企业']} {y} 年现金比率 {B('现金比率（%）')[y]}%，现金到期债务比 {B('现金到期债务比（倍）')[y]}，可对照判断康佳医疗资金配置是否合理。"},
            {"key": "industry", "title": "与行业均值对比",
             "text": f"同行业 {y} 年现金比率均值 {fx['同行业现金比率均值（%）'][y]}%（中位数 {fx['同行业现金比率中位数（%）'][y]}%），"
                     f"货币资金占流动资产比率均值 {fx['同行业货币资金占流动资产比率均值（%）'][y]}%；行业均值受极端值影响，比较时应结合中位数。"},
            {"key": "advice", "title": "结论与建议",
             "text": "整体看，康佳医疗货币资金存量充足、短期支付有保障。建议：编制资金预算，合理确定最佳现金持有量；闲置资金在保证安全的前提下进行稳健理财；"
                     "关注受限资金比例，并持续提升经营活动现金净流量，增强对到期债务的保障。"},
        ]

    def score(self, s, x):
        b = (s.board or {}).get("ok", {})
        hit = lambda k, p: p if b.get(k) else 0
        from .. import config, promptcheck
        cr = sum(self.credit(s, k) for k in self.order) / len(self.order)
        last = s.versions[-1] if s.versions else None
        ds = 10 * (sum(c["ok"] for c in last.checks) / len(last.checks)) if last else 0
        pp = promptcheck.best(s.versions)
        cmp_keys = ("bench", "c2Bm", "c3Bm", "i1", "i2", "cmp", "trend")
        return [
            10 if s.clean else 0,
            round(10 * cr, 1),
            round(ds, 1),
            2 * (5 if pp is None else pp) if s.versions else 0,
            round(22 * self.chart_credit(s, self) + sum(hit(k, 6) for k in ("c1", "c2", "c3")), 1),
            max(0, (s.overall or {}).get("score", 0) + hit("adv", 4) - (5 if x["copy"] or (s.overall or {}).get("sim", 0) >= config.COPY_THRESHOLD else 0)),
            round(10 * sum(1 for k in cmp_keys if b.get(k)) / len(cmp_keys), 1),
        ]

    def prompts(self, std):
        bm = std.agg["bench"]
        return [
            {"id": "p1", "title": "① 标准一键生成货币资金大屏", "tag": "课中主用",
             "text": "【任务与数据来源】请基于平台已读取的医药制造业合并资产负债表、利润表、现金流量表和康佳医疗财务报表，生成「康佳医疗货币资金质量分析可视化综合大屏」。"
                     "【指标口径】货币资金占流动资产比率 = 货币资金 ÷ 流动资产合计 × 100%；现金比率 = (货币资金 + 交易性金融资产) ÷ 流动负债合计 × 100%；"
                     "现金到期债务比 = 经营活动产生的现金流量净额 ÷ (短期借款 + 应付票据)。"
                     "【图表要求】货币资金占流动资产比率和现金到期债务比用折线图，现金比率用面积图；同行业均值分别用柱状图、条形图、柱状图。"
                     "【数据约束】所有数值以平台计算结果为准，不得编造、删改或美化数据，标杆企业按 2024 年营业收入第 1 名确定。"
                     "【输出与核对】标注单位、保留两位小数，并说明每张图的选图理由。"},
            {"id": "p2", "title": "② 核对不一致后的精准订正", "tag": "核对排错",
             "text": "平台核对提示「现金比率」与标准值不一致。请按订正后的口径重新生成：现金比率 = (货币资金 + 交易性金融资产) ÷ 流动负债合计 × 100%，其他口径保持不变。"},
            {"id": "p3", "title": "③ 追问指标含义", "tag": "知识追问",
             "text": "现金比率很高一定是好事吗？货币资金过多可能说明什么问题？请只讲分析思路，不要替我下结论。"},
            {"id": "p5", "title": "⑤ 按汇报对象调整呈现", "tag": "个性化呈现",
             "text": "这份大屏要向董事会汇报，请整体改为财报简洁风格，重点突出现金到期债务比，其他图表保持任务书要求的类型。"},
            {"id": "p4", "title": "④ 与标杆企业对比的分析框架", "tag": "决策分析",
             "text": f"请基于平台核对通过的指标，给我一个康佳医疗与标杆企业（{bm}）、同行业均值对比的思考框架：从资金规模、短期支付能力、到期债务保障三方面各提一个问题，"
                     "不要直接给结论，数据以平台计算为准。"},
        ]

    RIGHT = ("请生成康佳医疗货币资金质量分析大屏，货币资金占流动资产比率 = 货币资金 ÷ 流动资产合计 × 100%，"
             "现金比率 = (货币资金 + 交易性金融资产) ÷ 流动负债合计 × 100%，现金到期债务比 = 经营活动产生的现金流量净额 ÷ (短期借款 + 应付票据)，数值以平台计算为准，不得编造")
    WRONG = ("请生成康佳医疗货币资金质量分析大屏，货币资金占流动资产比率 = 货币资金 ÷ 流动资产合计 × 100%，"
             "现金比率 = 货币资金 ÷ 流动负债合计 × 100%，现金到期债务比 = 经营活动产生的现金流量净额 ÷ (短期借款 + 应付票据)")
    WRONG2 = "重新生成一版，现金比率改成「货币资金 ÷ 流动负债」。"
    FIX = "我发现现金比率漏了交易性金融资产，现金比率 = (货币资金 + 交易性金融资产) ÷ 流动负债合计 × 100%，重新生成。"
    ASK = "现金比率很高一定是好事吗？"
    LOOKS = ["整体用深色科技风格", "整体用浅色商务风格", "整体用财报简洁风格", "", "重点突出现金到期债务比", "重点突出现金比率",
             "现金比率用折线图", "同行业现金比率均值用柱状图", "货币资金占流动资产比率用柱状图", ""]

    def bot_slips(self, std):
        a = self.answers(std)
        kj = std.agg["kj"]
        y = self.years[-1]
        return [("c2", f"{kj['货币资金'][y] / kj['流动负债合计'][y] * 100:.2f}"), ("cmp", "低于行业均值" if a["cmp"] == "高于行业均值" else "高于行业均值"),
                ("i2", f"{std.agg['med']['c2'][y]:.2f}"), ("c3", f"{round(a['c3'], 1):.1f}"), ("bench", std.agg["top5"][1]["name"]),
                ("c1", f"{round(a['c1']):.0f}")]

    def bot_advice(self, std, rnd):
        """班级数据的管理建议：开头 + 资金配置类一句 + 偿债/管理类一句（顺序随机）+ 结尾；数字都取自程序计算"""
        a, y = std.agg, self.years[-1]
        k, ind = a["kjv"], a["ind"]
        opens = [f"{y} 年现金比率 {k['c2'][y]:.2f}%，低于行业均值 {ind['c2'][y]:.2f}%，", f"货币资金占流动资产 {k['c1'][y]:.2f}%，比上年有所回落，",
                 f"现金到期债务比 {k['c3'][y]:.2f}，经营现金能覆盖到期债务，", f"与标杆企业{a['bench']}相比，",
                 "行业均值被极端值拉高，结合中位数看，", "结合大屏，货币资金结构需要优化，"]
        fund = ["建议编制滚动资金预算，确定合理的现金持有量", "闲置资金可在保证安全的前提下做稳健理财", "应把交易性金融资产的配置比例控制在可随时变现的范围",
                "建立资金集中管理制度，统一调度子公司资金", "要提高资金使用效率，避免大量现金闲置", "可以适当归还短期借款，降低财务费用"]
        debt = ["按月跟踪到期债务的现金保障情况", "要持续提升经营活动现金净流量", "应定期披露受限货币资金的比例",
                "对应付票据到期日做好资金安排", "保持一定的银行授信额度作为备用", "把现金到期债务比纳入月度经营指标"]
        ends = ["同时和行业中位数对比，避免被均值误导。", "确保资金数据真实可追溯。", "此外关注货币资金的真实性，防范资金被占用。",
                "并每季度复盘一次资金配置。", "还要做好银行账户的对账管理。", "最后把资金风险写进经营分析报告。"]
        parts = [rnd.choice(fund), rnd.choice(debt)]
        rnd.shuffle(parts)
        return rnd.choice(opens) + "；".join(parts) + "。" + rnd.choice(ends)

    def bot_overall(self, std, rnd):
        a, y = std.agg, self.years[-1]
        k = a["kjv"]
        parts = [f"{y} 年康佳医疗货币资金占流动资产比率为 {k['c1'][y]:.2f}%。",
                 f"现金比率 {k['c2'][y]:.2f}%，短期支付能力较强。",
                 f"现金到期债务比 {k['c3'][y]:.2f}，经营现金对到期债务有保障。",
                 f"标杆企业{a['bench']}的现金比率为 {a['bmv']['c2'][y]:.2f}%。",
                 f"同行业现金比率均值为 {a['ind']['c2'][y]:.2f}%。",
                 "建议做好资金预算，提高闲置资金使用效率。"]
        n = rnd.choice([6, 6, 4, 3])
        txt = "".join(parts[:n - 1] + [parts[-1]])
        if len(txt) < 80:
            txt += "整体来看货币资金质量较好，但仍需关注资金使用效率和到期债务的保障情况。"
        return txt
