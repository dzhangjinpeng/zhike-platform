"""教师端：从各学生会话的事件流汇总出课堂实况。全部是程序统计，不经过 AI。"""
from __future__ import annotations

import time
from datetime import datetime

from . import chartqa, course, pack, roster, config, quiz, store, warning

STEP_NAMES = ["未上线", "① 上传数据", "② AI 生成", "③ 平台核对", "④ 仿真推演", "⑤ 答题板", "已提交"]
# 4.2–4.4 没有仿真推演：核对通过后填答题板，答题板全对后写整体结论
PACK_STEP_NAMES = ["未上线", "① 调用数据", "② AI 生成", "③ 平台核对", "④ 答题板", "⑤ 整体结论", "已提交"]


def names() -> list[str]:
    return STEP_NAMES if course.task() == "4.1" else PACK_STEP_NAMES
ERR_LABELS = [("比重", "营收占比口径错误"), ("偏离", "偏离度口径错误"), ("合格率", "合格率口径错误"),
              ("交付", "交付率口径错误"), ("采购金额", "采购金额汇总错误")]


def _hm(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S")


def _has(s: store.Session, kind: str) -> bool:
    return any(e["kind"] == kind for e in s.events)


def step(s: store.Session) -> int:
    if s.submitted:
        return 6
    if s.board:
        return 5
    if not s.clean:
        return 1
    if not s.versions:
        return 2
    if getattr(s, "task", "4.1") != "4.1":
        return 3 if not s.versions[-1].ok else 4
    if not s.versions[-1].ok or not _has(s, "sim"):
        return 3
    return 4


def _err_labels(s: store.Session) -> set[str]:
    return set().union(*(_err_labels_of(v) for v in s.versions)) if s.versions else set()


def summary(s: store.Session, now: float | None = None) -> dict:
    now = now or time.time()
    vs = s.versions
    mis = any(not v.ok for v in vs)
    passed = bool(vs) and vs[-1].ok
    last = s.events[-1] if s.events else None
    return {
        "sid": s.id, "name": s.name, "no": s.no, "pc": s.pc, "bot": s.bot,
        "step": step(s), "step_name": names()[step(s)],
        "versions": len(vs), "mis": mis, "passed": passed, "fixed": mis and passed,
        "first_ok": bool(vs) and vs[0].ok,
        "integ": len(s.integrity),
        "board": sum(s.board["ok"].values()) if s.board else None, "board_all": bool(s.board and s.board["all"]),
        "copy": round(s.copy_sim * 100) if s.copy_sim * 100 >= warning.CONFIG["I2"]["yellow"] else 0,
        "submitted": s.submitted,
        "overall": (s.overall or {}).get("score"),
        "online": s.bot or now - s.last_seen <= config.ONLINE_SECONDS,
        "last_action": last["text"] if last else "", "last_time": _hm(last["ts"]) if last else "",
        "last_vid": vs[-1].id if vs else None,
        "pre": s.quiz["pre"]["score"] if s.quiz.get("pre") else None,
        "post": s.quiz["post"]["score"] if s.quiz.get("post") else None,
        "ai_n": sum(1 for m in s.msgs if m.get("k") == "ai"),
        "seen": sorted({e.get("rid") for e in s.events if e["kind"] == "res" and e.get("rid")}),
    }


def evaluate(ss: list[store.Session], now: float) -> dict:
    return warning.evaluate(ss, step, names(), _err_labels_of, now)


def _err_labels_of(v: store.Version) -> set[str]:
    t = pack.get(course.task())
    if t:   # 4.2–4.4：按指标名归类（核对行带 field）
        return {(t.field(c["field"]).name if c.get("field") else c["name"]) + "口径错误" for c in v.checks if not c["ok"]}
    return {next((lab for key, lab in ERR_LABELS if key in c["name"]), c["name"]) for c in v.checks if not c["ok"]}


def _series(sessions: list[store.Session], now: float, pick) -> list[int]:
    """把某类事件在课堂时间轴上分 6 个点累计，用于迷你趋势图。"""
    if not sessions:
        return [0] * 6
    t0 = min(s.created for s in sessions)
    span = max(now - t0, 1)
    pts = [t0 + span * (i + 1) / 6 for i in range(6)]
    times = sorted(ts for s in sessions for ts in pick(s))
    return [sum(1 for t in times if t <= p) for p in pts]


def _first_ts(s, kind):
    return [e["ts"] for e in s.events if e["kind"] == kind][:1]


def overview() -> dict:
    now = time.time()
    ss = sorted(store.all_sessions(), key=lambda s: s.created)
    sums = [summary(s, now) for s in ss]
    ev = evaluate(ss, now)
    lv_order = {"red": 0, "yellow": 1}
    al = sorted((a for x in ev.values() for a in x["alerts"]), key=lambda a: (lv_order[a["level"]], -a["ts"]))
    for x in sums:
        e = ev[x["sid"]]
        x["risk"], x["risk_score"] = e["risk"], e["score"]
        x["warn_codes"] = [a["code"] for a in e["alerts"]]
        x["peer"] = e["values"].get("I3", 0) if e["values"].get("I3", 0) >= warning.CONFIG["I3"]["yellow"] else 0

    steps = [0] * 7
    for x in sums:
        steps[x["step"]] += 1
    gen = [x for x in sums if x["versions"]]
    err: dict[str, int] = {}
    for s in ss:
        for lab in _err_labels(s):
            err[lab] = err.get(lab, 0) + 1

    # 花名册：未登录的学生也列出来
    joined = {x["name"] for x in sums}
    absent = [{"sid": None, "name": n, "no": roster.number_of(n), "pc": f"{i + 1:02d}号机", "step": 0,
               "step_name": names()[0], "online": False}
              for i, n in enumerate(config.ROSTER["students"]) if n not in joined]

    return {
        "class": config.ROSTER["class"], "roster": len(config.ROSTER["students"]), "now": _hm(now), "demo_pc": config.demo_pc(),
        "joined": len(sums), "online": sum(x["online"] for x in sums), "bots": sum(x["bot"] for x in sums),
        "stats": {
            "generated": len(gen), "passed": sum(x["passed"] for x in sums),
            "pass_first": sum(x["passed"] and x["first_ok"] for x in sums),
            "pass_fixed": sum(x["fixed"] for x in sums),
            "alerts": len(al), "alerts_red": sum(a["level"] == "red" for a in al), "integrity": sum(x["integ"] for x in sums),
            "graded": sum(x["board"] is not None for x in sums), "submitted": sum(x["submitted"] for x in sums),
        },
        "series": {
            "generated": _series(ss, now, lambda s: _first_ts(s, "version")),
            "passed": _series(ss, now, lambda s: [v.ts for v in s.versions if v.ok][:1]),
            "alerts": _series(ss, now, lambda s: [v.ts for v in s.versions if not v.ok][:1]
                              + [e["ts"] for e in s.events if e["kind"] == "grade"][:1 if s.copy_sim >= config.COPY_THRESHOLD else 0]),
            "integrity": _series(ss, now, lambda s: [e["ts"] for e in s.events if e["kind"] == "integrity"]),
        },
        "steps": steps[1:],
        "step_names": names()[1:], "task": course.task(),
        "errors": sorted(({"name": k, "count": v} for k, v in err.items()), key=lambda e: -e["count"]),
        "errors_base": len(gen),
        "alerts": al,
        "warn": warning.class_summary(ev),
        "students": sums + absent,
        "quiz": quiz.stats(ss, {x["sid"]: x for x in sums}),
    }


def detail(s: store.Session) -> dict:
    out = summary(s)
    out["msgs"] = s.msgs
    out["events"] = [{"time": _hm(e["ts"]), "kind": e["kind"], "text": e["text"]} for e in s.events]
    out["answers"] = s.answers
    out["overall"] = s.overall
    out["checks"] = s.versions[-1].checks if s.versions else []
    out["qa"] = chartqa.evaluate(s.versions[-1]) if s.versions and getattr(s, "task", "4.1") == "4.1" else None
    out["errors"] = sorted(_err_labels(s))
    out["quiz"] = {k: quiz.result(s, k) for k in quiz.KINDS}
    end = next((e["ts"] for e in s.events if e["kind"] == "submit"), s.events[-1]["ts"] if s.events else s.created)
    out["duration_min"] = round((end - s.created) / 60, 1)
    ev = evaluate(sorted(store.all_sessions(), key=lambda x: x.created), time.time()).get(s.id, {})
    out["warn"] = {"alerts": ev.get("alerts", []), "values": ev.get("values", {}), "risk": ev.get("risk", "ok"),
                   "score": ev.get("score", 0)}
    return out
