"""任务 4.2–4.4 的公共部分：数据包、口径解析、程序核对、答题板判分。

和 4.1 一样坚持“计算层与 AI 层分离”：
- 指标口径由学生在对话里写明，程序按学生【字面】写的公式计算（写错也照算），再与标准口径逐项比对；
- 大屏上的每个数、答题板的标准答案都由这里的程序算出，AI 只负责说话。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..compute import FormulaError, _compile, eval_formula


@dataclass
class PackData:
    """调用资源中心数据后的结果（相当于 4.1 的 CleanResult）"""
    task: str
    company: str
    files: list                      # [{"name", "rows", "cols", "kind"}]
    log: list                        # [{"step", "detail", "effect"}]
    tables: dict = field(default_factory=dict)
    detail: list = field(default_factory=list)   # 兼容旧代码里 len(s.clean.detail)

    @property
    def buy(self):                   # 兼容 4.1 里个别读取年份的位置
        return pd.DataFrame({"年份": []})


@dataclass
class PackMetrics:
    formulas: dict
    agg: dict


@dataclass
class Field:
    key: str
    name: str                        # 指标名，如“应收账款周转率”
    standard: str                    # 标准口径，如 "[营业收入] / [平均应收账款]"
    vars: list                       # 允许使用的字段
    unit: str = "%"                  # "%" 计算结果 ×100；"次"/"" 不乘
    words: tuple = ()                # 学生可能的其他叫法
    note: str = ""                   # 口径说明（课件、速查卡片用）


@dataclass
class Req:
    key: str
    title: str
    type: str                        # 任务书要求的图表类型
    kw: str                          # 学生提示词里点名这张图的说法（正则）


@dataclass
class Blank:
    key: str
    label: str
    kind: str = "num"                # num / text / select
    unit: str = ""
    opts: tuple = ()
    hint: str = ""


# 字段的常见叫法 → 字段名；每个任务再补充自己的
OPS = [("除以", "/"), ("÷", "/"), ("／", "/"), ("乘以", "*"), ("×", "*"), ("＊", "*"), ("减去", "-"), ("−", "-"), ("—", "-"),
       ("－", "-"), ("减", "-"), ("加上", "+"), ("＋", "+"), ("加", "+"), ("（", "("), ("）", ")"), ("【", "("), ("】", ")")]
_SEP = r"\s*(?:=|＝|：|:|改成|改为|换成|按照|按|计算公式为|公式为|为|用|是|采用)\s*"
_END = re.compile(r"计算|来算|算出|得出|得到|求得|进行")


def _strip_pct(expr: str) -> str:
    """“× 100%”“*100”这类百分比换算不进公式（平台按单位自动换算）"""
    expr = re.sub(r"[*]\s*100\s*[%％]?", "", expr)
    expr = re.sub(r"[%％]", "", expr)
    return expr


def parse_formulas(text: str, fields: list[Field], var_words: dict[str, str]) -> tuple[dict, list[str]]:
    """从学生原话里找“指标名 = 公式”，严格按字面翻译成 [字段] 公式。返回 (公式, 没看懂的提示)。"""
    names = sorted(((w, f) for f in fields for w in (f.name, *f.words)), key=lambda x: -len(x[0]))
    out, notes = {}, []
    # 先把所有指标名的位置标出来，一个指标的公式到下一个指标名或句末为止
    spots = []
    taken = [False] * len(text)
    for w, f in names:
        for m in re.finditer(re.escape(w), text):
            if any(taken[m.start():m.end()]):
                continue
            for i in range(m.start(), m.end()):
                taken[i] = True
            spots.append((m.start(), m.end(), f))
    # 只有“指标名 + 等号/按/为…”才是一个定义的开始；公式里引用的指标名（如“营业收入增长率 − 应收账款增长率”）不算
    spots = sorted((x for x in spots if re.match(_SEP, text[x[1]:])), key=lambda x: x[0])
    for i, (st, en, f) in enumerate(spots):
        nxt = spots[i + 1][0] if i + 1 < len(spots) else len(text)
        seg = text[en:nxt]
        m = re.match(_SEP, seg)
        body = seg[m.end():]
        body = re.split(r"[，,。；;\n]", body)[0]
        cut = _END.search(body)
        if cut:
            body = body[:cut.start()]
        body = body.strip().strip("「」“”\"'《》 ")
        if not body or not any(w in body for w in var_words) and "[" not in body:
            continue          # “周转率用柱状图”这类说的是图表，不是公式
        expr = _translate(body, f, var_words)
        if expr is None:
            notes.append(f"「{f.name}」的公式“{body[:24]}”里有平台不认识的字段，请用数据表里的字段名书写，例如：{_pretty(f.standard)}")
            continue
        try:
            _compile(expr, f.vars)
        except FormulaError as e:
            notes.append(f"「{f.name}」：{e}")
            continue
        out[f.key] = expr
    return out, notes


def _translate(body: str, f: Field, var_words: dict[str, str]) -> str | None:
    s = body.replace(" ", "").replace("　", "")
    words = sorted(((w, v) for w, v in var_words.items() if v in f.vars), key=lambda x: -len(x[0]))
    slots: list[str] = []

    def put(v):
        slots.append(v)
        return f"\x00{len(slots) - 1}\x00"

    for w, v in words:
        s = s.replace(w, put(v))
    s = re.sub(r"\[([^\]]+)\]", lambda m: put(m.group(1)) if m.group(1) in f.vars else m.group(0), s)
    for a, b in OPS:
        s = s.replace(a, b)
    s = _strip_pct(s)
    s = re.sub(r"[的之]", "", s)
    if re.search(r"[^\x00\d+\-*/().]", s):
        return None
    s = re.sub(r"\x00(\d+)\x00", lambda m: f"[{slots[int(m.group(1))]}]", s)
    return s.replace("*", " * ").replace("/", " / ").replace("+", " + ").replace("-", " - ").replace("  ", " ").strip()


def _pretty(expr: str) -> str:
    return expr.replace("[", "").replace("]", "").replace(" / ", " ÷ ").replace(" * ", " × ")


pretty = _pretty


def ev(expr: str, df: pd.DataFrame, f: Field) -> pd.Series:
    """按公式逐行计算；分母为 0 的结果记为空值（不参与均值）。"""
    with np.errstate(divide="ignore", invalid="ignore"):
        r = eval_formula(expr, df, f.vars).astype(float)
    r = r.replace([np.inf, -np.inf], np.nan)
    return r * 100 if f.unit == "%" else r


def r2(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if np.isnan(x) else round(x, 2) + 0.0


def num(v):
    try:
        return float(str(v).replace(",", "").replace("%", "").replace("万元", "").replace("次", "").strip())
    except ValueError:
        return None


def norm(x) -> str:
    return "".join(str(x or "").split()).lower()


def near(v, t, tol: float = 0.05) -> bool:
    x = num(v)
    return x is not None and t is not None and abs(x - t) <= tol + 1e-9


def name_hit(ans, target: str, min_len: int = 2) -> bool:
    """名称题：学生写全称或去掉“地区/行业/省”等后缀都算对"""
    a, t = norm(ans), norm(target)
    if not a:
        return False
    if a == t or t in a:
        return True
    for suf in ("壮族自治区", "回族自治区", "维吾尔自治区", "自治区", "特别行政区", "地区", "行业", "省", "市"):
        if t.endswith(suf):
            t = t[: -len(suf)]
            break
    return len(t) >= min_len and t in a


def check_row(name: str, sv, tv, unit: str, field_key: str, tol: float = 0.01) -> dict:
    ok = sv is not None and tv is not None and abs(sv - tv) <= tol + 1e-9
    row = {"name": name, "value": sv, "standard": tv, "unit": unit, "ok": ok, "field": field_key}
    if not ok:
        if sv is None:
            row["reason"] = f"按你写的口径算不出「{name}」（分母为 0 或公式有误），请检查公式。"
        elif unit == "%" and "比" in name and sv > 100 >= (tv or 0):
            row["reason"] = f"按你的口径算出 {sv:.2f}%，比重类指标超过 100% 通常说明分子分母写反了。"
        else:
            row["reason"] = f"与标准值不一致，请检查「{name.split('年')[-1].strip()}」的计算口径。"
    return row
