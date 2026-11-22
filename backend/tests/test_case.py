import io
import os

os.environ["LLM_MOCK"] = "1"

import pandas as pd  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.main import app  # noqa: E402

c = TestClient(app)
S = config.SAMPLE


def _xl(df):
    b = io.BytesIO()
    df.to_excel(b, index=False)
    return b.getvalue()


def _other_company():
    """改造成“华康制药”：价格 ×1.3、表头换别名、只给 2023–2024 两年。"""
    det = pd.read_excel(os.path.join(S, "康佳医疗2024年重要原材料采购明细.xlsx"))
    buy = pd.read_excel(os.path.join(S, "康佳医疗2022-2024年原材料采购金额.xlsx")).pipe(lambda d: d[~d.iloc[:, 0].astype(str).str.startswith("2022")]).copy()
    rev = pd.read_excel(os.path.join(S, "康佳医疗2022-2024年营业收入总额.xlsx")).pipe(lambda d: d[~d.iloc[:, 0].astype(str).str.startswith("2022")]).copy()
    for col in det.columns:
        if "单价" in col or "市场" in col:
            det[col] = det[col].map(lambda x: round(x * 1.3, 4) if isinstance(x, (int, float)) else x)
    det = det.rename(columns={"原材料名称": "材料名称", "供应商": "供应商名称"})
    return [("files", ("华康制药明细.xlsx", _xl(det))), ("files", ("华康采购额.xlsx", _xl(buy))),
            ("files", ("华康营收.xlsx", _xl(rev)))]


def test_teacher_case_package_and_years():
    c.delete("/api/teacher/case")
    assert c.get("/api/teacher/case").json()["company"] == "康佳医疗"

    # 不合格的数据包被拒绝，不影响当前案例
    bad = c.post("/api/teacher/case", files=[("files", ("x.xlsx", _xl(pd.DataFrame({"客户": ["A"], "销售额": [1]}))))])
    assert bad.status_code == 400 and not c.get("/api/teacher/case").json()["custom"]

    r = c.post("/api/teacher/case", files=_other_company()).json()
    assert r["custom"] and r["company"] == "华康制药" and (r["first"], r["last"]) == ("2023", "2024")

    sid = c.post("/api/session", json={"name": "测试甲", "pc": "88"}).json()["sid"]
    up = c.post("/api/upload", data={"sid": sid, "use_sample": "true"}).json()
    assert up["case"]["company"] == "华康制药" and up["case"]["first"] == "2023"

    v = c.post("/api/chat", json={"sid": sid, "text": "营收占比 = 原材料采购金额 ÷ 营业收入总额 × 100%，生成大屏"}).json()
    ck = c.get(f"/api/versions/{v['version']['id']}/check").json()
    assert ck["ok"]
    html = c.get(f"/api/versions/{v['version']['id']}/dashboard.html").text
    assert "华康制药" in html and "康佳" not in html and "2023" in html

    assert c.delete("/api/teacher/case").json()["company"] == "康佳医疗"


def test_teacher_resource_upload(tmp_path, monkeypatch):
    from app import resources
    monkeypatch.setattr(resources, "DIR", tmp_path)
    monkeypatch.setattr(resources, "INDEX", tmp_path / "index.json")
    r = c.post("/api/resources", data={"title": "会计法（2024 修正）", "cat": "法律法规"},
               files={"file": ("会计法.pdf", b"%PDF-1.4 test", "application/pdf")})
    assert r.status_code == 200 and r.json()["cat"] == "法律法规"
    rid = r.json()["id"]
    items = c.get("/api/resources").json()["items"]
    assert items[0]["title"] == "会计法（2024 修正）" and items[0]["inline"]
    f = c.get(f"/api/resources/{rid}/file")
    assert f.content == b"%PDF-1.4 test" and f.headers["content-type"] == "application/pdf"
    assert c.post("/api/resources", files={"file": ("x.exe", b"MZ")}).status_code == 400
    assert c.delete(f"/api/resources/{rid}").json()["ok"] and c.get("/api/resources").json()["items"] == []


def test_notices(tmp_path, monkeypatch):
    from app import notices
    monkeypatch.setattr(notices, "PATH", tmp_path / "n.json")
    sid = c.post("/api/session", json={"name": "通知测试", "pc": "66"}).json()["sid"]
    a = c.post("/api/notices", json={"kind": "news", "title": "本周开展采购分析实训"}).json()
    b = c.post("/api/notices", json={"kind": "notice", "title": "请课前完成课前测", "body": "周三前完成", "pin": True}).json()
    assert b["pushed"] >= 1
    assert any("请课前完成课前测" in n["text"] for n in c.get("/api/inbox", params={"sid": sid}).json()["notices"])
    items = c.get("/api/notices").json()["items"]
    assert items[0]["id"] == b["id"] and {x["id"] for x in items} == {a["id"], b["id"]}
    assert c.post("/api/notices", json={"kind": "x", "title": "t"}).status_code == 400
    assert c.post("/api/notices", json={"kind": "news", "title": " "}).status_code == 400
    c.delete(f"/api/notices/{a['id']}")
    assert len(c.get("/api/notices").json()["items"]) == 1
