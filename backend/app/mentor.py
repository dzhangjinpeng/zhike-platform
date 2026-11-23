"""企业导师与岗位标准：由老师在「管理中心」填写（合作企业的真实导师与制度），存 data/uploads/mentor.json。
没填写时答题板不显示导师点评，不再使用任何示例导师。"""
from __future__ import annotations

import json
import threading
from datetime import datetime

from . import config

PATH = config.SAMPLE.parent / "uploads" / "mentor.json"
_lock = threading.Lock()


class MentorError(ValueError):
    pass


def get() -> dict | None:
    try:
        d = json.loads(PATH.read_text(encoding="utf-8")) if PATH.exists() else None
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
    with _lock:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        PATH.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


def reset() -> None:
    with _lock:
        PATH.unlink(missing_ok=True)


def review(adv: str) -> dict | None:
    m = get()
    if not m:
        return None
    stds = [{"text": s["text"], "source": s["source"], "hit": any(w in adv for w in s["keywords"])} for s in m["standards"]]
    return {"name": m["name"], "title": m["title"], "org": m["org"], "standards": stds, "hit": sum(s["hit"] for s in stds)}
