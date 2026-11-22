"""多个班级：新建、切换、改名、删除；教师端只统计当前班级"""
import os

os.environ["LLM_MOCK"] = "1"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config, roster  # noqa: E402
from app.main import app  # noqa: E402

c = TestClient(app)


@pytest.fixture(autouse=True)
def clean_roster(tmp_path, monkeypatch):
    monkeypatch.setattr(roster, "PATH", tmp_path / "roster.json")
    roster.load_saved()
    yield
    monkeypatch.undo()
    roster.load_saved()


def test_default_class_is_2501():
    j = c.get("/api/roster").json()
    assert j["class"] == "2501班" and [x["name"] for x in j["classes"]] == ["2501班"]


def test_class_lifecycle_and_scoping():
    c.post("/api/teacher/reset")
    a = c.post("/api/session", json={"name": "王子涵", "pc": "01"}).json()["sid"]
    j = c.post("/api/teacher/class", json={"action": "create", "name": "2502班"}).json()
    assert j["class"] == "2502班" and j["students"] == [] and len(j["classes"]) == 2
    # 新班级里看不到 2501 班的学生
    ov = c.get("/api/teacher/overview").json()
    assert ov["class"] == "2502班" and not any(x.get("sid") == a for x in ov["students"])
    b = c.post("/api/session", json={"name": "新同学", "pc": "02"}).json()["sid"]
    assert any(x.get("sid") == b for x in c.get("/api/teacher/overview").json()["students"])
    # 切回 2501 班：原来的学生还在，新同学不在
    c.post("/api/teacher/class", json={"action": "switch", "name": "2501班"})
    sids = {x.get("sid") for x in c.get("/api/teacher/overview").json()["students"]}
    assert a in sids and b not in sids
    # 改名后学生跟着走
    j = c.post("/api/teacher/class", json={"action": "rename", "name": "2501班", "new_name": "会计2501班"}).json()
    assert j["class"] == "会计2501班" and config.ROSTER["class"] == "会计2501班"
    assert a in {x.get("sid") for x in c.get("/api/teacher/overview").json()["students"]}
    assert c.post("/api/teacher/class", json={"action": "create", "name": "2502班"}).status_code == 400
    j = c.post("/api/teacher/class", json={"action": "delete", "name": "2502班"}).json()
    assert [x["name"] for x in j["classes"]] == ["会计2501班"]
    assert c.post("/api/teacher/class", json={"action": "delete", "name": "会计2501班"}).status_code == 400
    c.post("/api/teacher/reset")
