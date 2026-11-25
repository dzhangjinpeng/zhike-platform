"""会话存储：运行时在内存里，每 20 秒和关闭时存盘到 data/uploads/sessions.pkl，重启后自动恢复。

一个 Session = 一名学生的一次实训。除计算结果外，还记录：
- events：操作事件流（教师端时间线、步骤、预警都由它推出）
- msgs：对话记录（与前端消息格式一致，教师端“会话管理”直接回放）
- inbox：教师发来的提醒（学生端轮询拉取）
"""
from __future__ import annotations

import logging
import os
import pickle
import threading
import time
import uuid
from dataclasses import MISSING, dataclass, field, fields

from . import config, course
from .cleaning import CleanResult
from .compute import Metrics


@dataclass
class Version:
    id: str
    no: int
    formulas: dict
    charts: dict
    reasons: dict
    metrics: Metrics
    checks: list
    html: str
    time: str
    ts: float = field(default_factory=time.time)
    own: list | None = None                 # 生成这一版时学生自己写明了哪些口径（None = 旧存档，视为写明）
    prompt: dict | None = None              # 生成这一版的提示词规范检查（promptcheck.check 的结果）
    style: dict | None = None               # 学生要求的呈现方式：{"theme": dark/light/report, "hero": 突出的面板}

    @property
    def ok(self) -> bool:
        return all(c["ok"] for c in self.checks)


@dataclass
class Session:
    id: str
    name: str = "未命名学生"
    no: str = ""
    pc: str = ""
    bot: bool = False                       # 班级数据自动生成的学生
    live: bool = False                      # 已有人在这台机器上接手操作
    cls: str = ""                           # 签到时的当前班级
    task: str = "4.1"                       # 所属实训任务（按「本讲」）：4.1 采购 / 4.2 销售 / 4.3 应收账款 / 4.4 货币资金
    look_ver: int = 0                       # 班级数据的呈现规则版本：规则更新后，旧规则生成的机器人记录会被重新生成
    created: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)
    clean: CleanResult | None = None
    standard: Metrics | None = None
    versions: list[Version] = field(default_factory=list)
    history: list[str] = field(default_factory=list)
    formulas: dict = field(default_factory=dict)   # 学生累计写明的口径
    integrity: list[str] = field(default_factory=list)
    last_sim: dict | None = None
    events: list[dict] = field(default_factory=list)
    msgs: list[dict] = field(default_factory=list)
    inbox: list[dict] = field(default_factory=list)
    board: dict | None = None               # 最近一次答题板判分结果
    answers: dict | None = None
    ai_texts: list[str] = field(default_factory=list)  # AI 给过的全部文字（查照抄用）
    copy_sim: float = 0.0                   # 管理建议与 AI 回复的最高相似度
    copy_src: str = ""                       # 相似度最高的那条 AI 回复（作为证据）
    submitted: bool = False
    quiz: dict = field(default_factory=dict)   # pre/post -> {answers, right, score, ts}
    overall: dict | None = None             # 整体分析结论：学生初稿 + 覆盖维度 + AI 参考结论
    free: dict = field(default_factory=dict)   # 自由分析：{name, df, profile, sheets, charts}
    evals: dict = field(default_factory=dict)  # 四维评价：teacher / mentor / peer（收到的互评）/ peer_targets / peer_done

    def log(self, kind: str, text: str, **extra) -> None:
        now = time.time()
        self.events.append({"kind": kind, "text": text, "ts": now, **extra})
        self.last_seen = now


_lock = threading.Lock()
_sessions: dict[str, Session] = {}
log = logging.getLogger("zhike.store")
SAVE_PATH = config.DATA / "uploads" / "sessions.pkl"
_last_sig = None


def _fill_defaults(obj) -> None:
    """升级后旧存档里缺少的新字段补上默认值。"""
    for f in fields(obj):
        if not hasattr(obj, f.name):
            if f.default is not MISSING:
                setattr(obj, f.name, f.default)
            elif f.default_factory is not MISSING:
                setattr(obj, f.name, f.default_factory())


def _sig() -> tuple:
    return tuple(sorted((s.id, len(s.events), len(s.versions), len(s.msgs), s.cls, s.submitted) for s in _sessions.values()))


def save(force: bool = False) -> None:
    """有变化才写盘；先写临时文件再替换，避免写到一半断电留下坏文件。"""
    global _last_sig
    with _lock:
        sig = _sig()
        if not force and sig == _last_sig:
            return
        data = dict(_sessions)
    try:
        SAVE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = SAVE_PATH.with_suffix(".tmp")
        with open(tmp, "wb") as fh:
            pickle.dump(data, fh, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, SAVE_PATH)
        _last_sig = sig
    except Exception:  # noqa: BLE001  存盘失败不影响上课
        log.exception("课堂数据存盘失败")


def load() -> int:
    global _last_sig
    if not SAVE_PATH.exists():
        return 0
    try:
        with open(SAVE_PATH, "rb") as fh:
            data = pickle.load(fh)
        for s in data.values():
            _fill_defaults(s)
            for v in s.versions:
                _fill_defaults(v)
        with _lock:
            _sessions.clear()
            _sessions.update(data)
            _last_sig = _sig()
        log.info("已恢复 %d 名学生的课堂数据", len(data))
        return len(data)
    except Exception:  # noqa: BLE001  存档损坏或版本不兼容就从空课堂开始
        log.exception("课堂数据恢复失败，从空课堂开始")
        return 0


def autosave_loop(stop: threading.Event, every: float = 20) -> None:
    while not stop.wait(every):
        save()


def create(name: str = "", no: str = "", pc: str = "", bot: bool = False, task: str | None = None) -> Session:
    s = Session(id=uuid.uuid4().hex[:12], name=name or "未命名学生", no=no, pc=pc, bot=bot,
                cls=config.ROSTER.get("class", ""), task=task or course.task())
    s.log("join", f"进入实训（{s.pc or '未填机位'}）")
    with _lock:
        _sessions[s.id] = s
    return s


def get(sid: str) -> Session | None:
    return _sessions.get(sid)


def all_sessions(every: bool = False) -> list[Session]:
    """默认只返回当前班级、本讲任务的学生；every=True 返回所有班级、所有任务。"""
    cur, t = config.ROSTER.get("class", ""), course.task()
    with _lock:
        return [s for s in _sessions.values() if every or (s.cls == cur and s.task == t)]


# 被删掉的会话记下原因，学生端据此决定：老师重置 → 刷新重来；被同机位的新页面顶替 → 停下提示，不再自动重连（避免两个页面互相顶来顶去）
_gone: dict[str, str] = {}


def gone_reason(sid: str) -> str:
    return _gone.get(sid, "")


def _drop(sid: str, reason: str) -> None:
    _sessions.pop(sid, None)
    _gone[sid] = reason
    if len(_gone) > 2000:
        for k in list(_gone)[:1000]:
            _gone.pop(k, None)


def clear() -> None:
    """清空当前班级本讲任务的课堂数据，其他班级、其他任务不受影响。"""
    cur, t = config.ROSTER.get("class", ""), course.task()
    with _lock:
        for sid in [k for k, s in _sessions.items() if s.cls == cur and s.task == t]:
            _drop(sid, "reset")


def rename_class(old: str, new: str) -> None:
    with _lock:
        for s in _sessions.values():
            if s.cls == old:
                s.cls = new


def remove_pc(pc: str, all_tasks: bool = False) -> int:
    """重置演示机位：只删当前班级里坐在这台机器上的学生记录，其他学生不受影响。返回删了几条。
    all_tasks=True 时 4.1–4.4 各任务里这台机器的记录一起清掉（演示机位上课前一键还原）。"""
    cur, t = config.ROSTER.get("class", ""), course.task()
    with _lock:
        sids = [k for k, s in _sessions.items() if s.cls == cur and (all_tasks or s.task == t) and config.norm_pc(s.pc) == pc]
        for sid in sids:
            _drop(sid, "reset")
    return len(sids)


def remove(sid: str, reason: str = "replaced") -> None:
    with _lock:
        _drop(sid, reason)


def find_version(vid: str) -> tuple[Session, Version] | None:
    for s in all_sessions(every=True):
        for v in s.versions:
            if v.id == vid:
                return s, v
    return None
