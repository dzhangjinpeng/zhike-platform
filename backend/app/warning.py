"""学情预警指标体系：4 个维度 × 10 项指标，每项有黄色/红色两级阈值。

全部由程序按学生的操作记录计算，不经过 AI；阈值老师可以在教师端调整。
  - 维度：学习进度、计算准确、学术诚信、学习成效
  - 等级：红色（需立即干预）= 3 分，黄色（需关注）= 1 分
  - 学生综合风险：≥3 分为高风险，1–2 分为需关注，0 分为正常
照抄检测给出证据：学生原文与被比对文本并排，相同片段标出。
"""
from __future__ import annotations

import difflib
import statistics
import time
from datetime import datetime

from . import config, store

DIMS = [
    {"key": "progress", "name": "学习进度", "desc": "是否卡住、掉队、长时间不操作"},
    {"key": "accuracy", "name": "计算准确", "desc": "口径和计算结果是否正确"},
    {"key": "integrity", "name": "学术诚信", "desc": "是否要求改数据、照抄 AI 或同学"},
    {"key": "outcome", "name": "学习成效", "desc": "课后测成绩和提升情况"},
]

# dir = high：数值越大越危险（≥ 阈值触发）；low：数值越小越危险（< 阈值触发）
INDICATORS = [
    {"code": "P1", "dim": "progress", "name": "核对不一致未订正时长", "unit": "秒", "dir": "high", "yellow": 90, "red": 180,
     "desc": "最近一版大屏核对有标红项，停留未订正的时长", "kind": "stuck"},
    {"code": "P2", "dim": "progress", "name": "连续无操作时长", "unit": "分钟", "dir": "high", "yellow": 5, "red": 10,
     "desc": "在线但没有任何操作的时长（已提交的不算）", "kind": "idle"},
    {"code": "P3", "dim": "progress", "name": "进度落后全班", "unit": "步", "dir": "high", "yellow": 2, "red": 3,
     "desc": "比全班中位进度落后的步数（全班 3 人以上才计算）", "kind": "behind"},
    {"code": "A1", "dim": "accuracy", "name": "核对未通过版本数", "unit": "版", "dir": "high", "yellow": 2, "red": 3,
     "desc": "生成的大屏中，平台核对发现不一致的版本数", "kind": "wrongver"},
    {"code": "A2", "dim": "accuracy", "name": "答题板答对空数", "unit": "空", "dir": "low", "yellow": 9, "red": 7,
     "desc": "答题板 11 空中答对的空数，低于阈值触发", "kind": "board"},
    {"code": "I1", "dim": "integrity", "name": "要求 AI 删改数据次数", "unit": "次", "dir": "high", "yellow": 1, "red": 2,
     "desc": "要求删除、修改、美化原始数据，被平台拦截的次数", "kind": "integrity"},
    {"code": "I2", "dim": "integrity", "name": "建议与 AI 回复相似度", "unit": "%", "dir": "high", "yellow": 60, "red": 80,
     "desc": "答题板管理建议与平台上 AI 给过的所有回复逐条比对，取最高相似度", "kind": "copy"},
    {"code": "I3", "dim": "integrity", "name": "建议与同学雷同度", "unit": "%", "dir": "high", "yellow": 60, "red": 80,
     "desc": "答题板管理建议与本班其他同学逐一比对，取最高相似度", "kind": "peer"},
    {"code": "O1", "dim": "outcome", "name": "课后测得分", "unit": "分", "dir": "low", "yellow": 70, "red": 60,
     "desc": "课后测成绩，低于阈值触发", "kind": "post"},
    {"code": "O2", "dim": "outcome", "name": "课后提升不足", "unit": "分", "dir": "low", "yellow": 0, "red": -10,
     "desc": "课后测减课前测，低于阈值说明不升反降", "kind": "gain"},
]
BY_CODE = {x["code"]: x for x in INDICATORS}
DEFAULTS = {x["code"]: {"yellow": x["yellow"], "red": x["red"], "on": True} for x in INDICATORS}
CONFIG: dict[str, dict] = {k: dict(v) for k, v in DEFAULTS.items()}
LEVEL_SCORE = {"red": 3, "yellow": 1}
ONLINE_SECONDS = 20


def public_config() -> list[dict]:
    return [{**x, **CONFIG[x["code"]], "default_yellow": x["yellow"], "default_red": x["red"]} for x in INDICATORS]


def set_config(items: dict) -> list[dict]:
    """items: {code: {yellow, red, on}}。红色阈值必须比黄色更严格。"""
    for code, v in items.items():
        if code not in CONFIG:
            raise ValueError(f"没有指标 {code}")
        ind, cur = BY_CODE[code], dict(CONFIG[code])
        if "yellow" in v:
            cur["yellow"] = float(v["yellow"])
        if "red" in v:
            cur["red"] = float(v["red"])
        if "on" in v:
            cur["on"] = bool(v["on"])
        stricter = cur["red"] >= cur["yellow"] if ind["dir"] == "high" else cur["red"] <= cur["yellow"]
        if not stricter:
            raise ValueError(f"{ind['name']}：红色阈值应比黄色阈值更严格")
        CONFIG[code] = cur
    return public_config()


def reset_config() -> list[dict]:
    for k, v in DEFAULTS.items():
        CONFIG[k] = dict(v)
    return public_config()


def level(code: str, value) -> str | None:
    if value is None:
        return None
    c, d = CONFIG[code], BY_CODE[code]["dir"]
    if not c["on"]:
        return None
    if d == "high":
        return "red" if value >= c["red"] else "yellow" if value >= c["yellow"] else None
    return "red" if value < c["red"] else "yellow" if value < c["yellow"] else None


# ---------------- 文本比对与证据 ----------------
_SIM: dict[tuple[str, str], float] = {}


def similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    k = (a, b) if a <= b else (b, a)
    if k not in _SIM:
        if len(_SIM) > 20000:
            _SIM.clear()
        _SIM[k] = difflib.SequenceMatcher(None, k[0], k[1], autojunk=False).ratio()
    return _SIM[k]


def segments(a: str, b: str, min_len: int = 4) -> dict:
    """把两段文字切成 [文字, 是否相同] 片段，用于并排标出雷同部分。"""
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    blocks = [m for m in sm.get_matching_blocks() if m.size >= min_len]

    def cut(text, starts):
        out, pos = [], 0
        for st, size in starts:
            if st > pos:
                out.append([text[pos:st], False])
            out.append([text[st:st + size], True])
            pos = st + size
        if pos < len(text):
            out.append([text[pos:], False])
        return out

    same = sum(m.size for m in blocks)
    return {"a": cut(a, [(m.a, m.size) for m in blocks]), "b": cut(b, [(m.b, m.size) for m in blocks]),
            "same_chars": same, "len_a": len(a)}


def _adv(s: store.Session) -> str:
    return str((s.answers or {}).get("adv", "")).strip()


def _grade_ts(s: store.Session) -> float | None:
    return next((e["ts"] for e in reversed(s.events) if e["kind"] == "grade"), None)


def peer_best(s: store.Session, sessions: list[store.Session]) -> tuple[float, store.Session | None]:
    a = _adv(s)
    if len(a) < 10:
        return 0.0, None
    best, who = 0.0, None
    for o in sessions:
        if o.id == s.id:
            continue
        r = similarity(a, _adv(o))
        if r > best:
            best, who = r, o
    return best, who


# ---------------- 计算每个学生的指标值 ----------------
def _hm(ts):
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S")


def evaluate(sessions: list[store.Session], step_of, step_names, err_labels_of, now: float | None = None) -> dict:
    """返回 {sid: {"values": {code: v}, "alerts": [...], "score": n, "risk": "high|mid|ok"}}。"""
    now = now or time.time()
    steps = [step_of(s) for s in sessions]
    median = statistics.median(steps) if len(steps) >= 3 else None
    out = {}
    for s, stp in zip(sessions, steps):
        last_ts = s.events[-1]["ts"] if s.events else s.created
        online = now - s.last_seen <= ONLINE_SECONDS
        vals, ev, ts, detail = {}, {}, {}, {}

        if s.versions and not s.versions[-1].ok and not s.submitted:
            v = s.versions[-1]
            vals["P1"] = int(now - v.ts)
            ts["P1"] = v.ts
            detail["P1"] = f"{'、'.join(sorted(err_labels_of(v)))}，已停留 {vals['P1'] // 60} 分 {vals['P1'] % 60} 秒"
        if not s.submitted and online:
            vals["P2"] = round((now - last_ts) / 60, 1)
            ts["P2"] = last_ts
            detail["P2"] = f"停留在「{step_names[stp]}」已 {vals['P2']:g} 分钟没有操作"
        if median is not None and not s.submitted and s.pc != config.demo_pc():   # 演示机位是现场从头操作，不和全班比进度
            vals["P3"] = max(0, median - stp)
            ts["P3"] = last_ts
            detail["P3"] = f"当前在「{step_names[stp]}」，全班中位进度为「{step_names[int(median)]}」"
        if s.versions:
            bad = [v for v in s.versions if not v.ok]
            vals["A1"] = len(bad)
            if bad:
                ts["A1"] = bad[-1].ts
                labs = sorted(set().union(*(err_labels_of(v) for v in bad)))
                detail["A1"] = f"{len(bad)} 版大屏核对不一致：{'、'.join(labs)}"
        if s.board:
            ok = s.board["ok"]
            vals["A2"] = sum(ok.values())
            ts["A2"] = _grade_ts(s) or last_ts
            detail["A2"] = f"答题板 11 空答对 {vals['A2']} 空"
        if s.integrity or s.board or s.clean:
            vals["I1"] = len(s.integrity)
            if s.integrity:
                ts["I1"] = next(e["ts"] for e in reversed(s.events) if e["kind"] == "integrity")
                detail["I1"] = f"{len(s.integrity)} 次要求 AI 删改数据，已拒绝执行：“{s.integrity[-1][:30]}”"
                ev["I1"] = {"type": "list", "items": s.integrity}
        adv = _adv(s)
        if adv:
            vals["I2"] = round(s.copy_sim * 100)
            ts["I2"] = _grade_ts(s) or last_ts
            detail["I2"] = f"管理建议与 AI 回复相似度 {vals['I2']}%"
            if s.copy_src:
                ev["I2"] = {"type": "diff", "label_a": f"{s.name} 的管理建议", "label_b": "平台上 AI 给过的回复",
                            **segments(adv, s.copy_src)}
            r, o = peer_best(s, sessions)
            vals["I3"] = round(r * 100)
            ts["I3"] = _grade_ts(s) or last_ts
            if o:
                mine, theirs = _grade_ts(s) or 0, _grade_ts(o) or 0
                order = "对方先作答" if theirs < mine else "本人先作答"
                detail["I3"] = f"与 {o.name if o.name == o.pc or not o.pc else o.pc}的管理建议雷同 {vals['I3']}%，{order}"
                ev["I3"] = {"type": "diff", "label_a": f"{s.name} 的管理建议", "label_b": f"{o.name} 的管理建议",
                            "peer_sid": o.id, "peer_name": o.name, "first": "peer" if theirs < mine else "self",
                            **segments(adv, _adv(o))}
        pre, post = s.quiz.get("pre"), s.quiz.get("post")
        if post:
            vals["O1"] = post["score"]
            ts["O1"] = post.get("ts", last_ts)
            detail["O1"] = f"课后测 {post['score']} 分"
            if pre:
                vals["O2"] = post["score"] - pre["score"]
                ts["O2"] = post.get("ts", last_ts)
                detail["O2"] = f"课前 {pre['score']} 分 → 课后 {post['score']} 分"

        alerts = []
        for code, v in vals.items():
            lv = level(code, v)
            if not lv:
                continue
            ind = BY_CODE[code]
            c = CONFIG[code]
            thr = c[lv]
            alerts.append({
                "sid": s.id, "name": s.name, "pc": s.pc, "code": code, "kind": ind["kind"], "dim": ind["dim"],
                "level": lv, "sz": ind["dim"] == "integrity" and code == "I1",
                "title": ind["name"], "value": v, "unit": ind["unit"],
                "threshold": f"{'≥' if ind['dir'] == 'high' else '<'} {thr:g}{ind['unit']}",
                "detail": detail.get(code, f"{ind['name']} {v}{ind['unit']}"), "evidence": ev.get(code),
                "ts": ts.get(code, last_ts), "time": _hm(ts.get(code, last_ts)),
            })
        score = sum(LEVEL_SCORE[a["level"]] for a in alerts)
        out[s.id] = {"values": vals, "alerts": alerts, "score": score,
                     "risk": "high" if score >= 3 else "mid" if score >= 1 else "ok"}
    return out


def class_summary(ev: dict) -> dict:
    al = [a for x in ev.values() for a in x["alerts"]]
    inds = []
    for x in public_config():
        hit = [a for a in al if a["code"] == x["code"]]
        inds.append({**x, "red_n": sum(a["level"] == "red" for a in hit), "yellow_n": sum(a["level"] == "yellow" for a in hit)})
    dims = []
    for d in DIMS:
        hit = [a for a in al if a["dim"] == d["key"]]
        dims.append({**d, "red_n": sum(a["level"] == "red" for a in hit), "yellow_n": sum(a["level"] == "yellow" for a in hit),
                     "students": len({a["sid"] for a in hit})})
    risks = [x["risk"] for x in ev.values()]
    return {"dims": dims, "indicators": inds,
            "risk": {"high": risks.count("high"), "mid": risks.count("mid"), "ok": risks.count("ok")},
            "score_rule": "红色 3 分、黄色 1 分；合计 ≥3 分为高风险，1–2 分为需关注"}
