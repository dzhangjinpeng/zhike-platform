"""企业导师与岗位标准：老师在「管理中心」填写合作企业的导师与制度，存 data/uploads/mentor.json。
没填写时使用 data/mentor_default.json：企业标为「课程案例企业」，岗位标准全部取自课程案例里的业务规则（不虚构具体人员）。"""
from __future__ import annotations

import json
import threading
from datetime import datetime

from . import config

PATH = config.SAMPLE.parent / "uploads" / "mentor.json"
DEFAULT = config.SAMPLE.parent / "mentor_default.json"
_lock = threading.Lock()


def _paths(task: str | None = None) -> tuple:
    """每个任务一套导师与岗位标准：4.1 沿用 mentor.json，4.2–4.4 用 mentor_4.x.json"""
    from . import course
    t = task or course.task()
    if t == "4.1":
        return PATH, DEFAULT
    return PATH.with_name(f"mentor_{t}.json"), DEFAULT.with_name(f"mentor_default_{t}.json")


class MentorError(ValueError):
    pass


def get(task: str | None = None) -> dict | None:
    try:
        path, default = _paths(task)
        p = path if path.exists() else default
        d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    except (OSError, json.JSONDecodeError):
        return None
    return d if d and d.get("org") and d.get("standards") else None


def save(body: dict) -> dict:
    name = str(body.get("name") or "").strip()[:20]
    title = str(body.get("title") or "").strip()[:40]
    org = str(body.get("org") or "").strip()[:40]
    if not org:           # 平台不显示姓名，只需企业与职务
        raise MentorError("请填写导师所在企业")
    stds = []
    for s in body.get("standards") or []:
        text = str(s.get("text") or "").strip()[:120]
        if not text:
            continue
        kws = s.get("keywords") or []
        if isinstance(kws, str):
            kws = kws.replace("，", ",").replace("、", ",").replace(" ", ",").split(",")
        kws = [k.strip()[:10] for k in kws if k and k.strip()][:10]
        if not kws:
            raise MentorError(f"「{text[:12]}…」请至少填一个关键词，用来判断学生建议是否覆盖这条标准")
        stds.append({"text": text, "source": str(s.get("source") or "").strip()[:40] or org, "keywords": kws})
    if not stds:
        raise MentorError("请至少填写一条岗位标准")
    if len(stds) > 8:
        raise MentorError("岗位标准最多 8 条")
    d = {"name": name, "title": title or "企业导师", "org": org, "standards": stds,
         "time": datetime.now().strftime("%m-%d %H:%M")}
    path = _paths()[0]
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


def reset() -> None:
    with _lock:
        _paths()[0].unlink(missing_ok=True)


def review(adv: str, task: str | None = None) -> dict | None:
    m = get(task) if task else get()
    if not m:
        return None
    stds = [{"text": s["text"], "source": s["source"], "hit": any(w in adv for w in s["keywords"])} for s in m["standards"]]
    return {"name": m["name"], "title": m["title"], "org": m["org"], "standards": stds, "hit": sum(s["hit"] for s in stds)}
