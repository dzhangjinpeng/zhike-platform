"""资源中心：老师上传的真实资料文件（课件、讲义、法规原文 PDF 等）。

文件存到 backend/data/uploads/resources/，元数据存 index.json，重启服务后仍在。
"""
from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path

from . import config

DIR = config.SAMPLE.parent / "uploads" / "resources"
INDEX = DIR / "index.json"
MAX_BYTES = 50 * 1024 * 1024
MAX_VIDEO_BYTES = 800 * 1024 * 1024          # 课程操作视频常见 100–700 MB
TYPES = {
    ".pdf": "application/pdf", ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".ppt": "application/vnd.ms-powerpoint", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword", ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls": "application/vnd.ms-excel", ".csv": "text/csv", ".txt": "text/plain; charset=utf-8",
    ".mp4": "video/mp4", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
}
INLINE = {".pdf", ".mp4", ".png", ".jpg", ".jpeg", ".txt"}   # 浏览器能直接打开的
CATS = ["课件讲义", "线上课程", "法律法规", "案例资料", "数据集", "其他"]
_lock = threading.Lock()


class ResError(ValueError):
    pass


def _load() -> list[dict]:
    if not INDEX.exists():
        return []
    try:
        return json.loads(INDEX.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []


def _save(items: list[dict]) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


def _size(n: int) -> str:
    return f"{n / 1024 / 1024:.1f} MB" if n >= 1024 * 1024 else f"{max(1, round(n / 1024))} KB"


def listing() -> list[dict]:
    return [{**x, "size_text": _size(x["size"]), "inline": x["ext"] in INLINE} for x in _load()]


def add(filename: str, raw: bytes, title: str, cat: str, note: str) -> dict:
    ext = Path(filename or "").suffix.lower()
    if ext not in TYPES:
        raise ResError(f"不支持的文件类型 {ext or '（无扩展名）'}，支持：{' '.join(sorted(TYPES))}")
    if not raw:
        raise ResError("文件是空的")
    limit = MAX_VIDEO_BYTES if ext == ".mp4" else MAX_BYTES
    if len(raw) > limit:
        raise ResError(f"文件超过 {limit // 1024 // 1024} MB")
    rid = uuid.uuid4().hex[:10]
    DIR.mkdir(parents=True, exist_ok=True)
    (DIR / f"{rid}{ext}").write_bytes(raw)
    name = re.sub(r"[\\/:*?\"<>|]", "_", Path(filename).name)
    item = {"id": rid, "title": (title or Path(name).stem).strip()[:60], "cat": cat if cat in CATS else "其他",
            "note": (note or "").strip()[:200], "filename": name, "ext": ext, "size": len(raw),
            "time": datetime.now().strftime("%Y-%m-%d %H:%M")}
    with _lock:
        items = _load()
        items.insert(0, item)
        _save(items)
    return item


def remove(rid: str) -> None:
    with _lock:
        items = _load()
        it = next((x for x in items if x["id"] == rid), None)
        if not it:
            raise ResError("资料不存在")
        (DIR / f"{rid}{it['ext']}").unlink(missing_ok=True)
        _save([x for x in items if x["id"] != rid])


def path(rid: str) -> tuple[dict, Path]:
    """返回元数据和文件路径（大文件用流式发送，不整个读进内存）"""
    it = next((x for x in _load() if x["id"] == rid), None)
    p = DIR / f"{rid}{it['ext']}" if it else None
    if not it or not p.exists():
        raise ResError("资料不存在")
    return it, p


def get(rid: str) -> tuple[dict, bytes]:
    it = next((x for x in _load() if x["id"] == rid), None)
    p = DIR / f"{rid}{it['ext']}" if it else None
    if not it or not p.exists():
        raise ResError("资料不存在")
    return it, p.read_bytes()
