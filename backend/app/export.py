"""Excel 计算底稿：计算字段写成 Excel 公式，教师可以在 Excel 里直接复核。"""
from __future__ import annotations

import io
import re
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .compute import STANDARD_FORMULAS, Metrics

HEAD = PatternFill("solid", fgColor="1A6DFF")
P, N = "0.00%", "#,##0.00"

DETAIL_COL = {"原材料名称": "A", "供应商": "B", "省/自治区": "C", "采购单价": "D", "市场价格": "E", "采购数量": "F",
              "合格数量": "G", "按时交付数量": "H", "采购金额": "I"}
YEAR_COL = {"原材料采购金额": "B", "营业收入总额": "C"}


def _xl(expr: str, cols: dict, row: int) -> str:
    return "=" + re.sub(r"\[([^\]]+)\]", lambda m: f"{cols[m.group(1)]}{row}", expr).replace("×", "*").replace("÷", "/")


def _header(ws, cols, widths):
    ws.append(cols)
    for i, c in enumerate(ws[1], start=0):
        c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), HEAD, Alignment(horizontal="center")
        ws.column_dimensions[c.column_letter].width = widths[i] if i < len(widths) else 14


def build(student: Metrics, checks: list[dict], version: str, clean_log: list[dict], sim: dict | None) -> bytes:
    wb = Workbook()
    f = student.formulas

    ws = wb.active
    ws.title = "1_采购明细(含计算字段)"
    _header(ws, list(DETAIL_COL) + ["价格偏离度", "质量合格率", "及时交付率"], [16, 28, 10, 10, 10, 11, 11, 13, 15, 12, 12, 12])
    for i, (_, r) in enumerate(student.items.iterrows(), start=2):
        ws.append([r[c] for c in DETAIL_COL] + [_xl(f["dev"], DETAIL_COL, i), _xl(f["pass"], DETAIL_COL, i), _xl(f["ontime"], DETAIL_COL, i)])
        for col in "DE":
            ws[f"{col}{i}"].number_format = "0.00"
        ws[f"I{i}"].number_format = N
        for col in "JKL":
            ws[f"{col}{i}"].number_format = P
    last = len(student.items) + 1
    ws.append(["合计 / 均值"] + [""] * 7 + [f"=SUM(I2:I{last})", f"=AVERAGE(J2:J{last})", f"=MIN(K2:K{last})", f"=AVERAGE(L2:L{last})"])
    ws[f"I{last + 1}"].number_format = N
    for col in "JKL":
        ws[f"{col}{last + 1}"].number_format = P
        ws[f"{col}{last + 1}"].font = Font(bold=True)

    ws2 = wb.create_sheet("2_三年采购与营收")
    _header(ws2, ["年份", "原材料采购金额(万元)", "营业收入总额(万元)", "比重(标准口径)", "比重(学生口径)", "核对结果"], [10, 20, 20, 18, 18, 22])
    same = f["ratio"] == STANDARD_FORMULAS["ratio"]
    for i, (_, r) in enumerate(student.years.iterrows(), start=2):
        ws2.append([int(r["年份"]), r["原材料采购金额"], r["营业收入总额"], _xl(STANDARD_FORMULAS["ratio"], YEAR_COL, i),
                    _xl(f["ratio"], YEAR_COL, i), f'=IF(ABS(E{i}-D{i})<=0.0001,"一致","不一致")'])
        ws2[f"B{i}"].number_format = ws2[f"C{i}"].number_format = N
        ws2[f"D{i}"].number_format = ws2[f"E{i}"].number_format = P
    ws2.append([])
    ws2.append(["学生口径", f["ratio"], "", "", "", "与标准一致" if same else "与标准不同"])

    ws3 = wb.create_sheet("3_平台核对结果")
    _header(ws3, ["核对指标", "学生大屏值", "程序标准值", "偏差", "结果(±0.01)"], [30, 18, 18, 14, 14])
    for i, c in enumerate(checks, start=2):
        pct = c["unit"] == "%"
        ws3.append([c["name"], c["value"] / 100 if pct else c["value"], c["standard"] / 100 if pct else c["standard"],
                    f"=B{i}-C{i}", f'=IF(ABS(D{i})<={0.0001 if pct else 0.01},"一致","不一致")'])
        for col in "BCD":
            ws3[f"{col}{i}"].number_format = P if pct else N

    ws4 = wb.create_sheet("4_清洗明细与说明")
    _header(ws4, ["步骤", "处理内容", "影响"], [14, 70, 14])
    for x in clean_log:
        ws4.append([x["step"], x["detail"], x["effect"]])
    ws4.append([])
    for line in [f"大屏版本：{version}", f"导出时间：{datetime.now():%Y-%m-%d %H:%M}",
                 "1. 计算层与 AI 层分离：本底稿全部数值由平台程序计算，单元格内保留公式，可直接复核。",
                 "2. AI 不心算：大屏上的数字均来自本底稿，AI 只负责选择图表和撰写说明。",
                 "3. AI 只给思路：答题板结论由学生依据本底稿和大屏独立填写。"]:
        ws4.append([line])

    if sim:
        ws5 = wb.create_sheet("5_仿真推演")
        _header(ws5, ["推演指标", "基准", "推演结果", "变动"], [28, 18, 18, 14])
        p = sim["scen"]["params"]
        for i, r in enumerate(sim["rows"], start=2):
            pct = r["unit"] == "%"
            ws5.append([r["name"], r["base"] / 100 if pct else r["base"], r["scen"] / 100 if pct else r["scen"], f"=C{i}-B{i}"])
            for col in "BCD":
                ws5[f"{col}{i}"].number_format = P if pct else ("0" if r["unit"] == "支" else N)
        ws5.append([])
        ws5.append(["推演参数", f"单价变动 {p['price']}%；营收变动 {p['rev']}%；第一大省份断供 {p['cut']}%；转单溢价 {p['prem']}%；"
                             f"最低合格率 {p['qual']}%"])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
