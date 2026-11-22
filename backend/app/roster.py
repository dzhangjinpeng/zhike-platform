"""班级与花名册：可以建多个班级，每个班有自己的名单；同一时间只有一个「当前班级」。

保存在 data/uploads/roster.json：{"current": 班名, "classes": [{class, students, nos, custom, time}, ...]}。
没保存过时用 data/roster.json（示例名单）。当前班级直接写进 config.ROSTER，其它模块无需改动；
学生签到时记下当前班级，教师端只统计当前班级的学生（见 store.all_sessions）。"""
from __future__ import annotations

import io
import json
import re
from datetime import datetime

from . import config

PATH = config.SAMPLE.parent / "uploads" / "roster.json"
DEFAULT = dict(config.ROSTER)


class RosterError(ValueError):
    pass


def _apply(d: dict) -> None:
    config.ROSTER.clear()
    config.ROSTER.update(d)


def _default_state() -> dict:
    return {"current": DEFAULT["class"], "classes": [dict(DEFAULT)]}


def _state() -> dict:
    try:
        if PATH.exists():
            st = json.loads(PATH.read_text(encoding="utf-8"))
            if "students" in st:                     # 旧格式：只有一个班
                st = {"current": st.get("class", "本班"), "classes": [st]}
            if st.get("classes"):
                return st
    except (OSError, json.JSONDecodeError):
        pass
    return _default_state()


def _persist(st: dict) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    cur = next((c for c in st["classes"] if c["class"] == st["current"]), st["classes"][0])
    st["current"] = cur["class"]
    _apply(cur)


def _seats_only(st: dict) -> dict:
    """平台不收集姓名：名单里只要出现不是“NN号机”的条目，就整班换成机位号"""
    for c in st.get("classes", []):
        if any(not re.fullmatch(r"\d{2}号机", str(x)) for x in c.get("students", [])):
            c["students"] = [f"{i + 1:02d}号机" for i in range(len(c["students"]) or len(DEFAULT["students"]))]
            c["nos"] = []
    return st


def load_saved() -> None:
    st = _seats_only(_state())
    cur = next((c for c in st["classes"] if c["class"] == st["current"]), st["classes"][0])
    _apply(cur)


def info() -> dict:
    r = config.ROSTER
    st = _state()
    return {"class": r.get("class", ""), "students": r.get("students", []), "nos": r.get("nos", []),
            "custom": bool(r.get("custom")), "time": r.get("time", ""),
            "classes": [{"name": c["class"], "n": len(c.get("students", []))} for c in st["classes"]]}


def _name(x: str) -> str:
    n = str(x or "").strip()[:30]
    if not n:
        raise RosterError("班级名称不能为空")
    return n


def class_action(action: str, name: str = "", new_name: str = "") -> dict:
    """新建 / 切换 / 改名 / 删除班级。"""
    st = _state()
    names = [c["class"] for c in st["classes"]]
    if action == "create":
        n = _name(name)
        if n in names:
            raise RosterError(f"已经有「{n}」了")
        st["classes"].append({"class": n, "students": [], "nos": [], "custom": True,
                              "time": datetime.now().strftime("%m-%d %H:%M")})
        st["current"] = n
    elif action == "switch":
        if name not in names:
            raise RosterError("没有这个班级")
        st["current"] = name
    elif action == "rename":
        old, n = name or st["current"], _name(new_name)
        if old not in names:
            raise RosterError("没有这个班级")
        if n != old and n in names:
            raise RosterError(f"已经有「{n}」了")
        for c in st["classes"]:
            if c["class"] == old:
                c["class"] = n
        if st["current"] == old:
            st["current"] = n
        from . import store
        store.rename_class(old, n)
    elif action == "delete":
        if name not in names:
            raise RosterError("没有这个班级")
        if len(names) == 1:
            raise RosterError("至少保留一个班级")
        st["classes"] = [c for c in st["classes"] if c["class"] != name]
        if st["current"] == name:
            st["current"] = st["classes"][0]["class"]
    else:
        raise RosterError("未知操作")
    _persist(st)
    return info()


def _clean_name(x) -> str:
    s = str(x).strip()
    return "" if s in ("", "nan", "None") else s[:20]


def parse(filename: str, raw: bytes) -> tuple[list[str], list[str]]:
    """返回 (姓名列表, 学号列表)。Excel/CSV 找“姓名”列和“学号”列；找不到就用第一列。TXT 每行一个名字（可写“学号 姓名”）。"""
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()
    names, nos = [], []
    if ext in ("xlsx", "xls", "csv"):
        import pandas as pd
        try:
            if ext == "csv":
                try:
                    df = pd.read_csv(io.BytesIO(raw), dtype=str, encoding="utf-8-sig")
                except UnicodeDecodeError:
                    df = pd.read_csv(io.BytesIO(raw), dtype=str, encoding="gb18030")
            else:
                df = pd.read_excel(io.BytesIO(raw), dtype=str)
        except Exception as e:  # noqa: BLE001
            raise RosterError(f"读不了这个文件：{e}") from e
        cols = [str(c).strip() for c in df.columns]
        ncol = next((c for c in df.columns if "姓名" in str(c) or str(c).strip() in ("名字", "学生")), df.columns[0])
        icol = next((c for c in df.columns if "学号" in str(c)), None)
        for _, row in df.iterrows():
            n = _clean_name(row[ncol])
            if n:
                names.append(n)
                nos.append(_clean_name(row[icol]) if icol is not None else "")
        if not cols:
            raise RosterError("表格是空的")
    elif ext in ("txt", ""):
        for enc in ("utf-8-sig", "gb18030"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                text = ""
        for line in text.splitlines():
            parts = [p for p in re.split(r"[\s,，\t]+", line.strip()) if p]
            if not parts:
                continue
            no = next((p for p in parts if re.fullmatch(r"\d{4,}", p)), "")
            name = next((p for p in parts if not re.fullmatch(r"\d+", p)), "")
            if name:
                names.append(name[:20])
                nos.append(no)
    else:
        raise RosterError("请上传 Excel、CSV 或 TXT 文件")
    seen, out_n, out_i = set(), [], []
    for n, i in zip(names, nos):
        if n not in seen:
            seen.add(n)
            out_n.append(n)
            out_i.append(i)
    if not out_n:
        raise RosterError("没有找到学生姓名。Excel 请保留“姓名”列；TXT 每行一个名字")
    if len(out_n) > 80:
        raise RosterError("一次最多导入 80 名学生")
    return out_n, out_i


def save(class_name: str, names: list[str], nos: list[str]) -> dict:
    """导入名单到当前班级（传了班名就顺便改名）。"""
    st = _state()
    cur = next((c for c in st["classes"] if c["class"] == st["current"]), st["classes"][0])
    cur.update({"students": names, "nos": nos if any(nos) else [], "custom": True,
                "time": datetime.now().strftime("%m-%d %H:%M")})
    _persist(st)
    if class_name.strip() and class_name.strip() != cur["class"]:
        return class_action("rename", cur["class"], class_name)
    return info()


def reset() -> dict:
    """当前班级恢复为示例名单（班名不变）。"""
    st = _state()
    cur = next((c for c in st["classes"] if c["class"] == st["current"]), st["classes"][0])
    cur.update({"students": list(DEFAULT["students"]), "nos": [], "custom": False, "time": ""})
    _persist(st)
    return info()


def number_of(name: str) -> str:
    r = config.ROSTER
    names = r.get("students", [])
    if name not in names:
        return ""
    i = names.index(name)
    nos = r.get("nos") or []
    if i < len(nos) and nos[i]:
        return nos[i]
    return "" if r.get("custom") else f"202501{i + 1:02d}"


load_saved()
