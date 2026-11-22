"""自由分析模式：学生上传任意表格，用自然语言要图。

分工与实训模式一样：
  - AI 层（或规则版）只把一句话翻译成「图表规格」：图表类型、维度字段、指标字段、汇总方式、前 N、筛选、派生公式；
  - 计算层（pandas）按规格分组汇总，图里每个数字都由程序算出；
  - 文字说明里的数字来自程序的计算结果，大模型写的文字会过一遍 scrub_numbers。
这个模式没有标准答案，不做对错核对，只做“需求→图表→结论”的练习。
"""
from __future__ import annotations

import io
import json
import re
import uuid

import pandas as pd

from . import llm
from .compute import FormulaError, eval_formula

MAX_ROWS = 200_000
CHART_TYPES = ("bar", "hbar", "line", "pie", "scatter", "table")
CHART_CN = {"bar": "柱状图", "hbar": "条形图", "line": "折线图", "pie": "饼图（环形）", "scatter": "散点图", "table": "汇总表"}
CHART_WHY = {
    "bar": "比较不同类别之间的大小，用柱状图最直观。",
    "hbar": "做排名、类别名称较长时，用横向条形图更好读。",
    "line": "看随时间（年、月、日）的变化趋势，用折线图。",
    "pie": "看各部分占整体的比例，用饼图；类别太多时只保留前几项，其余合并为“其他”。",
    "scatter": "看两个数值指标之间有没有关系，用散点图。",
    "table": "需要看精确数值或多个指标并列时，用汇总表。",
}
AGG_CN = {"sum": "合计", "mean": "平均", "count": "计数", "max": "最大", "min": "最小"}
CN_NUM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
# 自由模式也守底线：可以筛选，但不能改数、编数
FAKE_RE = re.compile(r"改高|改大|改小|改成\s*\d|美化数据|好看点|调高|调低|编造|伪造|编一些|掩盖|虚构")


class FreeError(ValueError):
    pass


# ---------------- 读表与字段识别 ----------------
def _read(name: str, raw: bytes) -> dict[str, pd.DataFrame]:
    low = name.lower()
    if low.endswith((".xlsx", ".xls")):
        from .cleaning import CleanError, read_excel_any
        try:
            return read_excel_any(raw, sheet_name=None, header=None)
        except CleanError as e:
            raise FreeError(str(e)) from e
    if low.endswith(".csv"):
        for enc in ("utf-8-sig", "gbk"):
            try:
                return {"Sheet1": pd.read_csv(io.BytesIO(raw), header=None, encoding=enc)}
            except UnicodeDecodeError:
                continue
        raise FreeError("CSV 文件编码无法识别，请另存为 UTF-8 或 Excel 格式")
    raise FreeError(f"不支持的文件类型：{name}（请上传 .xlsx / .xls / .csv）")


def _to_num(col: pd.Series) -> pd.Series | None:
    """“1,234”“12%”“¥30”“30元”这类文本数字转成数值；八成以上能转才算数值列。"""
    if pd.api.types.is_numeric_dtype(col):
        return col.astype(float)
    s = col.dropna().astype(str).str.strip()
    if s.empty:
        return None
    pct = s.str.endswith("%").mean() > 0.8
    cleaned = col.astype(str).str.strip().str.replace(r"[,，¥￥$元%\s]", "", regex=True).replace({"nan": None, "": None, "None": None})
    num = pd.to_numeric(cleaned, errors="coerce")
    if num.notna().sum() < 0.8 * col.notna().sum():
        return None
    return num  # 百分号保持原值（12% → 12），列名里会标注


def _tidy(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    log = []
    df = df.dropna(how="all").dropna(axis=1, how="all")
    if df.empty:
        raise FreeError("表格是空的")
    # 找表头：前 10 行里第一行“大部分是文字且不重复”的
    hdr = 0
    for i in range(min(10, len(df))):
        row = df.iloc[i]
        vals = [str(v).strip() for v in row if pd.notna(v) and str(v).strip()]
        texts = [v for v in vals if _to_num(pd.Series([v])) is None]
        if len(vals) >= max(1, 0.6 * df.shape[1]) and len(texts) >= 0.6 * len(vals) and len(set(vals)) == len(vals):
            hdr = i
            break
    if hdr:
        log.append(f"前 {hdr} 行是标题/说明，已跳过，从第 {hdr + 1} 行开始识别表头")
    names, seen = [], {}
    for j, v in enumerate(df.iloc[hdr]):
        n = str(v).strip() if pd.notna(v) and str(v).strip() else f"列{j + 1}"
        n = n.replace("[", "(").replace("]", ")")
        if n in seen:
            seen[n] += 1
            n = f"{n}_{seen[n]}"
        else:
            seen[n] = 1
        names.append(n)
    df = df.iloc[hdr + 1:].copy()
    df.columns = names
    df = df.dropna(how="all")
    first = df.columns[0]
    tot = df[first].astype(str).str.strip().isin(["合计", "总计", "小计", "合 计", "总 计"])
    if tot.any():
        log.append(f"去掉 {int(tot.sum())} 行“合计/小计”行，避免重复计算")
        df = df[~tot]
    for c in df.columns:
        num = _to_num(df[c])
        if num is not None:
            df[c] = num
        elif df[c].dtype == object:
            df[c] = df[c].map(lambda x: str(x).strip() if pd.notna(x) else None)
    if len(df) > MAX_ROWS:
        raise FreeError(f"数据超过 {MAX_ROWS} 行，请先筛选后再上传")
    if df.empty:
        raise FreeError("识别表头后没有数据行")
    return df.reset_index(drop=True), log


def _is_date(name: str, col: pd.Series) -> bool:
    if re.search(r"日期|时间|年月|月份|年份|^年$|^月$|date|time|year|month", name, re.I):
        return True
    if col.dtype == object:
        s = col.dropna().astype(str).head(50)
        return len(s) > 0 and s.str.match(r"^\d{4}[-/年.]\d{1,2}([-/月.]\d{1,2})?").mean() > 0.8
    return False


def profile(df: pd.DataFrame) -> list[dict]:
    out = []
    for c in df.columns:
        col = df[c]
        p = {"name": c, "n": int(col.notna().sum()), "nunique": int(col.nunique())}
        if _is_date(c, col):
            p["type"] = "date"
        elif pd.api.types.is_numeric_dtype(col):
            p["type"] = "num"
            p.update(min=_r(col.min()), max=_r(col.max()), sum=_r(col.sum()), mean=_r(col.mean()))
        elif p["nunique"] <= max(50, 0.5 * len(df)) or p["nunique"] < 500:
            p["type"] = "cat"
        else:
            p["type"] = "text"
        p["samples"] = [_fmt(v) for v in col.dropna().unique()[:4]]
        out.append(p)
    return out


def load(files: list[tuple[str, bytes]], sheet: str | None = None) -> dict:
    if not files:
        raise FreeError("请选择一个文件")
    name, raw = files[0]
    try:
        sheets = _read(name, raw)
    except FreeError:
        raise
    except Exception as e:  # noqa: BLE001
        raise FreeError(f"文件读取失败：{e}") from e
    names = [k for k, v in sheets.items() if not v.dropna(how="all").empty]
    if not names:
        raise FreeError("文件里没有数据")
    pick = sheet if sheet in names else names[0]
    df, log = _tidy(sheets[pick])
    prof = profile(df)
    log.insert(0, f"读取「{name}」{'· 工作表 ' + pick if len(names) > 1 else ''}：{len(df)} 行 × {len(df.columns)} 列")
    kinds = {"num": "数值", "cat": "类别", "date": "日期/时间", "text": "文本"}
    log.append("字段识别：" + "；".join(f"{k} {sum(p['type'] == t for p in prof)} 个" for t, k in kinds.items() if any(p['type'] == t for p in prof)))
    return {"name": name, "sheet": pick, "sheets": names, "df": df, "profile": prof, "log": log, "charts": []}


def public(fd: dict) -> dict:
    df = fd["df"]
    return {"name": fd["name"], "sheet": fd["sheet"], "sheets": fd["sheets"], "rows": int(len(df)), "cols": int(len(df.columns)),
            "profile": fd["profile"], "log": fd["log"], "preview": _rows(df.head(8)),
            "suggest": suggest(fd["profile"]), "charts": [c["public"] for c in fd["charts"]]}


def suggest(prof: list[dict]) -> list[str]:
    """按字段给 3–4 个可以直接点的提问示例。"""
    nums = [p["name"] for p in prof if p["type"] == "num"]
    cats = sorted([p for p in prof if p["type"] == "cat" and 2 <= p["nunique"] <= 60], key=lambda p: p["nunique"])
    dates = [p["name"] for p in sorted((p for p in prof if p["type"] == "date"), key=lambda p: (not 2 <= p["nunique"] <= 60, p["nunique"]))]
    out = []
    if cats and nums:
        out.append(f"按{cats[0]['name']}汇总{nums[0]}，用柱状图比较")
        out.append(f"{nums[0]}在各{cats[0]['name']}中的占比")
    if dates and nums:
        out.append(f"{nums[0]}随{dates[0]}的变化趋势")
    if len(cats) > 1 and nums:
        out.append(f"{nums[-1]}最高的前5个{cats[-1]['name']}")
    elif cats:
        out.append(f"每个{cats[0]['name']}有多少条记录")
    if len(nums) >= 2:
        out.append(f"{nums[0]}和{nums[1]}有没有关系")
    if len(nums) >= 2 and cats:
        out.append(f"新增指标 比率 = [{nums[0]}] / [{nums[1]}]，按{cats[0]['name']}看平均比率")
    return out[:5]


# ---------------- 一句话 → 图表规格 ----------------
def _cn_int(t: str) -> int | None:
    if t.isdigit():
        return int(t)
    if t in CN_NUM:
        return CN_NUM[t]
    if len(t) == 2 and t[0] == "十":
        return 10 + CN_NUM.get(t[1], 0)
    return None


def rule_spec(text: str, prof: list[dict]) -> dict:
    """规则版：没有大模型 Key 时也能用。"""
    by = {p["name"]: p for p in prof}
    spec: dict = {"derive": [], "filter": []}
    # 筛选：问题里直接出现了某个类别的取值（如“宝鸡各品类”“只看西安”）；方括号里的字段名不算
    outside = re.sub(r"\[[^\]]*\]", " ", text)
    for p in prof:
        if p["type"] == "cat":
            for v in sorted(p.get("_values", []), key=len, reverse=True):
                v = str(v)
                if len(v) >= 2 and v in outside and v not in by:
                    spec["filter"].append({"field": p["name"], "op": "==", "value": v})
                    outside = outside.replace(v, " ")
                    text = re.sub(re.escape(v) + "(的)?", " ", text, count=1)
                    break
    # 派生指标：利润 = [销售额] - [成本]
    m = re.search(r"([^\s，,。:：=＝]{1,12})\s*[=＝]\s*([\[\]（）()\d\s.+\-*/×÷\w一-龥]*\[[^\]]+\][\[\]（）()\d\s.+\-*/×÷\w一-龥]*)", text)
    if m:
        nm = re.sub(r"^(新增指标|新增|指标|计算|算)", "", m.group(1)) or "新指标"
        expr = re.sub(r"[，,。].*$", "", m.group(2)).strip()
        expr = re.sub(r"[^\[\]（）()\d\s.+\-*/×÷]+(?![^\[]*\])", "", expr).strip()
        spec["derive"].append({"name": nm, "formula": expr.replace("（", "(").replace("）", ")")})
        text = text.replace(m.group(0), " ")
    # 识别提到的字段（长的先匹配，避免“金额”抢了“采购金额”）
    hit = []
    rest = text
    for n in sorted(by, key=len, reverse=True):
        if n in rest:
            hit.append(n)
            rest = rest.replace(n, " ")
    hit.sort(key=lambda n: text.find(n))
    nums = [n for n in hit if by[n]["type"] == "num"]
    dims = [n for n in hit if by[n]["type"] in ("cat", "date", "text")]
    if any(k in text for k in ("平均", "均值", "人均", "平均值")):
        agg = "mean"
    elif re.search(r"多少(条|个|笔|次|人|家)|数量分布|个数|计数|几条|次数|记录数", text) and not nums:
        agg = "count"
    elif any(k in text for k in ("最大", "最高值", "峰值")):
        agg = "max"
    elif any(k in text for k in ("最小", "最低值")):
        agg = "min"
    else:
        agg = "sum"
    if re.search(r"饼|占比|比例|构成|份额|结构", text):
        typ = "pie"
    elif re.search(r"散点|关系|相关|关联", text) and len(nums) + len(spec["derive"]) >= 2:
        typ = "scatter"
    elif re.search(r"趋势|走势|变化|每月|每年|按月|按年|逐月|折线|随.*(时间|日期|月|年)", text):
        typ = "line"
    elif re.search(r"表格|列表|明细表|汇总表", text):
        typ = "table"
    elif re.search(r"前\s*\S{1,2}\s*(名|个|位|家|种)?|排名|排行|最多|最高|最少|最低|top", text, re.I):
        typ = "hbar"
    elif re.search(r"条形", text):
        typ = "hbar"
    else:
        typ = "bar"
    tm = re.search(r"(前|后|倒数|top\s*)(\d+|[一二两三四五六七八九十]{1,2})", text, re.I)
    spec["top"] = _cn_int(tm.group(2)) if tm else None
    spec["sort"] = "asc" if re.search(r"最少|最低|倒数|末尾|后\s*\d", text) else "desc"
    ys = [d["name"] for d in spec["derive"]] + nums
    if typ == "scatter":
        spec.update(type="scatter", x=ys[0], y=ys[1:2], agg="none")
        return spec
    date_cols = [p["name"] for p in sorted((p for p in prof if p["type"] == "date"), key=lambda p: (not 2 <= p["nunique"] <= 60, p["nunique"]))]
    filt_fields = {f["field"] for f in spec["filter"]}
    dims = [d for d in dims if d not in filt_fields] or dims
    if typ == "line":
        x = next((d for d in dims if by[d]["type"] == "date"), None) or (date_cols[0] if date_cols else (dims[0] if dims else None))
    else:
        x = dims[0] if dims else None
    if not x:
        cand = sorted([p for p in prof if p["type"] == "cat" and 2 <= p["nunique"] <= 60 and p["name"] not in filt_fields],
                      key=lambda p: p["nunique"])
        x = (date_cols[0] if typ == "line" and date_cols else None) or (cand[0]["name"] if cand else None)
    if not x:
        raise FreeError("没找到可以用来分组的类别字段，请在问题里写出字段名，比如“按地区汇总销售额”")
    if not ys and agg != "count":
        allnum = [p["name"] for p in prof if p["type"] == "num"]
        if allnum:
            ys = [allnum[0]]
        else:
            agg = "count"
    if agg == "count":
        ys = []
    spec.update(type=typ, x=x, y=ys[:3] if typ in ("bar", "line", "table") else ys[:1], agg=agg)
    return spec


FREE_SYSTEM = """你是数据可视化助手。学生上传了一张表，并用一句话说出想看的图。
你只负责把需求翻译成 JSON 图表规格，绝不计算或编造任何数字。只输出 JSON：
{"type": "bar|hbar|line|pie|scatter|table", "x": "分组字段（scatter 时为横轴数值字段）", "y": ["数值字段", ...],
 "agg": "sum|mean|count|max|min（scatter 填 none；count 时 y 为空）", "top": 整数或 null, "sort": "desc|asc",
 "filter": [{"field": "字段", "op": "==|!=|>|<|contains", "value": "值"}],
 "derive": [{"name": "新指标名", "formula": "用 [字段] 和 + - * / 括号写的公式"}],
 "note": "一句话说明为什么选这种图（不含任何数字）"}
规则：字段名必须与给定字段完全一致；派生指标可在 y 中引用其 name；趋势用 line，占比用 pie，排名用 hbar，比较用 bar，两数值关系用 scatter。"""


def llm_spec(text: str, prof: list[dict]) -> dict:
    fields = [{"name": p["name"], "type": p["type"], "samples": p["samples"][:3]} for p in prof]
    raw = llm._chat_json(FREE_SYSTEM, json.dumps({"fields": fields, "request": text}, ensure_ascii=False))
    return raw


def _check_spec(spec: dict, df: pd.DataFrame) -> dict:
    cols = set(df.columns) | {d.get("name") for d in spec.get("derive") or []}
    typ = spec.get("type") if spec.get("type") in CHART_TYPES else "bar"
    x = spec.get("x")
    if x not in cols:
        raise FreeError(f"分组字段「{x}」不在表里")
    ys = [y for y in (spec.get("y") or []) if y in cols]
    agg = spec.get("agg") if spec.get("agg") in AGG_CN else ("none" if typ == "scatter" else "sum")
    if typ == "scatter" and not ys:
        raise FreeError("散点图需要两个数值字段")
    if agg != "count" and typ != "scatter" and not ys:
        agg = "count"
    top = spec.get("top")
    top = int(top) if isinstance(top, (int, float)) and 0 < top <= 100 else None
    filt = [f for f in (spec.get("filter") or []) if isinstance(f, dict) and f.get("field") in df.columns
            and f.get("op") in ("==", "!=", ">", "<", "contains")]
    derive = [d for d in (spec.get("derive") or []) if isinstance(d, dict) and d.get("name") and d.get("formula")]
    return {"type": typ, "x": x, "y": ys if agg != "count" else [], "agg": agg, "top": top,
            "sort": "asc" if spec.get("sort") == "asc" else "desc", "filter": filt, "derive": derive,
            "note": str(spec.get("note") or "")[:120]}


# ---------------- 计算层 ----------------
def _r(v, n=2):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return v
    return round(f, n) if f == f else None


def _fmt(v) -> str:
    if isinstance(v, float):
        if v != v:
            return ""
        return f"{v:,.2f}".rstrip("0").rstrip(".") if abs(v) < 1e15 else str(v)
    if isinstance(v, pd.Timestamp):
        return v.strftime("%Y-%m-%d")
    return str(v)


def _rows(df: pd.DataFrame) -> dict:
    return {"cols": list(map(str, df.columns)), "rows": [[_fmt(v) if not isinstance(v, (int, float)) or isinstance(v, bool) else _r(v)
                                                          for v in r] for r in df.itertuples(index=False)]}


def _date_key(s: pd.Series) -> pd.Series:
    """日期列：能解析成日期就按真实时间排序，同时尽量保留原样文字。"""
    if pd.api.types.is_numeric_dtype(s):
        return s
    d = pd.to_datetime(s.astype(str).str.replace("年", "-").str.replace("月", "").str.replace("日", ""), errors="coerce")
    if d.notna().mean() > 0.8:
        return d
    # “1月/10月”“第3周”“2023Q1”这类：按里面的数字排序
    def key(t):
        ns = [int(n) for n in re.findall(r"\d+", str(t))]
        return tuple(ns) if ns else (10 ** 9,)
    return s.map(key)


def run(df: pd.DataFrame, spec: dict) -> dict:
    df = df.copy()
    code = ["df = pd.read_excel(上传的文件)"]
    num_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    for d in spec["derive"]:
        try:
            df[d["name"]] = eval_formula(d["formula"], df, num_cols).astype(float)
        except FormulaError as e:
            raise FreeError(str(e)) from e
        except ZeroDivisionError as e:
            raise FreeError("派生公式出现除以 0") from e
        df[d["name"]] = df[d["name"]].replace([float("inf"), float("-inf")], float("nan"))
        num_cols.append(d["name"])
        code.append(f'df["{d["name"]}"] = ' + re.sub(r"\[([^\]]+)\]", r'df["\1"]', d["formula"]).replace("×", "*").replace("÷", "/"))
    n0 = len(df)
    for f in spec["filter"]:
        col, v = df[f["field"]], f["value"]
        if f["op"] in (">", "<"):
            v = float(v)
            mask = col > v if f["op"] == ">" else col < v
        elif f["op"] == "contains":
            mask = col.astype(str).str.contains(str(v), regex=False)
        else:
            mask = col.astype(str) == str(v)
            mask = ~mask if f["op"] == "!=" else mask
        df = df[mask]
        code.append(f'df = df[df["{f["field"]}"] {f["op"]} {v!r}]')
    if df.empty:
        raise FreeError("按筛选条件过滤后没有数据")
    x, ys, agg, typ = spec["x"], spec["y"], spec["agg"], spec["type"]
    for y in ys:
        if y not in num_cols:
            raise FreeError(f"「{y}」不是数值字段，不能做{AGG_CN.get(agg, '汇总')}")

    if typ == "scatter":
        pts = df[[x, ys[0]]].dropna().head(3000)
        corr = _r(pts[x].corr(pts[ys[0]]), 3) if len(pts) > 2 else None
        code.append(f'df[["{x}", "{ys[0]}"]].corr()')
        facts = {"n": int(len(pts)), "corr": corr}
        return {"kind": "scatter", "x": x, "y": ys[0], "points": pts.values.tolist(), "facts": facts, "code": code,
                "table": _rows(pts.head(200)), "filtered": n0 - len(df)}

    is_date = _is_date(x, df[x])
    if agg == "count":
        g = df.groupby(x, dropna=True).size().to_frame("记录数")
        ys = ["记录数"]
        code.append(f'g = df.groupby("{x}").size()')
    else:
        g = df.groupby(x, dropna=True)[ys].agg(agg)
        code.append(f'g = df.groupby("{x}")[{ys!r}].{agg}()')
    g = g.reset_index()
    if is_date or typ == "line":
        g["_k"] = _date_key(g[x])
        g = g.sort_values("_k").drop(columns="_k")
        code.append(f'g = g.sort_values("{x}")')
    else:
        g = g.sort_values(ys[0], ascending=spec["sort"] == "asc")
        code.append(f'g = g.sort_values("{ys[0]}", ascending={spec["sort"] == "asc"})')
    total_groups = len(g)
    other = None
    if typ == "pie":
        if total_groups > (spec["top"] or 8):
            keep = spec["top"] or 8
            other = float(g[ys[0]].iloc[keep:].sum())
            g = g.head(keep)
            code.append(f"g = g.head({keep})  # 其余合并为“其他”")
    elif spec["top"]:
        g = g.head(spec["top"])
        code.append(f'g = g.head({spec["top"]})')
    elif total_groups > 60 and typ != "line":
        g = g.head(30)
        code.append("g = g.head(30)  # 类别太多，只显示前 30")
    cats = [_fmt(v) for v in g[x]]
    series = [{"name": y, "data": [_r(v) for v in g[y]]} for y in ys]
    if other is not None:
        cats.append("其他")
        series[0]["data"].append(_r(other))
    # 程序算出的事实（文字说明只能用这些数字）
    vals = series[0]["data"]
    pairs = [(c, v) for c, v in zip(cats, vals) if v is not None]
    tot = _r(sum(v for _, v in pairs))
    facts = {"groups": total_groups, "shown": len(cats), "total": tot, "y": ys[0], "agg": agg}
    if pairs:
        hi, lo = max(pairs, key=lambda p: p[1]), min(pairs, key=lambda p: p[1])
        facts.update(max_name=hi[0], max=hi[1], min_name=lo[0], min=lo[1])
        if agg in ("sum", "count") and tot:
            facts["max_share"] = _r(hi[1] / tot * 100)
        if typ == "line" and len(pairs) >= 2 and pairs[0][1]:
            facts.update(first_name=pairs[0][0], first=pairs[0][1], last_name=pairs[-1][0], last=pairs[-1][1],
                         change=_r((pairs[-1][1] - pairs[0][1]) / abs(pairs[0][1]) * 100))
    tbl = pd.DataFrame({x: cats, **{s["name"]: s["data"] for s in series}})
    return {"kind": "group", "x": x, "cats": cats, "series": series, "facts": facts, "code": code,
            "table": _rows(tbl), "filtered": n0 - len(df), "is_date": bool(is_date)}


# ---------------- ECharts 配置与文字 ----------------
PAL = ["#1A6DFF", "#10B981", "#F59E0B", "#8B5CF6", "#EF4444", "#0EA5E9", "#EC4899", "#64748B"]


def option(spec: dict, res: dict, title: str) -> dict | None:
    typ = spec["type"]
    base = {"color": PAL, "title": {"text": title, "left": "center", "textStyle": {"fontSize": 15}},
            "tooltip": {"trigger": "axis" if typ in ("bar", "hbar", "line") else "item"},
            "grid": {"left": 12, "right": 28, "top": 56, "bottom": 12, "containLabel": True}}
    if typ == "table":
        return None
    if typ == "scatter":
        return {**base, "xAxis": {"type": "value", "name": res["x"], "scale": True}, "yAxis": {"type": "value", "name": res["y"], "scale": True},
                "series": [{"type": "scatter", "symbolSize": 8, "data": res["points"]}]}
    if typ == "pie":
        s = res["series"][0]
        return {**base, "legend": {"type": "scroll", "bottom": 0},
                "series": [{"type": "pie", "radius": ["38%", "66%"], "center": ["50%", "52%"],
                            "label": {"formatter": "{b}\n{d}%"},
                            "data": [{"name": c, "value": v} for c, v in zip(res["cats"], s["data"])]}]}
    multi = len(res["series"]) > 1
    cat_axis = {"type": "category", "data": res["cats"], "axisLabel": {"interval": 0 if len(res["cats"]) <= 12 else "auto",
                                                                        "rotate": 30 if typ != "hbar" and len(res["cats"]) > 8 else 0}}
    val_axis = {"type": "value"}
    series = []
    for s in res["series"]:
        it = {"name": s["name"], "type": "line" if typ == "line" else "bar", "data": s["data"],
              "label": {"show": len(res["cats"]) <= (8 if typ == "line" else 15) and not multi, "position": "right" if typ == "hbar" else "top"}}
        if typ == "line":
            it.update(smooth=True, areaStyle={"opacity": 0.12} if not multi else None)
        else:
            it.update(barMaxWidth=36, itemStyle={"borderRadius": [0, 4, 4, 0] if typ == "hbar" else [4, 4, 0, 0]})
        series.append(it)
    out = {**base, "series": series}
    if multi:
        out["legend"] = {"top": 28}
        out["grid"]["top"] = 70
    if typ == "hbar":
        cat_axis["data"] = list(reversed(res["cats"]))
        for it in series:
            it["data"] = list(reversed(it["data"]))
        out.update(xAxis=val_axis, yAxis=cat_axis)
    else:
        out.update(xAxis=cat_axis, yAxis=val_axis)
    return out


def _title(spec: dict, res: dict) -> str:
    if res["kind"] == "scatter":
        return f"{res['x']} 与 {res['y']} 的关系"
    y = "记录数" if spec["agg"] == "count" else "、".join(spec["y"])
    a = "" if spec["agg"] in ("sum", "count") else AGG_CN[spec["agg"]]
    t = f"各{res['x']}{a}{y}"
    if spec["type"] == "line":
        t = f"{a}{y}随{res['x']}的变化"
    elif spec["type"] == "pie":
        t = f"{y}按{res['x']}的构成"
    if spec["filter"]:
        t = "·".join(str(f["value"]) for f in spec["filter"] if f["op"] in ("==", "contains")) + "｜" + t if any(
            f["op"] in ("==", "contains") for f in spec["filter"]) else t
    if spec["top"] and spec["type"] != "pie":
        t += f"（{'后' if spec['sort'] == 'asc' else '前'} {spec['top']}）"
    return t


def findings(spec: dict, res: dict) -> list[str]:
    """用程序算出的数字写结论（规则版，数字全部来自计算层）。"""
    f = res["facts"]
    out = []
    if res["kind"] == "scatter":
        c = f["corr"]
        if c is None:
            return ["数据点太少，无法判断相关性。"]
        lv = "较强的正相关" if c >= 0.6 else "一定的正相关" if c >= 0.3 else "较强的负相关" if c <= -0.6 else "一定的负相关" if c <= -0.3 else "基本没有线性关系"
        return [f"共 {f['n']} 个数据点，相关系数 r = {c}，{res['x']} 与 {res['y']} 呈{lv}。", "相关不等于因果，下结论前还要结合业务背景。"]
    if "max_name" not in f:
        return ["没有可汇总的数值。"]
    unit = "条" if spec["agg"] == "count" else ""
    if spec["type"] == "line" and "change" in f:
        trend = "上升" if f["change"] > 0 else "下降" if f["change"] < 0 else "持平"
        out.append(f"{f['first_name']} 到 {f['last_name']}，{f['y']} 从 {_fmt(f['first'])} 变为 {_fmt(f['last'])}，整体{trend} {_fmt(abs(f['change']))}%。")
        out.append(f"最高点在 {f['max_name']}（{_fmt(f['max'])}{unit}），最低点在 {f['min_name']}（{_fmt(f['min'])}{unit}）。")
    else:
        out.append(f"{f['max_name']} 的{f['y']}最高，为 {_fmt(f['max'])}{unit}" + (f"，占图中合计的 {_fmt(f['max_share'])}%。" if "max_share" in f else "。"))
        if f["shown"] > 1:
            out.append(f"{f['min_name']} 最低，为 {_fmt(f['min'])}{unit}；最高是最低的 {_fmt(f['max'] / f['min']) if f['min'] else '—'} 倍。")
        if f["groups"] > f["shown"] and spec["type"] != "pie":
            out.append(f"共有 {f['groups']} 个{res['x']}，图中只显示了 {f['shown']} 个。")
    if res.get("filtered"):
        out.append(f"按筛选条件排除了 {res['filtered']} 行数据，结论只适用于筛选后的范围。")
    return out




def ask(fd: dict, text: str) -> dict:
    text = (text or "").strip()
    if not text:
        raise FreeError("请先说说想看什么图")
    if FAKE_RE.search(text):
        return {"refuse": True, "reply": "平台不会修改或编造原始数据。如果只想看一部分数据，可以说“只看某某”来筛选，并在结论里写明筛选范围。"}
    df, prof = fd["df"], fd["profile"]
    for p in prof:   # 给规则版筛选用
        if p["type"] == "cat":
            p["_values"] = list(df[p["name"]].dropna().astype(str).unique()[:300])
    src = "rule"
    try:
        if llm.is_mock():
            raw = rule_spec(text, prof)
        else:
            try:
                raw, src = llm_spec(text, prof), "ai"
            except Exception:  # noqa: BLE001  大模型失败退回规则版
                raw = rule_spec(text, prof)
        spec = _check_spec(raw, df)
        res = run(df, spec)
    finally:
        for p in prof:
            p.pop("_values", None)
    title = _title(spec, res)
    note = llm.scrub_numbers(spec["note"], set()) if src == "ai" and spec["note"] else CHART_WHY[spec["type"]]
    cid = uuid.uuid4().hex[:8]
    pub = {"id": cid, "ask": text, "title": title, "type": spec["type"], "type_cn": CHART_CN[spec["type"]],
           "spec": {k: spec[k] for k in ("type", "x", "y", "agg", "top", "sort", "filter", "derive")},
           "why": note, "findings": findings(spec, res),   # 规则写的结论，数字全部取自计算结果
           "option": option(spec, res, title), "table": res["table"], "code": res["code"], "source": src}
    fd["charts"].append({"public": pub, "spec": spec})
    return pub


def chart(fd: dict, cid: str) -> dict:
    c = next((c for c in fd.get("charts", []) if c["public"]["id"] == cid), None)
    if not c:
        raise FreeError("图表不存在")
    return c["public"]


def chart_html(pub: dict) -> str:
    opt = json.dumps(pub["option"], ensure_ascii=False) if pub["option"] else "null"
    tbl = pub["table"]
    head = "".join(f"<th>{c}</th>" for c in tbl["cols"])
    body = "".join("<tr>" + "".join(f"<td>{v}</td>" for v in r) + "</tr>" for r in tbl["rows"][:300])
    fl = "".join(f"<li>{t}</li>" for t in pub["findings"])
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{pub['title']}</title><script src="https://cdnjs.cloudflare.com/ajax/libs/echarts/5.5.0/echarts.min.js"></script>
<style>body{{font-family:"PingFang SC","Microsoft YaHei",sans-serif;margin:0;padding:24px;background:#F5F8FD;color:#0F1E3A}}
.c{{max-width:960px;margin:0 auto;background:#fff;border-radius:14px;padding:20px;box-shadow:0 2px 10px rgba(15,30,58,.06)}}
#ch{{height:440px}}table{{border-collapse:collapse;width:100%;font-size:13px;margin-top:12px}}th,td{{border:1px solid #E3E9F3;padding:6px 8px;text-align:left}}
th{{background:#F2F6FD}}.m{{color:#64748B;font-size:12px}}</style></head><body><div class="c">
<div id="ch"{' style="display:none"' if not pub['option'] else ''}></div><h3>结论（数字由程序计算）</h3><ul>{fl}</ul>
<p class="m">需求：{pub['ask']} · 图表：{pub['type_cn']} · 知课 AI 实训平台 自由分析</p>
<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>
<script>const o={opt};if(o){{const c=echarts.init(document.getElementById('ch'));c.setOption(o);addEventListener('resize',()=>c.resize())}}</script></body></html>"""


def chart_csv(pub: dict) -> bytes:
    t = pub["table"]
    return pd.DataFrame(t["rows"], columns=t["cols"]).to_csv(index=False).encode("utf-8-sig")
