"""重置演示机位：只清这台机器上的记录，其他学生不受影响"""
import os

os.environ["LLM_MOCK"] = "1"
from fastapi.testclient import TestClient  # noqa: E402

from app import config, store  # noqa: E402
from app.main import app  # noqa: E402

c = TestClient(app)


def test_norm_pc():
    assert config.norm_pc("30") == config.norm_pc("30号") == config.norm_pc(" 30号机 ") == "30号机"
    assert config.norm_pc("5号机") == "05号机"


def test_reset_only_demo_seat():
    seat = config.demo_pc()
    a = c.post("/api/session", json={"name": "演示甲", "pc": seat.replace("号机", "")}).json()["sid"]
    b = c.post("/api/session", json={"name": "普通乙", "pc": "05"}).json()["sid"]
    assert store.get(a).pc == seat
    j = c.post("/api/teacher/demo-seat/reset").json()
    assert j["pc"] == seat and j["removed"] >= 1
    assert store.get(a) is None and store.get(b) is not None
    assert c.get(f"/api/inbox?sid={a}").status_code == 404        # 学生端据此自动刷新重来
    assert c.get("/api/teacher/overview").json()["demo_pc"] == seat


def test_join_by_seat_no_name():
    """平台不收集姓名：填了机位号就以机位号作为标识"""
    j = c.post("/api/session", json={"name": "某某", "pc": "7"}).json()
    assert j["name"] == j["pc"] == "07号机"


def test_rejoin_same_seat_resumes():
    """切换/重新签到到已有机位：接上原来的记录，不新建、不删除"""
    a = c.post("/api/session", json={"pc": "12"}).json()["sid"]
    j = c.post("/api/session", json={"pc": "12"}).json()
    assert j["sid"] == a and j["resumed"]
    assert c.get(f"/api/inbox?sid={a}").status_code == 200
    assert sum(1 for x in store.all_sessions() if x.pc == "12号机") == 1
    assert c.get("/api/seats").json()["12号机"]["submitted"] is False
    c.post("/api/teacher/demo-seat/reset")
    s = c.post("/api/session", json={"pc": config.demo_pc()}).json()["sid"]
    c.post("/api/teacher/demo-seat/reset")
    assert c.get(f"/api/inbox?sid={s}").json()["detail"] == "reset"
