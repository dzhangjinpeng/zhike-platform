"""4.2–4.4 计算底稿：大屏每张图背后的数据 + 口径 + 核对结果，导出为 Excel，便于学生复核。"""
from __future__ import annotations

import io
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .base import pretty
from .spec import CHART_NAMES


def build(t, v, log: list) -> bytes:
    wb = Workbook()
    head = PatternFill("solid", fgColor="1A6DFF")

    def sheet(ws, rows, widths):
        for r in rows:
            ws.append(r)
        for c in ws[1]:
            c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), head, Alignment(horizontal="center")
        for i, w in enumerate(widths):
            ws.column_dimensions[chr(65 + i)].width = w

    ws = wb.active
    ws.title = "1_口径与核对"
    rows = [["项目", "学生口径 / 学生值", "标准口径 / 标准值", "结果"]]
    for f in t.fields:
        e = v.formulas[f.key]
        rows.append([f.name, pretty(e), pretty(f.standard), "一致" if e == f.standard else "不同"])
    rows.append(["", "", "", ""])
    for c in v.checks:
        rows.append([c["name"], c["value"], c["standard"], "一致" if c["ok"] else "不一致"])
    sheet(ws, rows, [44, 40, 40, 10])

    ws = wb.create_sheet("2_大屏数据")
    ws.append(["图表", "图表类型", "类别", "系列", "数值", "单位"])
    titles = {r.key: r.title for r in t.reqs}
    for p in t.panels(v.metrics):
        for s in p["series"]:
            for c, val in zip(p["cats"], s["data"]):
                ws.append([titles[p["key"]], CHART_NAMES.get(v.charts.get(p["key"]), ""), c, s["name"], val,
                           p.get("unit2") if s.get("right") else p["unit"]])
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), head
    for col, w in zip("ABCDEF", [44, 12, 22, 28, 16, 8]):
        ws.column_dimensions[col].width = w

    ws = wb.create_sheet("3_数据处理明细")
    sheet(ws, [["步骤", "处理内容", "影响"]] + [[x["step"], x["detail"], x["effect"]] for x in log], [14, 90, 14])

    ws = wb.create_sheet("4_说明")
    for r in [[f"{t.company}{t.name} · 计算底稿"], [""], ["大屏版本", f"v{v.no}"], ["导出时间", datetime.now().strftime("%Y-%m-%d %H:%M")],
              ["说明", "全部数值由平台程序按学生写明的口径计算，AI 不参与计算；未写明的口径按标准口径计算。"]]:
        ws.append(r)
    ws.column_dimensions["A"].width = 14
    ws.column_dimensions["B"].width = 80
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
