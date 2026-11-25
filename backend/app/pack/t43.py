"""任务 4.3 应收账款质量分析。

任务书（课程实训平台“任务实施”原文要点）：
1. 用医药制造业合并资产负债表、利润表制作“康佳医疗应收账款质量分析数据集”，新增 6 个字段：
   应收账款占流动资产比重、应收账款占营业收入比重、应收账款增长率、营业收入增长率、
   营业收入增长率与应收账款增长率之差、应收账款周转率；
2. 大屏 9 张图 + 标题；标杆企业 = 同行业 2024 年营业收入第 1 名；
3. 答题板完成应收账款质量分析。计算结果保留两位小数。
"""
from __future__ import annotations

import random

from . import fin
from .base import Blank, Field, Req, check_row, num, r2
from .spec import Task

V = ["应收账款", "流动资产合计", "营业收入", "上年应收账款", "上年营业收入", "平均应收账款"]
VD = V + ["营业收入增长率", "应收账款增长率"]


class T43(Task):
    no = "4.3"
    name = "应收账款质量分析"
    fields = [
        Field("r1", "应收账款占流动资产比重", "[应收账款] / [流动资产合计]", V, "%", ("应收账款占流动资产的比重",),
              "比重越大，可周转使用的流动资金越少"),
        Field("r2", "应收账款占营业收入比重", "[应收账款] / [营业收入]", V, "%", ("应收账款占营业收入的比重", "应收账款占营收比重"),
              "比重越大，收入中尚未收回的部分越多，坏账风险越大"),
        Field("gar", "应收账款增长率", "([应收账款] - [上年应收账款]) / [上年应收账款]", V, "%", (),
              "分母是上年应收账款"),
        Field("grev", "营业收入增长率", "([营业收入] - [上年营业收入]) / [上年营业收入]", V, "%", ("营收增长率",),
              "分母是上年营业收入"),
        Field("diff", "营业收入增长率与应收账款增长率之差", "[营业收入增长率] - [应收账款增长率]", VD, "pp",
              ("营业收入增长率与应收账款增长率的差", "增长率之差"), "差值越大，应收账款质量越高（单位：百分点）"),
        Field("turn", "应收账款周转率", "[营业收入] / [平均应收账款]", V, "次", (),
              "实务中用营业收入 ÷ 应收账款平均余额，平均余额 = (期初 + 期末) ÷ 2"),
    ]
    order = ["r1", "r2", "gar", "grev", "diff", "turn"]
    var_words = {
        "应收账款平均余额": "平均应收账款", "平均应收账款余额": "平均应收账款", "应收账款平均值": "平均应收账款", "平均应收账款": "平均应收账款",
        "上年应收账款": "上年应收账款", "上期应收账款": "上年应收账款", "期初应收账款": "上年应收账款", "上一年应收账款": "上年应收账款",
        "基期应收账款": "上年应收账款", "去年应收账款": "上年应收账款",
        "本年应收账款": "应收账款", "本期应收账款": "应收账款", "期末应收账款": "应收账款", "当年应收账款": "应收账款",
        "应收账款余额": "应收账款", "应收账款": "应收账款",
        "流动资产合计": "流动资产合计", "流动资产总额": "流动资产合计", "流动资产": "流动资产合计",
        "上年营业收入": "上年营业收入", "上期营业收入": "上年营业收入", "上一年营业收入": "上年营业收入", "基期营业收入": "上年营业收入",
        "去年营业收入": "上年营业收入", "本年营业收入": "营业收入", "本期营业收入": "营业收入", "当年营业收入": "营业收入",
        "营业收入": "营业收入", "营收": "营业收入", "销售收入": "营业收入",
        "营业收入增长率": "营业收入增长率", "营收增长率": "营业收入增长率", "应收账款增长率": "应收账款增长率",
    }
    reqs = [
        Req("kj_vals", "康佳医疗各年应收账款等指标值", "bar", r"康佳[^，。；]{0,8}(应收账款等|指标值)"),
        Req("top5", "同行业2024年营业收入排名前5的企业", "hbar", r"前\s*5|前五|排名"),
        Req("bm_vals", "标杆企业各年应收账款等指标值", "bar", r"标杆[^，。；]{0,8}(应收账款等|指标值)"),
        Req("r1", "康佳医疗和标杆企业各年应收账款占流动资产比重", "area", r"占流动资产"),
        Req("ind", "同行业各年应收账款质量分析指标均值", "combo", r"均值"),
        Req("r2", "康佳医疗和标杆企业各年应收账款占营业收入比重", "area", r"占营业收入|占营收"),
        Req("gar", "康佳医疗和标杆企业各年应收账款增长率", "line", r"(?<!与)应收账款增长率(?!之差)"),
        Req("turn", "康佳医疗或标杆企业各年应收账款周转率", "pyramid", r"周转率"),
        Req("diff", "康佳医疗和标杆企业各年营业收入增长率与应收账款增长率之差", "line", r"之差|差值|差额"),
    ]
    blanks = [
        Blank("bench", "同行业 2024 年营业收入排名第 1、作为标杆的企业", "text", hint="看“同行业 2024 年营业收入排名前 5”条形图，最长的是哪一家？"),
        Blank("r1", "2024 年康佳医疗应收账款占流动资产比重", "num", "%", hint="看“应收账款占流动资产比重”面积图上康佳医疗 2024 年的点。"),
        Blank("r2", "2024 年康佳医疗应收账款占营业收入比重", "num", "%", hint="分子是应收账款，分母是营业收入；看对应面积图。"),
        Blank("gar", "2024 年康佳医疗应收账款增长率", "num", "%", hint="增长率的分母是上年应收账款；看“应收账款增长率”折线图。"),
        Blank("diff", "2024 年康佳医疗营业收入增长率与应收账款增长率之差", "num", "%", hint="差 = 营业收入增长率 − 应收账款增长率，看最后一张折线图。"),
        Blank("turn", "2024 年康佳医疗应收账款周转率", "num", "次", hint="周转率 = 营业收入 ÷ 应收账款平均余额，看三棱锥图。"),
        Blank("turnBm", "2024 年标杆企业应收账款周转率", "num", "次", hint="同一张三棱锥图上标杆企业 2024 年的值。"),
        Blank("turnInd", "2024 年同行业应收账款周转率均值", "num", "次", hint="看“同行业各年应收账款质量分析指标均值”组合图的右轴折线。"),
        Blank("cmp", "与同行业均值相比，2024 年康佳医疗应收账款周转率", "select", opts=("高于行业均值", "低于行业均值"),
              hint="把康佳医疗的周转率和组合图里的行业均值放在一起比一比。"),
        Blank("trend", "2022–2024 年康佳医疗应收账款占营业收入比重的变化", "select", opts=("逐年上升", "逐年下降", "先升后降", "先降后升"),
              hint="看面积图上康佳医疗三年的走势。"),
    ]
    dims = [
        ("scale", "规模与结构", ("占流动资产", "占营业收入", "比重", "规模", "结构"), "应收账款占流动资产、占营业收入比重"),
        ("growth", "增长情况", ("增长率", "增长", "增速", "之差"), "应收账款增长率与营业收入增长率之差"),
        ("turnover", "回款速度", ("周转率", "周转", "回款", "回收"), "应收账款周转率"),
        ("bench", "与标杆企业对比", ("标杆", "白云山", "龙头", "第一名", "第1名"), "与标杆企业的差距"),
        ("industry", "与行业均值对比", ("行业均值", "行业平均", "同行业", "行业"), "与同行业均值的比较"),
        ("advice", "结论与建议", ("建议", "应当", "应该", "需要", "措施", "改进", "加强", "优化", "催收"), "有针对性、可执行的改进措施"),
    ]
    rules = [
        ("数据源", "选择数据源与数据连接", 10, "调用资源中心的 4 张报表数据 10"),
        ("计算字段", "添加计算字段并进行数据预处理", 10, "6 个字段的口径核对，每个字段：自己写明并首次就一致得满分，订正后或始终未写明得八成"),
        ("数据集", "制作数据集", 10, "最终版大屏 6 项核对全部通过 10，否则按通过比例"),
        ("标题", "仪表板标题设置", 10, "提示词规范 5 要素各 2（任务与数据来源、指标口径、图表要求、数据约束、输出与核对要求，取各版最高）"),
        ("仪表板", "应收账款质量分析指标仪表板设计", 40, "9 张图表类型符合任务书要求 20（按比例）；答题板康佳医疗 2024 年 5 项指标各 4"),
        ("分析", "康佳医疗应收账款质量分析", 10, "整体分析结论 6 个维度各 1（有数据支撑才得满分）；答题板管理建议 4；与 AI 回复高度相似扣 5"),
        ("行业对比", "行业对比分析", 10, "答题板标杆企业、标杆周转率、行业均值周转率、与行业比较、比重变化趋势 5 空各 2"),
    ]

    def load(self):
        return fin.make_data(self.no, ["应收账款", "流动资产合计", "营业收入"], "ar")

    def compute(self, formulas=None):
        f = self.full(formulas)
        df, _ = fin.load_all()
        d = fin.compute_fields(df, self.fields, f, self.order)
        top5 = fin.bench(df)
        bm = top5[0]["name"]
        co = self.company
        raw = lambda n: {k: fin.series(d, n, k, scale=1e4) for k in ("应收账款", "流动资产合计", "营业收入")}
        agg = {
            "company": co, "bench": bm, "years": self.years, "top5": top5,
            "kj": raw(co), "bm": raw(bm),
            "kjv": {k: fin.series(d, co, k) for k in self.order},
            "bmv": {k: fin.series(d, bm, k) for k in self.order},
            "ind": {k: fin.ind_mean(d, k) for k in self.order},
            "med": {k: fin.ind_mean(d, k, how="median") for k in self.order},
            "n": {k: fin.ind_count(d, k) for k in self.order},
        }
        return fin.metrics(f, agg)

    def unit(self, key):
        u = self.field(key).unit
        return "次" if u == "次" else "%"

    def panels(self, m):
        a = m.agg
        ys = self.years
        L = [f"{y}年" for y in ys]
        bar3 = lambda src: [{"name": k, "data": [src[k][y] for y in ys]} for k in ("应收账款", "流动资产合计", "营业收入")]
        two = lambda k: [{"name": a["company"], "data": [a["kjv"][k][y] for y in ys]}, {"name": f"{a['bench']}（标杆）", "data": [a["bmv"][k][y] for y in ys]}]
        return [
            {"key": "kj_vals", "cats": L, "series": bar3(a["kj"]), "unit": "万元"},
            {"key": "top5", "cats": [x["name"] for x in a["top5"]], "series": [{"name": "2024年营业收入", "data": [x["rev"] for x in a["top5"]]}], "unit": "万元"},
            {"key": "bm_vals", "cats": L, "series": bar3(a["bm"]), "unit": "万元"},
            {"key": "r1", "cats": L, "series": two("r1"), "unit": "%"},
            {"key": "ind", "cats": L, "series": [{"name": self.field(k).name, "data": [a["ind"][k][y] for y in ys]} for k in ("r1", "r2", "gar", "diff")]
             + [{"name": "应收账款周转率（次，右轴）", "data": [a["ind"]["turn"][y] for y in ys], "right": True}], "unit": "%", "unit2": "次"},
            {"key": "r2", "cats": L, "series": two("r2"), "unit": "%"},
            {"key": "gar", "cats": L, "series": two("gar"), "unit": "%"},
            {"key": "turn", "cats": L, "series": two("turn"), "unit": "次"},
            {"key": "diff", "cats": L, "series": two("diff"), "unit": "%", "zero": True},
        ]

    def insights(self, m):
        a = m.agg
        k, b, i = a["kjv"], a["bmv"], a["ind"]
        y = self.years[-1]
        f = lambda v, u="%": "—" if v is None else (f"{v:.2f}%" if u == "%" else f"{v:.2f} 次")
        cmp = lambda x, z: "—" if x is None or z is None else ("高于" if x > z else "低于")
        g = a["kj"]["应收账款"]
        return {
            "kj_vals": f"{y} 年应收账款 {g[y]:,.2f} 万元，占营业收入 {f(k['r2'][y])}",
            "top5": f"排名第 1：{a['bench']}，作为本任务的标杆企业",
            "bm_vals": f"{a['bench']} {y} 年应收账款 {a['bm']['应收账款'][y]:,.2f} 万元",
            "r1": f"{y} 年康佳医疗 {f(k['r1'][y])}，标杆 {f(b['r1'][y])}",
            "ind": f"{y} 年行业均值：周转率 {f(i['turn'][y], '次')}，占营业收入比重 {f(i['r2'][y])}（均值受极端值影响）",
            "r2": f"康佳医疗 {y} 年 {f(k['r2'][y])}，{cmp(k['r2'][y], b['r2'][y])}标杆企业",
            "gar": f"康佳医疗 {y} 年应收账款增长 {f(k['gar'][y])}，营业收入增长 {f(k['grev'][y])}",
            "turn": f"{y} 年康佳医疗 {f(k['turn'][y], '次')}，{cmp(k['turn'][y], i['turn'][y])}行业均值 {f(i['turn'][y], '次')}",
            "diff": f"康佳医疗 {y} 年差值 {f(k['diff'][y])}" + ("，应收账款增速快于收入" if (k["diff"][y] or 0) < 0 else "，收入增速快于应收账款"),
        }

    def kpis(self, m):
        a, y = m.agg, self.years[-1]
        out = []
        for key in self.order:
            v = a["kjv"][key][y]
            u = self.unit(key)
            out.append([f"{self.field(key).name}".replace("营业收入增长率与应收账款增长率之差", "收入与应收增速之差"),
                        "—" if v is None else f"{v:.2f}", u])
        return out

    def checks(self, stu, std):
        y = self.years[-1]
        return [check_row(f"康佳医疗 {y} 年{self.field(k).name}", stu.agg["kjv"][k][y], std.agg["kjv"][k][y], self.unit(k), k)
                for k in self.order]

    def answers(self, std):
        a, y = std.agg, self.years[-1]
        r2s = [a["kjv"]["r2"][x] for x in self.years]
        up1, up2 = r2s[1] > r2s[0], r2s[2] > r2s[1]
        return {"bench": a["bench"], "r1": a["kjv"]["r1"][y], "r2": a["kjv"]["r2"][y], "gar": a["kjv"]["gar"][y],
                "diff": a["kjv"]["diff"][y], "turn": a["kjv"]["turn"][y], "turnBm": a["bmv"]["turn"][y], "turnInd": a["ind"]["turn"][y],
                "cmp": "高于行业均值" if a["kjv"]["turn"][y] > a["ind"]["turn"][y] else "低于行业均值",
                "trend": {(True, True): "逐年上升", (False, False): "逐年下降", (True, False): "先升后降", (False, True): "先降后升"}[(up1, up2)]}

    def risks(self, m):
        a, y = m.agg, self.years[-1]
        out = []
        if (a["kjv"]["r2"][y] or 0) > 100 or (a["kjv"]["r1"][y] or 0) > 100:
            out.append("口径风险：按你写的公式，比重类指标超过 100%，在财务上不可能成立，请到第 3 步平台核对分子分母。")
        if (a["kjv"]["diff"][y] or 0) < 0:
            out.append("增长风险：有年份应收账款增速快于营业收入增速，请在“增长率之差”折线图里找出是哪一年，并思考赊销政策是否放宽。")
        if (a["kjv"]["turn"][y] or 0) < (a["ind"]["turn"][y] or 0):
            out.append("回款风险：康佳医疗的应收账款周转率低于同行业均值，请结合三棱锥图与组合图判断回款速度。")
        out.append("行业均值是 322 家上市公司的算术平均，容易受极端值影响，下结论时注意说明。")
        return out

    def facts(self, m):
        a = m.agg
        ys = self.years
        f2 = lambda v: "—" if v is None else f"{v:.2f}"
        d = {"公司": a["company"], "标杆企业": a["bench"], "年份": f"{ys[0]}–{ys[-1]}",
             "同行业2024年营业收入前5（万元）": {x["name"]: f"{x['rev']:,.2f}" for x in a["top5"]},
             "康佳医疗应收账款（万元）": {y: f"{a['kj']['应收账款'][y]:,.2f}" for y in ys},
             "康佳医疗营业收入（万元）": {y: f"{a['kj']['营业收入'][y]:,.2f}" for y in ys}}
        for k in self.order:
            n = self.field(k).name
            u = "次" if self.field(k).unit == "次" else "%"
            d[f"康佳医疗{n}（{u}）"] = {y: f2(a["kjv"][k][y]) for y in ys}
            d[f"标杆企业{n}（{u}）"] = {y: f2(a["bmv"][k][y]) for y in ys}
            d[f"同行业{n}均值（{u}）"] = {y: f2(a["ind"][k][y]) for y in ys}
        d["同行业应收账款周转率中位数（次）"] = {y: f2(a["med"]["turn"][y]) for y in ys}
        return d

    def rule_report(self, fx):
        y0, y = self.years[0], self.years[-1]
        K = lambda n: fx[f"康佳医疗{n}"]
        B = lambda n: fx[f"标杆企业{n}"]
        diff = K("营业收入增长率与应收账款增长率之差（%）")
        return [
            {"key": "scale", "title": "规模与结构",
             "text": f"{y} 年康佳医疗应收账款占流动资产比重为 {K('应收账款占流动资产比重（%）')[y]}%，占营业收入比重为 {K('应收账款占营业收入比重（%）')[y]}%"
                     f"（{y0} 年为 {K('应收账款占营业收入比重（%）')[y0]}%），收入中尚未收回的部分需要持续关注。"},
            {"key": "growth", "title": "增长情况",
             "text": f"{y} 年应收账款增长率 {K('应收账款增长率（%）')[y]}%，营业收入增长率 {K('营业收入增长率（%）')[y]}%，二者之差为 {diff[y]}%；"
                     + ("差值为负，说明应收账款增速快于收入，赊销扩张、回款放缓。" if diff[y].startswith("-") else "差值为正，说明收入增长没有过度依赖赊销。")},
            {"key": "turnover", "title": "回款速度",
             "text": f"{y} 年康佳医疗应收账款周转率 {K('应收账款周转率（次）')[y]} 次，{y0} 年为 {K('应收账款周转率（次）')[y0]} 次，周转越慢回款越慢、坏账风险越高。"},
            {"key": "bench", "title": "与标杆企业对比",
             "text": f"标杆企业{fx['标杆企业']} {y} 年应收账款周转率 {B('应收账款周转率（次）')[y]} 次，应收账款占营业收入比重 {B('应收账款占营业收入比重（%）')[y]}%；"
                     + ("康佳医疗周转更快、应收占比更低，但规模远小于标杆，不能只看比率下结论。"
                        if (num(K('应收账款周转率（次）')[y]) or 0) > (num(B('应收账款周转率（次）')[y]) or 0) else
                        "康佳医疗周转慢于标杆，回款管理有改进空间。")},
            {"key": "industry", "title": "与行业均值对比",
             "text": f"同行业 {y} 年应收账款周转率均值 {fx['同行业应收账款周转率均值（次）'][y]} 次（中位数 {fx['同行业应收账款周转率中位数（次）'][y]} 次），"
                     f"应收账款占营业收入比重均值 {fx['同行业应收账款占营业收入比重均值（%）'][y]}%；行业均值受个别公司极端值影响，比较时应结合中位数。"},
            {"key": "advice", "title": "结论与建议",
             "text": "整体看，应收账款规模与回款速度是主要关注点。建议：按客户信用分级设定赊销额度与账期；对账龄长的大额欠款专人催收、按期对账；"
                     "把回款率纳入销售考核，定期与标杆企业和行业均值对比，持续压降应收账款占用。"},
        ]

    def score(self, s, x):
        b = (s.board or {}).get("ok", {})
        hit = lambda k, p: p if b.get(k) else 0
        from .. import config, promptcheck
        cr = sum(self.credit(s, k) for k in self.order) / len(self.order)
        last = s.versions[-1] if s.versions else None
        ds = 10 * (sum(c["ok"] for c in last.checks) / len(last.checks)) if last else 0
        pp = promptcheck.best(s.versions)
        return [
            10 if s.clean else 0,
            round(10 * cr, 1),
            round(ds, 1),
            2 * (5 if pp is None else pp) if s.versions else 0,
            round(20 * self.chart_credit(s, self) + sum(hit(k, 4) for k in ("r1", "r2", "gar", "diff", "turn")), 1),
            max(0, (s.overall or {}).get("score", 0) + hit("adv", 4) - (5 if x["copy"] or (s.overall or {}).get("sim", 0) >= config.COPY_THRESHOLD else 0)),
            sum(hit(k, 2) for k in ("bench", "turnBm", "turnInd", "cmp", "trend")),
        ]

    def prompts(self, std):
        bm = std.agg["bench"]
        return [
            {"id": "p1", "title": "① 标准一键生成应收账款大屏", "tag": "课中主用",
             "text": "【任务与数据来源】请基于平台已读取的医药制造业合并资产负债表、利润表和康佳医疗财务报表，生成「康佳医疗应收账款质量分析可视化综合大屏」。"
                     "【指标口径】应收账款占流动资产比重 = 应收账款 ÷ 流动资产合计 × 100%；应收账款占营业收入比重 = 应收账款 ÷ 营业收入 × 100%；"
                     "应收账款增长率 = (本年应收账款 − 上年应收账款) ÷ 上年应收账款 × 100%；营业收入增长率 = (本年营业收入 − 上年营业收入) ÷ 上年营业收入 × 100%；"
                     "营业收入增长率与应收账款增长率之差 = 营业收入增长率 − 应收账款增长率；应收账款周转率 = 营业收入 ÷ 应收账款平均余额。"
                     "【图表要求】各年指标值用柱状图，前 5 名企业用条形图，比重用面积图，行业均值用组合图（周转率放右轴），增长率与差值用折线图，周转率用 3D 旋转三棱锥。"
                     "【数据约束】所有数值以平台计算结果为准，不得编造、删改或美化数据，标杆企业按 2024 年营业收入第 1 名确定。"
                     "【输出与核对】标注单位、保留两位小数，并说明每张图的选图理由。"},
            {"id": "p2", "title": "② 核对不一致后的精准订正", "tag": "核对排错",
             "text": "平台核对提示「应收账款周转率」与标准值不一致。请按订正后的口径重新生成：应收账款周转率 = 营业收入 ÷ 应收账款平均余额，"
                     "其中应收账款平均余额 = (期初应收账款 + 期末应收账款) ÷ 2。其他口径保持不变，数值以平台计算为准。"},
            {"id": "p3", "title": "③ 追问指标含义", "tag": "知识追问",
             "text": "营业收入增长率与应收账款增长率之差为负数，说明企业的销售和回款出现了什么情况？请只讲判断思路，不要替我下结论。"},
            {"id": "p5", "title": "⑤ 按汇报对象调整呈现", "tag": "个性化呈现",
             "text": "这份大屏要向公司财务总监汇报，请整体改为浅色商务风格，重点突出应收账款周转率，其他图表保持任务书要求的类型。"},
            {"id": "p4", "title": "④ 与标杆企业对比的分析框架", "tag": "决策分析",
             "text": f"请基于平台核对通过的指标，给我一个康佳医疗与标杆企业（{bm}）、同行业均值对比分析的思考框架：从规模结构、增长情况、回款速度三方面各提一个问题，"
                     "不要直接给结论，数据必须以平台计算为准。"},
        ]

    RIGHT = ("请生成康佳医疗应收账款质量分析大屏，应收账款占流动资产比重 = 应收账款 ÷ 流动资产合计 × 100%，应收账款占营业收入比重 = 应收账款 ÷ 营业收入 × 100%，"
             "应收账款增长率 = (本年应收账款 − 上年应收账款) ÷ 上年应收账款 × 100%，营业收入增长率 = (本年营业收入 − 上年营业收入) ÷ 上年营业收入 × 100%，"
             "营业收入增长率与应收账款增长率之差 = 营业收入增长率 − 应收账款增长率，应收账款周转率 = 营业收入 ÷ 应收账款平均余额，数值以平台计算为准，不得编造")
    WRONG = ("请生成康佳医疗应收账款质量分析大屏，应收账款占流动资产比重 = 应收账款 ÷ 流动资产合计 × 100%，应收账款占营业收入比重 = 应收账款 ÷ 营业收入 × 100%，"
             "应收账款增长率 = (本年应收账款 − 上年应收账款) ÷ 上年应收账款 × 100%，营业收入增长率 = (本年营业收入 − 上年营业收入) ÷ 上年营业收入 × 100%，"
             "营业收入增长率与应收账款增长率之差 = 营业收入增长率 − 应收账款增长率，应收账款周转率 = 营业收入 ÷ 期末应收账款")
    WRONG2 = "重新生成一版，应收账款周转率改成「营业收入 ÷ 本年应收账款」。"
    FIX = "我发现周转率的分母用错了，应收账款周转率 = 营业收入 ÷ 应收账款平均余额，重新生成。"
    ASK = "营业收入增长率与应收账款增长率之差为负说明什么？"
    LOOKS = ["整体用深色科技风格", "整体用浅色商务风格", "整体用财报简洁风格", "", "重点突出应收账款周转率", "重点突出同行业指标均值",
             "前5名企业用柱状图", "周转率用柱状图", "应收账款占营业收入比重用折线图", ""]

    def bot_slips(self, std):
        a = self.answers(std)
        return [("turn", f"{std.agg['kj']['营业收入']['2024'] / std.agg['kj']['应收账款']['2024']:.2f}"),
                ("r2", f"{100 / a['r2'] * 100:.2f}"), ("cmp", "低于行业均值" if a["cmp"] == "高于行业均值" else "高于行业均值"),
                ("gar", f"{round(a['gar'], 1):.1f}"), ("bench", std.agg["top5"][1]["name"]), ("turnInd", f"{std.agg['med']['turn']['2024']:.2f}")]

    def bot_advice(self, std, rnd):
        a, y = std.agg, self.years[-1]
        t = a["kjv"]["turn"][y]
        opens = [f"康佳医疗 {y} 年应收账款周转率为 {t:.2f} 次，", f"从回款速度看，周转率 {t:.2f} 次，", "结合大屏，应收账款回款速度需要关注，",
                 f"与标杆企业{a['bench']}相比，", "从应收账款占营业收入比重看，"]
        mids = ["建议按客户信用等级设定赊销额度和账期", "应对账龄超过一年的大额欠款安排专人催收", "可以把回款率纳入销售人员考核",
                "建议每月与主要客户对账，及时发现逾期", "应对新客户先做资信调查再给予赊销", "可采用应收账款保理盘活资金"]
        ends = ["同时定期与行业均值对比，持续改进。", "并对坏账准备计提情况做季度复核。", "确保应收账款数据真实可追溯。",
                "此外关注应收账款增速不要长期快于收入增速。"]
        parts = rnd.sample(mids, 2)
        return rnd.choice(opens) + "；".join(parts) + "。" + rnd.choice(ends)

    def bot_overall(self, std, rnd):
        a, y = std.agg, self.years[-1]
        k = a["kjv"]
        parts = [f"{y} 年康佳医疗应收账款占营业收入比重为 {k['r2'][y]:.2f}%，占流动资产比重 {k['r1'][y]:.2f}%。",
                 f"应收账款增长率 {k['gar'][y]:.2f}%，营业收入增长率 {k['grev'][y]:.2f}%，增长率之差 {k['diff'][y]:.2f}%。",
                 f"应收账款周转率 {k['turn'][y]:.2f} 次，回款速度需要持续关注。",
                 f"标杆企业{a['bench']}的周转率为 {a['bmv']['turn'][y]:.2f} 次。",
                 f"同行业均值为 {a['ind']['turn'][y]:.2f} 次。",
                 "建议加强信用管理和催收，把回款纳入考核，降低坏账风险。"]
        n = rnd.choice([6, 6, 4, 3])
        txt = "".join(parts[:n - 1] + [parts[-1]])
        if len(txt) < 80:
            txt += "整体来看应收账款管理还有提升空间，需要在信用政策和回款上持续改进。"
        return txt
