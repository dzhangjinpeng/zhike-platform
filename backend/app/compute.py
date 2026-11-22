"""计算层：所有数值只在这里产生。AI 层只能拿到这里算好的结果。

公式用“[字段名]”写法，例如 "[原材料采购金额] / [营业收入总额]"。
求值走 Python ast 白名单：只允许字段、数字、+ - * / 和括号，杜绝任意代码执行。
"""
from __future__ import annotations

import ast
import operator
import re
from dataclasses import dataclass

import pandas as pd

from .cleaning import CleanResult
from .config import REFERENCE

DETAIL_FIELDS = ["采购单价", "市场价格", "采购数量", "合格数量", "按时交付数量", "采购金额"]
YEAR_FIELDS = ["原材料采购金额", "营业收入总额"]

INDICATORS = {
    "dev": {"name": "价格偏离度", "scope": "detail", "standard": "([采购单价] - [市场价格]) / [市场价格]"},
    "pass": {"name": "质量合格率", "scope": "detail", "standard": "[合格数量] / [采购数量]"},
    "ontime": {"name": "及时交付率", "scope": "detail", "standard": "[按时交付数量] / [采购数量]"},
    "ratio": {"name": "采购金额占营业收入比重", "scope": "year", "standard": "[原材料采购金额] / [营业收入总额]"},
}
STANDARD_FORMULAS = {k: v["standard"] for k, v in INDICATORS.items()}

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


class FormulaError(ValueError):
    pass


def _compile(expr: str, allowed: list[str]):
    names: dict[str, str] = {}

    def sub(m):
        f = m.group(1).strip()
        if f not in allowed:
            raise FormulaError(f"公式中的字段「{f}」不在数据表中，可用字段：{'、'.join(allowed)}")
        key = f"v{len(names)}"
        names[key] = f
        return key

    py = re.sub(r"\[([^\]]+)\]", sub, expr).replace("×", "*").replace("÷", "/")
    try:
        tree = ast.parse(py, mode="eval")
    except SyntaxError as e:
        raise FormulaError(f"公式格式有误：{expr}") from e
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.USub, ast.Name, ast.Load,
                                 ast.Constant, *tuple(_OPS))):
            raise FormulaError(f"公式只能包含字段、数字和 + − × ÷ 括号：{expr}")
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            raise FormulaError(f"公式中有非数字常量：{expr}")
    if not names:
        raise FormulaError(f"公式里没有引用任何字段：{expr}")
    return tree, names


def eval_formula(expr: str, df: pd.DataFrame, allowed: list[str]) -> pd.Series:
    tree, names = _compile(expr, allowed)

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.BinOp):
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp):
            return -ev(n.operand)
        if isinstance(n, ast.Name):
            return df[names[n.id]]
        return n.value

    return ev(tree)


def validate_formula(key: str, expr: str) -> None:
    scope = INDICATORS[key]["scope"]
    _compile(expr, DETAIL_FIELDS if scope == "detail" else YEAR_FIELDS)


@dataclass
class Metrics:
    formulas: dict
    items: pd.DataFrame       # 每种原材料 + dev/pass/ontime（%）
    years: pd.DataFrame       # 年份、采购金额、营业收入、ratio（%）
    agg: dict


def compute(clean: CleanResult, formulas: dict | None = None) -> Metrics:
    f = {**STANDARD_FORMULAS, **(formulas or {})}
    items = clean.detail.copy()
    for key in ("dev", "pass", "ontime"):
        items[key] = eval_formula(f[key], items, DETAIL_FIELDS).astype(float) * 100
    years = clean.buy.merge(clean.rev, on="年份")
    years["ratio"] = eval_formula(f["ratio"], years, YEAR_FIELDS).astype(float) * 100

    sup = items.groupby("供应商").agg(amt=("采购金额", "sum"), qty=("采购数量", "sum"), pq=("合格数量", "sum"),
                                     prov=("省/自治区", "first"), ontime=("ontime", "mean")).reset_index()
    sup["pass"] = sup["pq"] / sup["qty"] * 100
    sup = sup.sort_values("amt", ascending=False)
    prov = items.groupby("省/自治区")["采购金额"].sum().sort_values(ascending=False)
    low = items.sort_values("pass").head(5)
    minp = items.loc[items["pass"].idxmin()]
    y = {int(r["年份"]): r for _, r in years.iterrows()}

    agg = {
        "company": clean.company,
        "detail_file": next((f["name"] for f in clean.files if f["kind"] == "采购明细表"), "采购明细.xlsx"),
        "buy": {str(k): round(float(v["原材料采购金额"]), 2) for k, v in y.items()},
        "rev": {str(k): round(float(v["营业收入总额"]), 2) for k, v in y.items()},
        "ratio": {str(k): round(float(v["ratio"]), 2) for k, v in y.items()},
        "detail_amt_sum": round(float(items["采购金额"].sum()), 2),
        "dev_avg": round(float(items["dev"].mean()), 2),
        "on_avg": round(float(items["ontime"].mean()), 2),
        "min_pass": {"name": minp["原材料名称"], "value": round(float(minp["pass"]), 2), "qty": int(minp["采购数量"])},
        "low_pass5": [{"name": r["原材料名称"], "value": round(float(r["pass"]), 2)} for _, r in low.iterrows()],
        "top5_sup": [{"name": r["供应商"], "amt": round(float(r["amt"]), 2)} for _, r in sup.head(5).iterrows()],
        "suppliers": [{"name": r["供应商"], "prov": r["prov"], "amt": round(float(r["amt"]), 2),
                       "pass": round(float(r["pass"]), 2), "ontime": round(float(r["ontime"]), 2)} for _, r in sup.iterrows()],
        "provinces": [{"name": k, "amt": round(float(v), 2)} for k, v in prov.items()],
        "top_prov": {"name": prov.index[0], "amt": round(float(prov.iloc[0]), 2),
                     "share": round(float(prov.iloc[0] / items["采购金额"].sum() * 100), 2)},
        "min_on_sup": min(({"name": r["供应商"], "value": round(float(r["ontime"]), 2)} for _, r in sup.iterrows()),
                          key=lambda x: x["value"]),
        "sup_pass_min": round(float(sup["pass"].min()), 2),
        "items": [{"name": r["原材料名称"], "p": float(r["采购单价"]), "m": float(r["市场价格"]), "qty": int(r["采购数量"]),
                   "dev": round(float(r["dev"]), 2), "pass": round(float(r["pass"]), 2), "ontime": round(float(r["ontime"]), 2)}
                  for _, r in items.iterrows()],
    }
    return Metrics(formulas=f, items=items, years=years, agg=agg)


def check(student: Metrics, standard: Metrics) -> list[dict]:
    """学生口径结果与标准结果逐项比对。"""
    tol = REFERENCE["tolerance"]
    s, t = student.agg, standard.agg
    last, first = max(s["ratio"]), min(s["buy"])
    rows = [
        (f"{first} 年原材料采购金额", s["buy"][first], t["buy"][first], "万元", tol["amount"]),
        (f"{last} 年原材料采购金额", s["buy"][last], t["buy"][last], "万元", tol["amount"]),
        (f"{last} 年采购金额占营业收入比重", s["ratio"][last], t["ratio"][last], "%", tol["percent"]),
        ("价格偏离度均值", s["dev_avg"], t["dev_avg"], "%", tol["percent"]),
        ("平均及时交付率", s["on_avg"], t["on_avg"], "%", tol["percent"]),
        ("合格率最低原材料", s["min_pass"]["value"], t["min_pass"]["value"], "%", tol["percent"]),
    ]
    out = []
    for name, sv, tv, unit, tl in rows:
        ok = abs(sv - tv) <= tl + 1e-9
        item = {"name": name, "value": sv, "standard": tv, "unit": unit, "ok": ok}
        if name == "合格率最低原材料":
            item["label"] = f"{s['min_pass']['name']} ({sv:.2f}%)"
            item["ok"] = ok and s["min_pass"]["name"] == t["min_pass"]["name"]
        if not item["ok"] and unit == "%" and sv > 100 and "比重" in name:
            item["reason"] = f"比重类指标不可能超过 100%，你的计算结果为 {sv:.2f}%，请检查分子分母是否写反。"
        elif not item["ok"]:
            item["reason"] = f"与标准值不一致，请检查「{name}」的计算口径。"
        out.append(item)
    # 注：明细表只列“重要原材料”，其合计（真实数据 531,019.50 万元）本来就小于全年采购总额，不做相等校验
    return out


def code_text(formulas: dict, checks: list[dict], detail_file: str = "采购明细.xlsx") -> str:
    """生成“计算层实际执行的代码”，供核对页展示。"""
    def py(expr, var):
        return re.sub(r"\[([^\]]+)\]", lambda m: f'{var}["{m.group(1)}"]', expr)

    std = STANDARD_FORMULAS
    lines = [
        "import pandas as pd",
        f'detail = pd.read_excel("{detail_file}")',
        "detail = clean(detail)        # 去重、类型转换、补全空值（见清洗明细）",
        "",
        "# 计算字段：严格按学生写明的口径",
    ]
    for key, col in (("dev", "价格偏离度"), ("pass", "质量合格率"), ("ontime", "及时交付率")):
        mark = "" if formulas[key] == std[key] else "   # ← 学生口径与标准不同"
        lines.append(f'detail["{col}"] = {py(formulas[key], "detail")}{mark}')
    lines += ['year = buy.merge(rev, on="年份")']
    mark = "" if formulas["ratio"] == std["ratio"] else "   # ← 学生口径与标准不同"
    lines.append(f'year["采购占营收比重"] = {py(formulas["ratio"], "year")}{mark}')
    lines += ["", "# 与标准值逐项核对，容差 ±0.01"]
    for c in checks:
        v = c.get("label") or (f"{c['value']:,.2f} {c['unit']}" if c["unit"] == "万元" else f"{c['value']:.2f}%")
        res = "一致" if c["ok"] else f"不一致（标准 {c['standard']:,.2f}{'%' if c['unit'] == '%' else ' 万元'}）"
        lines.append(f">>> {c['name']:<16} {v:<18} {res}")
    return "\n".join(lines)
