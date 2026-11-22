"""首页「教学要闻 / 通知公告」：老师在教师端发布，存到 data/uploads/notices.json，重启服务也保留。"""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime

from . import config

PATH = config.SAMPLE.parent / "uploads" / "notices.json"
KINDS = {"news": "教学要闻", "notice": "通知公告"}
_lock = threading.Lock()


class NoticeError(ValueError):
    pass


def _load() -> list[dict]:
    try:
        return json.loads(PATH.read_text(encoding="utf-8")) if PATH.exists() else []
    except (OSError, json.JSONDecodeError):
        return []


def _save(items: list[dict]) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


def listing() -> list[dict]:
    items = _load()
    return sorted(items, key=lambda x: (not x.get("pin"), x["ts"]), reverse=False)[::1] if False else \
        sorted(items, key=lambda x: (0 if x.get("pin") else 1, -x["ts"]))


def add(kind: str, title: str, body: str, pin: bool) -> dict:
    title, body = (title or "").strip(), (body or "").strip()
    if kind not in KINDS:
        raise NoticeError("类型只能是教学要闻或通知公告")
    if not title:
        raise NoticeError("请填写标题")
    now = datetime.now()
    item = {"id": uuid.uuid4().hex[:10], "kind": kind, "title": title[:60], "body": body[:2000], "pin": bool(pin),
            "ts": now.timestamp(), "date": now.strftime("%m-%d %H:%M")}
    with _lock:
        items = _load()
        items.append(item)
        _save(items)
    return item


def remove(nid: str) -> None:
    with _lock:
        items = _load()
        if not any(x["id"] == nid for x in items):
            raise NoticeError("公告不存在")
        _save([x for x in items if x["id"] != nid])
