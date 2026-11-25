"""课前测 / 课后测：题库与标准答案只在服务器，交卷后程序判分，并汇总教师端学情。"""
from __future__ import annotations

import json
import time

from . import config, store

BANK = json.loads((config.DATA / "quiz.json").read_text(encoding="utf-8"))   # 任务 4.1
KPS = BANK["kps"]
_BANKS = {"4.1": BANK}


def bank(task: str | None = None) -> dict:
    """按任务取题库：4.1 用 quiz.json，4.2–4.4 用 quiz_4.x.json；不传任务时取「本讲」"""
    from . import course
    t = task or course.task()
    if t not in _BANKS:
        p = config.DATA / f"quiz_{t}.json"
        _BANKS[t] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else BANK
    return _BANKS[t]
KINDS = ("pre", "post")


class QuizError(ValueError):
    pass



def _advice(s, weak: list[str]) -> str:
    """按学生当前所处阶段给建议：还没做完就课中巡视；做完了看课后测是否还错同样的知识点"""
    who = s.pc or "该生"
    if not s.submitted:
        return f"课中优先巡视 {who}，说明口径时重点提醒「{'、'.join(weak[:2])}」"
    if not s.quiz.get("post"):
        return f"{who} 已提交实训，提醒完成课后测，检验「{'、'.join(weak[:2])}」是否掌握"
    still = [k for k in weak if k in _weak(s, "post")]
    if still:
        return f"{who} 课后测仍错「{'、'.join(still[:2])}」，课后单独补讲"
    return f"{who} 课前薄弱的「{'、'.join(weak[:2])}」课后测已答对"

def public(kind: str, task: str | None = None) -> dict:
    """发给学生端的题目：不含答案和解析。"""
    qs = bank(task)[kind]
    return {"kind": kind, "questions": [{"t": q["t"], "o": q["o"], "kp": q["kp"], "tag": q.get("tag"), "sz": q.get("sz", False),
                                         "multi": isinstance(q["a"], list), "src": q.get("src")}
                                        for q in qs]}


def _norm(v, q):
    """多选题答案统一成升序列表，单选题统一成整数"""
    if isinstance(q["a"], list):
        vals = v if isinstance(v, list) else [v]
        return sorted({int(x) for x in vals})
    return int(v)


def kp_rate(right: list[bool], kind: str, task: str | None = None) -> dict:
    """单个学生每个知识点的正确率（%），该卷没考的知识点不出现。"""
    out: dict[str, list[int]] = {}
    for q, r in zip(bank(task)[kind], right):
        out.setdefault(q["kp"], []).append(int(r))
    return {k: round(sum(v) / len(v) * 100) for k, v in out.items()}


def submit(s: store.Session, kind: str, answers: dict) -> dict:
    if kind not in KINDS:
        raise QuizError("测验类型错误")
    if s.quiz.get(kind):
        raise QuizError("已经交过卷了，不能重复提交")
    qs = bank(s.task)[kind]
    ans = []
    for i in range(len(qs)):
        v = answers.get(str(i), answers.get(i))
        if v is None or v == []:
            raise QuizError(f"第 {i + 1} 题还没作答")
        ans.append(_norm(v, qs[i]))
    right = [a == (sorted(q["a"]) if isinstance(q["a"], list) else q["a"]) for a, q in zip(ans, qs)]
    score = round(sum(right) / len(qs) * 100)
    s.quiz[kind] = {"answers": ans, "right": right, "score": score, "ts": time.time()}
    name = "课前测" if kind == "pre" else "课后测"
    s.log(f"quiz_{kind}", f"完成{name}：{score} 分（{sum(right)}/{len(qs)}）")
    return result(s, kind)


def result(s: store.Session, kind: str) -> dict | None:
    r = s.quiz.get(kind)
    if not r:
        return None
    qs = bank(s.task)[kind]
    return {"score": r["score"], "answers": r["answers"], "right": r["right"],
            "key": [q["a"] for q in qs], "why": [q["why"] for q in qs], "kp": kp_rate(r["right"], kind, s.task)}


# ---------------- 教师端学情 ----------------
def _class_kp(sessions, kind) -> list[float | None]:
    tot = {k: [0, 0] for k in bank()["kps"]}
    for s in sessions:
        r = s.quiz.get(kind)
        if not r:
            continue
        for q, ok in zip(bank(s.task)[kind], r["right"]):
            if q["kp"] in tot:
                tot[q["kp"]][0] += int(ok)
                tot[q["kp"]][1] += 1
    return [round(a / n * 100, 1) if n else None for a, n in tot.values()]


def _avg(xs):
    return round(sum(xs) / len(xs), 1) if xs else None


def _weak(s, kind) -> list[str]:
    r = s.quiz.get(kind)
    if not r:
        return []
    seen = []
    for q, ok in zip(bank(s.task)[kind], r["right"]):
        if not ok and q["kp"] not in seen:
            seen.append(q["kp"])
    return seen


def stats(sessions: list[store.Session], summaries: dict) -> dict:
    pre = [s for s in sessions if s.quiz.get("pre")]
    post = [s for s in sessions if s.quiz.get("post")]
    pre_scores = [s.quiz["pre"]["score"] for s in pre]
    post_scores = [s.quiz["post"]["score"] for s in post]
    both = [s for s in post if s.quiz.get("pre")]

    pre_kp = _class_kp(sessions, "pre")
    KPS = bank()["kps"]
    BANK = bank()
    weakest = min(((k, v) for k, v in zip(KPS, pre_kp) if v is not None), key=lambda x: x[1], default=None)
    buckets = [0, 0, 0, 0]
    for x in pre_scores:
        buckets[0 if x < 60 else 1 if x < 80 else 2 if x < 100 else 3] += 1

    focus = []
    for s in sorted(pre, key=lambda s: s.quiz["pre"]["score"]):
        sc = s.quiz["pre"]["score"]
        if sc >= 80:
            break
        weak = _weak(s, "pre")
        focus.append({"sid": s.id, "name": s.name, "pc": s.pc, "bot": s.bot, "score": sc, "weak": weak,
                      "step_name": summaries[s.id]["step_name"],
                      "advice": _advice(s, weak)})

    eth_q = next(i for i, q in enumerate(BANK["post"]) if q.get("sz"))
    eth = [0] * len(BANK["post"][eth_q]["o"])
    for s in post:
        eth[s.quiz["post"]["answers"][eth_q]] += 1

    post_kp = _class_kp(sessions, "post")
    gain = [(k, b - a) for k, a, b in zip(KPS, pre_kp, post_kp) if a is not None and b is not None]
    best = max(gain, key=lambda x: x[1], default=None)
    joined = len(sessions)
    sums = list(summaries.values())
    return {
        "kps": KPS,
        "pre": {"submitted": len(pre), "avg": _avg(pre_scores), "pass_rate": round(sum(x >= 60 for x in pre_scores) / len(pre) * 100, 1) if pre else None,
                "max": max(pre_scores, default=None), "min": min(pre_scores, default=None),
                "kp": pre_kp, "weakest": {"name": weakest[0], "rate": weakest[1]} if weakest else None,
                "dist": buckets, "focus": focus,
                "series": _series_ts([s.quiz["pre"]["ts"] for s in pre], sessions)},
        "post": {"submitted": len(post), "avg": _avg(post_scores),
                 "pre_avg_same": _avg([s.quiz["pre"]["score"] for s in both]), "post_avg_same": _avg([s.quiz["post"]["score"] for s in both]),
                 "need_help": sum(x < 80 for x in post_scores), "kp": post_kp, "best_gain": {"name": best[0], "gain": round(best[1])} if best else None,
                 "eth": eth, "eth_labels": BANK["post"][eth_q]["eth"], "eth_right": eth[BANK["post"][eth_q]["a"]] if post else 0},
        "rings": {"joined": joined, "passed": sum(x["passed"] for x in sums), "board_all": sum(x["board_all"] for x in sums)},
    }


def _series_ts(times, sessions) -> list[int]:
    if not sessions:
        return [0] * 6
    t0, t1 = min(s.created for s in sessions), time.time()
    span = max(t1 - t0, 1)
    return [sum(1 for t in times if t <= t0 + span * (i + 1) / 6) for i in range(6)]
