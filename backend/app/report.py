"""本节课总结：按课程「4.1 采购分析任务评价表」的 8 项分值，把学生的操作记录折算成综合成绩，可导出 Excel。

每一项都由两类证据组成：大屏口径核对（平台程序比对）和答题板对应空（程序判对错），不经过 AI；
规则原文同时显示在页面和导出表里，老师可以复核。
"""
from __future__ import annotations

import io
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from . import config, evaluation, promptcheck, store, teacher

# (简称, 评价表任务清单原文, 分值, 计算方法)
RULES = [
    ("数据源", "选择数据源与数据连接", 10, "调用或上传 3 张数据表并完成清洗 10"),
    ("采购金额", "原材料采购金额分析", 10, "大屏核对采购金额口径 2、营收占比口径 2（自己写明并一次写对得满分，订正后或始终未写明得八成）；答题板首末年采购金额、营收占比 3 空各 2"),
    ("偏离度", "重要原材料采购价格与市场价格偏离度分析", 15, "大屏核对价格偏离度口径 5；答题板“偏离度最高的原材料” 10"),
    ("供应商", "采购供应商分析", 10, "答题板第 1 大供应商 5、采购最集中省份 5"),
    ("合格率", "质量合格率分析", 15, "大屏核对合格率口径 5；答题板最低合格率原材料 5、合格率数值 5"),
    ("交付率", "原材料及时交付率分析", 15, "大屏核对及时交付率口径 5；答题板平均及时交付率 10"),
    ("大屏", "采购主题分析可视化综合大屏呈现", 15, "提示词规范 5（任务与数据来源、指标口径、图表要求、数据约束、输出与核对要求 5 个要素各 1，取各版大屏中最高的一次）；最终版大屏核对全部通过 5；答题板趋势图表选型 5"),
    ("主题分析", "康佳医疗采购主题分析", 10, "整体分析结论覆盖规模、价格、质量、交付、集中度、建议 6 个维度各 1（有数据支撑才得满分）；答题板第 5 题管理建议 4；与 AI 回复高度相似扣 5"),
]
CHECK_NOTE = "口径核对分：首个大屏即一致得满分，写错后自行订正得 80%，最终仍不一致不得分"
DEDUCT = "学术诚信：每触发一次数据诚信拦截（要求删改、美化数据）从总分扣 5，最低 0 分"
# 答题板各空（表头简称），顺序与学生端一致
BOARD_COLS = [("y22", "首年采购额"), ("y24", "末年采购额"), ("r24", "营收占比%"), ("sel", "趋势图"), ("minMat", "最低合格率原材料"),
              ("minPass", "最低合格率%"), ("onAvg", "平均交付率%"), ("topSup", "第1大供应商"), ("topProv", "最集中省份"),
              ("devMat", "偏离度最高原材料"), ("adv", "管理建议")]
LEVELS = [(90, "优秀"), (75, "良好"), (60, "合格"), (0, "待提升")]


def _pack():
    from . import course, pack
    return pack.get(course.task())


def rules() -> list:
    t = _pack()
    return t.rules if t else RULES


def board_cols() -> list:
    t = _pack()
    if not t:
        return BOARD_COLS
    return [(b.key, b.label.replace("2024 年", "").replace("康佳医疗", "")[:10]) for b in t.blanks] + [("adv", "管理建议")]


def _level(total: float | None) -> str:
    if total is None:
        return "缺勤"
    return next(name for floor, name in LEVELS if total >= floor)


def _comment(x: dict, errs: list[str]) -> str:
    """一句话评语：只陈述平台记录到的事实。"""
    if not x.get("sid"):
        return "本节课未登录实训平台"
    parts = []
    if x.get("unstated") and x["passed"]:
        parts.append(("营收占比" if not _pack() else "部分指标") + "口径始终未写明（平台按标准口径计算）")
    elif x["passed"] and x["first_ok"]:
        parts.append("口径一次写对")
    elif x["fixed"]:
        parts.append(f"{'、'.join(errs) or '口径错误'}，经核对后自行订正")
    elif x["versions"]:
        parts.append(f"{'、'.join(errs) or '口径错误'}，尚未订正")
    else:
        parts.append(f"停在「{x['step_name']}」，未生成大屏")
    if x.get("prompt") is not None and x["versions"]:
        parts.append(f"提示词规范 {x['prompt']}/5")
    if x["board"] is not None:
        parts.append(f"答题板 {x['board']}/{len(board_cols())}")
    elif x["versions"]:
        parts.append(f"停在「{x['step_name']}」，未完成答题板")
    if x["post"] is None and x["versions"]:
        parts.append("未做课后测")
    if x["integ"]:
        parts.append(f"触发诚信拦截 {x['integ']} 次")
    if x["copy"]:
        parts.append(f"建议与 AI 相似度 {x['copy']}%")
    if x["pre"] is not None and x["post"] is not None:
        parts.append(f"测验 {x['pre']}→{x['post']} 分")
    return "；".join(parts)


def _row_credit(s: store.Session, match) -> float:
    """某类口径核对行：首版一致 1，后来订正一致 0.8，最终仍不一致 0。"""
    if not s.versions:
        return 0.0
    def ok(v):
        rows = [c for c in v.checks if match(c["name"])]
        return bool(rows) and all(c["ok"] for c in rows)
    return 1.0 if ok(s.versions[0]) else 0.8 if ok(s.versions[-1]) else 0.0


def _ratio_credit(s: store.Session) -> float:
    """营收占比口径：只看学生自己写明口径的版本。首次写明即一致 1；后来订正一致 0.8；
    始终没写明（全靠平台按标准口径算）而最终一致 0.8；最终仍不一致 0。"""
    if not s.versions:
        return 0.0
    ok = lambda v: all(c["ok"] for c in v.checks if "比重" in c["name"])
    own = [v for v in s.versions if v.own is None or "ratio" in v.own]
    if not own:
        return 0.8 if ok(s.versions[-1]) else 0.0
    return 1.0 if ok(own[0]) else 0.8 if ok(s.versions[-1]) else 0.0


def ratio_unstated(s: store.Session) -> bool:
    t = _pack()
    if t:
        return bool(s.versions) and any(all(v.own is not None and f.key not in v.own for v in s.versions) for f in t.fields)
    return bool(s.versions) and all(v.own is not None and "ratio" not in v.own for v in s.versions)


def _prompt_pts(s: store.Session) -> int:
    """提示词规范分：各版大屏提示词 5 要素检查的最高分；旧存档没有记录、但生成过大屏的按满分。"""
    b = promptcheck.best(s.versions)
    return 5 if b is None else b


def _score(s: store.Session, x: dict) -> dict:
    t = _pack()
    if t:
        pts = t.score(s, x)
        deduct = 5 * x["integ"]
        return {"pts": pts, "deduct": deduct, "total": round(max(0, sum(pts) - deduct), 1)}
    b = (s.board or {}).get("ok", {})
    hit = lambda k, pts: pts if b.get(k) else 0
    amt = 2 * _row_credit(s, lambda n: "采购金额" in n and "比重" not in n) + 2 * _ratio_credit(s)
    pts = [
        10 if s.clean else 0,
        round(amt + hit("y22", 2) + hit("y24", 2) + hit("r24", 2), 1),
        round(5 * _row_credit(s, lambda n: "偏离度" in n) + hit("devMat", 10), 1),
        hit("topSup", 5) + hit("topProv", 5),
        round(5 * _row_credit(s, lambda n: "合格率" in n) + hit("minMat", 5) + hit("minPass", 5), 1),
        round(5 * _row_credit(s, lambda n: "交付率" in n) + hit("onAvg", 10), 1),
        _prompt_pts(s) + (5 if s.versions and s.versions[-1].ok else 0) + hit("sel", 5),
        max(0, (s.overall or {}).get("score", 0) + hit("adv", 4) - (5 if x["copy"] or (s.overall or {}).get("sim", 0) >= config.COPY_THRESHOLD else 0)),
    ]
    deduct = 5 * x["integ"]
    return {"pts": pts, "deduct": deduct, "total": round(max(0, sum(pts) - deduct), 1)}


def class_report() -> dict:
    ov = teacher.overview()
    sess = {s.id: s for s in store.all_sessions()}
    errs_of = {sid: sorted(teacher._err_labels(s)) for sid, s in sess.items()}
    rows = []
    for x in ov["students"]:
        r = {"name": x["name"], "no": x.get("no") or "", "pc": x.get("pc") or "", "sid": x.get("sid"),
             "bot": bool(x.get("bot")), "step_name": x["step_name"]}
        if x.get("sid"):
            r.update(_score(sess[x["sid"]], x))
            ss = sess[x["sid"]]
            r["answers"] = {k: str((ss.answers or {}).get(k, "")) for k, _ in board_cols()} if ss.answers else None
            r["ok"] = dict((ss.board or {}).get("ok", {})) or None
            oa = ss.overall or {}
            r["overall"] = {"text": oa["text"], "score": oa["score"], "sim": round(oa.get("sim", 0) * 100),
                            "missed": [c["name"] for c in oa["cov"] if not c["hit"]],
                            "nodata": [c["name"] for c in oa["cov"] if c["hit"] and not c["data"] and c["key"] != "advice"],
                            "comment": oa["ai"].get("comment", "")} if oa else None
            r.update({"board": x["board"], "pre": x["pre"], "post": x["post"], "integ": x["integ"],
                      "copy": x["copy"], "submitted": x["submitted"], "risk": x.get("risk", "ok")})
        else:
            r.update({"total": None, "submitted": False})
        r["level"] = _level(r["total"])
        if x.get("sid"):
            x = {**x, "unstated": ratio_unstated(sess[x["sid"]]), "prompt": promptcheck.best(sess[x["sid"]].versions)}
        r["comment"] = _comment(x, errs_of.get(x.get("sid"), []))
        r["eval"] = evaluation.view(sess[x["sid"]], r) if x.get("sid") else None
        rows.append(r)
    rows.sort(key=lambda r: (r["total"] is None, -(r["total"] or 0)))
    scored = [r["total"] for r in rows if r["total"] is not None]
    dist = {name: sum(1 for r in rows if r["level"] == name) for _, name in LEVELS}
    dist["缺勤"] = sum(1 for r in rows if r["level"] == "缺勤")
    q = ov["quiz"]
    return {
        "class": ov["class"], "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "roster": ov["roster"], "joined": ov["joined"], "bots": ov["bots"],
        "submitted": ov["stats"]["submitted"], "passed": ov["stats"]["passed"],
        "pass_first": ov["stats"]["pass_first"], "pass_fixed": ov["stats"]["pass_fixed"],
        "integrity": ov["stats"]["integrity"], "alerts_red": ov["stats"]["alerts_red"],
        "avg": round(sum(scored) / len(scored), 1) if scored else None,
        "max": max(scored) if scored else None, "min": min(scored) if scored else None,
        "dist": dist, "errors": ov["errors"][:3],
        "pre_avg": q["pre"]["avg"], "post_avg": q["post"]["avg"],
        "board_cols": [{"key": k, "name": n} for k, n in board_cols()],
        "rules": [{"short": a, "name": n, "pts": p, "how": h} for a, n, p, h in rules()],
        "check_note": CHECK_NOTE, "deduct_note": DEDUCT,
        "eval_weights": [{"key": k, "name": evaluation.NAMES[k], "weight": w} for k, w in evaluation.WEIGHTS.items()],
        "rows": rows,
    }


def _who(x: dict) -> str:
    """导出表只写机位号，不写姓名"""
    return x.get("pc") or x["name"]


def report_xlsx() -> bytes:
    r = class_report()
    wb = Workbook()
    ws = wb.active
    ws.title = "全班成绩"
    head = ["排名", "机位号", "学号", "综合成绩", "等级"] + [f"{x['short']}({x['pts']})" for x in r["rules"]] +            ["诚信扣分", "完成阶段", "课前测", "课后测", "是否提交", "评语"]
    ws.append(head)
    for i, x in enumerate(r["rows"], 1):
        ws.append([i if x["total"] is not None else "", _who(x), x["no"],
                   x["total"], x["level"], *(x.get("pts") or [None] * len(r["rules"])),
                   -x["deduct"] if x.get("deduct") else (0 if x.get("pts") else None), x["step_name"], x.get("pre"), x.get("post"), "是" if x["submitted"] else "否", x["comment"]])
    fill = PatternFill("solid", fgColor="1A6DFF")
    for c in ws[1]:
        c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), fill, Alignment(horizontal="center")
    from openpyxl.utils import get_column_letter
    widths = [6, 12, 12, 10, 8] + [10] * len(r["rules"]) + [9, 14, 8, 8, 9, 60]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"

    s2 = wb.create_sheet("班级概况")
    for row in [["班级", r["class"]], ["导出时间", r["date"]], ["机位数", r["roster"]], ["到课人数", r["joined"]],
                ["已提交", r["submitted"]], ["核对通过", r["passed"]],
                ["一次写对", r["pass_first"]], ["订正后通过", r["pass_fixed"]], ["诚信拦截次数", r["integrity"]],
                ["综合成绩平均分", r["avg"]], ["最高分", r["max"]], ["最低分", r["min"]],
                ["课前测平均分", r["pre_avg"]], ["课后测平均分", r["post_avg"]], [],
                ["等级分布", ""]] + [[k, v] for k, v in r["dist"].items()] + [[], ["最常见错误", "人数"]] + \
            [[e["name"], e["count"]] for e in r["errors"]]:
        s2.append(row)
    s2.column_dimensions["A"].width, s2.column_dimensions["B"].width = 18, 24

    s4 = wb.create_sheet("答题板明细")
    BC = board_cols()
    s4.append(["机位号", "学号"] + [n for _, n in BC] + ["答对空数"])
    red = Font(color="DC2626")
    for x in r["rows"]:
        if not x.get("answers"):
            continue
        s4.append([_who(x), x["no"]] + [x["answers"][k] for k, _ in BC] + [x["board"]])
        for j, (k, _) in enumerate(BC):
            if x["ok"] and not x["ok"].get(k, True):
                s4.cell(row=s4.max_row, column=3 + j).font = red
    for c in s4[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), fill
    for i, w in enumerate([12, 12] + [12] * (len(BC) - 1) + [60, 9], 1):
        s4.column_dimensions[get_column_letter(i)].width = w
    s4.append([])
    s4.append(["说明：红色为程序判错的空；只列出提交过答题板的学生。"])

    s5 = wb.create_sheet("整体分析结论")
    s5.append(["机位号", "学号", "学生初稿（提交后锁定）", "维度得分/6", "未写到的维度", "写到但无数据", "与 AI 相似度%", "AI 点评"])
    for x in r["rows"]:
        ov = x.get("overall")
        if ov:
            s5.append([_who(x), x["no"], ov["text"], ov["score"], "、".join(ov["missed"]),
                       "、".join(ov["nodata"]), ov["sim"], ov["comment"]])
            s5.cell(row=s5.max_row, column=3).alignment = Alignment(wrap_text=True, vertical="top")
    for c in s5[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), fill
    for i, w in enumerate([12, 12, 70, 10, 22, 18, 12, 50], 1):
        s5.column_dimensions[get_column_letter(i)].width = w

    s6 = wb.create_sheet("四维评价")
    keys = list(evaluation.WEIGHTS)
    s6.append(["机位号", "学号", "四维总评"] + [f"{evaluation.NAMES[k]}（{evaluation.WEIGHTS[k]}%）" for k in keys]
              + ["教师评语", "企业导师评语", "同学评语"])
    for x in r["rows"]:
        e = x.get("eval")
        if not e:
            continue
        d = {y["key"]: y for y in e["dims"]}
        s6.append([_who(x), x["no"], e["total"]]
                  + [d[k]["score"] if k in d and d[k]["done"] else ("未启用" if k not in d else "待评") for k in keys]
                  + [(d.get("teacher") or {}).get("comment", ""), (d.get("mentor") or {}).get("comment", ""),
                     "；".join((d.get("peer") or {}).get("comments", []))])
    for c in s6[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), fill
    for i, w in enumerate([12, 12, 10, 14, 14, 14, 16, 40, 40, 60], 1):
        s6.column_dimensions[get_column_letter(i)].width = w
    s6.append([])
    s6.append(["说明：AI 评价 = 平台按评价表 8 项折算的综合成绩；学生互评 = 同学用图表质量量表 5 维打星的平均 ÷ 5 × 100；"
               "未评的维度不参与加权，按已有维度权重重新折算；没有填写企业导师时不启用企业导师评价。"])

    s3 = wb.create_sheet("计分规则")
    t = _pack()
    s3.append([f"任务清单（{t.no + ' ' + t.name if t else '4.1 采购分析'}任务评价表）", "分值", "平台计算方法"])
    for x in r["rules"]:
        s3.append([x["name"], x["pts"], x["how"]])
    s3.append(["合计", 100, ""])
    s3.append([])
    s3.append(["口径核对", "", r["check_note"]])
    s3.append(["扣分项", "", r["deduct_note"]])
    s3.append(["说明", "", "全部由平台程序依据学生操作记录计算，不经过 AI；等级：90 优秀 / 75 良好 / 60 合格 / 以下待提升；课前测、课后测单独列出，供参考，不计入综合成绩"])
    s3.column_dimensions["A"].width, s3.column_dimensions["C"].width = 40, 80
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
