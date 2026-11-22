"""课堂数据存盘：重启后学生进度和大屏都能恢复"""
import os

os.environ["LLM_MOCK"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app import store  # noqa: E402
from app.main import app  # noqa: E402


def test_sessions_survive_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "SAVE_PATH", tmp_path / "sessions.pkl")
    with TestClient(app) as c:                       # 进入 with 才会触发启动/关闭（lifespan）
        c.post("/api/teacher/reset")
        sid = c.post("/api/session", json={"name": "王子涵", "pc": "01"}).json()["sid"]
        c.post("/api/upload", data={"sid": sid, "use_sample": "true"})
        c.post("/api/chat", json={"sid": sid, "text": "营收占比 = 原材料采购金额 ÷ 营业收入总额 × 100%，生成大屏"})
        vid = store.get(sid).versions[-1].id
    assert (tmp_path / "sessions.pkl").exists()      # 关闭时已存盘
    store._sessions.clear()                          # 模拟重启：内存清空
    assert c.get(f"/api/versions/{vid}/dashboard.html").status_code == 404
    with TestClient(app) as c:
        assert store.get(sid) and store.get(sid).name == "01号机"
        r = c.get(f"/api/versions/{vid}/dashboard.html")
        assert r.status_code == 200 and "<html" in r.text.lower()
        assert c.get("/api/versions/nope/dashboard.html").status_code == 404
        c.post("/api/teacher/reset")


def test_old_save_gets_new_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "SAVE_PATH", tmp_path / "sessions.pkl")
    s = store.Session(id="x1", name="甲")
    del s.__dict__["cls"]                            # 模拟旧版本存档里没有 cls 字段
    store._fill_defaults(s)
    assert s.cls == ""
