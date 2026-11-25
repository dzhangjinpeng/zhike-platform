"""任务定义的公共骨架：每个任务（4.2 / 4.3 / 4.4）只需写清数据、口径、图表、答题板和评价规则。"""
from __future__ import annotations

import re
import threading

from .base import Blank, Field, PackMetrics, Req, check_row, name_hit, near, parse_formulas, pretty

CHART_NAMES = {"line": "折线图", "area": "面积图", "bar": "柱状图", "hbar": "条形图", "pie": "饼图", "rose": "玫瑰图",
               "treemap": "树状图", "map": "地图", "combo": "组合图", "pyramid": "3D 旋转三棱锥", "table": "数据表"}
CHART_WORDS = [
    (r"3D\s*旋转三棱锥|三棱锥|金字塔", "pyramid"),
    (r"组合图|柱线组合|双轴图", "combo"),
    (r"面积图|面积", "area"),
    (r"玫瑰图|南丁格尔|玫瑰", "rose"),
    (r"矩形树图|树状图|树图|矩形树", "treemap"),
    (r"横向条形|条形图|条形", "hbar"),
    (r"柱状图|柱形图|柱状|柱形|柱图", "bar"),
    (r"折线图|折现图|折线|趋势线|曲线", "line"),
    (r"环形图|饼图|饼状|环图", "pie"),
    (r"区块地图|地图", "map"),
    (r"明细表|数据表|表格", "table"),
]
_NEG = re.compile(r"不要|不用|别|不必|不需要|无需")


_STD: dict = {}
_STD_LOCK = threading.Lock()


class Task:
    no = ""
    name = ""                        # 如“应收账款质量分析”
    company = "康佳医疗"
    fields: list[Field] = []
    var_words: dict[str, str] = {}
    reqs: list[Req] = []
    blanks: list[Blank] = []
    dims: list[tuple] = []           # (key, 维度名, 关键词, 应引用的事实)
    rules: list[tuple] = []          # (简称, 评价表原文, 分值, 计算方法)
    order: list[str] | None = None   # 指标计算顺序（后面的可引用前面的）
    years: list[str] = ["2022", "2023", "2024"]
    unit_note = "金额单位：万元"

    # ---------- 子类实现 ----------
    def load(self):
        raise NotImplementedError

    def compute(self, formulas: dict | None = None) -> PackMetrics:
        raise NotImplementedError

    def std(self) -> PackMetrics:
        """标准口径的计算结果：原始数据不变，算一次缓存起来（行业表 322 家公司，低配服务器上每次重算很慢）。
        缺数据时抛 DataMissing，不缓存，补传文件后自动生效。调用方只读，不要修改返回值。"""
        hit = _STD.get(self.no)
        if hit is None:
            with _STD_LOCK:
                hit = _STD.get(self.no)
                if hit is None:
                    hit = _STD[self.no] = self.compute()
        return hit

    def panels(self, m: PackMetrics) -> list[dict]:
        raise NotImplementedError

    def checks(self, stu: PackMetrics, std: PackMetrics) -> list[dict]:
        raise NotImplementedError

    def answers(self, std: PackMetrics) -> dict:
        raise NotImplementedError

    def kpis(self, m: PackMetrics) -> list[list[str]]:
        return []

    def facts(self, m: PackMetrics) -> dict:
        raise NotImplementedError

    def rule_report(self, fx: dict) -> list[dict]:
        raise NotImplementedError

    def score(self, s, x: dict) -> list[float]:
        raise NotImplementedError

    def risks(self, m: PackMetrics) -> list[str]:
        return []

    def prompts(self, std: PackMetrics) -> list[dict]:
        return []

    def bot_slips(self, std: PackMetrics) -> list[tuple]:
        return []

    def bot_overall(self, std: PackMetrics, rnd) -> str:
        return ""

    def bot_advice(self, std: PackMetrics, rnd) -> str:
        return ""

    # ---------- 通用 ----------
    @property
    def title(self) -> str:
        return f"{self.company}{self.name}可视化综合大屏"

    @property
    def standard(self) -> dict:
        return {f.key: f.standard for f in self.fields}

    def field(self, key: str) -> Field:
        return next(f for f in self.fields if f.key == key)

    def full(self, formulas: dict | None) -> dict:
        return {**self.standard, **(formulas or {})}

    def parse(self, text: str) -> tuple[dict, list[str]]:
        return parse_formulas(text, self.fields, self.var_words)

    def parse_charts(self, text: str) -> dict:
        out = {}
        for c in [c for c in re.split(r"[。；;\n，,]", text) if c.strip()]:
            if _NEG.search(c):
                continue
            types = []
            rest = c
            for pat, t in CHART_WORDS:
                if re.search(pat, rest):
                    types.append(t)
                    rest = re.sub(pat, "※", rest)
            if len(types) != 1:
                continue
            for r in self.reqs:
                if re.search(r.kw, c):
                    out[r.key] = types[0]
                    break
        return out

    def default_charts(self) -> dict:
        return {r.key: r.type for r in self.reqs}

    def chart_review(self, charts: dict) -> list[dict]:
        """图表要求核对：任务书对每张图规定了图表类型，逐项比对学生大屏实际用的类型"""
        return [{"key": r.key, "title": r.title, "need": CHART_NAMES[r.type], "got": CHART_NAMES.get(charts.get(r.key), "—"),
                 "ok": charts.get(r.key) == r.type} for r in self.reqs]

    def grade(self, answers: dict, std: PackMetrics) -> dict:
        exp = self.answers(std)
        ok = {}
        for b in self.blanks:
            a = answers.get(b.key, "")
            t = exp[b.key]
            if b.kind == "num":
                ok[b.key] = near(a, t)
            elif b.kind == "select":
                ok[b.key] = str(a).strip() == str(t)
            else:
                ok[b.key] = name_hit(a, t)
        adv = str(answers.get("adv", "")).strip()
        ok["adv"] = len(adv) >= 20
        hints = {b.key: b.hint for b in self.blanks if not ok[b.key]}
        return {"ok": ok, "all": all(ok.values()), "hints": hints,
                "advice_comment": "建议有数据、有依据。" if ok["adv"] else "请结合具体数据写出至少 20 字的建议。"}

    def spec(self, std: PackMetrics | None = None) -> dict:
        """发给学生端的任务说明（不含标准答案）"""
        return {
            "no": self.no, "name": self.name, "company": self.company, "title": self.title, "years": self.years,
            "unit": self.unit_note,
            "fields": [{"key": f.key, "name": f.name, "std": pretty(f.standard), "unit": f.unit, "vars": f.vars, "note": f.note}
                       for f in self.fields],
            "reqs": [{"key": r.key, "title": r.title, "type": r.type, "type_name": CHART_NAMES[r.type]} for r in self.reqs],
            "blanks": [{"key": b.key, "label": b.label, "kind": b.kind, "unit": b.unit, "opts": list(b.opts)} for b in self.blanks],
            "dims": [{"key": d[0], "name": d[1]} for d in self.dims],
            "prompts": self.prompts(std) if std else [],
            "rules": [{"short": r[0], "name": r[1], "pts": r[2], "how": r[3]} for r in self.rules],
        }

    # 报告用：某类口径核对行的得分（首版一致 1；订正后一致 0.8；始终没写明而最终一致 0.8；最终不一致 0）
    @staticmethod
    def credit(s, key: str) -> float:
        if not s.versions:
            return 0.0
        ok = lambda v: all(c["ok"] for c in v.checks if c.get("field") == key)
        own = [v for v in s.versions if v.own is None or key in v.own]
        if not own:
            return 0.8 if ok(s.versions[-1]) else 0.0
        return 1.0 if ok(own[0]) else 0.8 if ok(s.versions[-1]) else 0.0

    @staticmethod
    def chart_credit(s, t: "Task") -> float:
        """最终版大屏图表类型符合任务书要求的比例"""
        if not s.versions:
            return 0.0
        rv = t.chart_review(s.versions[-1].charts)
        return sum(r["ok"] for r in rv) / max(1, len(rv))


__all__ = ["Task", "CHART_NAMES", "check_row"]
