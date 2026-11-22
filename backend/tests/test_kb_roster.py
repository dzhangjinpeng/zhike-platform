"""知识库检索、提问命中计数、AI 能力模块计数、提示词接口、花名册导入。"""
import io
import zipfile

from fastapi.testclient import TestClient

from app import config, kb, resources, roster
from app.main import app


def _isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(kb, "STATE", tmp_path / "kb_state.json")
    monkeypatch.setattr(resources, "DIR", tmp_path / "res")
    monkeypatch.setattr(resources, "INDEX", tmp_path / "res" / "index.json")
    monkeypatch.setattr(roster, "PATH", tmp_path / "roster.json")


def test_kb_search_and_hits(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    c = TestClient(app)
    hits = c.get("/api/kb/search", params={"q": "采购合同质量不合格怎么追责"}).json()["hits"]
    assert hits and "民法典" in hits[0]["title"]
    assert c.get("/api/kb/search", params={"q": "今天天气怎么样"}).json()["hits"] == []
    # 检索测试不计入命中
    assert sum(x["hits"] for x in c.get("/api/kb").json()["collections"]) == 0

    sid = c.post("/api/session", json={"name": "测试", "pc": "01"}).json()["sid"]
    c.post("/api/upload", data={"sid": sid, "use_sample": "true"})
    r = c.post("/api/chat", json={"sid": sid, "text": "合格率低的供应商，按采购合同可以怎么追责？"}).json()
    assert r["type"] == "question" and r["refs"]
    assert sum(x["hits"] for x in c.get("/api/kb").json()["collections"]) == len(r["refs"])
    mods = {m["id"]: m for m in c.get("/api/teacher/modules").json()["modules"]}
    assert mods["kb"]["calls"] >= len(r["refs"]) and mods["clean"]["calls"] >= 1

    # 暂停法规库后不再命中法规
    c.post("/api/kb/laws/toggle", json={"on": False})
    hits = c.get("/api/kb/search", params={"q": "采购合同质量不合格怎么追责"}).json()["hits"]
    assert all(h["kb"] != "laws" for h in hits)
    c.post("/api/teacher/reset")


def test_kb_indexes_uploaded_docx(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", "<w:document><w:body><w:p><w:r><w:t>供应商黑名单制度：连续两次到货抽检不合格的供应商暂停合作。</w:t></w:r></w:p></w:body></w:document>")
    c = TestClient(app)
    r = c.post("/api/resources", data={"title": "供应商管理办法", "cat": "案例资料"},
               files={"file": ("办法.docx", buf.getvalue())})
    assert r.status_code == 200, r.text
    doc = next(d for d in c.get("/api/kb").json()["docs"] if d["title"] == "供应商管理办法")
    assert doc["chunks"] >= 1 and doc["status"] == "已入库"
    hits = c.get("/api/kb/search", params={"q": "供应商黑名单制度"}).json()["hits"]
    assert hits and hits[0]["title"] == "供应商管理办法"


def test_prompts_are_real():
    from app import prompts
    items = TestClient(app).get("/api/prompts").json()["items"]
    assert any(x["body"] == prompts.TURN_SYSTEM for x in items)


def test_roster_import(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    saved = dict(config.ROSTER)
    try:
        c = TestClient(app)
        csv = "学号,姓名\n2024001,测试甲\n2024002,测试乙\n".encode("utf-8")
        r = c.post("/api/teacher/roster", data={"class_name": "会计2401班"}, files={"file": ("名单.csv", csv)}).json()
        assert r["students"] == ["测试甲", "测试乙"] and r["class"] == "会计2401班"
        o = c.get("/api/teacher/overview").json()
        assert o["roster"] == 2 and {x["no"] for x in o["students"] if not x["sid"]} == {"2024001", "2024002"}
        bad = c.post("/api/teacher/roster", files={"file": ("x.pdf", b"%PDF")})
        assert bad.status_code == 400
    finally:
        config.ROSTER.clear()
        config.ROSTER.update(saved)


def test_course_and_standard():
    c = TestClient(app)
    info = c.get("/api/course").json()
    assert info["current"] == "4.1" and not info["custom"]
    r = c.post("/api/teacher/course", json={"name": "财务大数据分析", "current": "2.1",
                                            "outline": "单元 1 认知\n1.1 转型 2\n单元 2 采集\n2.1 内部数据 4\n2.2 外部数据"})
    assert r.status_code == 200, r.text
    st = {t["no"]: t["st"] for u in r.json()["units"] for t in u["tasks"]}
    assert st == {"1.1": "done", "2.1": "doing", "2.2": "todo"}
    assert c.post("/api/teacher/course", json={"outline": "乱写", "current": "1"}).status_code == 400
    std = c.get("/api/case/standard").json()
    assert std["ratio_last"] == 37.97 and std["ratio_inv"] == 263.37 and std["min_pass"]["name"] == "Pilot 导丝"


def test_dataset_resource_not_indexed(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    c = TestClient(app)
    csv = ("证券代码,营业收入\n" + "\n".join(f"60{i:04d},{i * 1000}" for i in range(50))).encode("utf-8")
    r = c.post("/api/resources", data={"title": "行业利润表", "cat": "数据集"}, files={"file": ("行业.csv", csv)})
    assert r.status_code == 200, r.text
    doc = next(d for d in c.get("/api/kb").json()["docs"] if d["title"] == "行业利润表")
    assert doc["chunks"] == 0 and doc["status"] == "数据集，不参与检索"


def test_video_resource_streams_with_range(monkeypatch, tmp_path):
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setattr(resources, "MAX_VIDEO_BYTES", 1024 * 1024)
    monkeypatch.setattr(resources, "MAX_BYTES", 1000)            # 视频不受普通文件上限限制
    c = TestClient(app)
    raw = b"\0\0\0\x18ftypisom" + bytes(range(256)) * 200
    r = c.post("/api/resources", data={"title": "任务情境", "cat": "案例资料"}, files={"file": ("情境.mp4", raw)})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    part = c.get(f"/api/resources/{rid}/file", headers={"Range": "bytes=100-199"})
    assert part.status_code == 206 and part.content == raw[100:200]
    doc = next(d for d in c.get("/api/kb").json()["docs"] if d["title"] == "任务情境")
    assert doc["status"] == "视频 / 图片，不参与检索"
