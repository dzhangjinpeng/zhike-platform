"""四维评价：教师评价、学生互评、企业导师评价、AI 评价，加权合成一个百分制成绩。

- AI 评价：平台按评价表 8 项自动折算的综合成绩（过程数据 + 程序核对，规则可复核），附平台评语。
- 教师评价：老师在教师端逐个学生打分（0–100）并写评语。
- 企业导师评价：企业导师在教师端打分写评语（要先在「管理中心」填写真实导师；没填写就不显示这一维）。
- 学生互评：提交后，平台给每人分配 2 份同学的最终大屏，用「图表质量评判量表」的 5 个维度各打 1–5 星，
  匿名、不能评自己。被评得分 = 收到的全部星级平均 ÷ 5 × 100。
还没有评的维度不参与加权（按已有维度的权重重新折算），页面上标明“待评”。
"""
from __future__ import annotations

import time

from . import mentor, store

WEIGHTS = {"teacher": 40, "ai": 30, "peer": 15, "mentor": 15}
NAMES = {"teacher": "教师评价", "peer": "学生互评", "mentor": "企业导师评价", "ai": "AI 评价"}
PEER_DIMS = ["口径正确", "决策适配", "维度绑定", "视觉可读", "支撑判断"]
PEER_N = 2


class EvalError(ValueError):
    pass


def _ev(s: store.Session) -> dict:
    if not isinstance(getattr(s, "evals", None), dict):
        s.evals = {}
    return s.evals


def targets(s: store.Session) -> list[str]:
    """分配给 s 的互评对象（按签到顺序取后面的同学，循环；分配后固定，人数不够时以后补齐）。"""
    ev = _ev(s)
    got = [t for t in ev.get("peer_targets", []) if store.get(t)]
    if s.submitted and len(got) < PEER_N:
        allx = sorted((x for x in store.all_sessions(every=True) if x.submitted and x.versions and x.cls == s.cls and x.task == s.task),
                      key=lambda x: x.created)
        ids = [x.id for x in allx]
        if s.id in ids:
            i = ids.index(s.id)
            for k in range(1, len(ids)):
                t = ids[(i + k) % len(ids)]
                if t not in got and len(got) < PEER_N:
                    got.append(t)
        ev["peer_targets"] = got
    return got


def peer_submit(s: store.Session, target: str, scores: list, comment: str) -> None:
    if not s.submitted:
        raise EvalError("提交本节课实训后才能互评")
    if target == s.id:
        raise EvalError("不能评自己")
    if target not in targets(s):
        raise EvalError("这份作品没有分配给你")
    try:
        sc = [int(x) for x in scores]
    except (TypeError, ValueError):
        raise EvalError("请给 5 个维度都打星") from None
    if len(sc) != len(PEER_DIMS) or any(x < 1 or x > 5 for x in sc):
        raise EvalError("请给 5 个维度都打 1–5 星")
    comment = (comment or "").strip()[:200]      # 评语选填，打星即可提交
    t = store.get(target)
    if not t:
        raise EvalError("这位同学的作品已不存在")
    got = _ev(t).setdefault("peer", [])
    got[:] = [x for x in got if x["from"] != s.id]
    got.append({"from": s.id, "scores": sc, "comment": comment, "ts": time.time()})
    _ev(s).setdefault("peer_done", [])
    if target not in _ev(s)["peer_done"]:
        _ev(s)["peer_done"].append(target)
    s.log("peer", "完成一份同伴互评")
    t.log("peer_recv", "收到一份同伴互评")


def staff_submit(s: store.Session, role: str, score, comment: str) -> None:
    if role not in ("teacher", "mentor"):
        raise EvalError("评价角色只能是教师或企业导师")
    if role == "mentor" and not mentor.get():
        raise EvalError("请先在「管理中心」填写企业导师信息")
    try:
        v = round(float(score), 1)
    except (TypeError, ValueError):
        raise EvalError("请填写 0–100 的分数") from None
    if not 0 <= v <= 100:
        raise EvalError("请填写 0–100 的分数")
    m = mentor.get() if role == "mentor" else None
    _ev(s)[role] = {"score": v, "comment": (comment or "").strip()[:300], "ts": time.time(),
                    "by": (f'{m["org"]}{m["title"]}' if m else "任课教师")}
    s.log("eval", f"{NAMES[role]}已评分")


def view(s: store.Session, ai: dict | None) -> dict:
    """ai：本节课总结里该生的那一行（含 total、comment）。"""
    ev = _ev(s)
    peer = ev.get("peer", [])
    dims = {
        "teacher": ev.get("teacher"),
        "mentor": ev.get("mentor"),
        "ai": {"score": ai["total"], "comment": ai.get("comment", ""), "by": "平台 AI"} if s.submitted and ai and ai.get("total") is not None else None,
        "peer": {"score": round(sum(sum(x["scores"]) for x in peer) / (len(peer) * 25) * 100, 1),
                 "n": len(peer), "by": f"{len(peer)} 位同学",
                 "avg": [round(sum(x["scores"][i] for x in peer) / len(peer), 2) for i in range(len(PEER_DIMS))],
                 "comments": [x["comment"] for x in peer if x["comment"]]} if peer else None,
    }
    has_mentor = bool(mentor.get())
    keys = [k for k in WEIGHTS if k != "mentor" or has_mentor]
    done = [k for k in keys if dims[k]]
    wsum = sum(WEIGHTS[k] for k in done)
    total = round(sum(dims[k]["score"] * WEIGHTS[k] for k in done) / wsum, 1) if wsum else None
    return {"dims": [{"key": k, "name": NAMES[k], "weight": WEIGHTS[k], **(dims[k] or {}), "done": bool(dims[k])} for k in keys],
            "total": total, "complete": len(done) == len(keys), "peer_dims": PEER_DIMS}


def tasks(s: store.Session) -> list[dict]:
    done = set(_ev(s).get("peer_done", []))
    out = []
    for i, t in enumerate(targets(s)):
        x = store.get(t)
        if x and x.versions:
            out.append({"target": t, "label": f"同学作品 {chr(65 + i)}", "vid": x.versions[-1].id, "done": t in done})
    return out
