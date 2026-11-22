"""访问口令与教师口令"""
import os

os.environ["LLM_MOCK"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app import auth  # noqa: E402
from app.main import app  # noqa: E402


def test_codes_off_by_default():
    c = TestClient(app)
    assert c.get("/api/teacher/overview").status_code == 200
    assert c.get("/api/auth/status").json() == {"access": False, "teacher_required": False, "teacher": True}


def test_access_and_teacher_codes(monkeypatch):
    monkeypatch.setattr(auth, "ACCESS_CODE", "kc2026")
    monkeypatch.setattr(auth, "TEACHER_CODE", "t-9527")
    auth._fails.clear()
    c = TestClient(app)
    assert c.get("/api/health").status_code == 401
    assert "访问口令" in c.get("/").text
    assert c.post("/api/auth/login", json={"kind": "a", "code": "wrong"}).status_code == 401
    assert c.post("/api/auth/login", json={"kind": "a", "code": "kc2026"}).status_code == 200
    assert c.get("/api/health").status_code == 200
    # 学生端要读的接口放行，教师数据和写操作需要教师口令
    assert c.get("/api/teacher/case").status_code == 200
    assert c.get("/api/teacher/overview").status_code == 403
    assert c.post("/api/notices", json={"title": "x", "body": "y"}).status_code == 403
    assert c.delete("/api/resources/abc").status_code == 403
    assert c.post("/api/auth/login", json={"kind": "t", "code": "t-9527"}).status_code == 200
    assert c.get("/api/teacher/overview").status_code == 200
    assert c.get("/api/auth/status").json()["teacher"] is True
    c.post("/api/auth/logout")
    assert c.get("/api/teacher/overview").status_code == 403


def test_login_throttle(monkeypatch):
    monkeypatch.setattr(auth, "ACCESS_CODE", "kc2026")
    auth._fails.clear()
    c = TestClient(app)
    for _ in range(10):
        auth.fail("testclient")
    assert c.post("/api/auth/login", json={"kind": "a", "code": "kc2026"}).status_code == 429
    auth._fails.clear()
