"""4.3 / 4.4 共用：康佳医疗与医药制造业同行业上市公司的报表数据。

数据来源：课程实训平台数据源「康佳医疗财务报表」与「制造业--医药制造业 资产负债表 / 利润表 / 现金流量表」，
原样读取（金额单位：元），不做任何修改。标杆企业按任务书要求取同行业 2024 年营业收入第 1 名，由程序排序得出。
"""
from __future__ import annotations

import functools
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd

from .. import config
from .base import Field, PackData, PackMetrics, ev, r2

COMPANY = "康佳医疗"
YEARS = [2022, 2023, 2024]


def data_dir() -> Path:
    return Path(os.getenv("ZHIKE_TASK_DATA") or (config.DATA / "cailian_raw"))


FILES = {
    "bs": "制造业--医药制造业资产负债表.xlsx",
    "is": "制造业--医药制造业利润表.xlsx",
    "cf": "制造业--医药制造业现金流量表.xlsx",
    "kj": "康佳医疗财务报表.xlsx",
}
COLS = {
    "bs": ["货币资金", "交易性金融资产", "应收账款", "流动资产合计", "短期借款", "应付票据", "流动负债合计"],
    "is": ["营业收入"],
    "cf": ["经营活动产生的现金流量净额"],
}


class DataMissing(RuntimeError):
    pass


def _year(x) -> int:
    return int(re.search(r"\d{4}", str(x)).group())


@functools.lru_cache(maxsize=1)
def load_all() -> tuple[pd.DataFrame, dict]:
    """返回 (长表：每家公司每年一行，含康佳医疗；文件信息)"""
    d = data_dir()
    miss = [f for f in FILES.values() if not (d / f).exists()]
    if miss:
        raise DataMissing("服务器上缺少本任务的数据文件：" + "、".join(miss) + f"（应放在 {d}）")
    info = {}
    ind = None
    for k in ("bs", "is", "cf"):
        t = pd.read_excel(d / FILES[k])
        info[k] = {"name": FILES[k], "rows": int(len(t)), "cols": int(t.shape[1]), "companies": int(t["证券名称"].nunique())}
        t = t[["证券名称", "年份"] + COLS[k]].copy()
        t["年份"] = t["年份"].map(_year)
        ind = t if ind is None else ind.merge(t, on=["证券名称", "年份"], how="outer")
    ind["康佳"] = False
    # 康佳医疗：宽表（财务指标 × 年份），转成同样的长表
    x = pd.ExcelFile(d / FILES["kj"])
    rows: dict[int, dict] = {}
    for sh in x.sheet_names:
        t = x.parse(sh)
        t["财务指标"] = t["财务指标"].astype(str).str.replace(r"\s", "", regex=True)
        for c in t.columns:
            if re.fullmatch(r"\d{4}年", str(c)):
                y = _year(c)
                for _, r in t.iterrows():
                    rows.setdefault(y, {})[r["财务指标"]] = r[c]
    info["kj"] = {"name": FILES["kj"], "sheets": x.sheet_names}
    need = sum(COLS.values(), [])
    kj = pd.DataFrame([{"证券名称": COMPANY, "年份": y, **{c: v.get(c, np.nan) for c in need}} for y, v in sorted(rows.items())])
    kj["康佳"] = True
    df = pd.concat([ind, kj], ignore_index=True)
    for c in need:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.sort_values(["证券名称", "年份"]).reset_index(drop=True)
    g = df.groupby("证券名称")
    prev_year = g["年份"].shift()
    ok = prev_year == df["年份"] - 1
    df["上年应收账款"] = g["应收账款"].shift().where(ok)
    df["上年营业收入"] = g["营业收入"].shift().where(ok)
    df["平均应收账款"] = (df["应收账款"] + df["上年应收账款"]) / 2
    return df, info


def bench(df: pd.DataFrame) -> list[dict]:
    """同行业 2024 年营业收入前 5（不含康佳医疗）"""
    t = df[(~df["康佳"]) & (df["年份"] == 2024)].sort_values("营业收入", ascending=False).head(5)
    return [{"name": r["证券名称"], "rev": round(float(r["营业收入"]) / 1e4, 2)} for _, r in t.iterrows()]


def data_log(info: dict, df: pd.DataFrame, used: list[str]) -> list[dict]:
    n = info["bs"]["companies"]
    return [
        {"step": "读取数据源", "detail": f"医药制造业合并资产负债表、利润表、现金流量表各 {info['bs']['rows']} 行（{n} 家上市公司 × 2020–2024 年），"
                                     f"康佳医疗财务报表 {len(info['kj']['sheets'])} 张", "effect": "4 个文件"},
        {"step": "统一年份", "detail": "「年份」由文本（如“2024年”）转为数值年份，三张行业报表按「证券名称 + 年份」合并", "effect": f"{len(df)} 行"},
        {"step": "宽表转长表", "detail": "康佳医疗报表是“财务指标 × 年份”的宽表，转为与行业数据相同的“公司 × 年份”结构", "effect": "1 家"},
        {"step": "选取字段", "detail": "本任务只用到：" + "、".join(used), "effect": f"{len(used)} 个字段"},
        {"step": "上年数据", "detail": "按公司排序后取上一年度的应收账款、营业收入，用于增长率与平均余额（只取相邻年份）", "effect": "程序生成"},
        {"step": "分母为 0", "detail": "个别公司短期借款与应付票据均为 0、或应收账款为 0，比率无法计算，记为空值，不参与行业均值", "effect": "如实保留"},
    ]


def compute_fields(df: pd.DataFrame, fields: list[Field], formulas: dict, order: list[str] | None = None) -> pd.DataFrame:
    """按（学生的）口径给每家公司每年算出指标列"""
    out = df.copy()
    for key in order or [f.key for f in fields]:
        f = next(x for x in fields if x.key == key)
        out[key] = ev(formulas[key], out, f)
        # 后面的公式可以引用前面算出的指标（如“营业收入增长率 − 应收账款增长率”）
        out[f.name] = out[key]
    return out


def series(df: pd.DataFrame, name: str, col: str, years=YEARS, scale: float = 1.0) -> dict:
    t = df[df["证券名称"] == name].set_index("年份")[col]
    return {str(y): r2(t.get(y, np.nan) / scale) for y in years}


def ind_mean(df: pd.DataFrame, col: str, years=YEARS, how: str = "mean") -> dict:
    t = df[(~df["康佳"]) & df["年份"].isin(years)]
    g = t.groupby("年份")[col]
    v = g.mean() if how == "mean" else g.median()
    return {str(y): r2(v.get(y, np.nan)) for y in years}


def ind_count(df: pd.DataFrame, col: str, years=YEARS) -> dict:
    t = df[(~df["康佳"]) & df["年份"].isin(years)]
    return {str(y): int(t[t["年份"] == y][col].notna().sum()) for y in years}


def make_data(task: str, used: list[str], kind: str) -> PackData:
    df, info = load_all()
    files = [{"name": info[k]["name"], "rows": info[k]["rows"], "cols": info[k]["cols"], "kind": f"医药制造业{n}（{info[k]['companies']} 家 × 5 年）"}
             for k, n in (("bs", "合并资产负债表"), ("is", "合并利润表"), ("cf", "合并现金流量表"))]
    files.append({"name": info["kj"]["name"], "rows": len(info["kj"]["sheets"]), "cols": 5, "kind": "康佳医疗 " + "、".join(
        s.replace("康佳医疗", "") for s in info["kj"]["sheets"])})
    return PackData(task=task, company=COMPANY, files=files, log=data_log(info, df, used))


def metrics(formulas: dict, agg: dict) -> PackMetrics:
    return PackMetrics(formulas=dict(formulas), agg=agg)
