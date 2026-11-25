"""任务 4.2–4.4 的实训包：与 4.1 同样的五步闭环，按「管理中心 → 本讲」切换。"""
from __future__ import annotations

from .spec import Task

_REG: dict[str, Task] = {}


def _load() -> dict[str, Task]:
    if not _REG:
        from .t42 import T42
        from .t43 import T43
        from .t44 import T44
        for t in (T42(), T43(), T44()):
            _REG[t.no] = t
    return _REG


def get(no: str) -> Task | None:
    return _load().get(no)


def nos() -> list[str]:
    return list(_load())
