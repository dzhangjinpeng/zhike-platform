"""课程目录与教学进度：老师在「管理中心」粘贴课程目录、选择本讲，存 data/uploads/course.json。
进度只按“本讲”推算：本讲之前为已讲、本讲、之后为未讲，不再显示任何虚构的完成率。

目录文本格式（每行一条）：
    单元 1 财务大数据认知
    1.1 大数据时代的财务转型 2        ← 编号 标题 [学时]
"""
from __future__ import annotations

import json
import re
import threading

from . import config

PATH = config.SAMPLE.parent / "uploads" / "course.json"
_lock = threading.Lock()

# 与课程实训平台上《财务大数据分析》的课程目录一致；平台未标注学时，未写学时的按 2 学时计，老师可在管理中心修改
DEFAULT_OUTLINE = """单元 1 财务大数据认知
1.1 走进财务大数据
1.2 财务大数据分析环境构建
单元 2 财务数据采集
2.1 直连数据源获取
2.2 网页数据源获取
单元 3 财务数据预处理
3.1 数据清洗
3.2 数据集成
单元 4 企业经营数据分析
4.1 采购分析
4.2 销售分析
4.3 应收账款质量分析
4.4 货币资金质量分析
4.5 现金流量质量分析
单元 5 企业财务报表分析
5.1 资产负债表分析
5.2 利润表可视化设计
5.3 现金流量表分析
单元 6 企业财务指标分析
6.1 偿债能力分析
6.2 营运能力分析
6.3 盈利能力分析
6.4 发展能力分析
6.5 综合能力分析
6.6 行业竞争力分析
单元 7 大数据财税风险预警
7.1 税务风险预警分析
7.2 财务风险预警分析
单元 8 财务分析报告撰写
8.1 外部环境分析报告
8.2 企业财务分析报告"""


class CourseError(ValueError):
    pass


def parse(text: str) -> list[dict]:
    units: list[dict] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("单元") or line.startswith("模块") or line.startswith("项目"):
            units.append({"id": f"u{len(units) + 1}", "t": line, "tasks": []})
            continue
        m = re.match(r"^(\d+(?:\.\d+)*)\s*[、.．]?\s*(.+?)(?:\s+(\d+(?:\.\d+)?))?$", line)
        if not m:
            raise CourseError(f"看不懂这一行：「{line[:20]}」。任务行请写成“编号 标题 学时”，例如“4.1 采购分析 2”")
        if not units:
            units.append({"id": "u1", "t": "单元 1", "tasks": []})
        units[-1]["tasks"].append({"no": m.group(1), "t": m.group(2).strip()[:40], "h": float(m.group(3) or 2)})
    units = [u for u in units if u["tasks"]]
    if not units:
        raise CourseError("目录是空的")
    nos = [t["no"] for u in units for t in u["tasks"]]
    if len(nos) != len(set(nos)):
        raise CourseError("任务编号有重复")
    return units


def _load() -> dict:
    try:
        return json.loads(PATH.read_text(encoding="utf-8")) if PATH.exists() else {}
    except (OSError, json.JSONDecodeError):
        return {}


def info() -> dict:
    d = _load()
    text = d.get("outline") or DEFAULT_OUTLINE
    units = parse(text)
    nos = [t["no"] for u in units for t in u["tasks"]]
    cur = d.get("current") if d.get("current") in nos else ("4.1" if "4.1" in nos else nos[0])
    idx = nos.index(cur)
    for u in units:
        for t in u["tasks"]:
            i = nos.index(t["no"])
            t["st"] = "done" if i < idx else "doing" if i == idx else "todo"
    return {"name": d.get("name") or "财务大数据分析", "outline": text, "units": units, "current": cur,
            "custom": bool(d.get("outline")), "set": bool(d)}


def save(name: str, outline: str, current: str) -> dict:
    units = parse(outline)
    nos = [t["no"] for u in units for t in u["tasks"]]
    if current not in nos:
        raise CourseError(f"本讲「{current}」不在目录里")
    with _lock:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        PATH.write_text(json.dumps({"name": (name or "").strip()[:30], "outline": outline.strip(), "current": current},
                                   ensure_ascii=False, indent=1), encoding="utf-8")
    return info()


# 已做成完整实训的任务：本讲是其中之一时，学生端、教师端、班级数据都切到这个任务；其他讲次沿用 4.1
TASKS = ("4.1", "4.2", "4.3", "4.4")
_cache = {"mt": None, "cur": "4.1"}


def task() -> str:
    try:
        mt = (str(PATH), PATH.stat().st_mtime_ns)
    except OSError:
        mt = (str(PATH), 0)
    if _cache["mt"] != mt:
        _cache.update(mt=mt, cur=info()["current"])
    return _cache["cur"] if _cache["cur"] in TASKS else "4.1"
