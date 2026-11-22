"""数据清洗：识别 3 张表 → 字段对齐 → 去重 → 类型转换 → 补全空值，并记录每一步做了什么。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

DETAIL_COLS = ["原材料名称", "供应商", "省/自治区", "采购单价", "市场价格", "采购数量", "合格数量", "按时交付数量", "采购金额"]
NUM_COLS = ["采购单价", "市场价格", "采购数量", "合格数量", "按时交付数量", "采购金额"]

# 学生上传的表头可能不完全一致，这里做常见别名对齐
ALIASES = {
    "材料名称": "原材料名称", "原材料": "原材料名称", "名称": "原材料名称",
    "供应商名称": "供应商",
    "省份": "省/自治区", "省": "省/自治区", "省/市": "省/自治区", "地区": "省/自治区",
    "单价": "采购单价", "采购价格": "采购单价",
    "市场价": "市场价格", "市场单价": "市场价格",
    "数量": "采购数量",
    "合格量": "合格数量",
    "及时交付数量": "按时交付数量", "按时交付量": "按时交付数量",
    "金额": "采购金额",
    "采购金额(万元)": "原材料采购金额", "原材料采购金额(万元)": "原材料采购金额",
    "营业收入": "营业收入总额", "营业收入(万元)": "营业收入总额", "营业收入总额(万元)": "营业收入总额",
}


@dataclass
class CleanResult:
    detail: pd.DataFrame
    buy: pd.DataFrame          # 年份, 原材料采购金额
    rev: pd.DataFrame          # 年份, 营业收入总额
    log: list[dict] = field(default_factory=list)
    files: list[dict] = field(default_factory=list)
    company: str = "企业"


def guess_company(names: list[str]) -> str:
    """从文件名猜公司名：取第一个数字或“采购/营业”之前的部分，如“康佳医疗2024年…” → 康佳医疗。"""
    for n in names:
        stem = re.sub(r"\.(xlsx|xls|csv)$", "", n, flags=re.I)
        m = re.match(r"^\s*([^\d_\-（(]+?)(?=\d|_|-|（|\(|采购|营业|原材料|明细|数据|年度|营收|$)", stem)
        name = m.group(1).strip() if m else ""
        bad = {"采购", "营业", "原材料", "明细", "数据", "年度", "营收", "data", "sheet", "book", "新建"}
        if 2 <= len(name) <= 20 and not any(name.lower().startswith(w) for w in bad):
            return name
    return "企业"


class CleanError(ValueError):
    pass


def _norm_cols(df: pd.DataFrame) -> pd.DataFrame:
    cols = []
    for c in df.columns:
        c2 = str(c).strip().replace("（", "(").replace("）", ")").replace(" ", "")
        cols.append(ALIASES.get(c2, c2))
    df = df.copy()
    df.columns = cols
    return df


def _to_number(v):
    if pd.isna(v):
        return v
    if isinstance(v, (int, float)):
        return v
    s = re.sub(r"[,，\s]|万元|元|%", "", str(v))
    try:
        return float(s)
    except ValueError:
        return None


def _identify(frames: list[tuple[str, pd.DataFrame]], renames: list[str] | None = None):
    detail = buy = rev = None
    files = []
    for name, df in frames:
        before = [str(c).strip() for c in df.columns]
        df = _norm_cols(df)
        if renames is not None:
            renames += [f"「{a}」→「{b}」" for a, b in zip(before, df.columns) if a.replace(" ", "") != b]
        cols = set(df.columns)
        if {"原材料名称", "供应商"} <= cols:
            detail, kind = df, "采购明细表"
        elif "原材料采购金额" in cols:
            buy, kind = df, "年度采购金额表"
        elif "营业收入总额" in cols:
            rev, kind = df, "年度营业收入表"
        else:
            kind = "未识别"
        files.append({"name": name, "kind": kind, "rows": int(len(df)), "cols": int(len(df.columns))})
    missing = [k for k, v in (("采购明细表", detail), ("年度采购金额表", buy), ("年度营业收入表", rev)) if v is None]
    if missing:
        raise CleanError("缺少数据表：" + "、".join(missing) + "。请检查表头是否包含对应字段。")
    return detail, buy, rev, files


def clean(frames: list[tuple[str, pd.DataFrame]], company: str | None = None) -> CleanResult:
    renames: list[str] = []
    detail, buy, rev, files = _identify(frames, renames)
    log: list[dict] = []
    if renames:
        log.append({"step": "字段对齐", "detail": "表头统一为平台口径：" + "、".join(dict.fromkeys(renames)), "effect": f"{len(set(renames))} 个"})

    lack = [c for c in DETAIL_COLS if c not in detail.columns]
    if lack:
        raise CleanError("采购明细表缺少字段：" + "、".join(lack))
    extra = [str(c) for c in detail.columns if c not in DETAIL_COLS]
    if extra:
        log.append({"step": "删除无关字段", "detail": "采购明细中「" + "」「".join(extra) + "」不参与本任务计算，已移除", "effect": f"{len(extra)} 列"})
    detail = detail[DETAIL_COLS].copy()
    detail.insert(0, "_row", range(2, len(detail) + 2))  # Excel 行号（第 1 行是表头）

    # 1. 去重（除行号外完全相同）
    body = detail.drop(columns="_row")
    dup_mask = body.duplicated(keep="first")
    n0 = len(detail)
    keys = body.astype(str).agg("|".join, axis=1)
    for k, idx in enumerate(detail.index[dup_mask]):
        first = detail.loc[keys[keys == keys[idx]].index[0], "_row"]
        log.append({"step": "删除重复行",
                    "detail": f"采购明细第 {detail.at[idx, '_row']} 行与第 {first} 行完全重复（{body.at[idx, '原材料名称']}）",
                    "effect": f"{n0 - k} → {n0 - k - 1} 行"})
    detail = detail[~dup_mask].copy()

    # 2. 类型转换：文本型数字
    for c in NUM_COLS:
        texts = detail[c].map(lambda v: isinstance(v, str))
        if texts.any():
            log.append({"step": "类型转换", "detail": f"「{c}」{int(texts.sum())} 处带单位的文本转为数值",
                        "effect": f"{int(texts.sum())} 处"})
        detail[c] = detail[c].map(_to_number).astype(float)

    # 3. 补全空值：省份按同一供应商的其他记录补全
    for idx in detail.index[detail["省/自治区"].isna()]:
        sup = detail.at[idx, "供应商"]
        known = detail.loc[(detail["供应商"] == sup) & detail["省/自治区"].notna(), "省/自治区"]
        if len(known):
            detail.at[idx, "省/自治区"] = known.iloc[0]
            log.append({"step": "补全空值", "detail": f"{detail.at[idx, '原材料名称']} ·「省/自治区」为空，按同一供应商的登记地补为“{known.iloc[0]}”",
                        "effect": "1 处"})
        else:
            log.append({"step": "空值待处理", "detail": f"{detail.at[idx, '原材料名称']} ·「省/自治区」为空且无法推断，请人工补充",
                        "effect": "1 处"})
    bad = detail[NUM_COLS].isna().any(axis=1)
    if bad.any():
        names = "、".join(detail.loc[bad, "原材料名称"].astype(str))
        raise CleanError(f"以下原材料存在无法识别的数值，请检查：{names}")

    # 4. 年度表
    buy = buy[["年份", "原材料采购金额"]].copy()
    rev = rev[["年份", "营业收入总额"]].copy()
    for df, c, nm in ((buy, "原材料采购金额", "年度采购金额表"), (rev, "营业收入总额", "年度营业收入表")):
        if df["年份"].map(lambda v: isinstance(v, str)).any():
            log.append({"step": "类型转换", "detail": f"{nm}「年份」由文本（如“{df['年份'].iloc[0]}”）转为数值年份", "effect": f"{len(df)} 处"})
        df["年份"] = df["年份"].map(lambda v: int(re.sub(r"\D", "", str(v))))
        df[c] = df[c].map(_to_number).astype(float)
    if list(buy["年份"]) != sorted(buy["年份"]):
        log.append({"step": "排序", "detail": "年度表按年份从早到晚重新排序，便于画趋势折线", "effect": "2 张表"})
    buy = buy.sort_values("年份").reset_index(drop=True)
    rev = rev.sort_values("年份").reset_index(drop=True)

    log.append({"step": "字段识别", "detail": "识别 9 个明细字段，「省/自治区」设为地理维度，「年份」设为时间维度", "effect": "9 个"})
    detail = detail.drop(columns="_row").reset_index(drop=True)
    return CleanResult(detail=detail, buy=buy, rev=rev, log=log, files=files, company=company or guess_company([f["name"] for f in files]))


def load_sample(folder: Path) -> CleanResult:
    frames = [(p.name, pd.read_excel(p)) for p in sorted(folder.glob("*.xlsx"))]
    return clean(frames)


def read_excel_any(raw: bytes, **kw):
    """按文件内容（而不是扩展名）读表：真 .xlsx、老 .xls、改了扩展名的文件、财务软件导出的“假 xls”（其实是文本表格）都能读。"""
    import io
    if raw[:2] == b"PK":                       # .xlsx（zip 包）
        return pd.read_excel(io.BytesIO(raw), engine="openpyxl", **kw)
    if raw[:4] == bytes.fromhex("d0cf11e0"):   # 老版 .xls（OLE 复合文档）
        return pd.read_excel(io.BytesIO(raw), engine="xlrd", **kw)
    for enc in ("utf-8-sig", "gbk"):          # 文本导出：制表符或逗号分隔
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        sep = "\t" if text.count("\t") > text.count(",") else ","
        df = pd.read_csv(io.StringIO(text), sep=sep, header=kw.get("header", "infer"))
        return {"Sheet1": df} if kw.get("sheet_name", 0) is None else df
    raise CleanError("文件不是有效的 Excel 表格，请用 Excel 打开后另存为 .xlsx 再上传")


def read_frames(files: list[tuple[str, bytes]]) -> list[tuple[str, pd.DataFrame]]:
    import io
    out = []
    for name, raw in files:
        low = name.lower()
        if low.endswith((".xlsx", ".xls")):
            out.append((name, read_excel_any(raw)))
        elif low.endswith(".csv"):
            try:
                out.append((name, pd.read_csv(io.BytesIO(raw), encoding="utf-8-sig")))
            except UnicodeDecodeError:
                out.append((name, pd.read_csv(io.BytesIO(raw), encoding="gbk")))
        else:
            raise CleanError(f"不支持的文件类型：{name}（请上传 .xlsx / .xls / .csv）")
    return out
